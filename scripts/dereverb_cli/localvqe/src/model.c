#include "model.h"
#include "gguf.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void read_channel_list(const gguf_file *g, const char *prefix,
                              int *arr, int *count) {
    char key[96];
    snprintf(key, sizeof(key), "%s.count", prefix);
    uint32_t n = 0;
    gguf_key_u32(g, key, &n);
    if (n > LV_MAX_CHANNELS) n = LV_MAX_CHANNELS;
    *count = (int)n;
    for (uint32_t i = 0; i < n; i++) {
        snprintf(key, sizeof(key), "%s.%u", prefix, i);
        uint32_t v = 0;
        gguf_key_u32(g, key, &v);
        arr[i] = (int)v;
    }
}

int lv_model_load(const char *path, lv_model *m, int verbose) {
    memset(m, 0, sizeof(*m));
    gguf_file *g = gguf_open(path);
    if (!g) return -1;

    lv_hparams *hp = &m->hparams;
    uint32_t u;
    float fv;
    int bv;
    hp->n_fft = gguf_key_u32(g, "localvqe.n_fft", &u) ? (int)u : 512;
    hp->hop_length = gguf_key_u32(g, "localvqe.hop_length", &u) ? (int)u : 256;
    hp->n_freq_bins = gguf_key_u32(g, "localvqe.n_freq_bins", &u) ? (int)u : 256;
    hp->sample_rate = gguf_key_u32(g, "localvqe.sample_rate", &u) ? (int)u : 16000;
    hp->dmax = gguf_key_u32(g, "localvqe.dmax", &u) ? (int)u : 64;
    hp->align_hidden = gguf_key_u32(g, "localvqe.align_hidden", &u) ? (int)u : 32;
    hp->power_law_c = gguf_key_f32(g, "localvqe.power_law_c", &fv) ? fv : 0.3f;
    hp->bn_folded = gguf_key_bool(g, "localvqe.bn_folded", &bv) ? bv : 1;
    hp->kernel_size_h = gguf_key_u32(g, "localvqe.kernel_size_h", &u) ? (int)u : 4;
    hp->kernel_size_w = gguf_key_u32(g, "localvqe.kernel_size_w", &u) ? (int)u : 3;
    hp->bottleneck_hidden = gguf_key_u32(g, "localvqe.bottleneck_hidden", &u) ? (int)u : 0;
    hp->version = gguf_key_u32(g, "localvqe.version", &u) ? (int)u : 1;
    read_channel_list(g, "localvqe.mic_channels", hp->mic_channels, &hp->n_mic_channels);
    read_channel_list(g, "localvqe.far_channels", hp->far_channels, &hp->n_far_channels);

    /* persistent arena for weight data */
    m->weights_ctx = lv_ctx_new(8u * 1024 * 1024);

    int nt = gguf_n_tensors(g);
    if (nt > LV_MAX_TENSORS) { fprintf(stderr, "model: too many tensors (%d)\n", nt); gguf_close(g); return -2; }
    for (int i = 0; i < nt; i++) {
        const char *name = gguf_tensor_name(g, i);
        if (!gguf_tensor_is_f32(g, i)) {
            fprintf(stderr, "model: tensor %s is not F32 (this loader is F32-only)\n", name);
            gguf_close(g); lv_model_free(m); return -3;
        }
        int64_t ne[4]; int nd;
        gguf_tensor_shape(g, i, ne, &nd);
        int64_t n = ne[0] * ne[1] * ne[2] * ne[3];
        lv_tensor *t = lv_new(m->weights_ctx, ne[0], ne[1], ne[2], ne[3]);
        if (gguf_tensor_read_f32(g, i, t->data, n) != 0) { gguf_close(g); lv_model_free(m); return -4; }
        lv_named_tensor *ntp = &m->tensors[m->n_tensors++];
        snprintf(ntp->name, sizeof(ntp->name), "%s", name);
        ntp->t = t;
    }

    lv_model_build_index(m);

    if (verbose) {
        printf("Loaded %d tensors: n_fft=%d hop=%d F=%d dmax=%d version=%d "
               "bn_hidden=%d c=%.2f kernel=(%d,%d)\n",
               m->n_tensors, hp->n_fft, hp->hop_length, hp->n_freq_bins, hp->dmax,
               hp->version, hp->bottleneck_hidden, hp->power_law_c,
               hp->kernel_size_h, hp->kernel_size_w);
    }
    gguf_close(g);
    return 0;
}

void lv_model_free(lv_model *m) {
    if (!m) return;
    if (m->weights_ctx) { lv_ctx_free(m->weights_ctx); m->weights_ctx = NULL; }
    m->n_tensors = 0;
}

static uint32_t fnv1a(const char *s) {
    uint32_t h = 2166136261u;
    for (; *s; s++) { h ^= (unsigned char)*s; h *= 16777619u; }
    return h;
}

/* Build the open-addressing name->index hash. Call after tensors are loaded. */
void lv_model_build_index(lv_model *m) {
    for (int i = 0; i < LV_HASH_SIZE; i++) m->hash[i] = 0;
    for (int i = 0; i < m->n_tensors; i++) {
        uint32_t h = fnv1a(m->tensors[i].name) & (LV_HASH_SIZE - 1);
        while (m->hash[h]) h = (h + 1) & (LV_HASH_SIZE - 1);
        m->hash[h] = i + 1;
    }
}

lv_tensor *lv_model_weight(const lv_model *m, const char *name) {
    uint32_t h = fnv1a(name) & (LV_HASH_SIZE - 1);
    for (int probe = 0; probe < LV_HASH_SIZE; probe++) {
        int idx = m->hash[h];
        if (!idx) return NULL;
        if (strcmp(m->tensors[idx - 1].name, name) == 0) return m->tensors[idx - 1].t;
        h = (h + 1) & (LV_HASH_SIZE - 1);
    }
    return NULL;
}
