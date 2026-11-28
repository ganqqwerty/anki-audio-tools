/*
 * LocalVQE streaming forward pass in pure C.
 *
 * Mirrors build_stream_graph()/process_frame_graph() from the reference
 * ggml implementation, executed imperatively per frame. Intermediates are
 * bump-allocated from a per-frame arena; history persists in lv_stream.
 */

#include "graph.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* DFT basis for the 3-tap CCM (matches reference CCM_VR / CCM_VI). */
static const float CCM_VR[3] = { 1.0f, -0.5f, -0.5f };
static const float CCM_VI[3] = { 0.0f, 0.86602540378f, -0.86602540378f };

/* ── history management ─────────────────────────────────────────────────── */

static lv_conv_hist *get_conv_hist(lv_stream *st, int64_t F, int64_t T, int64_t C) {
    int i = st->chist_idx++;
    if (i >= LV_MAX_CONV_HIST) { fprintf(stderr, "graph: too many conv histories\n"); abort(); }
    lv_conv_hist *h = &st->conv_hist[i];
    if (i >= st->n_conv_hist) {
        /* first frame: allocate */
        h->F = F; h->T = T; h->C = C;
        h->data = (float *)calloc((size_t)(F * T * C), sizeof(float));
        st->n_conv_hist = i + 1;
    }
    return h;
}

/* Shift conv history along time (dim1) and append current frame x (F,1,C). */
static void update_conv_hist(lv_conv_hist *h, const lv_tensor *x) {
    int64_t F = h->F, T = h->T, C = h->C;
    for (int64_t c = 0; c < C; c++) {
        float *base = h->data + c * F * T;
        for (int64_t t = 0; t < T - 1; t++)
            memcpy(base + t * F, base + (t + 1) * F, (size_t)F * sizeof(float));
        /* append x[:,0,c] into last time slot */
        float *last = base + (T - 1) * F;
        for (int64_t f = 0; f < F; f++)
            last[f] = *(const float *)((const unsigned char *)x->data +
                                       f * x->nb[0] + c * x->nb[2]);
    }
}

/* Shift a (D, depth, W) history along dim1 and append frame cur (D,1,W). */
static void update_seq_hist(float *data, int64_t D, int64_t depth, int64_t W,
                            const lv_tensor *cur) {
    for (int64_t w = 0; w < W; w++) {
        float *base = data + w * D * depth;
        for (int64_t t = 0; t < depth - 1; t++)
            memcpy(base + t * D, base + (t + 1) * D, (size_t)D * sizeof(float));
        float *last = base + (depth - 1) * D;
        for (int64_t d = 0; d < D; d++)
            last[d] = *(const float *)((const unsigned char *)cur->data +
                                       d * cur->nb[0] + w * cur->nb[2]);
    }
}

/* ── building blocks ────────────────────────────────────────────────────── */

static lv_tensor *causal_conv_s(lv_ctx *ctx, lv_stream *st, lv_tensor *x,
                                lv_tensor *weight, lv_tensor *bias, int sF) {
    int64_t F = x->ne[0], C_in = x->ne[2];
    int kW = (int)weight->ne[0], kH = (int)weight->ne[1];
    int histT = kH - 1;
    int pad_left = (kW - 1) / 2, pad_right = kW - 1 - pad_left;

    lv_conv_hist *h = get_conv_hist(st, F, histT, C_in);
    lv_tensor *hist = lv_wrap(ctx, h->data, F, histT, C_in, 1);
    lv_tensor *cat = lv_concat(ctx, hist, x, 1);        /* (F, kH, C_in) */
    update_conv_hist(h, x);

    lv_tensor *x4d = lv_reshape_4d(ctx, cat, F, kH, C_in, 1);
    lv_tensor *padded = lv_pad_ext(ctx, x4d, pad_left, pad_right, 0, 0, 0, 0, 0, 0);
    lv_tensor *conv = lv_conv_2d(ctx, weight, padded, sF);
    lv_tensor *b = lv_reshape_4d(ctx, bias, 1, 1, bias->ne[0], 1);
    return lv_add(ctx, conv, b);
}

