
# app/tasks.py
import os, sys
import requests
import pandas as pd
from time import perf_counter
from celery import Celery
from celery.exceptions import Ignore
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from .config import settings
from .database import SessionLocal
from .models import File, FileItem, Post, ItemStatus, FileStatus, ServiceStatus
from .utils import text_hash, now_tehran
from .logger import logger


# ------------------ Celery ------------------
celery = Celery("tagger", broker=settings.CELERY_BROKER_URL, backend=settings.CELERY_RESULT_BACKEND)

def _db_sess() -> Session:
    return SessionLocal()

def _mask(s: str) -> str:
    if not s:
        return ""
    return s.replace("taggingpass", "********")

@celery.on_after_configure.connect
def _print_boot_info(sender, **kwargs):
    print(
        f"[BOOT] broker={settings.CELERY_BROKER_URL}  backend={settings.CELERY_RESULT_BACKEND}\n"
        f"[BOOT] DATABASE_URL={_mask(getattr(settings, 'DATABASE_URL', ''))}\n"
        f"[BOOT] APIs: PLATFORM={settings.API_PLATFORM} AMNIATI={settings.API_AMNIATI} HAKEMIATI={settings.API_HAKEMIATI}",
        file=sys.stderr, flush=True
    )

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
    """
    1=مثبت, 0=منفی, 2=خنثی, None/unknown=نامشخص
    """
    if v is None:
        return "نامشخص"
    s = str(v).strip()
    if s.isdigit():
        code = int(s)
        return {1: "مثبت", 0: "منفی", 2: "خنثی"}.get(code, "نامشخص")
    if s in ("مثبت", "منفی", "خنثی"):
        return s
    return "نامشخص"

def _detect_text_col(df: pd.DataFrame) -> str:
    cols = [str(c).strip() for c in df.columns]
    for c in ("متن", "text", "Text", "پیام"):
        if c in cols:
            return c
    return cols[0] if cols else None

def _compute_mortabet(roikard: str):
    if roikard == "نامشخص":
        return None
    # مثبت/منفی ⇒ True ، خنثی ⇒ False
    return True if roikard in ("مثبت", "منفی") else False

def _compute_fully_tagged_4(roikard, mortabet, amniati, hakemiati) -> bool:
    """
    fully_tagged = True فقط وقتی هر ۴ تگ معلوم باشند:
      - roikard ∈ {"مثبت","منفی","خنثی"}
      - mortabet is not None
      - amniati is not None
      - hakemiati is not None
    """
    return (roikard in ("مثبت", "منفی", "خنثی")) \
        and (mortabet is not None) \
        and (amniati is not None) \
        and (hakemiati is not None)


def _svc_mark_ok(name: str):
    db = _db_sess()
    try:
        row = db.query(ServiceStatus).filter(ServiceStatus.service == name).first()
        if not row:
            row = ServiceStatus(service=name)
        row.in_use = True
        row.last_ok_at = now_tehran()
        db.add(row)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()

def _svc_mark_err(name: str, err: Exception | str):
    db = _db_sess()
    try:
        row = db.query(ServiceStatus).filter(ServiceStatus.service == name).first()
        if not row:
            row = ServiceStatus(service=name)
        row.in_use = False
        row.last_error_at = now_tehran()
        row.last_error = (str(err) if err is not None else "")[:1000]
        db.add(row)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def call_platform_api(text: str):
    clean = _normalize_text(text)
    if not clean:
        raise ValueError("call_platform_api: empty text")
    try:
        data = _post_json(settings.API_PLATFORM, {"text": clean}, timeout=20)
        raw_label = data.get("label")
        roikard = _map_roikard(raw_label)
        _svc_mark_ok("platform")
        return roikard
    except Exception as e:
        _svc_mark_err("platform", e)
        raise

