#include <DHT.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <time.h>

#include "secrets.h"      // SSID dan PASS (file terpisah, jangan dibagikan)
#include "fish_infer.h"   // fitur + model (fish_model.h) + penstabil hasil

// ==========================================================
// PIN
// ==========================================================
#define DHTPIN          5
#define DHTTYPE         DHT11
#define LED_GREEN_PIN   4
#define LED_YELLOW_PIN  2
#define LED_RED_PIN     15
#define BUZZER_PIN      19     // output-capable, BUKAN 34-39
#define MQ135_PIN       34     // ADC1 (boleh dipindah ke 35)
#define OLED_SDA        21
#define OLED_SCL        22
#define OLED_ADDR       0x3C

// ==========================================================
// KALIBRASI MQ135
// PENTING: R0 dan rumus ppm harus sama dengan saat data training
// diambil. Kalau diubah, model harus dilatih ulang.
// ==========================================================
#define MQ_RL        1000.0
#define MQ_VCC       5.0
#define MQ_DIV       2.0       // R1=10k & R2=10k
float   MQ_R0      = 76.63;
#define MQ_WARMUP_MS 60000

// ==========================================================
// MQTT
// ==========================================================
const char* BROKER = "broker.emqx.io";
const char* BASE   = "sic8/naufalallamtaqi";

#define READ_INTERVAL   2000   // harus sekitar 2 detik, sama seperti saat logging data
#define MQTT_RETRY      5000
#define SESSION         "S01"
constexpr time_t MIN_VALID_EPOCH = 1704067200;

DHT dht(DHTPIN, DHTTYPE);
WiFiClient espClient;
PubSubClient mqtt(espClient);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);

FishInfer fish;                 // buffer fitur + model edge

unsigned long lastRead = 0, lastRetry = 0, lastBeep = 0;
bool buzzOn = false, oledOk = false;
int  level = 0;                 // 0 diam, 2 alarm (hanya dari hasil prediksi model)
int  predCls = -1;              // -1 mengumpulkan data, 0 empty, 1 fresh, 2 stale
float predConf = 0.0f;
char topicData[64], topicStatus[64];
bool ntpConfigured = false;

// ==========================================================
// BACA MQ135
// ==========================================================
float readMQ(float &ratio, float &ppm) {
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(MQ135_PIN);
  mv /= 8;
  float v = (mv / 1000.0) * MQ_DIV;
  if (v < 0.02) { ratio = -1; ppm = -1; return -1; }
  float rs = MQ_RL * (MQ_VCC - v) / v;
  ratio = rs / MQ_R0;
  ppm   = 116.6020682 * pow(ratio, -2.769034857);
  return rs;
}

// ==========================================================
// BUZZER NON-BLOCKING
// level 2 (prediksi TIDAK SEGAR): 200ms on / 200ms off
// ==========================================================
void updateBuzzer() {
  unsigned long now = millis();

  if (level == 0) {
    if (buzzOn) { digitalWrite(BUZZER_PIN, LOW); buzzOn = false; }
    return;
  }

  if (now - lastBeep >= 200) {
    buzzOn = !buzzOn;
    digitalWrite(BUZZER_PIN, buzzOn);
    lastBeep = now;
  }
}

// ==========================================================
// LED dari hasil prediksi model (dipanggil tiap putaran loop)
//  -1 mengumpulkan data : kuning berkedip
//   0 KOSONG            : kuning nyala
//   1 SEGAR             : hijau
//   2 TIDAK SEGAR       : merah + buzzer
// ==========================================================
void updateLeds() {
  bool blink = ((millis() / 500) % 2) == 0;
  digitalWrite(LED_GREEN_PIN,  predCls == 1);
  digitalWrite(LED_YELLOW_PIN, predCls == 0 || (predCls == -1 && blink));
  digitalWrite(LED_RED_PIN,    predCls == 2);
}

// ==========================================================
// SETUP
// ==========================================================
void startNtpSync() {
  configTime(7 * 3600, 0, "pool.ntp.org", "time.nist.gov");
  ntpConfigured = true;
}

void setup() {
  Serial.begin(115200);

  pinMode(LED_GREEN_PIN, OUTPUT);
  pinMode(LED_YELLOW_PIN, OUTPUT);
  pinMode(LED_RED_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(LED_GREEN_PIN, LOW);
  digitalWrite(LED_YELLOW_PIN, LOW);
  digitalWrite(LED_RED_PIN, LOW);
  digitalWrite(BUZZER_PIN, LOW);

  analogReadResolution(12);
  analogSetPinAttenuation(MQ135_PIN, ADC_11db);

  dht.begin();
  snprintf(topicData,   sizeof(topicData),   "%s/data",   BASE);
  snprintf(topicStatus, sizeof(topicStatus), "%s/status", BASE);

  Wire.begin(OLED_SDA, OLED_SCL);
  oledOk = oled.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR);
  if (oledOk) {
    oled.setTextColor(SSD1306_WHITE);
    oled.clearDisplay();
    oled.setTextSize(1);
    oled.setCursor(0, 0);
    oled.println("SIC8 booting...");
    oled.println("MQ135 warmup 60s");
    oled.display();
  }

  WiFi.mode(WIFI_STA);
  WiFi.begin(SSID, PASS);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(300);
  Serial.println(WiFi.status() == WL_CONNECTED
                 ? "WiFi OK " + WiFi.localIP().toString()
                 : "WiFi gagal, prediksi edge tetap jalan");

  if (WiFi.status() == WL_CONNECTED) {
    startNtpSync();
    struct tm timeinfo;
    if (getLocalTime(&timeinfo, 15000)) {
      Serial.printf("Waktu tersinkron (WIB): %04d-%02d-%02d %02d:%02d:%02d\n",
                    timeinfo.tm_year + 1900, timeinfo.tm_mon + 1, timeinfo.tm_mday,
                    timeinfo.tm_hour, timeinfo.tm_min, timeinfo.tm_sec);
    } else {
      Serial.println("NTP belum tersinkron; menunggu sinkronisasi sebelum mengirim data");
    }
  }

  mqtt.setServer(BROKER, 1883);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(15);
}

