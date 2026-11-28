#include "lv_tensor.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef LV_USE_CBLAS
#  ifdef LV_CBLAS_ACCELERATE
#    include <Accelerate/Accelerate.h>
#  else
#    include <cblas.h>
#  endif
#endif

/* ── Arena ─────────────────────────────────────────────────────────────── */

#define LV_ALIGN 32

typedef struct lv_block {
    struct lv_block *next;
    size_t cap;
    size_t used;
    unsigned char *mem;
} lv_block;

struct lv_ctx {
    size_t block_size;
    lv_block *head;     /* first block */
    lv_block *cur;      /* current allocation block */
};

static lv_block *block_new(size_t cap) {
    lv_block *b = (lv_block *)malloc(sizeof(lv_block));
    if (!b) { fprintf(stderr, "lv_ctx: OOM (block hdr)\n"); abort(); }
    b->mem = (unsigned char *)malloc(cap);
    if (!b->mem) { fprintf(stderr, "lv_ctx: OOM (%zu bytes)\n", cap); abort(); }
    b->cap = cap;
    b->used = 0;
    b->next = NULL;
    return b;
}

lv_ctx *lv_ctx_new(size_t block_size) {
    lv_ctx *c = (lv_ctx *)calloc(1, sizeof(lv_ctx));
    if (!c) { fprintf(stderr, "lv_ctx: OOM\n"); abort(); }
    c->block_size = block_size ? block_size : (64u * 1024 * 1024);
    c->head = block_new(c->block_size);
    c->cur = c->head;
    return c;
}

void lv_ctx_reset(lv_ctx *ctx) {
    for (lv_block *b = ctx->head; b; b = b->next) b->used = 0;
    ctx->cur = ctx->head;
}

void lv_ctx_free(lv_ctx *ctx) {
    if (!ctx) return;
    lv_block *b = ctx->head;
    while (b) { lv_block *n = b->next; free(b->mem); free(b); b = n; }
    free(ctx);
}

void *lv_ctx_alloc(lv_ctx *ctx, size_t bytes) {
    size_t aligned = (bytes + (LV_ALIGN - 1)) & ~(size_t)(LV_ALIGN - 1);
    lv_block *b = ctx->cur;
    /* advance through existing blocks looking for room */
    while (b) {
        size_t off = (b->used + (LV_ALIGN - 1)) & ~(size_t)(LV_ALIGN - 1);
        if (off + aligned <= b->cap) {
            void *p = b->mem + off;
            b->used = off + aligned;
            ctx->cur = b;
            return p;
        }
        if (b->next) { b = b->next; continue; }
        break;
    }
    /* need a new block */
    size_t cap = aligned > ctx->block_size ? aligned : ctx->block_size;
    lv_block *nb = block_new(cap);
    if (b) b->next = nb; else ctx->head = nb;
    nb->used = aligned;
    ctx->cur = nb;
    return nb->mem;
}

/* ── Tensors ───────────────────────────────────────────────────────────── */

static void set_contig_strides(lv_tensor *t) {
    t->nb[0] = sizeof(float);
    t->nb[1] = t->nb[0] * (size_t)t->ne[0];
    t->nb[2] = t->nb[1] * (size_t)t->ne[1];
    t->nb[3] = t->nb[2] * (size_t)t->ne[2];
}

int64_t lv_nelements(const lv_tensor *t) {
    return t->ne[0] * t->ne[1] * t->ne[2] * t->ne[3];
}

int lv_is_contiguous(const lv_tensor *t) {
    return t->nb[0] == sizeof(float) &&
           t->nb[1] == t->nb[0] * (size_t)t->ne[0] &&
           t->nb[2] == t->nb[1] * (size_t)t->ne[1] &&
           t->nb[3] == t->nb[2] * (size_t)t->ne[2];
}

lv_tensor *lv_new(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3) {
    lv_tensor *t = (lv_tensor *)lv_ctx_alloc(ctx, sizeof(lv_tensor));
    t->ne[0] = ne0; t->ne[1] = ne1; t->ne[2] = ne2; t->ne[3] = ne3;
    set_contig_strides(t);
    t->data = (float *)lv_ctx_alloc(ctx, (size_t)lv_nelements(t) * sizeof(float));
    return t;
}