static lv_tensor *build_fe(lv_ctx *ctx, lv_tensor *stft, float power_c) {
    const float eps = 1e-12f;
    lv_tensor *sqr = lv_sqr(ctx, stft);
    lv_tensor *mag2 = lv_sum_rows(ctx, sqr);
    lv_tensor *mag2e = lv_scale_bias(ctx, mag2, 1.0f, eps);
    lv_tensor *mag = lv_sqrt(ctx, mag2e);
    lv_tensor *logm = lv_log(ctx, mag);
    lv_tensor *s = lv_exp(ctx, lv_scale(ctx, logm, power_c - 1.0f));
    s = lv_scale(ctx, s, 1.0f / (1.0f + eps));
    lv_tensor *scaled = lv_mul(ctx, stft, s);
    return lv_cont(ctx, lv_permute(ctx, scaled, 2, 1, 0, 3));  /* (F,1,2) */
}

/* CausalGroupNorm fused into two passes: normalize over (F,C) per time frame,
 * then per-channel affine. Replaces the permute/cont/reshape/mul/add chain. */
static lv_tensor *groupnorm(lv_ctx *ctx, lv_tensor *x, lv_tensor *gamma, lv_tensor *beta) {
    int64_t F = x->ne[0], T = x->ne[1], C = x->ne[2];
    const float eps = 1e-5f;
    if (!lv_is_contiguous(x)) x = lv_cont(ctx, x);
    lv_tensor *out = lv_new(ctx, F, T, C, 1);
    const float *xd = x->data, *g = gamma->data, *b = beta->data;
    float *od = out->data;
    int64_t n = F * C;
    for (int64_t t = 0; t < T; t++) {
        double sum = 0.0;
        for (int64_t c = 0; c < C; c++) {
            const float *col = xd + t * F + c * F * T;
            for (int64_t f = 0; f < F; f++) sum += col[f];
        }
        double mean = sum / (double)n;
        double var = 0.0;
        for (int64_t c = 0; c < C; c++) {
            const float *col = xd + t * F + c * F * T;
            for (int64_t f = 0; f < F; f++) { double dv = col[f] - mean; var += dv * dv; }
        }
        float inv = 1.0f / sqrtf((float)(var / (double)n) + eps);
        float fmean = (float)mean;
        for (int64_t c = 0; c < C; c++) {
            const float *col = xd + t * F + c * F * T;
            float *ocol = od + t * F + c * F * T;
            float sc = g[c] * inv, bc = b[c];
            for (int64_t f = 0; f < F; f++) ocol[f] = (col[f] - fmean) * sc + bc;
        }
    }
    return out;
}

static lv_tensor *act(lv_ctx *ctx, lv_tensor *x, int version) {
    return version >= 3 ? lv_silu(ctx, x) : lv_relu6(ctx, x);
}

static lv_tensor *reshape3(lv_ctx *ctx, lv_tensor *x) {
    return lv_reshape_3d(ctx, x, x->ne[0], x->ne[1], x->ne[2]);
}

/* v1.1+ encoder block (version>=2). */
static lv_tensor *encoder_block_v11(lv_ctx *ctx, lv_stream *st, lv_tensor *x,
                                    lv_tensor *norm_w, lv_tensor *norm_b,
                                    lv_tensor *conv_w, lv_tensor *conv_b,
                                    lv_tensor *res_norm_w, lv_tensor *res_norm_b,
                                    lv_tensor *res_w, lv_tensor *res_b, int version) {
    lv_tensor *xn = groupnorm(ctx, x, norm_w, norm_b);
    lv_tensor *y = causal_conv_s(ctx, st, xn, conv_w, conv_b, 2);
    y = act(ctx, y, version);
    y = reshape3(ctx, y);
    lv_tensor *yn = groupnorm(ctx, y, res_norm_w, res_norm_b);
    lv_tensor *res = causal_conv_s(ctx, st, yn, res_w, res_b, 1);
    res = reshape3(ctx, res);
    return lv_add(ctx, act(ctx, res, version), y);
}

/* v1 legacy encoder block (version==1): ELU, no pre-norm. */
static lv_tensor *encoder_block_v1(lv_ctx *ctx, lv_stream *st, lv_tensor *x,
                                   lv_tensor *conv_w, lv_tensor *conv_b,
                                   lv_tensor *res_w, lv_tensor *res_b) {
    lv_tensor *y = causal_conv_s(ctx, st, x, conv_w, conv_b, 2);
    y = lv_elu(ctx, y);
    y = reshape3(ctx, y);
    lv_tensor *res = causal_conv_s(ctx, st, y, res_w, res_b, 1);
    res = reshape3(ctx, res);
    return lv_add(ctx, lv_elu(ctx, res), y);
}