def call_amniati_api(text: str):
    clean = _normalize_text(text)
    if not clean:
        raise ValueError("call_amniati_api: empty text")
    try:
        data = _post_json(settings.API_AMNIATI, {"text": clean}, timeout=20)
        lbl = data.get("label")
        _svc_mark_ok("amniati")
        if lbl is None:
            return None
        return bool(lbl)
    except Exception as e:
        _svc_mark_err("amniati", e)
        raise

def call_hakemiati_api(text: str):
    clean = _normalize_text(text)
    if not clean:
        raise ValueError("call_hakemiati_api: empty text")
    try:
        data = _post_json(settings.API_HAKEMIATI, {"text": clean}, timeout=20)
        lbl = data.get("label")
        _svc_mark_ok("hakemiati")
        if lbl is None:
            return None
        return bool(lbl)
    except Exception as e:
        _svc_mark_err("hakemiati", e)
        raise

def _build_output_excel_from_db(file_obj: File) -> str:
    """
    از داده‌های ذخیره‌شدهٔ DB خروجی می‌سازیم:
      ستون‌ها: 'مرتبط'، 'رویکرد'، 'امنیتی'، 'حاکمیتی'
    """
    df = pd.read_excel(file_obj.upload_path)
    text_col = _detect_text_col(df)
    if text_col is None:
        raise ValueError("ستون متن یافت نشد")

    # اطمینان از وجود ستون‌های خروجی
    for col in ["مرتبط", "رویکرد", "امنیتی", "حاکمیتی"]:
        if col not in df.columns:
            df[col] = ""

    db = _db_sess()
    try:
        items = (
            db.query(FileItem)
              .filter(FileItem.file_id == file_obj.id)
              .order_by(FileItem.row_index)
              .all()
        )
        def _yn_unknown(b):
            return "نامشخص" if b is None else ("بله" if b else "خیر")

        for it in items:
            p = it.post
            idx = it.row_index - 1  # DataFrame صفر-مبنا

            r = (p.roikard or "نامشخص") if p is not None else "نامشخص"
            df.at[idx, "رویکرد"] = r
            if p is None:
                df.at[idx, "مرتبط"] = "نامشخص"
                df.at[idx, "امنیتی"] = "نامشخص"
                df.at[idx, "حاکمیتی"] = "نامشخص"
                continue

            if r == "نامشخص":
                df.at[idx, "مرتبط"] = "نامشخص"
            else:
                df.at[idx, "مرتبط"] = _yn_unknown(p.mortabet)

            df.at[idx, "امنیتی"]  = _yn_unknown(p.amniati)
            df.at[idx, "حاکمیتی"] = _yn_unknown(p.hakemiati)

    finally:
        db.close()

    base, _ = os.path.splitext(file_obj.original_filename or "output.xlsx")
    out_name = f"{base}_Tagged.xlsx"
    out_path = os.path.join(settings.OUTPUT_DIR, out_name)
    os.makedirs(settings.OUTPUT_DIR, exist_ok=True)
    df.to_excel(out_path, index=False, engine="openpyxl")
    return out_path

