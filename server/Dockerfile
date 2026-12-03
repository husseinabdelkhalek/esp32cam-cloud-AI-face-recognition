# استخدام نسخة بايثون خفيفة
FROM python:3.9-slim

# تحديث النظام وتثبيت مكتبات C++ المطلوبة لـ dlib و OpenCV
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    libgl1-mesa-glx \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# تحديد مجلد العمل
WORKDIR /code

# نسخ ملفات المشروع للسيرفر
COPY . /code

# تثبيت مكتبات البايثون
RUN pip install --no-cache-dir -r requirements.txt

# تشغيل السيرفر على بورت 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]