static lv_tensor *bottleneck_s(lv_ctx *ctx, lv_stream *st, lv_tensor *x,
                               lv_tensor *in_w, lv_tensor *in_b,
                               lv_tensor *out_w, lv_tensor *out_b,
                               lv_tensor *a_real, lv_tensor *a_imag,
                               lv_tensor *B_real, lv_tensor *B_imag,
                               lv_tensor *C_real, lv_tensor *C_imag, lv_tensor *D) {
    int64_t F = x->ne[0], C = x->ne[2];
    int64_t input_size = C * F;
    int64_t H = in_w->ne[1];

    if (!st->s4d_hr) {
        st->s4d_H = H;
        st->s4d_hr = (float *)calloc((size_t)H, sizeof(float));
        st->s4d_hi = (float *)calloc((size_t)H, sizeof(float));
    }

    lv_tensor *flat = lv_cont(ctx, lv_permute(ctx, x, 0, 2, 1, 3));  /* (F,C,1) */
    flat = lv_reshape_2d(ctx, flat, input_size, 1);

    lv_tensor *v = lv_add(ctx, lv_mul_mat(ctx, in_w, flat),
                          lv_reshape_2d(ctx, in_b, H, 1));
    lv_tensor *v1d = lv_reshape_1d(ctx, v, H);

    lv_tensor *hr = lv_wrap(ctx, st->s4d_hr, H, 1, 1, 1);
    lv_tensor *hi = lv_wrap(ctx, st->s4d_hi, H, 1, 1, 1);

    lv_tensor *hr_new = lv_add(ctx,
        lv_sub(ctx, lv_mul(ctx, a_real, hr), lv_mul(ctx, a_imag, hi)),
        lv_mul(ctx, B_real, v1d));
    lv_tensor *hi_new = lv_add(ctx,
        lv_add(ctx, lv_mul(ctx, a_real, hi), lv_mul(ctx, a_imag, hr)),
        lv_mul(ctx, B_imag, v1d));

    lv_tensor *y = lv_sub(ctx, lv_mul(ctx, C_real, hr_new), lv_mul(ctx, C_imag, hi_new));
    lv_tensor *y2d = lv_reshape_2d(ctx, y, H, 1);
    lv_tensor *proj = lv_add(ctx, lv_mul_mat(ctx, out_w, y2d),
                             lv_reshape_2d(ctx, out_b, input_size, 1));
    lv_tensor *D2d = lv_reshape_2d(ctx, D, input_size, 1);
    lv_tensor *fc = lv_add(ctx, proj, lv_mul(ctx, D2d, flat));

    /* persist new hidden state */
    memcpy(st->s4d_hr, hr_new->data, (size_t)H * sizeof(float));
    memcpy(st->s4d_hi, hi_new->data, (size_t)H * sizeof(float));

    lv_tensor *reshaped = lv_reshape_3d(ctx, fc, F, C, 1);
    return lv_cont(ctx, lv_permute(ctx, reshaped, 0, 2, 1, 3));  /* (F,1,C) */
}

