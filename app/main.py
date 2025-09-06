
# app/main.py
import os
from datetime import datetime
import pandas as pd
import requests
from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import desc
from .config import settings
from .database import Base, engine, get_db, SessionLocal
from .models import (
    User, Role, UserRole, RoleEnum,
    File as FileModel, FileItem, Post,
    FileStatus, ItemStatus
)
from .utils import ROIKARD_MAP
from .tasks import import_file, process_file
from .tasks import celery as celery_app
from .auth import router as auth_router, get_current_user, get_password_hash, require_admin

app = FastAPI(title=settings.APP_NAME)
app.include_router(auth_router)

def _normalize_text(x):
    if x is None:
        return None
    if not isinstance(x, str):
        x = str(x)
    x = x.replace("\u200c", " ").strip()
    return x or None

def _post_json(url, payload, timeout=15):
    r = requests.post(url, json=payload, headers={"Accept": "application/json"}, timeout=timeout)
    if r.status_code == 422:
        try:
            detail = r.json()
        except Exception:
            detail = r.text
        raise requests.HTTPError(f"422 Validation Error from {url}: {detail}", response=r)
    r.raise_for_status()
    return r.json()

def _map_roikard(v):
    if v is None:
        return "نامشخص"
    s = str(v).strip()
    if s.isdigit():
        code = int(s)
        return {1: "مثبت", 0: "منفی", 2: "خنثی"}.get(code, "نامشخص")
    if s in ("مثبت", "منفی", "خنثی"):
        return s
    return "نامشخص"

BASE_DIR = os.path.dirname(__file__)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    os.makedirs(settings.OUTPUT_DIR, exist_ok=True)
    db = SessionLocal()
    try:
        # نقش‌ها
        if db.query(Role).count() == 0:
            db.add_all([Role(name=RoleEnum.admin), Role(name=RoleEnum.analyst)])
            db.commit()

        # ادمین
        admin = db.query(User).filter(User.username == "admin").first()
        if not admin:
            admin = User(username="admin", password_hash=get_password_hash("admin123"))
            db.add(admin); db.commit(); db.refresh(admin)
            admin_role = db.query(Role).filter(Role.name == RoleEnum.admin).first()
            db.add(UserRole(user_id=admin.id, role_id=admin_role.id)); db.commit()
    finally:
        db.close()

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request, "app_name": settings.APP_NAME})

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request, "app_name": settings.APP_NAME})

@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return templates.TemplateResponse("signup.html", {"request": request, "app_name": settings.APP_NAME})