lv_tensor *lv_new_1d(lv_ctx *ctx, int64_t ne0) { return lv_new(ctx, ne0, 1, 1, 1); }
lv_tensor *lv_new_2d(lv_ctx *ctx, int64_t ne0, int64_t ne1) { return lv_new(ctx, ne0, ne1, 1, 1); }
lv_tensor *lv_new_3d(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2) { return lv_new(ctx, ne0, ne1, ne2, 1); }
lv_tensor *lv_new_4d(lv_ctx *ctx, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3) { return lv_new(ctx, ne0, ne1, ne2, ne3); }

lv_tensor *lv_wrap(lv_ctx *ctx, float *data,
                   int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3) {
    lv_tensor *t = (lv_tensor *)lv_ctx_alloc(ctx, sizeof(lv_tensor));
    t->ne[0] = ne0; t->ne[1] = ne1; t->ne[2] = ne2; t->ne[3] = ne3;
    set_contig_strides(t);
    t->data = data;
    return t;
}

static lv_tensor *alloc_meta(lv_ctx *ctx) {
    return (lv_tensor *)lv_ctx_alloc(ctx, sizeof(lv_tensor));
}

/* ── Reshape (shares data; requires contiguous src) ────────────────────── */

static lv_tensor *reshape(lv_ctx *ctx, lv_tensor *a,
                          int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3) {
    if (!lv_is_contiguous(a)) {
        fprintf(stderr, "lv_reshape: non-contiguous source\n");
        abort();
    }
    lv_tensor *t = alloc_meta(ctx);
    t->ne[0] = ne0; t->ne[1] = ne1; t->ne[2] = ne2; t->ne[3] = ne3;
    set_contig_strides(t);
    t->data = a->data;
    if (lv_nelements(t) != lv_nelements(a)) {
        fprintf(stderr, "lv_reshape: element count mismatch\n");
        abort();
    }
    return t;
}

lv_tensor *lv_reshape_1d(lv_ctx *ctx, lv_tensor *a, int64_t ne0) { return reshape(ctx, a, ne0, 1, 1, 1); }
lv_tensor *lv_reshape_2d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1) { return reshape(ctx, a, ne0, ne1, 1, 1); }
lv_tensor *lv_reshape_3d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2) { return reshape(ctx, a, ne0, ne1, ne2, 1); }
lv_tensor *lv_reshape_4d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2, int64_t ne3) { return reshape(ctx, a, ne0, ne1, ne2, ne3); }

lv_tensor *lv_permute(lv_ctx *ctx, lv_tensor *a, int ax0, int ax1, int ax2, int ax3) {
    lv_tensor *t = alloc_meta(ctx);
    int ax[4] = { ax0, ax1, ax2, ax3 };
    t->data = a->data;
    for (int i = 0; i < 4; i++) {
        t->ne[ax[i]] = a->ne[i];
        t->nb[ax[i]] = a->nb[i];
    }
    return t;
}

lv_tensor *lv_view_2d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1,
                      size_t nb1, size_t offset) {
    lv_tensor *t = alloc_meta(ctx);
    t->ne[0] = ne0; t->ne[1] = ne1; t->ne[2] = 1; t->ne[3] = 1;
    t->nb[0] = sizeof(float); t->nb[1] = nb1;
    t->nb[2] = nb1 * (size_t)ne1; t->nb[3] = t->nb[2];
    t->data = (float *)((unsigned char *)a->data + offset);
    return t;
}

lv_tensor *lv_view_3d(lv_ctx *ctx, lv_tensor *a, int64_t ne0, int64_t ne1, int64_t ne2,
                      size_t nb1, size_t nb2, size_t offset) {
    lv_tensor *t = alloc_meta(ctx);
    t->ne[0] = ne0; t->ne[1] = ne1; t->ne[2] = ne2; t->ne[3] = 1;
    t->nb[0] = sizeof(float); t->nb[1] = nb1; t->nb[2] = nb2;
    t->nb[3] = nb2 * (size_t)ne2;
    t->data = (float *)((unsigned char *)a->data + offset);
    return t;
}

/* element pointer for arbitrary strides */
static inline float *elem(const lv_tensor *t, int64_t i0, int64_t i1, int64_t i2, int64_t i3) {
    return (float *)((unsigned char *)t->data +
                     i0 * t->nb[0] + i1 * t->nb[1] + i2 * t->nb[2] + i3 * t->nb[3]);
}