@celery.task(name="app.tasks.import_file", bind=True, max_retries=3)
def import_file(self, file_id: int):
    print(f"[IMPORT] Start file_id={file_id}", file=sys.stderr, flush=True)
    db = _db_sess()
    try:
        f = db.get(File, file_id)
        if not f:
            print(f"[IMPORT] file_id={file_id} NOT FOUND in DB", file=sys.stderr, flush=True)
            return False

        if hasattr(f, "is_active") and not f.is_active:
            print(f"[IMPORT] file_id={file_id} is INACTIVE, ignore", file=sys.stderr, flush=True)
            return False

        f.status = FileStatus.importing
        f.processed_rows = 0
        db.commit()

        df = pd.read_excel(f.upload_path)
        text_col = _detect_text_col(df)
        if text_col is None:
            raise ValueError("ستون متن در فایل ورودی یافت نشد.")
        df[text_col] = df[text_col].apply(_normalize_text)

        f.total_rows = len(df)
        db.commit()

        platform = f.platform
        created_items = 0

        for idx, text in enumerate(df[text_col].tolist(), start=1):
            norm_text = _normalize_text(text)
            h = text_hash(norm_text or "")

            post = db.query(Post).filter(Post.platform == platform, Post.text_hash == h).first()
            if not post:
                post = Post(platform=platform, text_hash=h, text=(norm_text or ""))
                db.add(post); db.commit(); db.refresh(post)

            item = FileItem(file_id=f.id, row_index=idx, post_id=post.id, status=ItemStatus.pending)
            db.add(item)
            try:
                db.commit()
                created_items += 1
            except Exception:
                db.rollback()

        f.status = FileStatus.waiting
        db.commit()

        # صف پردازش + ذخیره task_id پردازش
        proc = process_file.delay(file_id)
        f.task_id = proc.id
        db.commit()

        print(
            f"[IMPORT] Done file_id={file_id} rows={f.total_rows} items={created_items}; enqueued process task {f.task_id}",
            file=sys.stderr, flush=True
        )
        return True

    except Exception as e:
        print(f"[IMPORT][ERROR] file_id={file_id} {e}", file=sys.stderr, flush=True)
        raise
    finally:
        db.close()