static lv_tensor *align_s(lv_ctx *ctx, lv_stream *st, lv_tensor *x_mic, lv_tensor *x_ref,
                          lv_tensor *pmw, lv_tensor *pmb, lv_tensor *prw, lv_tensor *prb,
                          lv_tensor *sw, lv_tensor *sb, int dmax) {
    int64_t F = x_mic->ne[0], C = x_mic->ne[2];
    int64_t H = pmw->ne[3];

    if (!st->align_K_hist) {
        st->align_F = F; st->align_C = C; st->align_H = H;
        st->align_K_hist = (float *)calloc((size_t)(F * (dmax - 1) * H), sizeof(float));
        st->align_ref_hist = (float *)calloc((size_t)(F * (dmax - 1) * C), sizeof(float));
        st->align_smooth_hist = (float *)calloc((size_t)(dmax * 4 * H), sizeof(float));
    }

    lv_tensor *mic4 = lv_reshape_4d(ctx, x_mic, F, 1, C, 1);
    lv_tensor *ref4 = lv_reshape_4d(ctx, x_ref, F, 1, C, 1);
    lv_tensor *Q4 = lv_add(ctx, lv_conv_2d(ctx, pmw, mic4, 1), lv_reshape_4d(ctx, pmb, 1, 1, H, 1));
    lv_tensor *K4 = lv_add(ctx, lv_conv_2d(ctx, prw, ref4, 1), lv_reshape_4d(ctx, prb, 1, 1, H, 1));
    lv_tensor *Q = lv_reshape_3d(ctx, Q4, F, 1, H);
    lv_tensor *K_cur = lv_reshape_3d(ctx, K4, F, 1, H);

    lv_tensor *K_hist = lv_wrap(ctx, st->align_K_hist, F, dmax - 1, H, 1);
    lv_tensor *K_full = lv_concat(ctx, K_hist, K_cur, 1);   /* (F, dmax, H) */
    update_seq_hist(st->align_K_hist, F, dmax - 1, H, K_cur);

    float scale = 1.0f / sqrtf((float)F);
    lv_tensor *QK = lv_mul(ctx, K_full, Q);                 /* (F, dmax, H) */
    lv_tensor *sim = lv_sum_rows(ctx, QK);                  /* (1, dmax, H) */
    sim = lv_scale(ctx, sim, scale);
    lv_tensor *V = lv_reshape_3d(ctx, sim, dmax, 1, H);

    lv_tensor *smooth_hist = lv_wrap(ctx, st->align_smooth_hist, dmax, 4, H, 1);
    lv_tensor *V_full = lv_concat(ctx, smooth_hist, V, 1);  /* (dmax, 5, H) */
    update_seq_hist(st->align_smooth_hist, dmax, 4, H, V);

    lv_tensor *Vp = lv_reshape_4d(ctx, V_full, dmax, 5, H, 1);
    Vp = lv_pad_ext(ctx, Vp, 1, 1, 0, 0, 0, 0, 0, 0);
    lv_tensor *Vc = lv_conv_2d(ctx, sw, Vp, 1);             /* (dmax, 1, 1, 1) */
    Vc = lv_add(ctx, Vc, lv_reshape_4d(ctx, sb, 1, 1, 1, 1));
    Vc = lv_reshape_2d(ctx, Vc, dmax, 1);
    lv_tensor *attn = lv_soft_max(ctx, Vc);                 /* (dmax, 1) */

    lv_tensor *ref_hist = lv_wrap(ctx, st->align_ref_hist, F, dmax - 1, C, 1);
    lv_tensor *ref_full = lv_concat(ctx, ref_hist, x_ref, 1);  /* (F, dmax, C) */
    update_seq_hist(st->align_ref_hist, F, dmax - 1, C, x_ref);

    lv_tensor *attn3 = lv_reshape_3d(ctx, attn, 1, dmax, 1);
    lv_tensor *weighted = lv_mul(ctx, ref_full, attn3);        /* (F, dmax, C) */
    lv_tensor *wperm = lv_cont(ctx, lv_permute(ctx, weighted, 1, 0, 2, 3));  /* (dmax,F,C) */
    lv_tensor *summed = lv_sum_rows(ctx, wperm);               /* (1, F, C) */
    return lv_reshape_3d(ctx, summed, F, 1, C);
}

/* v1.1+ decoder block. */
static lv_tensor *decoder_block_v11(lv_ctx *ctx, lv_stream *st, lv_tensor *x, lv_tensor *x_en,
                                    lv_tensor *skip_norm_w, lv_tensor *skip_norm_b,
                                    lv_tensor *skip_w, lv_tensor *skip_b,
                                    lv_tensor *res_norm_w, lv_tensor *res_norm_b,
                                    lv_tensor *res_w, lv_tensor *res_b,
                                    lv_tensor *deconv_norm_w, lv_tensor *deconv_norm_b,
                                    lv_tensor *deconv_w, lv_tensor *deconv_b,
                                    int is_last, int version) {
    int64_t F = x->ne[0], C = x->ne[2];

    lv_tensor *x_en_n = groupnorm(ctx, x_en, skip_norm_w, skip_norm_b);
    lv_tensor *x_en_4d = lv_reshape_4d(ctx, x_en_n, F, 1, C, 1);
    lv_tensor *skip = lv_conv_2d(ctx, skip_w, x_en_4d, 1);
    skip = lv_add(ctx, skip, lv_reshape_4d(ctx, skip_b, 1, 1, skip_b->ne[0], 1));
    skip = lv_reshape_3d(ctx, skip, F, 1, C);
    lv_tensor *y = lv_add(ctx, x, skip);

    lv_tensor *yn = groupnorm(ctx, y, res_norm_w, res_norm_b);
    lv_tensor *res = causal_conv_s(ctx, st, yn, res_w, res_b, 1);
    res = lv_reshape_3d(ctx, res, F, 1, C);
    res = lv_add(ctx, act(ctx, res, version), y);

    int64_t C_out = deconv_w->ne[3] / 2;
    lv_tensor *res_n = groupnorm(ctx, res, deconv_norm_w, deconv_norm_b);
    lv_tensor *deconv = causal_conv_s(ctx, st, res_n, deconv_w, deconv_b, 1);
    deconv = lv_reshape_3d(ctx, deconv, F, 1, C_out * 2);
    lv_tensor *r1 = lv_reshape_4d(ctx, deconv, F, 1, C_out, 2);
    lv_tensor *r2 = lv_permute(ctx, r1, 0, 2, 3, 1);
    lv_tensor *shuffled = lv_reshape_3d(ctx, lv_cont(ctx, r2), 2 * F, 1, C_out);
    if (!is_last) shuffled = act(ctx, shuffled, version);
    return shuffled;
}

