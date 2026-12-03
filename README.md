# ESP32-CAM Cloud AI Face Recognition System ☁️👁️🚪

A complete **cloud-powered** IoT Smart Door Lock & Face Recognition system built with **ESP32-CAM**, **FastAPI + `face_recognition`** hosted on **Hugging Face Spaces (Docker)**, **Firebase Firestore** for multi-camera isolated face storage, and a modern **bilingual (English / Arabic) Web Dashboard**.

---

## 🏗️ Architecture

```
[ESP32-CAM / Laptop Cam]
        │  HTTPS (JPEG Frame every 3s + Mode Polling)
        ▼
[Hugging Face Space (Docker + FastAPI + dlib/face_recognition)]
        │  Read/Write Face Encodings & Camera Modes (Go / Stop)
        ▼
[Firebase Firestore]
        ▲
        │  REST API (Register Face, Delete Face, Go/Stop, Live Debug Frame)
[Web Dashboard (Vercel Hosted OR Self-Hosted)]
```

---

## 📁 Project Structure

```text
esp32cam-cloud-ai-face/
├── server/                        # Cloud AI backend for Hugging Face Spaces
│   ├── app.py                     # FastAPI server (recognition, registration, debug feed)
│   ├── Dockerfile                 # Docker setup (Python 3.9 + dlib + OpenCV on port 7860)
│   ├── requirements.txt           # Python dependencies
│   └── firebase-adminsdk.example.json
├── esp32cam/                      # Arduino IDE firmware for ESP32-CAM
│   └── esp32cam_connect_to_ai_server/
│       └── esp32cam_connect_to_ai_server.ino
├── laptop-client/                 # Optional webcam client to test without ESP32 hardware
│   └── laptop_code.py
├── dashboard/                     # Bilingual (EN/AR) Web Control Dashboard
│   ├── index.html
│   ├── style.css
│   └── vercel.json
├── SETUP_GUIDE.txt                # Full step-by-step setup guide (Arabic & English)
└── README.md
```

---

## 🌐 Web Dashboard — Two Flexible Options

You can control your cameras, register/delete faces, toggle AI processing (`Go` / `Stop`), and view live AI-annotated debug frames using **either** of these options:

### Option 1: Use the Ready-to-Use Hosted Dashboard (Fastest ⚡)
No deployment needed! Open the live dashboard directly on Vercel:
👉 **https://espcam-dashboard.vercel.app/**

1. Choose your preferred language (**EN** or **عربي**) from the top-right toggle.
2. Enter your **Hugging Face Space URL** (e.g., `https://yourname-yourspace.hf.space`).
3. Enter your **Camera ID** (must match `camIdUrl` in your ESP32 code or `CAMERA_ID` in `laptop_code.py`).
4. Click **Connect & Sync Camera**.

### Option 2: Self-Host or Customize the Dashboard Code 🛠️
The complete source code is included inside the [`dashboard/`](./dashboard/) folder (`index.html`, `style.css`, `vercel.json`):
- Open `dashboard/index.html` locally in any browser, **or**
- Deploy the `dashboard/` folder directly to **Vercel**, **Netlify**, or **GitHub Pages** for your own custom domain.

---

## 🚀 Quick Setup Guide

### Step 1: Firebase Firestore Setup
1. Go to [Firebase Console](https://console.firebase.google.com/) and create a new project.
2. Enable **Cloud Firestore** (in production or test mode).
3. Go to **Project Settings → Service Accounts → Generate new private key**.
4. Rename the downloaded JSON file to `firebase-adminsdk.json`.

### Step 2: Deploy the AI Server on Hugging Face Spaces
1. Create a new **Space** on [Hugging Face](https://huggingface.co/spaces).
   - **SDK:** Select **Docker** → **Blank**.
   - **Visibility:** Public (so the ESP32-CAM and Dashboard can reach it without auth tokens).
2. Upload the files inside `server/`:
   - `app.py`
   - `Dockerfile`
   - `requirements.txt`
   - Your `firebase-adminsdk.json` *(keep this file out of public GitHub repos!)*
3. Wait for the Docker image to build (usually 3–5 minutes on first build).
4. Once status is **Running**, copy your direct Space URL:
   `https://<your-username>-<your-space-name>.hf.space`

### Step 3: Flash the ESP32-CAM
1. Open `esp32cam/esp32cam_connect_to_ai_server/esp32cam_connect_to_ai_server.ino` in **Arduino IDE**.
2. Install required board & libraries:
   - **ESP32** Board Manager (by Espressif)
   - **`ESP32Servo`** library
3. Update these 4 lines at the top of the sketch:
   ```cpp
   const char* ssid     = "YOUR_WIFI_SSID";
   const char* password = "YOUR_WIFI_PASSWORD";
   const char* hfHost   = "YOUR-USERNAME-YOUR-SPACE.hf.space"; // Without https://
   const char* camIdUrl = "front_door"; // Use %20 if your ID has spaces
   ```
4. Connect Servo signal wire to **GPIO 15**, upload to **AI Thinker ESP32-CAM**, and open Serial Monitor (`115200` baud).

### Step 4: (Optional) Test with Laptop Webcam
Don't have the ESP32-CAM wired up yet? Test the cloud pipeline immediately using your laptop webcam:
```bash
pip install opencv-python requests
```
Edit `HF_HOST` in `laptop-client/laptop_code.py`, then run:
```bash
python laptop-client/laptop_code.py
```

### Step 5: Control Everything from the Dashboard
1. Open **https://espcam-dashboard.vercel.app/** (or your self-hosted `dashboard/`).
2. Connect using your Hugging Face Space URL and Camera ID.
3. Click **Start (Go)** to begin sending frames.
4. Use **Register New Face**, enter a name, and look at the camera until registration completes.
5. Watch live bounding boxes in **Live AI Debug Frame** or open `https://<your-space>.hf.space/debug`.

---

## 📡 Backend API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/register_camera/{camera_id}` | Registers a camera document in Firestore |
| `POST` | `/recognize/{camera_id}` | Processes an uploaded JPEG frame & returns `open_door` or `deny` |
| `POST` | `/start_registration/{camera_id}` | Sets pending face registration for the next incoming frame |
| `GET` | `/check_registration/{camera_id}` | Checks whether pending face registration is `pending` or `done` |
| `GET` | `/faces/{camera_id}` | Lists all authorized face names for that camera |
| `DELETE` | `/delete_face/{camera_id}/{name}` | Removes an authorized face from Firestore |
| `POST` | `/set_camera_mode/{camera_id}` | Sets camera AI mode (`go` or `stop`) |
| `GET` | `/get_camera_mode/{camera_id}` | Polled by ESP32/laptop to check current mode |
| `GET` | `/debug` | Built-in live monitoring page for all active cameras |
| `GET` | `/debug/{camera_id}` | Returns the latest AI-annotated JPEG frame |

---

## 🔐 Security Notes
- **Never commit** `firebase-adminsdk.json` or real Wi-Fi credentials to a public GitHub repository.
- `.gitignore` is already configured to exclude `firebase-adminsdk.json` and temporary debug frames.

---

> 📄 For a detailed walkthrough in **Arabic & English**, see [`SETUP_GUIDE.txt`](./SETUP_GUIDE.txt).
