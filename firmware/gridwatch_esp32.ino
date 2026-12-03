// GridWatch device: ESP32 + PZEM-004T v3.0 (100A, with CT clamp)
// Libraries (Arduino Library Manager): "PZEM004Tv30" by Jakub Mandula, ArduinoJson (v7)
// NOT YET COMPILED/TESTED ON HARDWARE - treat as a starting point.
//
// SAFETY: the PZEM voltage terminals connect to 230 V mains. Get a licensed electrician
// to install it in a proper enclosure with a fuse. Never work on live wiring.
//
// INSTALL POINT: measure the GRID supply - i.e. BEFORE the inverter/UPS changeover.
// If you measure the inverter output you will record the inverter, not the DISCOM.

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <PZEM004Tv30.h>
#include <time.h>

const char* WIFI_SSID   = "YOUR_WIFI";
const char* WIFI_PASS   = "YOUR_PASSWORD";
const char* SERVER_URL  = "https://your-server.example.com/api/readings";
const char* DEVICE_TOKEN = "PASTE_TOKEN_FROM_add-site";
const uint32_t INTERVAL_MS = 60000;      // one reading per minute
const int BUF_MAX = 720;                 // keep up to 12 h of readings if internet is down

PZEM004Tv30 pzem(Serial2, 16, 17);      // RX=16, TX=17

struct Rd { time_t ts; float v, i, p, e, f; bool boot; };
Rd buf[BUF_MAX];
int bufLen = 0;
bool firstReading = true;
uint32_t lastMs = 0;

void wifiConnect() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
}

bool clockOk() { return time(nullptr) > 1700000000; }

void setup() {
  Serial.begin(115200);
  wifiConnect();
  configTime(0, 0, "pool.ntp.org", "time.google.com");   // UTC; server converts to IST
  for (int i = 0; i < 40 && !clockOk(); i++) delay(250);
}

void takeReading() {
  if (!clockOk()) return;                // never store readings with a wrong clock
  float v = pzem.voltage();
  if (isnan(v)) v = 0;                   // PZEM unpowered => no mains => 0 V
  Rd r = { time(nullptr), v, pzem.current(), pzem.power(), pzem.energy(), pzem.frequency(), firstReading };
  firstReading = false;
  if (bufLen == BUF_MAX) { memmove(buf, buf + 1, sizeof(Rd) * (BUF_MAX - 1)); bufLen--; }
  buf[bufLen++] = r;
}

void flush() {
  if (bufLen == 0) return;
  wifiConnect();
  if (WiFi.status() != WL_CONNECTED) return;
  int n = min(bufLen, 120);
  JsonDocument doc;
  JsonArray arr = doc["readings"].to<JsonArray>();
  for (int k = 0; k < n; k++) {
    JsonObject o = arr.add<JsonObject>();
    o["ts"] = (double)buf[k].ts;
    o["voltage"] = buf[k].v;
    if (!isnan(buf[k].i)) o["current"] = buf[k].i;
    if (!isnan(buf[k].p)) o["power"] = buf[k].p;
    if (!isnan(buf[k].e)) o["energy_kwh"] = buf[k].e;
    if (!isnan(buf[k].f)) o["frequency"] = buf[k].f;
    o["boot"] = buf[k].boot;
  }
  String body; serializeJson(doc, body);
  HTTPClient http;
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Token", DEVICE_TOKEN);
  int code = http.POST(body);
  http.end();
  if (code == 200) { memmove(buf, buf + n, sizeof(Rd) * (bufLen - n)); bufLen -= n; }
}

void loop() {
  if (millis() - lastMs >= INTERVAL_MS || lastMs == 0) {
    lastMs = millis();
    takeReading();
    flush();
  }
  delay(200);
}