lv_tensor *lv_cont(lv_ctx *ctx, lv_tensor *a) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n0 = a->ne[0], n1 = a->ne[1], n2 = a->ne[2], n3 = a->ne[3];
    float *d = t->data;
    for (int64_t i3 = 0; i3 < n3; i3++)
    for (int64_t i2 = 0; i2 < n2; i2++)
    for (int64_t i1 = 0; i1 < n1; i1++) {
        if (a->nb[0] == sizeof(float)) {
            const float *s = elem(a, 0, i1, i2, i3);
            memcpy(d, s, (size_t)n0 * sizeof(float));
            d += n0;
        } else {
            for (int64_t i0 = 0; i0 < n0; i0++) *d++ = *elem(a, i0, i1, i2, i3);
        }
    }
    return t;
}

lv_tensor *lv_concat(lv_ctx *ctx, lv_tensor *a, lv_tensor *b, int dim) {
    int64_t ne[4];
    for (int i = 0; i < 4; i++) ne[i] = a->ne[i];
    ne[dim] += b->ne[dim];
    lv_tensor *t = lv_new(ctx, ne[0], ne[1], ne[2], ne[3]);

    /* Fast path: contiguous operands. Copy contiguous slabs of `inner` elements
     * (the product of dims below `dim`) — one memcpy per outer index per side. */
    if (lv_is_contiguous(a) && lv_is_contiguous(b)) {
        int64_t inner = 1;
        for (int d = 0; d < dim; d++) inner *= ne[d];
        int64_t outer = 1;
        for (int d = dim + 1; d < 4; d++) outer *= ne[d];
        int64_t da = a->ne[dim], db = b->ne[dim];
        for (int64_t o = 0; o < outer; o++) {
            float *dst = t->data + o * inner * (da + db);
            memcpy(dst, a->data + o * inner * da, (size_t)(inner * da) * sizeof(float));
            memcpy(dst + inner * da, b->data + o * inner * db, (size_t)(inner * db) * sizeof(float));
        }
        return t;
    }
    for (int64_t i3 = 0; i3 < t->ne[3]; i3++)
    for (int64_t i2 = 0; i2 < t->ne[2]; i2++)
    for (int64_t i1 = 0; i1 < t->ne[1]; i1++)
    for (int64_t i0 = 0; i0 < t->ne[0]; i0++) {
        int64_t idx[4] = { i0, i1, i2, i3 };
        const float *src;
        if (idx[dim] < a->ne[dim]) {
            src = elem(a, idx[0], idx[1], idx[2], idx[3]);
        } else {
            int64_t j[4] = { i0, i1, i2, i3 };
            j[dim] -= a->ne[dim];
            src = elem(b, j[0], j[1], j[2], j[3]);
        }
        *elem(t, i0, i1, i2, i3) = *src;
    }
    return t;
}

lv_tensor *lv_pad_ext(lv_ctx *ctx, lv_tensor *a,
                      int p0l, int p0r, int p1l, int p1r,
                      int p2l, int p2r, int p3l, int p3r) {
    int64_t ne0 = a->ne[0] + p0l + p0r;
    int64_t ne1 = a->ne[1] + p1l + p1r;
    int64_t ne2 = a->ne[2] + p2l + p2r;
    int64_t ne3 = a->ne[3] + p3l + p3r;
    lv_tensor *t = lv_new(ctx, ne0, ne1, ne2, ne3);
    memset(t->data, 0, (size_t)lv_nelements(t) * sizeof(float));

    /* Fast path: only dim0 padded (the only case the graph uses), a contiguous.
     * Each input row of length a->ne0 maps to an output row, shifted by p0l. */
    if (lv_is_contiguous(a) && p1l == 0 && p1r == 0 && p2l == 0 && p2r == 0 && p3l == 0 && p3r == 0) {
        int64_t rows = a->ne[1] * a->ne[2] * a->ne[3];
        int64_t ra = a->ne[0], ro = ne0;
        for (int64_t r = 0; r < rows; r++)
            memcpy(t->data + r * ro + p0l, a->data + r * ra, (size_t)ra * sizeof(float));
        return t;
    }
    for (int64_t i3 = 0; i3 < a->ne[3]; i3++)
    for (int64_t i2 = 0; i2 < a->ne[2]; i2++)
    for (int64_t i1 = 0; i1 < a->ne[1]; i1++)
    for (int64_t i0 = 0; i0 < a->ne[0]; i0++) {
        *elem(t, i0 + p0l, i1 + p1l, i2 + p2l, i3 + p3l) = *elem(a, i0, i1, i2, i3);
    }
    return t;
}

