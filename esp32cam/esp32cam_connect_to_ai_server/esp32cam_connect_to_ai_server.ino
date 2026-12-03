#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>
#include <ESP32Servo.h>
#include <WiFiClientSecure.h> // مكتبة الاتصال المشفر بالسيرفر

const char* ssid     = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";

// Camera model pins (ESP32-CAM)
#define PWDN_GPIO_NUM    32
#define RESET_GPIO_NUM   -1
#define XCLK_GPIO_NUM     0
#define SIOD_GPIO_NUM    26
#define SIOC_GPIO_NUM    27
#define Y9_GPIO_NUM      35
#define Y8_GPIO_NUM      34
#define Y7_GPIO_NUM      39
#define Y6_GPIO_NUM      36
#define Y5_GPIO_NUM      21
#define Y4_GPIO_NUM      19
#define Y3_GPIO_NUM      18
#define Y2_GPIO_NUM       5
#define VSYNC_GPIO_NUM   25
#define HREF_GPIO_NUM    23
#define PCLK_GPIO_NUM    22

// Built-in LED pin (هنخليه 2 زي ما هو عشان منشغلش الفلاش الأبيض)
#define LED_PIN 2

// Servo pin
#define SERVO_PIN 15

// Web server port
WebServer server(80);

// Thresholds for light levels
const int DARK_THRESHOLD = 110;
const int BRIGHT_THRESHOLD = 130;

bool isLEDOn = false;

// إعداد السيرفو
Servo myServo;

// ==========================================
// متغيرات النظام الجديد (الذكاء الاصطناعي)
// ==========================================
bool startSending = false;
unsigned long lastCaptureTime = 0;
const int captureInterval = 3000; // إرسال صورة كل 3 ثواني لتخفيف الضغط
const char* hfHost = "YOUR-USERNAME-YOUR-SPACE.hf.space"; // Replace with your Hugging Face Space host (without https://)
const char* camIdUrl = "front_door"; // Camera ID (use %20 for spaces) // المسافة في الروابط بتتحول لـ %20

// تعريف مبدئي للمهام
void brightnessTask(void*);
void openDoor(String personName);

void startCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;
  config.xclk_freq_hz = 10000000; // تقليل التردد لـ 10MHz لزيادة الثبات ومنع خطأ FB-OVF
  config.pixel_format = PIXFORMAT_JPEG;
  config.grab_mode = CAMERA_GRAB_LATEST; // جلب آخر إطار تم التقاطه فوراً

  if(psramFound()){
    config.frame_size = FRAMESIZE_VGA;
    config.jpeg_quality = 22; 
    config.fb_count = 2; // ذاكرة ثنائية لمنع التداخل أثناء المعالجة الشبكية
  } else {
    config.frame_size = FRAMESIZE_CIF;
    config.jpeg_quality = 30;
    config.fb_count = 1;
  }

  esp_err_t err = esp_camera_init(&config);
  if(err != ESP_OK){
    Serial.printf("Camera init failed with error 0x%x", err);
    return;
  }
  Serial.println("Camera initialized successfully");

  // ==========================================
  // إعدادات تفتيح الصورة من حساس الكاميرا نفسه
  // ==========================================
  sensor_t * s = esp_camera_sensor_get();
  if (s != NULL) {
    s->set_brightness(s, 2);     // أقصى درجة سطوع (من -2 إلى 2)
    s->set_contrast(s, 1);       // زيادة التباين (من -2 إلى 2)
    s->set_saturation(s, 1);     // زيادة الألوان
    s->set_exposure_ctrl(s, 1);  // تفعيل التعرض التلقائي للضوء
    s->set_gain_ctrl(s, 1);      // تفعيل تضخيم الضوء التلقائي
  }
}

int calculateBrightness() {
  camera_fb_t *fb = esp_camera_fb_get();
  if(!fb){
    return 0;
  }
  long total = 0;
  int count = 0;
  for(size_t i = 0; i < fb->len; i += 3){
    uint8_t r = fb->buf[i];
    uint8_t g = fb->buf[i+1];
    uint8_t b = fb->buf[i+2];
    int brightness = (r*0.299) + (g*0.587) + (b*0.114);
    total += brightness;
    count++;
  }
  esp_camera_fb_return(fb);
  return count > 0 ? total/count : 0;
}