@celery.task(
    name="app.tasks.process_file",
    bind=True,
    autoretry_for=(requests.exceptions.RequestException,),
    retry_backoff=True,
    max_retries=5,
)
def process_file(self, file_id: int):
    print(f"[PROCESS] Start file_id={file_id}", file=sys.stderr, flush=True)
    db = _db_sess()
    try:
        file = db.get(File, file_id)
        if not file:
            print(f"[PROCESS] file_id={file_id} NOT FOUND", file=sys.stderr, flush=True)
            return False

        # احترام به لغو/عدم فعالیت
        if file.status == FileStatus.cancelled or (hasattr(file, "is_active") and not file.is_active):
            print(f"[PROCESS] file_id={file_id} CANCELLED/INACTIVE before start", file=sys.stderr, flush=True)
            raise Ignore()

        file.status = FileStatus.processing
        if file.processed_rows is None:
            file.processed_rows = 0
        db.commit()

        batch_size = 50
        total_tagged_in_run = 0

        while True:
            # چک لغو/عدم فعالیت در هر دور
            db.refresh(file)
            if file.status == FileStatus.cancelled or (hasattr(file, "is_active") and not file.is_active):
                print(f"[PROCESS] file_id={file_id} CANCELLED/INACTIVE mid-run", file=sys.stderr, flush=True)
                raise Ignore()

            items = (
                db.query(FileItem)
                .filter(
                    FileItem.file_id == file_id,
                    FileItem.status.in_([ItemStatus.pending, ItemStatus.processing]),
                )
                .order_by(FileItem.row_index)
                .limit(batch_size)
                .all()
            )
            if not items:
                break

            for item in items:
                # چک لغو قبل از هر آیتم
                db.refresh(file)
                if file.status == FileStatus.cancelled or (hasattr(file, "is_active") and not file.is_active):
                    print(f"[PROCESS] file_id={file_id} CANCELLED/INACTIVE mid-items", file=sys.stderr, flush=True)
                    raise Ignore()

                item.status = ItemStatus.processing
                db.commit()

                p = item.post
                try:
                    text = _normalize_text(p.text)
                    if not text:
                        item.status = ItemStatus.failed
                        item.error_message = "empty_text"
                        db.commit()
                        file.processed_rows = (file.processed_rows or 0) + 1
                        db.commit()
                        continue

                    t0 = perf_counter()

                    # فراخوانی APIها (هر کدام ممکنه استثناء بدهند)
                    try:
                        roikard = call_platform_api(text)
                    except Exception:
                        roikard = "نامشخص"

                    try:
                        amniati = call_amniati_api(text)
                    except Exception:
                        amniati = None

                    try:
                        hakemiati = call_hakemiati_api(text)
                    except Exception:
                        hakemiati = None

                    dt = perf_counter() - t0
                    logger.info(
                        f"[ITEM OK] file_id={file_id} item_id={item.id} row={item.row_index} took={dt:.2f}s "
                        f"roikard={roikard} amniati={amniati} hakemiati={hakemiati}"
                    )

                    # --- ذخیره روی Post ---
                    p.roikard   = roikard
                    p.mortabet  = _compute_mortabet(roikard)
                    p.amniati   = amniati
                    p.hakemiati = hakemiati
                    # فقط وقتی هر چهار تگ معلوم باشند ⇒ True
                    p.fully_tagged = _compute_fully_tagged_4(p.roikard, p.mortabet, p.amniati, p.hakemiati)

                    db.add(p)
                    db.commit()

                    # --- وضعیت آیتم ---
                    item.status = ItemStatus.tagged
                    db.add(item)
                    db.commit()
                    total_tagged_in_run += 1

                    # پیشرفت فایل
                    file.processed_rows = (file.processed_rows or 0) + 1
                    db.commit()

                except Exception as e:
                    logger.exception(
                        f"[ITEM FAIL] file_id={file_id} item_id={item.id} row={item.row_index} text_len={len(p.text or '')}",
                        extra={"file_id": file.id, "file_item_id": item.id, "user_id": file.user_id}
                    )
                    item.status = ItemStatus.failed
                    item.error_message = str(e)[:500]
                    db.add(item)
                    db.commit()
                    file.processed_rows = (file.processed_rows or 0) + 1
                    db.commit()
                    continue

        # جمع‌بندی وضعیت‌ها
        counts = dict(
            tagged=db.query(func.count(FileItem.id)).filter(FileItem.file_id == file_id, FileItem.status == ItemStatus.tagged).scalar() or 0,
            failed=db.query(func.count(FileItem.id)).filter(FileItem.file_id == file_id, FileItem.status == ItemStatus.failed).scalar() or 0,
            pending=db.query(func.count(FileItem.id)).filter(FileItem.file_id == file_id, FileItem.status == ItemStatus.pending).scalar() or 0,
            processing=db.query(func.count(FileItem.id)).filter(FileItem.file_id == file_id, FileItem.status == ItemStatus.processing).scalar() or 0,
        )

        # ایمن‌سازی پیشرفت
        file.processed_rows = counts["tagged"] + counts["failed"]
        db.commit()

        # وضعیت نهایی فایل
        db.refresh(file)
        if file.status != FileStatus.cancelled and (hasattr(file, "is_active") == False or file.is_active):
            file.status = FileStatus.done if counts["failed"] <= settings.MAX_ACCEPTABLE_FAILURES else FileStatus.failed
            db.commit()

            # خروجی نهایی از DB (بدون فراخوانی مجدد API)
            try:
                out_path = _build_output_excel_from_db(file)
                file.output_path = out_path
                db.commit()
                print(f"[PROCESS] Output ready at {out_path}", file=sys.stderr, flush=True)
            except Exception as e:
                logger.exception(
                    f"[PROCESS][OUTPUT ERROR] file_id={file_id} {e}",
                    extra={"file_id": file.id, "user_id": file.user_id}
                )

        print(
            f"[PROCESS] Done file_id={file_id} tagged_in_run={total_tagged_in_run} status={file.status} failed={counts['failed']}",
            file=sys.stderr, flush=True
        )
        return True

    except Ignore:
        try:
            if file and file.status != FileStatus.cancelled:
                file.status = FileStatus.cancelled
                db.commit()
        except Exception:
            pass
        return False

    except Exception as e:
        print(f"[PROCESS][ERROR] file_id={file_id} {e}", file=sys.stderr, flush=True)
        logger.exception(
            f"[PROCESS][FATAL] file_id={file_id} {e}",
            extra={"file_id": file_id, "user_id": getattr(file, 'user_id', None)}
        )
        raise

    finally:
        db.close()
