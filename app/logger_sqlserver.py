# logger_sqlserver.py
# -*- coding: utf-8 -*-
import logging
import pyodbc
from typing import Optional


class SqlServerHandler(logging.Handler):
    """
    logging.Handler که هر رکورد را در جدول dbo.error_logs درج می‌کند.
    ستون‌های جدول: id, when, file_id, file_item_id, user_id, service, message
    """

    def __init__(self, conn_str: str, table: str = "dbo.error_logs"):
        super().__init__()
        self.conn_str = conn_str
        self.table = table
        self.cnxn = pyodbc.connect(self.conn_str, autocommit=True)

        self._sql = f"""
        INSERT INTO {self.table} ([when], file_id, file_item_id, user_id, [service], [message])
        VALUES (SYSUTCDATETIME(), ?, ?, ?, ?, ?);
        """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            cur = self.cnxn.cursor()

            service = record.name or "App"
            msg = self.format(record)

            # مقادیر سفارشی از رکورد (اگر پاس داده نشد → None)
            file_id = getattr(record, "file_id", None)
            file_item_id = getattr(record, "file_item_id", None)
            user_id = getattr(record, "user_id", None)

            # اگر مقدار منفی یا صفر بود → None
            if not file_id or file_id <= 0:
                file_id = None
            if not file_item_id or file_item_id <= 0:
                file_item_id = None
            if not user_id or user_id <= 0:
                user_id = None

            cur.execute(self._sql, file_id, file_item_id, user_id, service, msg)
            cur.close()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        try:
            if hasattr(self, "cnxn") and self.cnxn:
                self.cnxn.close()
        finally:
            super().close()


def log_error(conn_str: str, service: str, message: str,
              file_id: Optional[int] = None,
              file_item_id: Optional[int] = None,
              user_id: Optional[int] = None,
              table: str = "dbo.error_logs") -> None:
    """
    تابع ساده برای درج مستقیم—اگر logging نمی‌خواهید.
    """
    sql = f"""
    INSERT INTO {table} ([when], file_id, file_item_id, user_id, [service], [message])
    VALUES (SYSUTCDATETIME(), ?, ?, ?, ?, ?);
    """

    # اگر مقدار نداشتی → None
    if not file_id or file_id <= 0:
        file_id = None
    if not file_item_id or file_item_id <= 0:
        file_item_id = None
    if not user_id or user_id <= 0:
        user_id = None

    with pyodbc.connect(conn_str, autocommit=True) as cn:
        cn.execute(sql, file_id, file_item_id, user_id, service, message)


if __name__ == "__main__":
    CONN_STR = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        "SERVER=localhost;"
        "DATABASE=TaggingDB;"
        "Trusted_Connection=yes;"
        "TrustServerCertificate=yes;"
    )

    logger = logging.getLogger("FileService")
    logger.setLevel(logging.INFO)
    handler = SqlServerHandler(CONN_STR)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    handler.setFormatter(fmt)
    logger.addHandler(handler)

    # لاگ ساده
    logger.info("Service started")

    # نمونه‌ی خطا (اینجا هنوز تستیه؛ در پروژه واقعی extra باید از فایل/کاربر پاس داده بشه)
    try:
        1 / 0
    except Exception:
        logger.exception(
            "Failed to process",
            extra={"file_id": 1, "user_id": 2}  # ← در پروژه واقعی این‌ها از DB پر میشه
        )

    # درج مستقیم
    log_error(CONN_STR, service="OneOff", message="Manual log test", file_id=1, user_id=2)