/* ── mul_mat ───────────────────────────────────────────────────────────── */

lv_tensor *lv_mul_mat(lv_ctx *ctx, lv_tensor *a, lv_tensor *b) {
    if (a->ne[0] != b->ne[0]) { fprintf(stderr, "lv_mul_mat: k mismatch %lld vs %lld\n",
                                         (long long)a->ne[0], (long long)b->ne[0]); abort(); }
    if (a->ne[2] != 1 || a->ne[3] != 1 || b->ne[2] != 1 || b->ne[3] != 1) {
        fprintf(stderr, "lv_mul_mat: only 2D supported\n"); abort();
    }
    int64_t k = a->ne[0];
    int64_t n = a->ne[1];   /* a columns */
    int64_t m = b->ne[1];   /* b columns */
    lv_tensor *t = lv_new(ctx, n, m, 1, 1);  /* result[i0=n fastest, i1=m] */
#ifdef LV_USE_CBLAS
    /* C(m,n) = B(m,k) * A(n,k)^T ; row-major. Matches result data layout. */
    cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans,
                (int)m, (int)n, (int)k,
                1.0f, b->data, (int)k, a->data, (int)k,
                0.0f, t->data, (int)n);
#else
    /* C(m,n) = B(m,k) * A(n,k)^T. Both A and B are row-major with k contiguous,
     * so each output is a contiguous dot product — auto-vectorizes under -O3.
     * Four independent accumulators give the compiler ILP to pipeline. */
    for (int64_t i = 0; i < m; i++) {
        const float *restrict brow = b->data + i * k;
        float *restrict crow = t->data + i * n;
        for (int64_t j = 0; j < n; j++) {
            const float *restrict arow = a->data + j * k;
            float a0 = 0.f, a1 = 0.f, a2 = 0.f, a3 = 0.f;
            int64_t kk = 0;
            for (; kk + 4 <= k; kk += 4) {
                a0 += arow[kk + 0] * brow[kk + 0];
                a1 += arow[kk + 1] * brow[kk + 1];
                a2 += arow[kk + 2] * brow[kk + 2];
                a3 += arow[kk + 3] * brow[kk + 3];
            }
            float acc = (a0 + a1) + (a2 + a3);
            for (; kk < k; kk++) acc += arow[kk] * brow[kk];
            crow[j] = acc;
        }
    }
#endif
    return t;
}

/* ── conv_2d (im2col + GEMM) ────────────────────────────────────────────── */

/* Contiguous dot product with 8 independent accumulators so the compiler
 * vectorizes the reduction (a plain float reduction won't vectorize without
 * -ffast-math; the fixed 8-wide split is a deterministic reordering we own). */
static inline float lv_dot(const float *restrict a, const float *restrict b, int64_t n) {
    float acc[8] = { 0, 0, 0, 0, 0, 0, 0, 0 };
    int64_t i = 0;
    for (; i + 8 <= n; i += 8)
        for (int j = 0; j < 8; j++) acc[j] += a[i + j] * b[i + j];
    float s = ((acc[0] + acc[1]) + (acc[2] + acc[3])) +
              ((acc[4] + acc[5]) + (acc[6] + acc[7]));
    for (; i < n; i++) s += a[i] * b[i];
    return s;
}

/* parallel-for over [0,n); defined in the threadpool section below. */
static void lv_parallel_for(int64_t n, void (*fn)(int64_t, int64_t, void *), void *arg);
#ifdef LV_SINGLE_THREAD
static void lv_parallel_for(int64_t n, void (*fn)(int64_t, int64_t, void *), void *arg) {
    fn(0, n, arg);
}
#endif

typedef struct {
    const float *col;     /* im2col matrix (M, K) row-major */
    const float *weight;  /* (OC, K) row-major: row oc = kernel->data + oc*K */
    float *od;            /* output (OW,OH,OC) for this batch: out(r,oc) = od[r + oc*M] */
    int64_t M, K;
} conv_gemm_arg;

