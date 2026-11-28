#include "gguf.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* GGUF metadata value types */
enum {
    GGUF_U8 = 0, GGUF_I8 = 1, GGUF_U16 = 2, GGUF_I16 = 3,
    GGUF_U32 = 4, GGUF_I32 = 5, GGUF_F32 = 6, GGUF_BOOL = 7,
    GGUF_STR = 8, GGUF_ARR = 9, GGUF_U64 = 10, GGUF_I64 = 11, GGUF_F64 = 12
};

/* ggml tensor types we care about */
#define GGML_TYPE_F32 0

typedef struct {
    char    *key;
    uint32_t type;
    int64_t  ival;   /* for integer / bool types */
    double   fval;   /* for float types */
    char    *sval;   /* for string type (owned) */
} gguf_kv;

typedef struct {
    char    *name;
    int      n_dims;
    int64_t  ne[4];
    uint32_t type;
    uint64_t offset;  /* relative to data section */
} gguf_ti;

struct gguf_file {
    FILE     *fp;
    gguf_kv  *kv;
    int       n_kv;
    gguf_ti  *ti;
    int       n_ti;
    uint64_t  data_offset;
};

/* ── primitive readers ─────────────────────────────────────────────────── */

static int rd(FILE *f, void *p, size_t n) { return fread(p, 1, n, f) == n; }
static int rd_u32(FILE *f, uint32_t *v) { return rd(f, v, 4); }
static int rd_u64(FILE *f, uint64_t *v) { return rd(f, v, 8); }

/* GGUF string: u64 length + bytes (not NUL-terminated). Returns malloc'd C string. */
static char *rd_str(FILE *f) {
    uint64_t len;
    if (!rd_u64(f, &len)) return NULL;
    char *s = (char *)malloc(len + 1);
    if (!s) return NULL;
    if (len && fread(s, 1, len, f) != len) { free(s); return NULL; }
    s[len] = '\0';
    return s;
}

static size_t type_size(uint32_t t) {
    switch (t) {
        case GGUF_U8: case GGUF_I8: case GGUF_BOOL: return 1;
        case GGUF_U16: case GGUF_I16: return 2;
        case GGUF_U32: case GGUF_I32: case GGUF_F32: return 4;
        case GGUF_U64: case GGUF_I64: case GGUF_F64: return 8;
        default: return 0;
    }
}

/* Read one scalar value of type t into kv (ival/fval/sval). */
static int rd_scalar(FILE *f, uint32_t t, gguf_kv *kv) {
    union { uint8_t u8; int8_t i8; uint16_t u16; int16_t i16;
            uint32_t u32; int32_t i32; float f32; uint64_t u64;
            int64_t i64; double f64; uint8_t b; } v;
    size_t sz = type_size(t);
    if (sz == 0) return 0;
    if (!rd(f, &v, sz)) return 0;
    switch (t) {
        case GGUF_U8:  kv->ival = v.u8;  break;
        case GGUF_I8:  kv->ival = v.i8;  break;
        case GGUF_U16: kv->ival = v.u16; break;
        case GGUF_I16: kv->ival = v.i16; break;
        case GGUF_U32: kv->ival = v.u32; break;
        case GGUF_I32: kv->ival = v.i32; break;
        case GGUF_U64: kv->ival = (int64_t)v.u64; break;
        case GGUF_I64: kv->ival = v.i64; break;
        case GGUF_BOOL: kv->ival = v.b ? 1 : 0; break;
        case GGUF_F32: kv->fval = v.f32; break;
        case GGUF_F64: kv->fval = v.f64; break;
        default: return 0;
    }
    return 1;
}

