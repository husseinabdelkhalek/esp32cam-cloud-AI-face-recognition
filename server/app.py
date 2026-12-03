import os
import cv2
import numpy as np
import face_recognition
import glob
import re
import time
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import firebase_admin
from firebase_admin import credentials, firestore

# ==========================================
# 1. إعدادات Firebase
# ==========================================
CREDENTIALS_FILE = "firebase-adminsdk.json"

if not firebase_admin._apps:
    cred = credentials.Certificate(CREDENTIALS_FILE)
    firebase_admin.initialize_app(cred)

db = firestore.client()
app = FastAPI()

# ==========================================
# 2. إعدادات CORS للسماح للوحة التحكم بالاتصال
# ==========================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# 3. تسجيل الكاميرا الجديدة (عند بدء تشغيل الـ ESP32)
# ==========================================
@app.post("/register_camera/{camera_id}")
def register_camera(camera_id: str):
    cam_ref = db.collection("cameras").document(camera_id)
    doc = cam_ref.get()
    
    if not doc.exists:
        cam_ref.set({
            "status": "online",
            "created_at": firestore.SERVER_TIMESTAMP
        })
        return {"status": "success", "message": f"تم تسجيل الكاميرا {camera_id} بنجاح."}
    
    return {"status": "success", "message": "الكاميرا مسجلة بالفعل."}

# ==========================================
# 4. إعطاء أمر للسيرفر ببدء "وضع التسجيل" للوجوه
# ==========================================
@app.post("/start_registration/{camera_id}")
def start_registration(camera_id: str, name: str = Form(...)):
    cam_ref = db.collection("cameras").document(camera_id)
    cam_ref.set({"pending_registration": name}, merge=True)
    return {"status": "success", "message": f"في انتظار صورة من الكاميرا لتسجيل {name}..."}

@app.get("/check_registration/{camera_id}")
def check_registration(camera_id: str):
    cam_doc = db.collection("cameras").document(camera_id).get()
    if cam_doc.exists:
        data = cam_doc.to_dict()
        if "pending_registration" in data:
            return {"status": "pending"} 
    return {"status": "done"} 

