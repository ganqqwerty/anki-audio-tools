#ifndef LOCALVQE_H
#define LOCALVQE_H

/*
 * LocalVQE pure-C inference C API.
 *
 * Mirrors the public surface of the reference engine (subset): load a GGUF
 * model, stream or batch-process 16 kHz mono audio, optional residual gate.
 */

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct localvqe_ctx localvqe_ctx;

/* Load a GGUF model (CPU). Returns NULL on failure. */
localvqe_ctx *localvqe_new(const char *model_path);
void          localvqe_free(localvqe_ctx *ctx);

/* Batch process: n_samples >= n_fft. Resets stream state first. out is
 * sample-aligned, n_samples floats. Returns 0 on success. */
int localvqe_process_f32(localvqe_ctx *ctx, const float *mic, const float *ref,
                         int n_samples, float *out);
int localvqe_process_s16(localvqe_ctx *ctx, const int16_t *mic, const int16_t *ref,
                         int n_samples, int16_t *out);

/* Streaming: one hop (hop_samples must equal hop_length). Keeps state. */
int localvqe_process_frame_f32(localvqe_ctx *ctx, const float *mic, const float *ref,
                               int hop_samples, float *out);

void localvqe_reset(localvqe_ctx *ctx);

int localvqe_sample_rate(const localvqe_ctx *ctx);
int localvqe_hop_length(const localvqe_ctx *ctx);
int localvqe_fft_size(const localvqe_ctx *ctx);

int localvqe_set_noise_gate(localvqe_ctx *ctx, int enabled, float threshold_dbfs);

const char *localvqe_last_error(const localvqe_ctx *ctx);

#ifdef __cplusplus
}
#endif

#endif /* LOCALVQE_H */