/* v1 legacy decoder block. */
static lv_tensor *decoder_block_v1(lv_ctx *ctx, lv_stream *st, lv_tensor *x, lv_tensor *x_en,
                                   lv_tensor *skip_w, lv_tensor *skip_b,
                                   lv_tensor *res_w, lv_tensor *res_b,
                                   lv_tensor *deconv_w, lv_tensor *deconv_b,
                                   lv_tensor *bn_scale, lv_tensor *bn_bias, int is_last) {
    int64_t F = x->ne[0], C = x->ne[2];
    lv_tensor *x_en_4d = lv_reshape_4d(ctx, x_en, F, 1, C, 1);
    lv_tensor *skip = lv_conv_2d(ctx, skip_w, x_en_4d, 1);
    skip = lv_add(ctx, skip, lv_reshape_4d(ctx, skip_b, 1, 1, skip_b->ne[0], 1));
    skip = lv_reshape_3d(ctx, skip, F, 1, C);
    lv_tensor *y = lv_add(ctx, x, skip);

    lv_tensor *res = causal_conv_s(ctx, st, y, res_w, res_b, 1);
    res = lv_reshape_3d(ctx, res, F, 1, C);
    res = lv_add(ctx, lv_elu(ctx, res), y);

    int64_t C_out = deconv_w->ne[3] / 2;
    lv_tensor *deconv = causal_conv_s(ctx, st, res, deconv_w, deconv_b, 1);
    deconv = lv_reshape_3d(ctx, deconv, F, 1, C_out * 2);
    lv_tensor *r1 = lv_reshape_4d(ctx, deconv, F, 1, C_out, 2);
    lv_tensor *r2 = lv_permute(ctx, r1, 0, 2, 3, 1);
    lv_tensor *shuffled = lv_reshape_3d(ctx, lv_cont(ctx, r2), 2 * F, 1, C_out);
    if (!is_last && bn_scale && bn_bias) {
        lv_tensor *sc = lv_reshape_3d(ctx, bn_scale, 1, 1, C_out);
        lv_tensor *bi = lv_reshape_3d(ctx, bn_bias, 1, 1, C_out);
        shuffled = lv_elu(ctx, lv_add(ctx, lv_mul(ctx, shuffled, sc), bi));
    }
    return shuffled;
}

static lv_tensor *freq_trim(lv_ctx *ctx, lv_tensor *x, int64_t target_F) {
    if (x->ne[0] <= target_F) return x;
    return lv_cont(ctx, lv_view_3d(ctx, x, target_F, x->ne[1], x->ne[2],
                                   x->nb[1], x->nb[2], 0));
}

