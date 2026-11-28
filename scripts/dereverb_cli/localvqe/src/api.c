#include "localvqe.h"
#include "model.h"
#include "graph.h"
#include "noise_gate.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct localvqe_ctx {
    lv_model  model;
    lv_stream stream;

    float *pcm_hist_mic;   /* hop */
    float *pcm_hist_ref;   /* hop */
    float *mic_window;     /* n_fft */
    float *ref_window;     /* n_fft */
    float *enh_window;     /* n_fft */
    float *ola;            /* n_fft */

    int n_fft, hop;

    int   noise_gate_enabled;
    float noise_gate_threshold_dbfs;

    /* scratch for s16 batch */
    float *s16_a, *s16_b, *s16_out;
    int    s16_cap;

    char last_error[256];
};

localvqe_ctx *localvqe_new(const char *model_path) {
    localvqe_ctx *c = (localvqe_ctx *)calloc(1, sizeof(localvqe_ctx));
    if (!c) return NULL;
    if (lv_model_load(model_path, &c->model, 1) != 0) { free(c); return NULL; }
    if (lv_stream_init(&c->stream, &c->model) != 0) {
        lv_model_free(&c->model); free(c); return NULL;
    }
    c->n_fft = c->model.hparams.n_fft;
    c->hop = c->model.hparams.hop_length;
    c->pcm_hist_mic = (float *)calloc(c->hop, sizeof(float));
    c->pcm_hist_ref = (float *)calloc(c->hop, sizeof(float));
    c->mic_window = (float *)calloc(c->n_fft, sizeof(float));
    c->ref_window = (float *)calloc(c->n_fft, sizeof(float));
    c->enh_window = (float *)calloc(c->n_fft, sizeof(float));
    c->ola = (float *)calloc(c->n_fft, sizeof(float));
    c->noise_gate_threshold_dbfs = -45.0f;
    return c;
}

void localvqe_free(localvqe_ctx *c) {
    if (!c) return;
    lv_stream_free(&c->stream);
    lv_model_free(&c->model);
    free(c->pcm_hist_mic); free(c->pcm_hist_ref);
    free(c->mic_window); free(c->ref_window); free(c->enh_window); free(c->ola);
    free(c->s16_a); free(c->s16_b); free(c->s16_out);
    free(c);
}

static void build_window(float *hist, const float *new_hop, int hop, float *window) {
    memcpy(window, hist, (size_t)hop * sizeof(float));
    memcpy(window + hop, new_hop, (size_t)hop * sizeof(float));
    memcpy(hist, new_hop, (size_t)hop * sizeof(float));
}

static void stream_one_frame(localvqe_ctx *c, const float *mic, const float *ref, float *out) {
    int n_fft = c->n_fft, hop = c->hop;
    build_window(c->pcm_hist_mic, mic, hop, c->mic_window);
    build_window(c->pcm_hist_ref, ref, hop, c->ref_window);

    lv_stream_process_frame(&c->stream, c->mic_window, c->ref_window, c->enh_window);

    for (int i = 0; i < n_fft; i++) c->ola[i] += c->enh_window[i];

    float scale = (c->model.hparams.version >= 2) ? 1.0f : 0.5f;
    for (int i = 0; i < hop; i++) out[i] = c->ola[i] * scale;
    if (c->noise_gate_enabled)
        lv_apply_noise_gate(out, hop, c->noise_gate_threshold_dbfs);

    memmove(c->ola, c->ola + hop, (size_t)(n_fft - hop) * sizeof(float));
    memset(c->ola + (n_fft - hop), 0, (size_t)hop * sizeof(float));
}

int localvqe_process_f32(localvqe_ctx *c, const float *mic, const float *ref,
                         int n_samples, float *out) {
    if (!c) return -1;
    c->last_error[0] = '\0';
    int n_fft = c->n_fft, hop = c->hop;
    if (n_samples < n_fft) {
        snprintf(c->last_error, sizeof(c->last_error),
                 "Input too short: need at least %d samples", n_fft);
        return -2;
    }
    lv_stream_reset(&c->stream);
    memset(c->pcm_hist_mic, 0, (size_t)hop * sizeof(float));
    memset(c->pcm_hist_ref, 0, (size_t)hop * sizeof(float));
    memset(c->ola, 0, (size_t)n_fft * sizeof(float));

    int n_frames = n_samples / hop;
    for (int t = 0; t < n_frames; t++)
        stream_one_frame(c, mic + t * hop, ref + t * hop, out + t * hop);
    int tail = n_samples - n_frames * hop;
    if (tail > 0) memset(out + n_frames * hop, 0, (size_t)tail * sizeof(float));
    return 0;
}

static void grow_s16(localvqe_ctx *c, int n) {
    if (c->s16_cap >= n) return;
    c->s16_a = (float *)realloc(c->s16_a, (size_t)n * sizeof(float));
    c->s16_b = (float *)realloc(c->s16_b, (size_t)n * sizeof(float));
    c->s16_out = (float *)realloc(c->s16_out, (size_t)n * sizeof(float));
    c->s16_cap = n;
}

int localvqe_process_s16(localvqe_ctx *c, const int16_t *mic, const int16_t *ref,
                         int n_samples, int16_t *out) {
    if (!c) return -1;
    grow_s16(c, n_samples);
    const float scale = 1.0f / 32768.0f;
    for (int i = 0; i < n_samples; i++) { c->s16_a[i] = mic[i] * scale; c->s16_b[i] = ref[i] * scale; }
    int ret = localvqe_process_f32(c, c->s16_a, c->s16_b, n_samples, c->s16_out);
    if (ret != 0) return ret;
    for (int i = 0; i < n_samples; i++) {
        float v = c->s16_out[i] * 32768.0f;
        if (v > 32767.0f) v = 32767.0f;
        if (v < -32768.0f) v = -32768.0f;
        out[i] = (int16_t)v;
    }
    return 0;
}

int localvqe_process_frame_f32(localvqe_ctx *c, const float *mic, const float *ref,
                               int hop_samples, float *out) {
    if (!c) return -1;
    if (hop_samples != c->hop) return -2;
    stream_one_frame(c, mic, ref, out);
    return 0;
}

void localvqe_reset(localvqe_ctx *c) {
    if (!c) return;
    lv_stream_reset(&c->stream);
    memset(c->pcm_hist_mic, 0, (size_t)c->hop * sizeof(float));
    memset(c->pcm_hist_ref, 0, (size_t)c->hop * sizeof(float));
    memset(c->ola, 0, (size_t)c->n_fft * sizeof(float));
}

int localvqe_sample_rate(const localvqe_ctx *c) { return c ? c->model.hparams.sample_rate : 0; }
int localvqe_hop_length(const localvqe_ctx *c) { return c ? c->hop : 0; }
int localvqe_fft_size(const localvqe_ctx *c) { return c ? c->n_fft : 0; }

int localvqe_set_noise_gate(localvqe_ctx *c, int enabled, float threshold_dbfs) {
    if (!c) return -1;
    c->noise_gate_enabled = enabled != 0;
    c->noise_gate_threshold_dbfs = threshold_dbfs;
    return 0;
}

const char *localvqe_last_error(const localvqe_ctx *c) {
    return c ? c->last_error : "null context";
}
