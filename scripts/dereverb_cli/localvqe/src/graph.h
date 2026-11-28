#ifndef LV_GRAPH_H
#define LV_GRAPH_H

#include "lv_tensor.h"
#include "model.h"

#define LV_MAX_CONV_HIST 64

typedef struct {
    float  *data;
    int64_t F, T, C;   /* T = history depth (kH-1) */
} lv_conv_hist;

/* Persistent streaming state: all history that survives frame-to-frame. */
typedef struct {
    const lv_model *m;
    lv_ctx         *arena;   /* per-frame intermediates, reset each frame */

    lv_conv_hist conv_hist[LV_MAX_CONV_HIST];
    int          n_conv_hist;   /* discovered on the first frame */
    int          chist_idx;     /* per-frame cursor */

    /* S4D complex hidden state (H each) */
    float  *s4d_hr, *s4d_hi;
    int64_t s4d_H;

    /* Align histories */
    float  *align_K_hist;      /* (F, dmax-1, H) */
    float  *align_ref_hist;    /* (F, dmax-1, C) */
    float  *align_smooth_hist; /* (dmax, 4, H) */
    int64_t align_F, align_C, align_H;

    /* CCM STFT history (F, 2, 2) */
    float  *ccm_hist;
    int64_t ccm_F;
} lv_stream;

/* Initialize streaming state for a loaded model. Returns 0 on success. */
int  lv_stream_init(lv_stream *st, const lv_model *m);
void lv_stream_free(lv_stream *st);
void lv_stream_reset(lv_stream *st);

/* Process one 512-sample analysis window pair -> 512-sample enhanced window. */
void lv_stream_process_frame(lv_stream *st,
                             const float *mic_window,
                             const float *ref_window,
                             float *enhanced_window);

#endif /* LV_GRAPH_H */