static lv_tensor *ccm_s(lv_ctx *ctx, lv_stream *st, lv_tensor *mask, lv_tensor *stft_in) {
    int64_t F = mask->ne[0];
    if (!st->ccm_hist) {
        st->ccm_F = F;
        st->ccm_hist = (float *)calloc((size_t)(F * 2 * 2), sizeof(float));
    }

    lv_tensor *stft_cur = lv_cont(ctx, lv_permute(ctx, stft_in, 2, 1, 0, 3));  /* (F,1,2) */
    lv_tensor *hist = lv_wrap(ctx, st->ccm_hist, F, 2, 2, 1);
    lv_tensor *stft_full = lv_concat(ctx, hist, stft_cur, 1);  /* (F,3,2) */
    update_seq_hist(st->ccm_hist, F, 2, 2, stft_cur);

    lv_tensor *xp = lv_pad_ext(ctx, stft_full, 1, 1, 0, 0, 0, 0, 0, 0);  /* (F+2,3,2) */

    lv_tensor *Hr = NULL, *Hi = NULL;
    for (int r = 0; r < 3; r++) {
        lv_tensor *m_r = lv_cont(ctx, lv_view_3d(ctx, mask, F, 1, 9,
                                                 mask->nb[1], mask->nb[2], r * 9 * mask->nb[2]));
        lv_tensor *sr = lv_scale(ctx, m_r, CCM_VR[r]);
        lv_tensor *si = lv_scale(ctx, m_r, CCM_VI[r]);
        Hr = Hr ? lv_add(ctx, Hr, sr) : sr;
        Hi = Hi ? lv_add(ctx, Hi, si) : si;
    }

    lv_tensor *er = NULL, *ei = NULL;
    for (int m = 0; m < 3; m++) {
        for (int n = 0; n < 3; n++) {
            int ki = m * 3 + n;
            lv_tensor *hr = lv_cont(ctx, lv_view_3d(ctx, Hr, F, 1, 1, Hr->nb[1], Hr->nb[2], ki * Hr->nb[2]));
            lv_tensor *hi = lv_cont(ctx, lv_view_3d(ctx, Hi, F, 1, 1, Hi->nb[1], Hi->nb[2], ki * Hi->nb[2]));
            lv_tensor *xr = lv_cont(ctx, lv_view_3d(ctx, xp, F, 1, 1, xp->nb[1], xp->nb[2],
                                                    m * xp->nb[1] + n * xp->nb[0]));
            lv_tensor *xi = lv_cont(ctx, lv_view_3d(ctx, xp, F, 1, 1, xp->nb[1], xp->nb[2],
                                                    xp->nb[2] + m * xp->nb[1] + n * xp->nb[0]));
            lv_tensor *cr = lv_sub(ctx, lv_mul(ctx, hr, xr), lv_mul(ctx, hi, xi));
            lv_tensor *ci = lv_add(ctx, lv_mul(ctx, hr, xi), lv_mul(ctx, hi, xr));
            er = er ? lv_add(ctx, er, cr) : cr;
            ei = ei ? lv_add(ctx, ei, ci) : ci;
        }
    }
    return lv_concat(ctx, er, ei, 2);  /* (F,1,2) */
}

/* ── init / reset / free ────────────────────────────────────────────────── */

int lv_stream_init(lv_stream *st, const lv_model *m) {
    memset(st, 0, sizeof(*st));
    st->m = m;
    st->arena = lv_ctx_new(64u * 1024 * 1024);
    int F = m->hparams.n_freq_bins;
    if (m->hparams.n_fft != 2 * F) {
        fprintf(stderr, "graph: n_fft (%d) != 2*n_freq_bins (%d)\n", m->hparams.n_fft, 2 * F);
        return -1;
    }
    return 0;
}

void lv_stream_free(lv_stream *st) {
    if (!st) return;
    for (int i = 0; i < st->n_conv_hist; i++) free(st->conv_hist[i].data);
    free(st->s4d_hr); free(st->s4d_hi);
    free(st->align_K_hist); free(st->align_ref_hist); free(st->align_smooth_hist);
    free(st->ccm_hist);
    if (st->arena) lv_ctx_free(st->arena);
    memset(st, 0, sizeof(*st));
}

void lv_stream_reset(lv_stream *st) {
    for (int i = 0; i < st->n_conv_hist; i++)
        memset(st->conv_hist[i].data, 0,
               (size_t)(st->conv_hist[i].F * st->conv_hist[i].T * st->conv_hist[i].C) * sizeof(float));
    if (st->s4d_hr) memset(st->s4d_hr, 0, (size_t)st->s4d_H * sizeof(float));
    if (st->s4d_hi) memset(st->s4d_hi, 0, (size_t)st->s4d_H * sizeof(float));
    int dmax = st->m->hparams.dmax;
    if (st->align_K_hist) memset(st->align_K_hist, 0, (size_t)(st->align_F * (dmax - 1) * st->align_H) * sizeof(float));
    if (st->align_ref_hist) memset(st->align_ref_hist, 0, (size_t)(st->align_F * (dmax - 1) * st->align_C) * sizeof(float));
    if (st->align_smooth_hist) memset(st->align_smooth_hist, 0, (size_t)(dmax * 4 * st->align_H) * sizeof(float));
    if (st->ccm_hist) memset(st->ccm_hist, 0, (size_t)(st->ccm_F * 2 * 2) * sizeof(float));
}

/* ── per-frame forward ──────────────────────────────────────────────────── */

#define W(name) lv_model_weight(m, (name))

