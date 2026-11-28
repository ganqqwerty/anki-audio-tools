#ifndef LV_WAV_H
#define LV_WAV_H

/*
 * Minimal WAV I/O: reads 16-bit PCM mono (downmixes multi-channel, scans
 * past unknown chunks) into float32 [-1,1], and writes 16-bit PCM mono.
 * No resampling — inputs are assumed 16 kHz, matching the model.
 */

#include <stdint.h>

/* Load a WAV file as mono float32. Returns malloc'd buffer (caller frees),
 * sets *n_out to sample count and *sr_out to sample rate. NULL on error. */
float *wav_load_mono(const char *path, int64_t *n_out, int *sr_out);

/* Write mono float32 as 16-bit PCM WAV. Returns 0 on success. */
int wav_save_mono(const char *path, const float *data, int64_t n, int sample_rate);

#endif /* LV_WAV_H */