void mqttService() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (!ntpConfigured) startNtpSync();
  if (mqtt.connected()) { mqtt.loop(); return; }
  if (millis() - lastRetry < MQTT_RETRY) return;
  lastRetry = millis();
  String cid = "sic8-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  if (mqtt.connect(cid.c_str(), nullptr, nullptr, topicStatus, 1, true, "offline")) {
    mqtt.publish(topicStatus, "online", true);
    Serial.println("MQTT OK");
  } else {
    Serial.printf("MQTT rc=%d\n", mqtt.state());
  }
}

// ==========================================================
// OLED
// ==========================================================
void updateOLED(float t, float h, bool err, float ratio, const char* mqState,
                int cls, float conf) {
  if (!oledOk) return;
  oled.clearDisplay();
  oled.setTextSize(1);
  oled.setCursor(0, 0);
  oled.print("SIC8 ");
  oled.print(WiFi.status() == WL_CONNECTED
             ? (mqtt.connected() ? "MQTT OK" : "MQTT --") : "NO WIFI");
  oled.drawLine(0, 10, 128, 10, SSD1306_WHITE);

  oled.setTextSize(2);
  oled.setCursor(0, 13);
  if (err) oled.print("ERROR");
  else { oled.print(t, 1); oled.print(" C"); }

  oled.setTextSize(1);
  oled.setCursor(0, 33);
  if (!err) { oled.print("RH  "); oled.print(h, 1); oled.print(" %"); }
  else oled.print("cek kabel DHT");

  oled.setCursor(0, 43);
  oled.print("GAS ");
  if (strcmp(mqState, "warmup") == 0) {
    oled.print("warmup ");
    oled.print((MQ_WARMUP_MS - millis()) / 1000);
    oled.print("s");
  } else if (strcmp(mqState, "error") == 0) {
    oled.print("no signal");
  } else {
    oled.print(ratio, 2);
  }

  oled.setCursor(0, 54);
  oled.print(FishInfer::display(cls));
  oled.print(" ");
  if (cls >= 0) { oled.print((int)(conf * 100)); oled.print("%"); }
  else          { oled.print(fish.count()); oled.print("/"); oled.print(FISH_WIN); }
  oled.display();
}

// ==========================================================
// LOOP
// ==========================================================
void loop() {
  mqttService();
  updateBuzzer();                       // tiap putaran, tidak terikat interval baca
  updateLeds();

  if (millis() - lastRead < READ_INTERVAL) return;
  lastRead = millis();

  float t = dht.readTemperature();
  float h = dht.readHumidity();
  bool err = isnan(t) || isnan(h);

  float ratio, ppm;
  readMQ(ratio, ppm);
  const char* mqState = (millis() < MQ_WARMUP_MS) ? "warmup"
                        : (ratio < 0 ? "error" : "ok");

  // ---- inference edge: model yang menentukan output ----
  if (strcmp(mqState, "ok") == 0) fish.push(millis() / 1000.0, ratio, ppm);
  else                            fish.reset();
  predCls  = fish.stableClass();
  predConf = fish.confidence();
  level    = (predCls == 2) ? 2 : 0;    // buzzer hanya aktif untuk TIDAK SEGAR

  updateOLED(t, h, err, ratio, mqState, predCls, predConf);

  time_t now = time(nullptr);
  struct tm timeinfo;
  if (now < MIN_VALID_EPOCH || !localtime_r(&now, &timeinfo)) {
    static unsigned long lastTimeWarning = 0;
    if (millis() - lastTimeWarning >= 10000) {
      Serial.println("Waktu belum valid; data belum dikirim ke MQTT");
      lastTimeWarning = millis();
    }
    return;
  }
  char iso_time[32];
  strftime(iso_time, sizeof(iso_time), "%Y-%m-%dT%H:%M:%S", &timeinfo);

  StaticJsonDocument<384> doc;
  doc["session_id"] = SESSION;
  doc["timestamp"]  = iso_time;
  doc["mq_state"]   = mqState;
  if (err) { doc["temp"] = nullptr; doc["rh"] = nullptr; doc["status"] = "error"; }
  else     { doc["temp"] = t;       doc["rh"] = h;       doc["status"] = "ok"; }
  if (ratio > 0) { doc["mq_ratio"] = ratio; doc["mq_ppm"] = ppm; }
  else           { doc["mq_ratio"] = nullptr; doc["mq_ppm"] = nullptr; }
  doc["pred"] = FishInfer::label(predCls);   // collecting / empty / fresh / stale
  doc["conf"] = predConf;                    // porsi pohon yang memilih kelas (0..1)

  char buf[384];
  serializeJson(doc, buf);
  Serial.println(buf);
  if (mqtt.connected()) mqtt.publish(topicData, buf);
}