/* Microkernel: 4 output channels at once. Reads each col row once and reuses
 * it across the 4 weight rows (4x the FMAs per load, ~4x less col traffic).
 * The width-4 lane loop vectorizes; the 4 outputs give independent ILP. */
static void conv_gemm_chunk(int64_t oc0, int64_t oc1, void *argp) {
    const conv_gemm_arg *a = (const conv_gemm_arg *)argp;
    const int64_t K = a->K, M = a->M;
    int64_t oc = oc0;
    for (; oc + 4 <= oc1; oc += 4) {
        const float *restrict w0 = a->weight + (oc + 0) * K;
        const float *restrict w1 = a->weight + (oc + 1) * K;
        const float *restrict w2 = a->weight + (oc + 2) * K;
        const float *restrict w3 = a->weight + (oc + 3) * K;
        float *restrict o0 = a->od + (oc + 0) * M;
        float *restrict o1 = a->od + (oc + 1) * M;
        float *restrict o2 = a->od + (oc + 2) * M;
        float *restrict o3 = a->od + (oc + 3) * M;
        for (int64_t r = 0; r < M; r++) {
            const float *restrict c = a->col + r * K;
            float s0[4] = {0,0,0,0}, s1[4] = {0,0,0,0}, s2[4] = {0,0,0,0}, s3[4] = {0,0,0,0};
            int64_t k = 0;
            for (; k + 4 <= K; k += 4)
                for (int l = 0; l < 4; l++) {
                    float cl = c[k + l];
                    s0[l] += cl * w0[k + l];
                    s1[l] += cl * w1[k + l];
                    s2[l] += cl * w2[k + l];
                    s3[l] += cl * w3[k + l];
                }
            float a0 = (s0[0]+s0[1])+(s0[2]+s0[3]);
            float a1 = (s1[0]+s1[1])+(s1[2]+s1[3]);
            float a2 = (s2[0]+s2[1])+(s2[2]+s2[3]);
            float a3 = (s3[0]+s3[1])+(s3[2]+s3[3]);
            for (; k < K; k++) { float cl = c[k]; a0 += cl*w0[k]; a1 += cl*w1[k]; a2 += cl*w2[k]; a3 += cl*w3[k]; }
            o0[r] = a0; o1[r] = a1; o2[r] = a2; o3[r] = a3;
        }
    }
    for (; oc < oc1; oc++) {              /* tail: < 4 channels */
        const float *wrow = a->weight + oc * K;
        float *orow = a->od + oc * M;
        for (int64_t r = 0; r < M; r++) orow[r] = lv_dot(a->col + r * K, wrow, K);
    }
}

lv_tensor *lv_conv_2d(lv_ctx *ctx, lv_tensor *kernel, lv_tensor *data, int sF) {
    int64_t kW = kernel->ne[0], kH = kernel->ne[1], IC = kernel->ne[2], OC = kernel->ne[3];
    int64_t W = data->ne[0], H = data->ne[1], N = data->ne[3];
    if (data->ne[2] != IC) { fprintf(stderr, "lv_conv_2d: IC mismatch\n"); abort(); }
    int64_t OW = (W - kW) / sF + 1;
    int64_t OH = (H - kH) + 1;
    int64_t M = OW * OH;           /* output spatial positions (im2col rows) */
    int64_t K = kW * kH * IC;      /* patch length (im2col cols) */
    lv_tensor *t = lv_new(ctx, OW, OH, OC, N);

    /* im2col scratch (M, K): col[r*K + (ic*kH+ky)*kW + kx] = data[ox*sF+kx, oy+ky, ic]
     * with k = kx + ky*kW + ic*kW*kH, matching the kernel's contiguous layout
     * so weight row oc is simply kernel->data + oc*K. */
    float *col = (float *)lv_ctx_alloc(ctx, (size_t)(M * K) * sizeof(float));

    for (int64_t n = 0; n < N; n++) {
        const float *xd = data->data + n * IC * W * H;
        for (int64_t oy = 0; oy < OH; oy++) {
            for (int64_t ox = 0; ox < OW; ox++) {
                float *crow = col + (oy * OW + ox) * K;
                for (int64_t ic = 0; ic < IC; ic++) {
                    const float *xr = xd + ic * W * H + oy * W + ox * sF;
                    for (int64_t ky = 0; ky < kH; ky++) {
                        float *cc = crow + (ic * kH + ky) * kW;
                        const float *xrr = xr + ky * W;
                        for (int64_t kx = 0; kx < kW; kx++) cc[kx] = xrr[kx];
                    }
                }
            }
        }
        conv_gemm_arg ga = { col, kernel->data, t->data + n * OC * M, M, K };
        /* Small convs: dispatch overhead outweighs the gain — run inline. */
        if (M * OC * K < 256 * 1024) conv_gemm_chunk(0, OC, &ga);
        else lv_parallel_for(OC, conv_gemm_chunk, &ga);
    }
    return t;
}

