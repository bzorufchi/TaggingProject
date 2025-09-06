
# app/auth.py
from datetime import datetime, timedelta
import re
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .database import get_db
from .models import User, Role, UserRole, RoleEnum, UserSession
from .config import settings
from .utils import now_tehran  # زمان تهران (naive)

try:
    from zoneinfo import ZoneInfo 
except Exception:
    ZoneInfo = None

router = APIRouter()

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 12

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: timedelta | None = None):
    """JWT با exp استاندارد (UTC). زمان‌های DB را مستقل و با now_tehran می‌نویسیم."""
    expire_utc = datetime.utcnow() + (expires_delta or timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS))
    to_encode = data.copy()
    to_encode.update({"exp": expire_utc})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM), expire_utc


def _to_naive_tehran(dt: datetime | None) -> datetime | None:
    """هر datetime (aware/naive/UTC/…) را به تهرانِ naive تبدیل می‌کند."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    try:
        if ZoneInfo is not None:
            return dt.astimezone(ZoneInfo("Asia/Tehran")).replace(tzinfo=None)
    except Exception:
        pass
    return dt.replace(tzinfo=None)



def _ensure_role(db: Session, role_name: RoleEnum) -> Role:
    """
    نقش خواسته‌شده را برمی‌گرداند؛ اگر نبود می‌سازد.
    وابسته به id نیست؛ روی name کار می‌کند.
    """
    role = db.query(Role).filter(Role.name == role_name).first()
    if not role:
        role = Role(name=role_name)
        db.add(role)
        db.commit()
        db.refresh(role)
    return role


def _assign_role(db: Session, user_id: int, role: Role) -> None:
    """
    نقش را به کاربر می‌دهد؛ در صورت تکراری بودن، quietly نادیده می‌گیرد.
    """
    try:
        db.add(UserRole(user_id=user_id, role_id=role.id))
        db.commit()
    except IntegrityError:
        db.rollback() 


def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> User:
    cred_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="اعتبار توکن نامعتبر است. دوباره وارد شوید.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise cred_exc
    except JWTError:
        raise cred_exc

    sess = db.query(UserSession).filter_by(token=token).first()
    now_local = now_tehran()
    sess_exp = _to_naive_tehran(sess.expires_at) if sess else None

    if not sess or sess.revoked or (sess_exp and sess_exp < now_local):
        raise HTTPException(status_code=401, detail="توکن منقضی یا ابطال شده است")


    if int(user_id) != int(sess.user_id):
        raise HTTPException(status_code=401, detail="عدم انطباق سشن/توکن")

    user = db.query(User).filter(User.id == sess.user_id).first()
    if not user:
        raise cred_exc

    return user


def require_admin(current_user: User = Depends(get_current_user)):
    roles = [ur.role.name for ur in current_user.roles] if current_user.roles else []
    if RoleEnum.admin not in roles:
        raise HTTPException(status_code=403, detail="فقط ادمین مجاز است")
    return current_user



@router.post("/auth/token")
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    request: Request = None,  # برای ثبت user-agent و IP
):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور اشتباه است")

    token, _ = create_access_token({"sub": str(user.id)})

    ts = now_tehran()
    expire_local = ts + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)

    # (اختیاری) اگر می‌خوای فقط یک سشن فعال داشته باشه، قبلی‌ها رو revoke کن
    active_sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == user.id, UserSession.revoked == False)
        .all()
    )
    for s in active_sessions:
        s.revoked = True
        s.logged_out_at = ts
        if hasattr(s, "revoke_reason"):
            s.revoke_reason = "login_new_session"
        db.add(s)


    user.last_login = ts
    db.add(user)


    ua = request.headers.get("user-agent") if request else None
    ip = request.client.host if (request and request.client) else None
    db.add(UserSession(
        user_id=user.id,
        token=token,
        issued_at=ts,
        expires_at=expire_local,
        user_agent=ua,
        ip=ip
    ))
    db.commit()

    return {"access_token": token, "token_type": "bearer", "username": user.username}


@router.post("/auth/logout")
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme),
):
    ts = now_tehran()

    sess = (db.query(UserSession)
            .filter(UserSession.user_id == current_user.id,
                    UserSession.token == token,
                    UserSession.revoked == False)
            .first())
    if sess:
        sess.revoked = True
        sess.logged_out_at = ts
        if hasattr(sess, "revoke_reason"):
            sess.revoke_reason = "user_logout"
        db.add(sess)
        db.commit()

    return {"message": "با موفقیت خارج شدید"}


class SignupIn(BaseModel):
    username: str
    password: str


USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
PWD_UPPER = re.compile(r"[A-Z]")
PWD_LOWER = re.compile(r"[a-z]")
PWD_DIGIT = re.compile(r"[0-9]")


@router.post("/auth/signup")
def signup(
    payload: SignupIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    username = (payload.username or "").strip()
    password = payload.password or ""

    if not USERNAME_RE.fullmatch(username):
        raise HTTPException(status_code=400, detail="نام کاربری باید فقط لاتین/عدد/زیرخط و حداقل ۳ کاراکتر باشد.")

    if len(password) < 8 or not PWD_UPPER.search(password) or not PWD_LOWER.search(password) or not PWD_DIGIT.search(password):
        raise HTTPException(status_code=400, detail="رمز عبور باید حداقل ۸ کاراکتر و شامل حروف بزرگ، کوچک و عدد باشد.")

    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=400, detail="این نام کاربری وجود دارد")

    # ایجاد کاربر
    user = User(username=username, password_hash=get_password_hash(password))
    db.add(user)
    db.commit()
    db.refresh(user)

    # نقش پیش‌فرض: analyst
    analyst_role = _ensure_role(db, RoleEnum.analyst)
    _assign_role(db, user.id, analyst_role)

    return {
        "message": f"کاربر {username} با موفقیت ایجاد شد",
        "user_id": user.id,
        "default_role": "analyst"
    }

@router.get("/auth/me")
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    roles = [ur.role.name for ur in current_user.roles] if current_user.roles else []
    return {
        "id": current_user.id,
        "username": current_user.username,
        "roles": roles,
        "is_admin": RoleEnum.admin in roles
    }