// دالة منفصلة لفتح الباب عشان نقدر ننادي عليها من أكتر من مكان
void openDoor(String personName) {
  Serial.println("\n========================================");
  Serial.println("[ACTION] تم التعرف بنجاح!");
  if(personName != "") {
    Serial.print("[ACTION] الاسم: ");
    Serial.println(personName);
  }
  Serial.println("[ACTION] فتح السيرفو لمدة 5 ثواني...");
  
  myServo.write(90);
  vTaskDelay(5000/portTICK_PERIOD_MS);
  myServo.write(0);
  
  Serial.println("[ACTION] تم إغلاق الباب");
  Serial.println("========================================\n");
}

void handleRoot() {
  String html = "<html><head><title>ESP32-CAM</title></head><body>";
  html += "<h1>Live Stream</h1>";
  html += "<img src=\"/stream\" width=\"640\" height=\"480\">";
  html += "<h2>LED Control</h2>";
  html += "<button onclick=\"location.href='/led/on'\">ON</button> ";
  html += "<button onclick=\"location.href='/led/off'\">OFF</button>";
  html += "<h2>Servo Control</h2>";
  html += "<button onclick=\"location.href='/unlock'\">Auto Unlock</button>";
  html += "<h2>Manual Servo</h2>";
  html += "<button onclick=\"location.href='/open_servo'\">Open Servo</button>";
  html += "</body></html>";
  server.send(200, "text/html", html);
}

void handleStream() {
  WiFiClient client = server.client();
  client.print("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n");
  while(client.connected()){
    camera_fb_t *fb = esp_camera_fb_get();
    if(!fb) break;
    client.print("--frame\r\nContent-Type: image/jpeg\r\n\r\n");
    client.write(fb->buf, fb->len);
    client.print("\r\n");
    esp_camera_fb_return(fb);
    vTaskDelay(10/portTICK_PERIOD_MS);
  }
}

void handleLedOn() {
  digitalWrite(LED_PIN, HIGH);
  isLEDOn = true;
  server.send(200, "text/plain", "LED ON");
}

void handleLedOff() {
  digitalWrite(LED_PIN, LOW);
  isLEDOn = false;
  server.send(200, "text/plain", "LED OFF");
}

void handleUnlock() {
  server.send(200, "text/plain", "Auto Unlock");
  openDoor("System/Web");
}

void handleOpenServo() {
  server.send(200, "text/plain", "Servo Opened");
  openDoor("Manual");
}

void handleAction() {
  if(server.hasArg("name")) {
    String personName = server.arg("name");
    server.send(200, "text/plain", "Door opened for: " + personName);
    openDoor(personName);
  } else {
    server.send(200, "text/plain", "Door opened");
    openDoor("Unknown");
  }
}

// ==========================================
// دالة إرسال الصورة لسيرفر الـ AI
// ==========================================
void sendFrameToAI() {
  camera_fb_t *fb = esp_camera_fb_get();
  if(!fb) {
    Serial.println("فشل في التقاط الصورة من الكاميرا");
    return;
  }
  
  Serial.println("--> جاري إرسال الصورة للسيرفر للتحليل...");
  
  WiFiClientSecure client;
  client.setInsecure(); // تخطي فحص شهادة الـ SSL لتسريع الاتصال
  
  if (client.connect(hfHost, 443)) {
    String boundary = "----ESP32Boundary" + String(millis());
    String head = "--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"image.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n";
    String tail = "\r\n--" + boundary + "--\r\n";
    
    uint32_t totalLen = head.length() + fb->len + tail.length();
    
    // بناء الهيدر الخاص بالطلب
    String request = String("POST /recognize/") + camIdUrl + " HTTP/1.1\r\n";
    request += String("Host: ") + hfHost + "\r\n";
    request += "Content-Length: " + String(totalLen) + "\r\n";
    request += "Content-Type: multipart/form-data; boundary=" + boundary + "\r\n";
    request += "Connection: close\r\n\r\n";
    
    client.print(request);
    client.print(head);
    
    // إرسال الصورة على دفعات (Chunks) عشان الرام متتمليش
    uint8_t *fbBuf = fb->buf;
    size_t fbLen = fb->len;
    for (size_t n = 0; n < fbLen; n = n + 1024) {
      if (n + 1024 < fbLen) {
        client.write(fbBuf, 1024);
      } else {
        client.write(fbBuf, fbLen % 1024);
      }
      fbBuf += 1024;
    }
    
    client.print(tail);
    
    // قراءة رد السيرفر
    String responseBody = "";
    bool isBody = false;
    while (client.connected() || client.available()) {
      if (client.available()) {
        String line = client.readStringUntil('\n');
        if (line == "\r") { isBody = true; continue; }
        if (isBody) { responseBody += line; }
      }
    }
    client.stop();
    
    Serial.println("رد السيرفر: " + responseBody);
    
    // تحليل الرد البسيط من غير الحاجة لمكتبة JSON
    if (responseBody.indexOf("\"action\":\"open_door\"") > 0 || responseBody.indexOf("\"action\": \"open_door\"") > 0) {
      String foundName = "مجهول";
      int nameIdx = responseBody.indexOf("\"name\"");
      if(nameIdx > 0) {
         int startQuote = responseBody.indexOf("\"", nameIdx + 6);
         if(startQuote > 0) {
            int endQuote = responseBody.indexOf("\"", startQuote + 1);
            if(endQuote > 0) {
                foundName = responseBody.substring(startQuote + 1, endQuote);
            }
         }
      }
      openDoor(foundName);
    } 
    else if (responseBody.indexOf("\"status\":\"registered\"") > 0 || responseBody.indexOf("\"status\": \"registered\"") > 0) {
      Serial.println("\n>>> 🟢 تم تسجيل الوجه الجديد بنجاح من خلال الكاميرا! <<<\n");
    }

  } else {
    Serial.println("فشل الاتصال بسيرفر Hugging Face!");
  }
  
  // لازم نفرغ الذاكرة بعد كل صورة
  esp_camera_fb_return(fb);
}