/* ── Elementwise binary (b broadcasts into a) ──────────────────────────── */

typedef float (*binop)(float, float);
static float op_add(float x, float y) { return x + y; }
static float op_sub(float x, float y) { return x - y; }
static float op_mul(float x, float y) { return x * y; }

static lv_tensor *binary(lv_ctx *ctx, lv_tensor *a, lv_tensor *b, binop f) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n0 = a->ne[0], n1 = a->ne[1], n2 = a->ne[2], n3 = a->ne[3];
    int64_t b0 = b->ne[0], b1 = b->ne[1], b2 = b->ne[2], b3 = b->ne[3];
    float *restrict d = t->data;
    const float *restrict ad = a->data;  /* a is contiguous */
    if (!lv_is_contiguous(b)) b = lv_cont(ctx, b);

    /* Fast path: identical shape → flat elementwise. */
    if (b0 == n0 && b1 == n1 && b2 == n2 && b3 == n3) {
        int64_t n = n0 * n1 * n2 * n3;
        const float *restrict bd = b->data;
        for (int64_t i = 0; i < n; i++) d[i] = f(ad[i], bd[i]);
        return t;
    }
    /* General broadcast (b is contiguous): hoist the row offset, and on the
     * innermost axis b is either length-1 (constant) or full (per-element) —
     * no per-element modulo. */
    const float *bbase = b->data;
    for (int64_t i3 = 0; i3 < n3; i3++)
    for (int64_t i2 = 0; i2 < n2; i2++)
    for (int64_t i1 = 0; i1 < n1; i1++) {
        const float *brow = bbase + (i1 % b1) * b0 + (i2 % b2) * b0 * b1
                                  + (i3 % b3) * b0 * b1 * b2;
        if (b0 == 1) {
            float bv = brow[0];
            for (int64_t i0 = 0; i0 < n0; i0++) *d++ = f(*ad++, bv);
        } else {
            for (int64_t i0 = 0; i0 < n0; i0++) *d++ = f(*ad++, brow[i0]);
        }
    }
    return t;
}

lv_tensor *lv_add(lv_ctx *ctx, lv_tensor *a, lv_tensor *b) { return binary(ctx, a, b, op_add); }
lv_tensor *lv_sub(lv_ctx *ctx, lv_tensor *a, lv_tensor *b) { return binary(ctx, a, b, op_sub); }
lv_tensor *lv_mul(lv_ctx *ctx, lv_tensor *a, lv_tensor *b) { return binary(ctx, a, b, op_mul); }

/* ── Unary ─────────────────────────────────────────────────────────────── */

static lv_tensor *unary(lv_ctx *ctx, lv_tensor *a, float (*f)(float)) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n = lv_nelements(a);
    const float *s = a->data;  /* contiguous */
    for (int64_t i = 0; i < n; i++) t->data[i] = f(s[i]);
    return t;
}

/* Branch/call-free expf (~1e-6 rel error) so SiLU vectorizes. exp(x)=2^(x/ln2):
 * split into integer power-of-two (exponent bits) and a [-0.5,0.5] polynomial. */
