#pragma once
// ============================================================
// Inference edge untuk klasifikasi kesegaran ikan (SIC8 Stage 3)
// - Menyimpan 15 sampel terakhir (sekitar 30 detik, interval 2 detik)
// - Menghitung 4 fitur: ppm_mean, ppm_slope, ratio_mean, ratio_slope
// - Menjalankan model (fish_model.h) dan menstabilkan hasilnya
// Fitur dan urutannya HARUS sama dengan saat training di Colab.
// ============================================================
#include <math.h>
#include <stdint.h>
#include "fish_model.h"

#define FISH_WIN       15      // jumlah sampel per jendela (sama dengan WIN di training)
#define FISH_GAP_MAX   5.0     // detik; jeda lebih dari ini mengosongkan buffer
#define FISH_STABLE_N  3       // prediksi harus sama N kali berturut-turut sebelum dianggap stabil
#define FISH_TREES     10      // jumlah pohon di model (untuk confidence)

class FishInfer {
 public:
  FishInfer() { reset(); }

  void reset() {
    n = 0; cand = -1; candCount = 0;
    stable = -1; raw = -1; conf = 0.0f;
  }

  // Panggil tiap sampel baru saat sensor MQ sudah "ok" (bukan warmup).
  // tSec = waktu dalam detik (misalnya millis() / 1000.0)
  void push(double tSec, double ratio, double ppm) {
    if (n > 0 && (tSec - bufT[n - 1]) > FISH_GAP_MAX) reset();
    if (n == FISH_WIN) {
      for (int i = 1; i < FISH_WIN; i++) {
        bufT[i - 1] = bufT[i]; bufR[i - 1] = bufR[i]; bufP[i - 1] = bufP[i];
      }
      n = FISH_WIN - 1;
    }
    bufT[n] = tSec; bufR[n] = ratio; bufP[n] = ppm;
    n++;
    if (n < FISH_WIN) return;

    feat[0] = (float)meanOf(bufP);
    feat[1] = (float)slopeOf(bufP);
    feat[2] = (float)meanOf(bufR);
    feat[3] = (float)slopeOf(bufR);

    raw = model.predict(feat);
#ifdef FISH_HAS_VOTES
    conf = (float)model.lastVotes[raw] / FISH_TREES;
#else
    conf = 0.0f;   // header hasil ekspor biasa tidak menyimpan jumlah suara
#endif

    if (raw == cand) candCount++;
    else { cand = raw; candCount = 1; }
    if (candCount >= FISH_STABLE_N) stable = cand;
  }

  int   count()       const { return n; }          // sampel terkumpul (0..FISH_WIN)
  int   stableClass() const { return stable; }     // -1 = mengumpulkan data, 0 empty, 1 fresh, 2 stale
  int   rawClass()    const { return raw; }
  float confidence()  const { return conf; }       // porsi pohon yang memilih kelas (0..1)

  // nama untuk mesin (sama dengan label training)
  static const char* label(int c) {
    switch (c) { case 0: return "empty"; case 1: return "fresh"; case 2: return "stale"; default: return "collecting"; }
  }
  // nama untuk tampilan OLED
  static const char* display(int c) {
    switch (c) { case 0: return "KOSONG"; case 1: return "SEGAR"; case 2: return "TIDAK SEGAR"; default: return "MENGUMPULKAN"; }
  }

  float feat[4] = {0, 0, 0, 0};

 private:
  Eloquent::ML::Port::FishClassifier model;
  double bufT[FISH_WIN], bufR[FISH_WIN], bufP[FISH_WIN];
  int n, cand, candCount, stable, raw;
  float conf;

  double meanOf(const double *y) const {
    double s = 0;
    for (int i = 0; i < FISH_WIN; i++) s += y[i];
    return s / FISH_WIN;
  }

  // regresi linear y terhadap waktu (detik), waktu relatif terhadap sampel pertama
  double slopeOf(const double *y) const {
    double t0 = bufT[0], sx = 0, sy = 0, sxy = 0, sxx = 0;
    for (int i = 0; i < FISH_WIN; i++) {
      double x = bufT[i] - t0;
      sx += x; sy += y[i]; sxy += x * y[i]; sxx += x * x;
    }
    double den = FISH_WIN * sxx - sx * sx;
    return den > 0 ? (FISH_WIN * sxy - sx * sy) / den : 0.0;
  }
};