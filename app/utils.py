import hashlib

ROIKARD_MAP = {0: "منفی", 1: "مثبت", 2: "خنثی"}

def text_hash(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


# utils.py
from datetime import datetime
from zoneinfo import ZoneInfo  

def now_tehran():
    # زمان محلی تهران اما بدون tzinfo (naive)
    return datetime.now(ZoneInfo("Asia/Tehran")).replace(tzinfo=None)

