#ifndef LV_TENSOR_H
#define LV_TENSOR_H

/*
 * Minimal tensor engine with GGML-compatible semantics.
 *
 * Conventions match ggml exactly so the LocalVQE forward pass can be
 * translated near-line-for-line from the reference C++/ggml implementation:
 *   - ne[0] is the fastest-varying (innermost, contiguous) dimension.
 *   - element (i0,i1,i2,i3) of a contiguous tensor lives at
 *     i0 + i1*ne0 + i2*ne0*ne1 + i3*ne0*ne1*ne2.
 *   - binary ops broadcast the second operand into the first (ggml_can_repeat).
 *   - mul_mat(a,b) -> ne {a->ne1, b->ne1}, result[i,j] = sum_k a[k,j]*b[k,i],
 *     dispatched through CBLAS.
 *
 * All tensors are float32. Intermediates are bump-allocated from an arena
 * (lv_ctx) that is reset every frame; weights/history live in their own
 * persistent contexts.
 */

#include <stddef.h>
#include <stdint.h>

#define LV_MAX_DIMS 4

typedef struct lv_tensor {
    int64_t ne[LV_MAX_DIMS];   /* number of elements per dim, ne[0] fastest */
    size_t  nb[LV_MAX_DIMS];   /* byte strides per dim */
    float  *data;
} lv_tensor;

/* ── Arena context ─────────────────────────────────────────────────────── */

typedef struct lv_ctx lv_ctx;

lv_ctx *lv_ctx_new(size_t block_size);  /* chunked bump allocator */
void    lv_ctx_reset(lv_ctx *ctx);      /* rewind; keeps chunks for reuse */
void    lv_ctx_free(lv_ctx *ctx);
void   *lv_ctx_alloc(lv_ctx *ctx, size_t bytes);

/* ── Tensor creation ───────────────────────────────────────────────────── */

lv_tensor *lv_new(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3);
lv_tensor *lv_new_1d(lv_ctx *ctx, int64_t ne0);
lv_tensor *lv_new_2d(lv_ctx *ctx, int64_t ne0, int64_t ne1);
lv_tensor *lv_new_3d(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2);
lv_tensor *lv_new_4d(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3);

/* Wrap externally-owned contiguous data as a tensor (no copy). */
lv_tensor *lv_wrap(lv_ctx *ctx, float *data,
                   int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3);

int64_t lv_nelements(const lv_tensor *t);
int     lv_is_contiguous(const lv_tensor *t);

/* ── Shape ops (share data unless noted) ───────────────────────────────── */

lv_tensor *lv_reshape_1d(lv_ctx *ctx, lv_tensor *a, int64_t ne0);
lv_tensor *lv_reshape_2d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1);
lv_tensor *lv_reshape_3d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2);
lv_tensor *lv_reshape_4d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3);

/* ggml_permute: source dim i maps to destination dim axis[i]. Non-contiguous. */
lv_tensor *lv_permute(lv_ctx *ctx, lv_tensor *a, int ax0, int ax1, int ax2, int ax3);

/* Strided views sharing a's data, starting at byte offset. */
lv_tensor *lv_view_2d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1,
                      size_t nb1, size_t offset);
lv_tensor *lv_view_3d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2,
                      size_t nb1, size_t nb2, size_t offset);

/* Materialize a contiguous copy (honors a's strides). */
lv_tensor *lv_cont(lv_ctx *ctx, lv_tensor *a);

/* Concatenate a and b along dim. Result is contiguous. */
lv_tensor *lv_concat(lv_ctx *ctx, lv_tensor *a, lv_tensor *b, int dim);

/* Pad each dim with left/right zeros. Result is contiguous. */
lv_tensor *lv_pad_ext(lv_ctx *ctx, lv_tensor *a,
                      int p0l, int p0r, int p1l, int p1r,
                      int p2l, int p2r, int p3l, int p3r);

/* ── Math ──────────────────────────────────────────────────────────────── */

/* mul_mat via CBLAS. a:(k,n), b:(k,m) -> (n,m); result[i,j]=sum_k a[k,j]*b[k,i]. */
lv_tensor *lv_mul_mat(lv_ctx *ctx, lv_tensor *a, lv_tensor *b);

/* 2D conv (cross-correlation), stride sF in dim0, stride 1 in dim1, no pad.
 * kernel:(kW,kH,IC,OC), data:(W,H,IC,N) -> ((W-kW)/sF+1, H-kH+1, OC, N). */
lv_tensor *lv_conv_2d(lv_ctx *ctx, lv_tensor *kernel, lv_tensor *data, int sF);

/* Elementwise; b broadcasts into a (result shape == a). */
lv_tensor *lv_add(lv_ctx *ctx, lv_tensor *a, lv_tensor *b);
lv_tensor *lv_sub(lv_ctx *ctx, lv_tensor *a, lv_tensor *b);
lv_tensor *lv_mul(lv_ctx *ctx, lv_tensor *a, lv_tensor *b);

lv_tensor *lv_scale(lv_ctx *ctx, lv_tensor *a, float s);
lv_tensor *lv_scale_bias(lv_ctx *ctx, lv_tensor *a, float s, float bias);
lv_tensor *lv_sqr(lv_ctx *ctx, lv_tensor *a);
lv_tensor *lv_sqrt(lv_ctx *ctx, lv_tensor *a);
lv_tensor *lv_log(lv_ctx *ctx, lv_tensor *a);
lv_tensor *lv_exp(lv_ctx *ctx, lv_tensor *a);

lv_tensor *lv_elu(lv_ctx *ctx, lv_tensor *a);
lv_tensor *lv_silu(lv_ctx *ctx, lv_tensor *a);
lv_tensor *lv_relu6(lv_ctx *ctx, lv_tensor *a);   /* clamp(x,0,6) */

lv_tensor *lv_sum_rows(lv_ctx *ctx, lv_tensor *a);  /* reduce ne0 -> 1 */
lv_tensor *lv_soft_max(lv_ctx *ctx, lv_tensor *a);  /* softmax over ne0 */
lv_tensor *lv_norm(lv_ctx *ctx, lv_tensor *a, float eps);  /* per-row over ne0 */

#endif /* LV_TENSOR_H */