# ==========================================
# 5. التعرف على الوجوه أو التسجيل (الـ ESP32 واللاب توب بيبعتوا هنا)
# ==========================================
@app.post("/recognize/{camera_id}")
def recognize_face(camera_id: str, file: UploadFile = File(...)):
    try:
        start_time = time.time()
        
        # قراءة الصورة الواردة بشكل متزامن لمنع Blocking في الـ Event Loop
        contents = file.file.read()
        nparr = np.frombuffer(contents, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        if frame is None:
            return {"status": "error", "message": "صورة تالفة أو غير مقروءة"}

        # تحويل الألوان لصيغة RGB المطلوبة لمكتبة face_recognition
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        # ⚡ ⚡ تحسين الأداء الأهم (تخفيض الحجم بـ 4 مرات): تسريع عملية اكتشاف الوجه بمقدار 16 ضعف!
        # هذا يمنع تراكم الطلبات وتباطؤ السيرفر عند عمل أكثر من كاميرا في نفس اللحظة.
        small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
        rgb_small_frame = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)
        
        # استخراج أماكن الوجوه من الصورة المصغرة لتوفير المعالجة
        face_locations = face_recognition.face_locations(rgb_small_frame)
        
        # استخراج ميزات الوجوه (Face Encodings) من الصورة الأصلية باستخدام الإحداثيات المكبرة لدقة عالية
        face_encodings = []
        if face_locations:
            face_locations_up = [(top * 4, right * 4, bottom * 4, left * 4) for (top, right, bottom, left) in face_locations]
            face_encodings = face_recognition.face_encodings(rgb_frame, face_locations_up)
        
        cam_ref = db.collection("cameras").document(camera_id)
        cam_doc = cam_ref.get()
        pending_name = None
        if cam_doc.exists:
            pending_name = cam_doc.to_dict().get("pending_registration")

        # --- أ. حالة تسجيل وجه جديد ---
        if pending_name:
            if not face_locations:
                # حفظ الصورة كـ Debug للعميل
                cv2.imwrite(f"debug_{camera_id}.jpg", frame)
                return {"status": "no_face", "action": "deny", "message": "لم يتم العثور على وجه لتسجيله، جاري الانتظار..."}
            
            # رسم مربع أصفر يوضح جاري التسجيل في لوحة التحكم
            top, right, bottom, left = face_locations[0]
            top_up, right_up, bottom_up, left_up = top * 4, right * 4, bottom * 4, left * 4
            cv2.rectangle(frame, (left_up, top_up), (right_up, bottom_up), (0, 255, 255), 2)
            cv2.putText(frame, f"Registering: {pending_name}", (left_up, top_up - 10), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
            cv2.imwrite(f"debug_{camera_id}.jpg", frame)
            
            encoding_list = face_encodings[0].tolist() 
            
            # حفظ الوجه في قاعدة البيانات الفرعية الخاصة بهذه الكاميرا فقط (Database Isolation)
            faces_ref = cam_ref.collection("faces")
            faces_ref.document(pending_name).set({
                "name": pending_name,
                "encoding": encoding_list,
                "added_at": firestore.SERVER_TIMESTAMP
            })
            
            cam_ref.update({"pending_registration": firestore.DELETE_FIELD})
            return {"status": "registered", "name": pending_name, "action": "deny"}

        # --- ب. حالة التعرف الطبيعية ---
        if not face_locations:
            # حفظ صورة فارغة بدون مربعات لتوضيح أنه لا توجد وجوه
            cv2.imwrite(f"debug_{camera_id}.jpg", frame)
            return {"status": "no_face", "action": "deny"}
            
        # جلب الوجوه المصرح لها لهذه الكاميرا فقط من Firestore
        faces_ref = db.collection("cameras").document(camera_id).collection("faces")
        docs = faces_ref.stream()
        
        known_face_encodings = []
        known_face_names = []
        
        for doc in docs:
            data = doc.to_dict()
            known_face_names.append(data['name'])
            known_face_encodings.append(np.array(data['encoding']))
            
        recognized_name = None
        
        # مقارنة جميع الوجوه المكتشفة في الكاميرا بالوجوه المخزنة
        for i, face_encoding in enumerate(face_encodings):
            top, right, bottom, left = face_locations[i]
            top_up, right_up, bottom_up, left_up = top * 4, right * 4, bottom * 4, left * 4
            
            # إذا لم يكن هناك وجوه مسجلة لهذه الكاميرا
            if not known_face_encodings:
                cv2.rectangle(frame, (left_up, top_up), (right_up, bottom_up), (0, 0, 255), 2)
                cv2.putText(frame, "Unknown (No Database)", (left_up, top_up - 10), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                continue
                
            face_distances = face_recognition.face_distance(known_face_encodings, face_encoding)
            best_match_index = np.argmin(face_distances)
            
            # التحقق من دقة التطابق (أقل من 0.5 تعني تطابق ممتاز)
            if face_distances[best_match_index] < 0.5:
                name = known_face_names[best_match_index]
                recognized_name = name
                # رسم مربع أخضر للوجه المعترف به وكتابة الاسم
                cv2.rectangle(frame, (left_up, top_up), (right_up, bottom_up), (0, 255, 0), 2)
                cv2.putText(frame, f"{name} ({face_distances[best_match_index]:.2f})", (left_up, top_up - 10), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            else:
                # رسم مربع أحمر للشخص غير المعروف
                cv2.rectangle(frame, (left_up, top_up), (right_up, bottom_up), (0, 0, 255), 2)
                cv2.putText(frame, "Unknown", (left_up, top_up - 10), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                
        # حفظ صورة البث للتصحيح باسم الكاميرا
        cv2.imwrite(f"debug_{camera_id}.jpg", frame)
        
        process_time = time.time() - start_time
        print(f"[SERVER] Processed frame for {camera_id} in {process_time:.3f}s. Detected {len(face_locations)} faces.")
        
        if recognized_name:
            return {
                "status": "success", 
                "name": recognized_name, 
                "action": "open_door"
            }
            
        return {"status": "unknown", "action": "deny"}
        
    except Exception as e:
        print(f"[SERVER ERROR] {str(e)}")
        return {"status": "error", "message": str(e)}

# ==========================================
# 6. عرض قائمة الأشخاص (للوحة التحكم)
# ==========================================
@app.get("/faces/{camera_id}")
def get_faces(camera_id: str):
    try:
        faces_ref = db.collection("cameras").document(camera_id).collection("faces")
        docs = faces_ref.stream()
        faces_list = [doc.to_dict()["name"] for doc in docs]
        return {"status": "success", "faces": faces_list}
    except Exception as e:
        return {"status": "error", "message": str(e)}

# ==========================================
# 7. مسح شخص من قاعدة البيانات (للوحة التحكم)
# ==========================================
@app.delete("/delete_face/{camera_id}/{name}")
def delete_face(camera_id: str, name: str):
    try:
        doc_ref = db.collection("cameras").document(camera_id).collection("faces").document(name)
        if doc_ref.get().exists:
            doc_ref.delete()
            return {"status": "success", "message": f"تم مسح {name} بنجاح."}
        else:
            return {"status": "error", "message": "هذا الاسم غير مسجل."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

# ==========================================
# 8. عرض لوحة المراقبة (Debug Dashboard)
# ==========================================
@app.get("/debug", response_class=HTMLResponse)
def get_debug_dashboard():
    # البحث عن كل ملفات الكاميرات الموجودة بالسيرفر
    debug_files = glob.glob("debug_*.jpg")
    camera_ids = []
    for f in debug_files:
        match = re.match(r"debug_(.+)\.jpg", f)
        if match:
            camera_ids.append(match.group(1))
            
    if not camera_ids:
        html_content = """
        <!DOCTYPE html>
        <html lang="ar" dir="rtl">
        <head>
            <meta charset="UTF-8">
            <title>لوحة مراقبة الكاميرات الذكية AI</title>
            <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;700&display=swap" rel="stylesheet">
            <style>
                body { font-family: 'Cairo', sans-serif; background-color: #0b0f19; color: #f3f4f6; text-align: center; padding: 100px 20px; }
                .container { max-width: 600px; margin: 0 auto; background: rgba(17, 24, 39, 0.7); padding: 40px; border-radius: 20px; border: 1px solid rgba(255,255,255,0.08); box-shadow: 0 10px 30px rgba(0,0,0,0.4); backdrop-filter: blur(12px); }
                h1 { color: #0ea5e9; font-size: 2rem; margin-bottom: 20px; }
                p { color: #9ca3af; font-size: 1.1rem; line-height: 1.6; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>🔴 لا توجد كاميرات نشطة</h1>
                <p>لم يتم استقبال أي صور من الكاميرات حتى الآن. يرجى تشغيل الكاميرات وإرسال الصور لتظهر هنا تلقائياً.</p>
            </div>
        </body>
        </html>
        """
        return html_content
        
    cards_html = ""
    for cid in camera_ids:
        display_name = cid.replace("%20", " ").replace("_", " ").title()
        cards_html += f"""
        <div class="card">
            <div class="card-header">
                <span class="status-dot"></span>
                <h3>{display_name}</h3>
                <span class="cam-id">ID: {cid}</span>
            </div>
            <div class="img-container">
                <img id="img-{cid}" src="/debug/{cid}?t={int(time.time())}" alt="{display_name}">
            </div>
            <div class="card-footer">
                <button onclick="refreshImage('{cid}')">تحديث يدوي</button>
                <span class="update-time" id="time-{cid}">آخر تحديث: الآن</span>
            </div>
        </div>
        """
        
    html_content = f"""
    <!DOCTYPE html>
    <html lang="ar" dir="rtl">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>لوحة مراقبة الكاميرات الذكية AI</title>
        <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&family=Cairo:wght@300;400;700&display=swap" rel="stylesheet">
        <style>
            :root {{
                --bg-primary: #0b0f19;
                --bg-secondary: rgba(17, 24, 39, 0.7);
                --accent-blue: #0ea5e9;
                --accent-cyan: #06b6d4;
                --text-main: #f3f4f6;
                --text-muted: #9ca3af;
                --border-color: rgba(255, 255, 255, 0.08);
            }}
            * {{
                box-sizing: border-box;
                margin: 0;
                padding: 0;
            }}
            body {{
                font-family: 'Cairo', 'Outfit', sans-serif;
                background-color: var(--bg-primary);
                color: var(--text-main);
                min-height: 100vh;
                padding: 30px;
                background-image: 
                    radial-gradient(at 0% 0%, rgba(14, 165, 233, 0.15) 0, transparent 50%),
                    radial-gradient(at 100% 100%, rgba(6, 182, 212, 0.15) 0, transparent 50%);
            }}
            header {{
                max-width: 1200px;
                margin: 0 auto 30px auto;
                text-align: center;
                border-bottom: 1px solid var(--border-color);
                padding-bottom: 20px;
            }}
            header h1 {{
                font-size: 2.5rem;
                font-weight: 800;
                background: linear-gradient(135deg, #38bdf8 0%, #06b6d4 100%);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
                margin-bottom: 10px;
            }}
            header p {{
                color: var(--text-muted);
                font-size: 1.1rem;
            }}
            .grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
                gap: 25px;
                max-width: 1200px;
                margin: 0 auto;
            }}
            @media (max-width: 500px) {{
                .grid {{
                    grid-template-columns: 1fr;
                }}
            }}
            .card {{
                background: var(--bg-secondary);
                border-radius: 20px;
                border: 1px solid var(--border-color);
                backdrop-filter: blur(12px);
                overflow: hidden;
                box-shadow: 0 10px 30px rgba(0, 0, 0, 0.4);
                transition: transform 0.3s ease, box-shadow 0.3s ease;
            }}
            .card:hover {{
                transform: translateY(-5px);
                box-shadow: 0 15px 40px rgba(14, 165, 233, 0.2);
                border-color: rgba(14, 165, 233, 0.3);
            }}
            .card-header {{
                padding: 15px 20px;
                display: flex;
                align-items: center;
                gap: 12px;
                border-bottom: 1px solid var(--border-color);
                background: rgba(0, 0, 0, 0.2);
            }}
            .status-dot {{
                width: 10px;
                height: 10px;
                background-color: #10b981;
                border-radius: 50%;
                box-shadow: 0 0 10px #10b981;
                animation: pulse 2s infinite;
            }}
            @keyframes pulse {{
                0% {{ opacity: 0.5; }}
                50% {{ opacity: 1; }}
                100% {{ opacity: 0.5; }}
            }}
            .card-header h3 {{
                font-size: 1.2rem;
                font-weight: 700;
                flex-grow: 1;
            }}
            .cam-id {{
                font-size: 0.85rem;
                color: var(--text-muted);
                background: rgba(255, 255, 255, 0.05);
                padding: 4px 8px;
                border-radius: 6px;
            }}
            .img-container {{
                position: relative;
                width: 100%;
                aspect-ratio: 4/3;
                background-color: #000;
                display: flex;
                align-items: center;
                justify-content: center;
                overflow: hidden;
            }}
            .img-container img {{
                width: 100%;
                height: 100%;
                object-fit: contain;
                transition: opacity 0.2s ease;
            }}
            .card-footer {{
                padding: 15px 20px;
                display: flex;
                align-items: center;
                justify-content: space-between;
                background: rgba(0, 0, 0, 0.1);
                border-top: 1px solid var(--border-color);
            }}
            .card-footer button {{
                background: linear-gradient(135deg, #0ea5e9 0%, #0284c7 100%);
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 8px;
                font-weight: 600;
                cursor: pointer;
                font-family: 'Cairo', sans-serif;
                transition: opacity 0.2s ease;
            }}
            .card-footer button:hover {{
                opacity: 0.9;
            }}
            .update-time {{
                font-size: 0.85rem;
                color: var(--text-muted);
            }}
        </style>
    </head>
    <body>
        <header>
            <h1>لوحة مراقبة الكاميرات الذكية AI</h1>
            <p>بث مباشر لجميع الكاميرات النشطة في نفس اللحظة</p>
        </header>
        
        <div class="grid">
            {cards_html}
        </div>

        <script>
            function refreshImage(cid) {{
                const img = document.getElementById('img-' + cid);
                if (img) {{
                    img.src = '/debug/' + cid + '?t=' + new Date().getTime();
                    document.getElementById('time-' + cid).innerText = 'آخر تحديث: ' + new Date().toLocaleTimeString();
                }}
            }}

            const cameraIds = {list(camera_ids)};
            
            // التحديث التلقائي كل ثانيتين لجميع الكاميرات النشطة
            setInterval(() => {{
                cameraIds.forEach(cid => {{
                    refreshImage(cid);
                }});
            }}, 2000);
        </script>
    </body>
    </html>
    """
    return html_content

@app.get("/debug/{camera_id}")
def get_debug_image(camera_id: str):
    debug_filename = f"debug_{camera_id}.jpg"
    if os.path.exists(debug_filename):
        headers = {
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
        return FileResponse(debug_filename, media_type="image/jpeg", headers=headers)
    return {"error": f"لم يتم استلام أي صورة من الكاميرا {camera_id} حتى الآن"}

# ==========================================
# 9. التحكم في تشغيل وإيقاف الكاميرا (الجديد)
# ==========================================
@app.post("/set_camera_mode/{camera_id}")
def set_camera_mode(camera_id: str, mode: str = Form(...)):
    # يحفظ وضع الكاميرا في الداتابيز (go أو stop)
    db.collection("cameras").document(camera_id).set({"ai_mode": mode}, merge=True)
    return {"status": "success", "message": f"تم تغيير حالة الكاميرا إلى {mode}"}

@app.get("/get_camera_mode/{camera_id}")
def get_camera_mode(camera_id: str):
    # الـ ESP32 واللاب توب بيستدعي الدالة دي عشان يعرف يشتغل ولا يقف
    doc = db.collection("cameras").document(camera_id).get()
    if doc.exists:
        return {"mode": doc.to_dict().get("ai_mode", "stop")} # الافتراضي stop لو مفيش أمر
    return {"mode": "stop"}