void checkCommandFromServer() {
  WiFiClientSecure client;
  client.setInsecure();
  if (client.connect(hfHost, 443)) {
    String request = String("GET /get_camera_mode/") + camIdUrl + " HTTP/1.1\r\n";
    request += String("Host: ") + hfHost + "\r\n";
    request += "Connection: close\r\n\r\n";
    client.print(request);
    
    String response = "";
    while (client.connected() || client.available()) {
      if (client.available()) {
        response += client.readStringUntil('\n');
      }
    }
    client.stop();
    
    if (response.indexOf("\"mode\":\"go\"") > 0 || response.indexOf("\"mode\": \"go\"") > 0) {
      if(!startSending) {
        startSending = true;
        Serial.println("\n▶️ ==== تم تفعيل إرسال الصور بأمر من الموقع ====\n");
      }
    } else {
      if(startSending) {
        startSending = false;
        Serial.println("\n⏸️ ==== تم إيقاف الإرسال بأمر من الموقع ====\n");
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  myServo.attach(SERVO_PIN);
  myServo.write(0);

  WiFi.begin(ssid, password);
  while(WiFi.status() != WL_CONNECTED){
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nConnected to WiFi");
  Serial.println(WiFi.localIP());

  startCamera();

  server.on("/", handleRoot);
  server.on("/stream", HTTP_GET, handleStream);
  server.on("/led/on", HTTP_GET, handleLedOn);
  server.on("/led/off", HTTP_GET, handleLedOff);
  server.on("/unlock", HTTP_GET, handleUnlock);
  server.on("/open_servo", HTTP_GET, handleOpenServo);
  server.on("/action", HTTP_POST, handleAction);
  
  server.begin();
  Serial.println("HTTP server started");
  Serial.println("تم بدء السيرفر بنجاح وسيتم فحص أوامر الكاميرا من الموقع تلقائياً.");

  // تم تعطيل مهمة الإضاءة التلقائية لأن قراءة البكسلات مباشرة من صورة JPEG تسبب خطأ FB-OVF وتعليق الكاميرا
  // xTaskCreate(brightnessTask, "Brightness", 4096, NULL, 1, NULL);
}

unsigned long lastCommandCheck = 0;

void loop() {
  server.handleClient();
  
  // فحص الأوامر من السيرفر كل 4 ثواني
  if (millis() - lastCommandCheck > 4000) {
    checkCommandFromServer();
    lastCommandCheck = millis();
  }
  
  // إرسال الصور بشكل دوري في حالة التفعيل
  if (startSending) {
    if (millis() - lastCaptureTime > captureInterval) {
      sendFrameToAI();
      lastCaptureTime = millis();
    }
  }
}

void brightnessTask(void*){
  while(true){
    int b = calculateBrightness();
    if(b < DARK_THRESHOLD && !isLEDOn){
      digitalWrite(LED_PIN, HIGH);
      isLEDOn = true;
    } else if(b > BRIGHT_THRESHOLD && isLEDOn){
      digitalWrite(LED_PIN, LOW);
      isLEDOn = false;
    }
    vTaskDelay(1000/portTICK_PERIOD_MS);
  }
}