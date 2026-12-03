import cv2
import requests
import time
import threading

# ==========================================
# إعدادات السيرفر والكاميرا الوهمية (اللاب توب)
# ==========================================
HF_HOST = "https://YOUR-USERNAME-YOUR-SPACE.hf.space"
CAMERA_ID = "laptop_cam"  # ده الـ ID بتاع اللاب توب (مختلف عن الـ ESP32)

start_sending = False
last_capture_time = 0
last_command_check = 0
CAPTURE_INTERVAL = 3.0  # إرسال صورة كل 3 ثواني
COMMAND_INTERVAL = 4.0  # فحص الأوامر من الموقع كل 4 ثواني

# دالة فحص أوامر التشغيل (Go / Stop) من السيرفر
def check_command():
    global start_sending
    try:
        url = f"{HF_HOST}/get_camera_mode/{CAMERA_ID}"
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get("mode") == "go":
                if not start_sending:
                    print("\n▶️ ==== تم تفعيل إرسال الصور بأمر من الموقع ====\n")
                    start_sending = True
            else:
                if start_sending:
                    print("\n⏸️ ==== تم إيقاف الإرسال بأمر من الموقع ====\n")
                    start_sending = False
    except Exception as e:
        print("فشل الاتصال للسؤال عن الأوامر.")

# دالة إرسال الصورة للسيرفر للتحليل
def send_frame(frame):
    try:
        print("--> جاري إرسال الصورة للسيرفر للتحليل...")
        url = f"{HF_HOST}/recognize/{CAMERA_ID}"
        
        # تحويل الصورة إلى صيغة JPEG زي ما الـ ESP32 بيعمل
        _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        
        # تجهيز الملف للإرسال (Multipart Form-Data)
        files = {'file': ('image.jpg', buffer.tobytes(), 'image/jpeg')}
        
        response = requests.post(url, files=files, timeout=10)
        
        print(f"رد السيرفر: {response.text}")
        
        # تحليل الرد (فتح الباب الوهمي أو التسجيل)
        if "open_door" in response.text:
            print("\n========================================")
            print("[ACTION] 🟢 تم التعرف بنجاح! السيرفو (بتاع اللاب توب) مفتوح الآن!")
            print("========================================\n")
        elif "registered" in response.text:
            print("\n>>> 🟢 تم تسجيل الوجه الجديد بنجاح من خلال كاميرا اللاب توب! <<<\n")
            
    except Exception as e:
        print("فشل إرسال الصورة للسيرفر!")

# ==========================================
# تشغيل الكاميرا والبرنامج الأساسي
# ==========================================
cap = cv2.VideoCapture(0) # فتح الكاميرا الافتراضية للاب توب

if not cap.isOpened():
    print("❌ لم يتم العثور على كاميرا في اللاب توب.")
    exit()

print(f"✅ كاميرا اللاب توب جاهزة وتعمل بـ ID: {CAMERA_ID}")
print("السيرفر السحابي سيتحكم الآن في الكاميرا (انتظر أمر Go من الموقع)")
print("ℹ️ اضغط على حرف 'q' من الكيبورد لإغلاق الكاميرا.")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    # عرض الكاميرا لايف على الشاشة
    cv2.imshow(f"Laptop Fake ESP-CAM ({CAMERA_ID})", frame)

    current_time = time.time()

    # 1. فحص الأوامر من السيرفر كل 4 ثواني (في خلفية مستقلة عشان ميهنجش الفيديو)
    if current_time - last_command_check > COMMAND_INTERVAL:
        threading.Thread(target=check_command).start()
        last_command_check = current_time

    # 2. إرسال الصورة كل 3 ثواني لو الوضع Go
    if start_sending:
        if current_time - last_capture_time > CAPTURE_INTERVAL:
            threading.Thread(target=send_frame, args=(frame.copy(),)).start()
            last_capture_time = current_time

    # إغلاق البرنامج لو دوست 'q'
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()