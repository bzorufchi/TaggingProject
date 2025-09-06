# Dockerfile (ریشه پروژه)
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# وابستگی‌های لازم برای pyodbc/MS SQL
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl gnupg2 unixodbc unixodbc-dev gcc g++ build-essential \
 && curl https://packages.microsoft.com/keys/microsoft.asc | apt-key add - \
 && curl https://packages.microsoft.com/config/debian/12/prod.list > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update && ACCEPT_EULA=Y apt-get install -y msodbcsql18 \
 && rm -rf /var/lib/apt/lists/*

# نصب پکیج‌ها
COPY requirements.txt ./requirements.txt
COPY requirements-windows.txt ./requirements-windows.txt
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir -r requirements-windows.txt
# کد
COPY app ./app
COPY storage ./storage

# پوشه‌های داده
RUN mkdir -p /data/uploads /data/outputs

# اجرای وب‌سرور، فرمانِ ورکر را در Compose override می‌کنیم
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