/* Consume (and discard) one array value, keeping the stream aligned. */
static int skip_array(FILE *f) {
    uint32_t at; uint64_t n;
    if (!rd_u32(f, &at) || !rd_u64(f, &n)) return 0;
    if (at == GGUF_STR) {
        for (uint64_t i = 0; i < n; i++) { char *s = rd_str(f); if (!s) return 0; free(s); }
        return 1;
    }
    if (at == GGUF_ARR) return 0;  /* nested arrays unsupported */
    size_t sz = type_size(at);
    if (sz == 0) return 0;
    return fseek(f, (long)(sz * n), SEEK_CUR) == 0;
}

gguf_file *gguf_open(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "gguf: cannot open %s\n", path); return NULL; }

    char magic[4];
    uint32_t version;
    uint64_t n_tensors, n_kv;
    if (!rd(f, magic, 4) || memcmp(magic, "GGUF", 4) != 0) {
        fprintf(stderr, "gguf: bad magic\n"); fclose(f); return NULL;
    }
    if (!rd_u32(f, &version) || version != 3) {
        fprintf(stderr, "gguf: unsupported version %u (need 3)\n", version);
        fclose(f); return NULL;
    }
    if (!rd_u64(f, &n_tensors) || !rd_u64(f, &n_kv)) { fclose(f); return NULL; }

    gguf_file *g = (gguf_file *)calloc(1, sizeof(gguf_file));
    g->fp = f;
    g->n_kv = (int)n_kv;
    g->kv = (gguf_kv *)calloc(n_kv ? n_kv : 1, sizeof(gguf_kv));

    for (int i = 0; i < g->n_kv; i++) {
        gguf_kv *kv = &g->kv[i];
        kv->key = rd_str(f);
        if (!kv->key || !rd_u32(f, &kv->type)) { fprintf(stderr, "gguf: kv parse error\n"); gguf_close(g); return NULL; }
        if (kv->type == GGUF_STR) {
            kv->sval = rd_str(f);
            if (!kv->sval) { gguf_close(g); return NULL; }
        } else if (kv->type == GGUF_ARR) {
            if (!skip_array(f)) { fprintf(stderr, "gguf: array parse error (%s)\n", kv->key); gguf_close(g); return NULL; }
        } else {
            if (!rd_scalar(f, kv->type, kv)) { fprintf(stderr, "gguf: scalar parse error (%s)\n", kv->key); gguf_close(g); return NULL; }
        }
    }

    g->n_ti = (int)n_tensors;
    g->ti = (gguf_ti *)calloc(n_tensors ? n_tensors : 1, sizeof(gguf_ti));
    for (int i = 0; i < g->n_ti; i++) {
        gguf_ti *ti = &g->ti[i];
        ti->name = rd_str(f);
        uint32_t nd;
        if (!ti->name || !rd_u32(f, &nd) || nd > 4) { fprintf(stderr, "gguf: tensor info error\n"); gguf_close(g); return NULL; }
        ti->n_dims = (int)nd;
        ti->ne[0] = ti->ne[1] = ti->ne[2] = ti->ne[3] = 1;
        for (uint32_t d = 0; d < nd; d++) {
            uint64_t dim;
            if (!rd_u64(f, &dim)) { gguf_close(g); return NULL; }
            ti->ne[d] = (int64_t)dim;
        }
        if (!rd_u32(f, &ti->type) || !rd_u64(f, &ti->offset)) { gguf_close(g); return NULL; }
    }

    /* alignment (default 32) */
    uint32_t align = 32;
    gguf_key_u32(g, "general.alignment", &align);
    long pos = ftell(f);
    uint64_t off = (uint64_t)pos;
    if (off % align) off += align - (off % align);
    g->data_offset = off;
    return g;
}

void gguf_close(gguf_file *g) {
    if (!g) return;
    if (g->kv) {
        for (int i = 0; i < g->n_kv; i++) { free(g->kv[i].key); free(g->kv[i].sval); }
        free(g->kv);
    }
    if (g->ti) { for (int i = 0; i < g->n_ti; i++) free(g->ti[i].name); free(g->ti); }
    if (g->fp) fclose(g->fp);
    free(g);
}