static lv_tensor *enc_block(lv_ctx *ctx, lv_stream *st, const lv_model *m,
                            lv_tensor *x, const char *prefix, int v11, int version) {
    char k[96];
    lv_tensor *cw, *cb, *rw, *rb;
    snprintf(k, sizeof(k), "%s.conv.weight", prefix); cw = W(k);
    snprintf(k, sizeof(k), "%s.conv.bias", prefix);   cb = W(k);
    snprintf(k, sizeof(k), "%s.resblock.conv.weight", prefix); rw = W(k);
    snprintf(k, sizeof(k), "%s.resblock.conv.bias", prefix);   rb = W(k);
    if (v11) {
        lv_tensor *nw, *nb, *rnw, *rnb;
        snprintf(k, sizeof(k), "%s.norm.weight", prefix); nw = W(k);
        snprintf(k, sizeof(k), "%s.norm.bias", prefix);   nb = W(k);
        snprintf(k, sizeof(k), "%s.resblock.norm.weight", prefix); rnw = W(k);
        snprintf(k, sizeof(k), "%s.resblock.norm.bias", prefix);   rnb = W(k);
        return encoder_block_v11(ctx, st, x, nw, nb, cw, cb, rnw, rnb, rw, rb, version);
    }
    return encoder_block_v1(ctx, st, x, cw, cb, rw, rb);
}

static lv_tensor *dec_block(lv_ctx *ctx, lv_stream *st, const lv_model *m,
                            lv_tensor *x, lv_tensor *x_en, const char *prefix,
                            int is_last, int v11, int version) {
    char k[96];
    if (v11) {
        lv_tensor *snw, *snb, *sw, *sb, *rnw, *rnb, *rw, *rb, *dnw, *dnb, *dw, *db;
        snprintf(k, sizeof(k), "%s.skip_norm.weight", prefix); snw = W(k);
        snprintf(k, sizeof(k), "%s.skip_norm.bias", prefix);   snb = W(k);
        snprintf(k, sizeof(k), "%s.skip_conv.weight", prefix); sw = W(k);
        snprintf(k, sizeof(k), "%s.skip_conv.bias", prefix);   sb = W(k);
        snprintf(k, sizeof(k), "%s.resblock.norm.weight", prefix); rnw = W(k);
        snprintf(k, sizeof(k), "%s.resblock.norm.bias", prefix);   rnb = W(k);
        snprintf(k, sizeof(k), "%s.resblock.conv.weight", prefix); rw = W(k);
        snprintf(k, sizeof(k), "%s.resblock.conv.bias", prefix);   rb = W(k);
        snprintf(k, sizeof(k), "%s.deconv.norm.weight", prefix); dnw = W(k);
        snprintf(k, sizeof(k), "%s.deconv.norm.bias", prefix);   dnb = W(k);
        snprintf(k, sizeof(k), "%s.deconv.conv.weight", prefix); dw = W(k);
        snprintf(k, sizeof(k), "%s.deconv.conv.bias", prefix);   db = W(k);
        return decoder_block_v11(ctx, st, x, x_en, snw, snb, sw, sb, rnw, rnb, rw, rb,
                                 dnw, dnb, dw, db, is_last, version);
    }
    lv_tensor *sw, *sb, *rw, *rb, *dw, *db, *bsc = NULL, *bbi = NULL;
    snprintf(k, sizeof(k), "%s.skip_conv.weight", prefix); sw = W(k);
    snprintf(k, sizeof(k), "%s.skip_conv.bias", prefix);   sb = W(k);
    snprintf(k, sizeof(k), "%s.resblock.conv.weight", prefix); rw = W(k);
    snprintf(k, sizeof(k), "%s.resblock.conv.bias", prefix);   rb = W(k);
    snprintf(k, sizeof(k), "%s.deconv.conv.weight", prefix); dw = W(k);
    snprintf(k, sizeof(k), "%s.deconv.conv.bias", prefix);   db = W(k);
    if (!is_last) {
        snprintf(k, sizeof(k), "%s.bn.scale", prefix); bsc = W(k);
        snprintf(k, sizeof(k), "%s.bn.bias", prefix);  bbi = W(k);
    }
    return decoder_block_v1(ctx, st, x, x_en, sw, sb, rw, rb, dw, db, bsc, bbi, is_last);
}