static inline float lv_expf_fast(float x) {
    x = x > 88.0f ? 88.0f : (x < -88.0f ? -88.0f : x);
    float t = x * 1.44269504088896341f;                 /* x / ln2 */
    int n = (int)(t + (t < 0.0f ? -0.5f : 0.5f));        /* round to nearest */
    float f = t - (float)n;                              /* in ~[-0.5, 0.5] */
    float p = 0.0001546f;
    p = p * f + 0.0013333f;
    p = p * f + 0.0096181f;
    p = p * f + 0.0555041f;
    p = p * f + 0.2402265f;
    p = p * f + 0.6931472f;
    p = p * f + 1.0f;                                    /* ~= 2^f */
    union { float ff; int ii; } u;
    u.ii = (n + 127) << 23;                              /* 2^n */
    return p * u.ff;
}

static float f_sqr(float x) { return x * x; }
static float f_sqrt(float x) { return sqrtf(x); }
static float f_log(float x) { return logf(x); }
static float f_exp(float x) { return expf(x); }
static float f_elu(float x) { return x > 0.0f ? x : expm1f(x); }
static float f_silu(float x) { return x / (1.0f + lv_expf_fast(-x)); }
static float f_relu6(float x) { return x < 0.0f ? 0.0f : (x > 6.0f ? 6.0f : x); }

lv_tensor *lv_sqr(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_sqr); }
lv_tensor *lv_sqrt(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_sqrt); }
lv_tensor *lv_log(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_log); }
lv_tensor *lv_exp(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_exp); }
lv_tensor *lv_elu(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_elu); }
lv_tensor *lv_silu(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_silu); }
lv_tensor *lv_relu6(lv_ctx *ctx, lv_tensor *a) { return unary(ctx, a, f_relu6); }

lv_tensor *lv_scale(lv_ctx *ctx, lv_tensor *a, float s) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n = lv_nelements(a);
    for (int64_t i = 0; i < n; i++) t->data[i] = a->data[i] * s;
    return t;
}

lv_tensor *lv_scale_bias(lv_ctx *ctx, lv_tensor *a, float s, float bias) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n = lv_nelements(a);
    for (int64_t i = 0; i < n; i++) t->data[i] = a->data[i] * s + bias;
    return t;
}

/* ── Reductions ────────────────────────────────────────────────────────── */

lv_tensor *lv_sum_rows(lv_ctx *ctx, lv_tensor *a) {
    lv_tensor *t = lv_new(ctx, 1, a->ne[1], a->ne[2], a->ne[3]);
    int64_t n0 = a->ne[0];
    float *d = t->data;
    for (int64_t i3 = 0; i3 < a->ne[3]; i3++)
    for (int64_t i2 = 0; i2 < a->ne[2]; i2++)
    for (int64_t i1 = 0; i1 < a->ne[1]; i1++) {
        const float *row = elem(a, 0, i1, i2, i3);  /* a contiguous: stride nb0 */
        float acc = 0.0f;
        for (int64_t i0 = 0; i0 < n0; i0++) acc += row[i0];
        *d++ = acc;
    }
    return t;
}

lv_tensor *lv_soft_max(lv_ctx *ctx, lv_tensor *a) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n0 = a->ne[0];
    for (int64_t i3 = 0; i3 < a->ne[3]; i3++)
    for (int64_t i2 = 0; i2 < a->ne[2]; i2++)
    for (int64_t i1 = 0; i1 < a->ne[1]; i1++) {
        const float *src = a->data + ((i3 * a->ne[2] + i2) * a->ne[1] + i1) * n0;
        float *dst = t->data + ((i3 * a->ne[2] + i2) * a->ne[1] + i1) * n0;
        float mx = src[0];
        for (int64_t i = 1; i < n0; i++) if (src[i] > mx) mx = src[i];
        float sum = 0.0f;
        for (int64_t i = 0; i < n0; i++) { float e = expf(src[i] - mx); dst[i] = e; sum += e; }
        float inv = 1.0f / sum;
        for (int64_t i = 0; i < n0; i++) dst[i] *= inv;
    }
    return t;
}

/* ── thread pool (pthreads; zero external deps) ─────────────────────────── */
#ifndef LV_SINGLE_THREAD
#include <pthread.h>
#include <unistd.h>

#define LV_MAX_THREADS 16

static struct {
    int nworkers;                      /* persistent worker threads (caller runs part 0) */
    pthread_t threads[LV_MAX_THREADS];
    pthread_mutex_t mtx;
    pthread_cond_t cv_start, cv_done;
    void (*fn)(int64_t, int64_t, void *);
    void *arg;
    int64_t total;
    int nparts;
    int generation;
    int seen[LV_MAX_THREADS];
    int remaining;
    int stop;
} P;
static pthread_once_t P_once = PTHREAD_ONCE_INIT;

