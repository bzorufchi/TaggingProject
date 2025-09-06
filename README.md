Tagging App (FastAPI + Celery + Redis + SQL Server)
سامانه‌ی برچسب‌گذاری متن با FastAPI (وب‌اپ)، Celery (ورکر آسنکرون)، Redis (Broker/Backend)، و SQL Server برای ذخیره‌سازی.

نکتهٔ محیطی: اگر به سرورهای داخلی (SQL Server یا وب‌سرویس‌ها) وصل می‌شوید، VPN (Kerio) را روشن کنید و مطمئن شوید Docker/Redis در حال اجراست.

امکانات

احراز هویت JWT و نقش‌ها (ادمین / کارشناس)

آپلود اکسل و انتخاب پلتفرم (Twitter/Instagram)

صف پردازش با Celery (تحمل قطعی و ادامه‌پذیر)

ثبت کامل وضعیت در دیتابیس: فایل‌ها، ردیف‌ها، لاگ خطا

جلوگیری از تکرار با sha256(text) + پلتفرم (Unique)

دانلود خروجی اکسل در هر زمان (ساخته‌شده از DB)

مانیتور سرویس‌ها در جدول service_status

مقداردهی خودکار کاربر ادمین در اولین اجرا (admin / admin123)


ساختار پروژه
app/
 ├─ main.py                # وب‌اپ FastAPI (Uvicorn)
 ├─ tasks.py               # تسک‌های Celery
 ├─ models.py              # مدل‌های SQLAlchemy
 ├─ database.py            # اتصال DB (SQL Server via pyodbc)
 ├─ config.py              # تنظیمات و متغیرهای محیطی
 ├─ utils.py, logger*.py   # ابزار و لاگ
 ├─ static/, templates/    # فایل‌های UI
storage/
Dockerfile
docker-compose.yml
docker-compose.prod.yml
requirements.txt
requirements-windows.txt


پیکربندی (Environment)
مقادیر پیش‌فرض در app/config.py خوانده می‌شوند. می‌توانید با .env یا متغیرهای محیطی تنظیم کنید:
# نمونه‌ی .env
APP_NAME=Tagging App
SECRET_KEY=CHANGE_ME_SECRET

# اتصال به SQL Server (ODBC Driver 17/18)
# نمونه 1: Windows Integrated
DATABASE_URL=mssql+pyodbc://@localhost/TaggingDB?driver=ODBC+Driver+17+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
# نمونه 2: با یوزر/پسورد
# DATABASE_URL=mssql+pyodbc://USER:PASS@HOST/TaggingDB?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes

# مسیرها (برای ذخیره فایل‌ها)
BASE_DIR=
STORAGE_DIR=
UPLOAD_DIR=
OUTPUT_DIR=

# وب‌سرویس‌های برچسب‌زن (پیش‌فرض‌های پروژه)
API_PLATFORM=http://10.0.0.16:8219/predict
API_AMNIATI=http://10.0.0.16:8220/predict
API_HAKEMIATI=http://10.0.0.16:8221/predict

# Celery / Redis
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1


مسیرهای UPLOAD_DIR و OUTPUT_DIR باید وجود داشته باشند و دسترسی نوشتن داشته باشند (پیش‌فرض داخل پوشه‌ی storage/ ساخته می‌شوند).


اجرای محلی (بدون Docker)
1) پیش‌نیازها

Python 3.11+

Redis (می‌توانید با Docker بالا بیاورید)

SQL Server و ODBC Driver 17/18

ویندوز: نصب Microsoft ODBC Driver + pyodbc

درایور را دقیقاً همان‌طور که در DATABASE_URL نوشته‌اید نصب کنید.

2) نصب وابستگی‌ها

python -m venv .venv
# Windows:
.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements-windows.txt
# Linux/Mac:
# source .venv/bin/activate
# pip install -r requirements.txt


اجرای redis
docker run -d --name tagging-redis -p 6379:6379 redis:7-alpine

اجرای Worker (Celery)روی ویندوز حتماً از -P solo استفاده کنید.

celery -A app.tasks.celery worker -l INFO -P solo

اجرای API (Uvicorn)
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

صفحه‌ها:

http://127.0.0.1:8000/ (آپلود)

http://127.0.0.1:8000/dashboard (وضعیت)

ورود پیش‌فرض: admin / admin123 (در اولین اجرا ساخته می‌شود)


روند پردازش

کاربر اکسل را آپلود می‌کند → رکورد files ساخته می‌شود.

تسک import_file، سطرها را به file_items و posts تبدیل می‌کند.

تسک process_file، برای هر ردیف سه وب‌سرویس را صدا می‌زند و نتیجه را در posts ذخیره می‌کند.

فیلد fully_tagged وقتی TRUE می‌شود که هر سه برچسب مقدار داشته باشند:

roikard ∈ {مثبت/منفی/خنثی} (≠ "نامشخص")

amniati ∈ {True/False} (≠ None)

hakemiati ∈ {True/False} (≠ None)

خروجی اکسل از داده‌های DB ساخته می‌شود و از /download/{file_id} قابل دریافت است.


مسیرهای دیباگ

GET /debug/health : وضعیت ورکر/محیط

POST /debug/requeue-last : صف‌بندی مجدد آخرین فایل

POST /debug/process-sync/{file_id} : اجرای هم‌زمان (برای تست)