@app.post("/upload")
def upload_excel(
    file: UploadFile = File(...),
    platform: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if platform not in ("twitter", "instagram"):
        raise HTTPException(status_code=400, detail="platform must be twitter/instagram")

    safe_name = f"{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{file.filename}"
    save_path = os.path.join(settings.UPLOAD_DIR, safe_name)
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    with open(save_path, "wb") as f:
        f.write(file.file.read())

    frow = FileModel(
        user_id=user.id,
        platform=platform,
        original_filename=file.filename,
        upload_path=save_path,
        status=FileStatus.importing,
        total_rows=0,
        processed_rows=0
    )
    db.add(frow); db.commit(); db.refresh(frow)

    task = import_file.delay(frow.id)
    frow.task_id = task.id   # در import_file بعداً با task_id پردازش جایگزین می‌شود
    db.commit()

    print(f"[UPLOAD] queued file_id={frow.id} task_id={frow.task_id}")
    return {"file_id": frow.id, "status": frow.status, "task_id": frow.task_id}

@app.get("/files")
def list_files(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        db.query(FileModel)
          .filter(FileModel.user_id == user.id, FileModel.is_active == True)
          .order_by(FileModel.created_at.desc())
          .all()
    )
    out = []
    for f in rows:
        progress = int((f.processed_rows / f.total_rows) * 100) if f.total_rows else 0
        out.append({
            "file_id": f.id,
            "platform": f.platform,
            "filename": f.original_filename,
            "status": f.status,         # استرینگ enum
            "progress": progress,
            "created_at": f.created_at,
            "updated_at": f.updated_at
        })
    return out

@app.get("/status/{file_id}")
def file_status(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    f = db.get(FileModel, file_id)
    if not f or f.user_id != user.id:
        raise HTTPException(404, "File not found")
    progress = int((f.processed_rows / f.total_rows) * 100) if f.total_rows else 0
    download_url = f"/download/{f.id}" if f.status == FileStatus.done else None
    return {
        "file_id": f.id,
        "status": f.status,
        "processed_rows": f.processed_rows,
        "total_rows": f.total_rows,
        "progress": progress,
        "download_url": download_url,
        "created_at": f.created_at,
        "updated_at": f.updated_at
    }

@app.get("/download/{file_id}")
def download_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """
    دانلود سریع: فقط اگر خروجی از قبل توسط تسک ساخته و روی دیسک موجود باشد.
    اینجا دیگر هیچ برچسب‌زنی/ساخت فایلی انجام نمی‌شود تا کلیک دانلود کند نشود.
    """
    f = db.get(FileModel, file_id)
    if not f or f.user_id != user.id:
        raise HTTPException(404, "File not found")

    if f.output_path and os.path.exists(f.output_path):
        out_name = os.path.basename(f.output_path)
        return FileResponse(
            path=f.output_path,
            filename=out_name,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Cache-Control": "no-store"}
        )

    # اگر خروجی هنوز ساخته نشده باشد
    raise HTTPException(400, "خروجی هنوز آمادهٔ دانلود نیست")

# ----------------- Debug -----------------
@app.get("/debug/health", include_in_schema=False)
def debug_health(db: Session = Depends(get_db), user=Depends(get_current_user)):
    try:
        pongs = celery_app.control.ping(timeout=2.0)
    except Exception as e:
        pongs = [{"error": str(e)}]
    last = db.query(FileModel).filter(FileModel.user_id == user.id).order_by(desc(FileModel.id)).first()
    return {
        "celery_ping": pongs,
        "env": {
            "broker": settings.CELERY_BROKER_URL,
            "backend": settings.CELERY_RESULT_BACKEND,
            "database": getattr(settings, "DATABASE_URL", ""),
        },
        "last_file": {
            "id": last.id if last else None,
            "status": last.status if last else None,
            "total_rows": last.total_rows if last else None,
            "processed_rows": last.processed_rows if last else None,
        }
    }

@app.post("/debug/requeue-last", include_in_schema=False)
def requeue_last(db: Session = Depends(get_db), user=Depends(get_current_user)):
    f = db.query(FileModel).filter(FileModel.user_id == user.id).order_by(desc(FileModel.id)).first()
    if not f:
        raise HTTPException(404, "no file")
    task = import_file.delay(f.id)
    f.task_id = task.id; db.commit()
    return {"file_id": f.id, "task_id": f.task_id, "status": f.status}

@app.post("/debug/process-sync/{file_id}", include_in_schema=False)
def process_sync(file_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    f = db.get(FileModel, file_id)
    if not f or f.user_id != user.id:
        raise HTTPException(404, "file not found")
    import_file.run(f.id)
    process_file.run(f.id)
    db.refresh(f)
    return {"file_id": f.id, "status": f.status, "processed_rows": f.processed_rows, "total_rows": f.total_rows}

# ----------------- حذف و لغو -----------------
@app.delete("/files/{file_id}")
def soft_delete_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    f = db.get(FileModel, file_id)
    if not f or f.user_id != user.id:
        raise HTTPException(404, "File not found")
    if f.status == FileStatus.processing:
        raise HTTPException(400, "Cannot remove while processing")
    f.is_active = False
    db.commit()
    return {"detail": "File removed from list", "file_id": f.id}

@app.delete("/files/{file_id}/cancel")
def cancel_file(file_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    f = db.get(FileModel, file_id)
    if not f or f.user_id != user.id:
        raise HTTPException(404, "File not found")

    # تغییر وضعیت فایل به لغو
    f.status = FileStatus.cancelled
    db.commit()

    # تلاش برای revoke تسک (در صورتی که تسک Celery وجود داشته باشد)
    if f.task_id:
        try:
            celery_app.control.revoke(f.task_id, terminate=True, signal="SIGKILL")
        except Exception as e:
            print("Revoke error:", e)

    return {"detail": "File cancelled", "file_id": f.id}