static void run_part(int part) {
    int np = P.nparts;
    int64_t lo = P.total * part / np;
    int64_t hi = P.total * (part + 1) / np;
    if (hi > lo) P.fn(lo, hi, P.arg);
}

static void *lv_worker(void *vp) {
    int id = (int)(intptr_t)vp;        /* worker id -> part id+1 */
    for (;;) {
        pthread_mutex_lock(&P.mtx);
        while (!P.stop && P.seen[id] == P.generation)
            pthread_cond_wait(&P.cv_start, &P.mtx);
        if (P.stop) { pthread_mutex_unlock(&P.mtx); return NULL; }
        P.seen[id] = P.generation;
        int part = id + 1;
        int active = part < P.nparts;
        pthread_mutex_unlock(&P.mtx);
        if (active) {
            run_part(part);
            pthread_mutex_lock(&P.mtx);
            if (--P.remaining == 0) pthread_cond_signal(&P.cv_done);
            pthread_mutex_unlock(&P.mtx);
        }
    }
}

static void lv_pool_init(void) {
    int nthreads = 0;
    const char *env = getenv("LVQE_THREADS");
    if (env) nthreads = atoi(env);
    if (nthreads <= 0) {
        long nproc = sysconf(_SC_NPROCESSORS_ONLN);
        nthreads = (nproc > 4) ? 4 : (int)nproc;   /* model is small; cap at 4 */
        if (nthreads < 1) nthreads = 1;
    }
    if (nthreads > LV_MAX_THREADS) nthreads = LV_MAX_THREADS;
    P.nworkers = nthreads - 1;
    pthread_mutex_init(&P.mtx, NULL);
    pthread_cond_init(&P.cv_start, NULL);
    pthread_cond_init(&P.cv_done, NULL);
    for (int i = 0; i < P.nworkers; i++)
        pthread_create(&P.threads[i], NULL, lv_worker, (void *)(intptr_t)i);
}

static void lv_parallel_for(int64_t n, void (*fn)(int64_t, int64_t, void *), void *arg) {
    pthread_once(&P_once, lv_pool_init);
    int nparts = P.nworkers + 1;
    if (nparts > n) nparts = (int)n;
    if (nparts < 1) nparts = 1;
    if (nparts == 1) { fn(0, n, arg); return; }

    pthread_mutex_lock(&P.mtx);
    P.fn = fn; P.arg = arg; P.total = n; P.nparts = nparts;
    P.remaining = nparts - 1;          /* worker parts; caller runs part 0 */
    P.generation++;
    pthread_cond_broadcast(&P.cv_start);
    pthread_mutex_unlock(&P.mtx);

    run_part(0);

    pthread_mutex_lock(&P.mtx);
    while (P.remaining > 0) pthread_cond_wait(&P.cv_done, &P.mtx);
    pthread_mutex_unlock(&P.mtx);
}
#endif /* !LV_SINGLE_THREAD */

lv_tensor *lv_norm(lv_ctx *ctx, lv_tensor *a, float eps) {
    lv_tensor *t = lv_new(ctx, a->ne[0], a->ne[1], a->ne[2], a->ne[3]);
    int64_t n0 = a->ne[0];
    for (int64_t i3 = 0; i3 < a->ne[3]; i3++)
    for (int64_t i2 = 0; i2 < a->ne[2]; i2++)
    for (int64_t i1 = 0; i1 < a->ne[1]; i1++) {
        const float *src = a->data + ((i3 * a->ne[2] + i2) * a->ne[1] + i1) * n0;
        float *dst = t->data + ((i3 * a->ne[2] + i2) * a->ne[1] + i1) * n0;
        double mean = 0.0;
        for (int64_t i = 0; i < n0; i++) mean += src[i];
        mean /= (double)n0;
        double var = 0.0;
        for (int64_t i = 0; i < n0; i++) { double dx = src[i] - mean; var += dx * dx; }
        var /= (double)n0;
        float inv = 1.0f / sqrtf((float)var + eps);
        for (int64_t i = 0; i < n0; i++) dst[i] = ((float)(src[i] - mean)) * inv;
    }
    return t;
}