void lv_stream_process_frame(lv_stream *st,
                             const float *mic_window, const float *ref_window,
                             float *enhanced_window) {
    const lv_model *m = st->m;
    lv_ctx *ctx = st->arena;
    lv_ctx_reset(ctx);
    st->chist_idx = 0;

    const lv_hparams *hp = &m->hparams;
    int F = hp->n_freq_bins;
    int K = hp->n_fft;
    int version = hp->version;
    int v11 = version >= 2;

    lv_tensor *W_enc = W("encoder.conv.weight");
    lv_tensor *W_dec = W("decoder.linear.weight");
    lv_tensor *W_enc_2d = lv_reshape_2d(ctx, W_enc, K, K);

    lv_tensor *mic_pcm = lv_wrap(ctx, (float *)mic_window, K, 1, 1, 1);
    lv_tensor *ref_pcm = lv_wrap(ctx, (float *)ref_window, K, 1, 1, 1);
    lv_tensor *mic_in = lv_reshape_3d(ctx, lv_mul_mat(ctx, W_enc_2d, mic_pcm), 2, 1, F);
    lv_tensor *ref_in = lv_reshape_3d(ctx, lv_mul_mat(ctx, W_enc_2d, ref_pcm), 2, 1, F);

    lv_tensor *mic_fe = build_fe(ctx, mic_in, hp->power_law_c);
    lv_tensor *ref_fe = build_fe(ctx, ref_in, hp->power_law_c);

    lv_tensor *mic_e1 = enc_block(ctx, st, m, mic_fe, "mic_enc1", v11, version);
    lv_tensor *mic_e2 = enc_block(ctx, st, m, mic_e1, "mic_enc2", v11, version);
    lv_tensor *far_e1 = enc_block(ctx, st, m, ref_fe, "far_enc1", v11, version);
    lv_tensor *far_e2 = enc_block(ctx, st, m, far_e1, "far_enc2", v11, version);

    lv_tensor *aligned = align_s(ctx, st, mic_e2, far_e2,
                                 W("align.pconv_mic.weight"), W("align.pconv_mic.bias"),
                                 W("align.pconv_ref.weight"), W("align.pconv_ref.bias"),
                                 W("align.conv.1.weight"), W("align.conv.1.bias"), hp->dmax);

    lv_tensor *cat = lv_concat(ctx, mic_e2, aligned, 2);
    lv_tensor *mic_e3 = enc_block(ctx, st, m, cat, "mic_enc3", v11, version);
    lv_tensor *mic_e4 = enc_block(ctx, st, m, mic_e3, "mic_enc4", v11, version);
    lv_tensor *mic_e5 = enc_block(ctx, st, m, mic_e4, "mic_enc5", v11, version);

    lv_tensor *bn = bottleneck_s(ctx, st, mic_e5,
                                 W("bottleneck.input_proj.weight"), W("bottleneck.input_proj.bias"),
                                 W("bottleneck.output_proj.weight"), W("bottleneck.output_proj.bias"),
                                 W("bottleneck.a_real"), W("bottleneck.a_imag"),
                                 W("bottleneck.B_real"), W("bottleneck.B_imag"),
                                 W("bottleneck.C_real"), W("bottleneck.C_imag"), W("bottleneck.D"));

    lv_tensor *d5 = dec_block(ctx, st, m, bn, mic_e5, "dec5", 0, v11, version);
    d5 = freq_trim(ctx, d5, mic_e4->ne[0]);
    lv_tensor *d4 = dec_block(ctx, st, m, d5, mic_e4, "dec4", 0, v11, version);
    d4 = freq_trim(ctx, d4, mic_e3->ne[0]);
    lv_tensor *d3 = dec_block(ctx, st, m, d4, mic_e3, "dec3", 0, v11, version);
    d3 = freq_trim(ctx, d3, mic_e2->ne[0]);
    lv_tensor *d2 = dec_block(ctx, st, m, d3, mic_e2, "dec2", 0, v11, version);
    d2 = freq_trim(ctx, d2, mic_e1->ne[0]);
    lv_tensor *d1 = dec_block(ctx, st, m, d2, mic_e1, "dec1", 1, v11, version);
    d1 = freq_trim(ctx, d1, mic_fe->ne[0]);

    lv_tensor *ccm_out = ccm_s(ctx, st, d1, mic_in);
    lv_tensor *enhanced_out = lv_cont(ctx, lv_permute(ctx, ccm_out, 2, 1, 0, 3));  /* (2,1,F) */
    lv_tensor *enh_flat = lv_reshape_1d(ctx, enhanced_out, K);
    lv_tensor *pcm = lv_mul_mat(ctx, W_dec, lv_reshape_2d(ctx, enh_flat, K, 1));
    memcpy(enhanced_window, pcm->data, (size_t)K * sizeof(float));
}
