#ifndef LV_NPY_H
#define LV_NPY_H

/* Minimal NumPy .npy I/O for float32 C-contiguous arrays. */

#include <stdint.h>

/* Load a 1-D-flattened float32 npy. Returns malloc'd data, sets *n. NULL on error. */
float *npy_load_f32(const char *path, int64_t *n);

/* Save a 1-D float32 npy. Returns 0 on success. */
int npy_save_f32_1d(const char *path, const float *data, int64_t n);

#endif /* LV_NPY_H */