static const gguf_kv *find_kv(const gguf_file *g, const char *key) {
    for (int i = 0; i < g->n_kv; i++) if (strcmp(g->kv[i].key, key) == 0) return &g->kv[i];
    return NULL;
}

static int is_int_type(uint32_t t) {
    return t == GGUF_U8 || t == GGUF_I8 || t == GGUF_U16 || t == GGUF_I16 ||
           t == GGUF_U32 || t == GGUF_I32 || t == GGUF_U64 || t == GGUF_I64 || t == GGUF_BOOL;
}

int gguf_key_u32(const gguf_file *g, const char *key, uint32_t *out) {
    const gguf_kv *kv = find_kv(g, key);
    if (!kv || !is_int_type(kv->type)) return 0;
    *out = (uint32_t)kv->ival; return 1;
}
int gguf_key_i32(const gguf_file *g, const char *key, int32_t *out) {
    const gguf_kv *kv = find_kv(g, key);
    if (!kv || !is_int_type(kv->type)) return 0;
    *out = (int32_t)kv->ival; return 1;
}
int gguf_key_f32(const gguf_file *g, const char *key, float *out) {
    const gguf_kv *kv = find_kv(g, key);
    if (!kv) return 0;
    if (kv->type == GGUF_F32 || kv->type == GGUF_F64) { *out = (float)kv->fval; return 1; }
    if (is_int_type(kv->type)) { *out = (float)kv->ival; return 1; }
    return 0;
}
int gguf_key_bool(const gguf_file *g, const char *key, int *out) {
    const gguf_kv *kv = find_kv(g, key);
    if (!kv || !is_int_type(kv->type)) return 0;
    *out = kv->ival ? 1 : 0; return 1;
}
const char *gguf_key_str(const gguf_file *g, const char *key) {
    const gguf_kv *kv = find_kv(g, key);
    return (kv && kv->type == GGUF_STR) ? kv->sval : NULL;
}

int gguf_n_tensors(const gguf_file *g) { return g->n_ti; }
const char *gguf_tensor_name(const gguf_file *g, int i) { return g->ti[i].name; }

int gguf_find_tensor(const gguf_file *g, const char *name) {
    for (int i = 0; i < g->n_ti; i++) if (strcmp(g->ti[i].name, name) == 0) return i;
    return -1;
}

int gguf_tensor_shape(const gguf_file *g, int i, int64_t ne[4], int *n_dims) {
    if (i < 0 || i >= g->n_ti) return 0;
    for (int d = 0; d < 4; d++) ne[d] = g->ti[i].ne[d];
    if (n_dims) *n_dims = g->ti[i].n_dims;
    return 1;
}

int gguf_tensor_is_f32(const gguf_file *g, int i) {
    return i >= 0 && i < g->n_ti && g->ti[i].type == GGML_TYPE_F32;
}

int64_t gguf_tensor_nelements(const gguf_file *g, int i) {
    if (i < 0 || i >= g->n_ti) return 0;
    const gguf_ti *t = &g->ti[i];
    return t->ne[0] * t->ne[1] * t->ne[2] * t->ne[3];
}

int gguf_tensor_read_f32(gguf_file *g, int i, float *dst, int64_t n) {
    if (i < 0 || i >= g->n_ti) return -1;
    if (g->ti[i].type != GGML_TYPE_F32) {
        fprintf(stderr, "gguf: tensor %s is not F32\n", g->ti[i].name); return -2;
    }
    if (n != gguf_tensor_nelements(g, i)) return -3;
    uint64_t pos = g->data_offset + g->ti[i].offset;
    if (fseek(g->fp, (long)pos, SEEK_SET) != 0) return -4;
    if (fread(dst, sizeof(float), (size_t)n, g->fp) != (size_t)n) {
        fprintf(stderr, "gguf: short read for %s\n", g->ti[i].name); return -5;
    }
    return 0;
}
