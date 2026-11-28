#ifndef LV_NOISE_GATE_H
#define LV_NOISE_GATE_H

/* Hard frame-level noise gate (direct port of the reference). Zeros the
 * buffer if its RMS in dBFS is at or below the threshold. */

#include <math.h>
#include <string.h>

static inline void lv_apply_noise_gate(float *x, int n, float threshold_dbfs) {
    if (n <= 0) return;
    double sumsq = 0.0;
    for (int i = 0; i < n; i++) sumsq += (double)x[i] * x[i];
    double mean_sq = sumsq / (double)n;
    double rms_db = 10.0 * log10(mean_sq + 1e-30);
    if (rms_db <= (double)threshold_dbfs) memset(x, 0, (size_t)n * sizeof(float));
}

#endif /* LV_NOISE_GATE_H */
