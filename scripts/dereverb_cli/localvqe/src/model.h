#ifndef LV_MODEL_H
#define LV_MODEL_H

#include "lv_tensor.h"

#define LV_MAX_TENSORS 256
#define LV_MAX_CHANNELS 16

typedef struct {
    int n_fft;
    int hop_length;
    int n_freq_bins;
    int sample_rate;
    int dmax;
    int align_hidden;
    float power_law_c;
    int bn_folded;
    int kernel_size_h;
    int kernel_size_w;
    int bottleneck_hidden;
    int version;          /* 1=ELU/BN, 2=GroupNorm+ReLU6, 3=GroupNorm+SiLU */
    int mic_channels[LV_MAX_CHANNELS];
    int n_mic_channels;
    int far_channels[LV_MAX_CHANNELS];
    int n_far_channels;
} lv_hparams;

typedef struct {
    char       name[96];
    lv_tensor *t;
} lv_named_tensor;

#define LV_HASH_SIZE 512  /* power of two, > 2 * LV_MAX_TENSORS */

typedef struct {
    lv_hparams      hparams;
    lv_ctx         *weights_ctx;   /* persistent arena holding weight data */
    lv_named_tensor tensors[LV_MAX_TENSORS];
    int             n_tensors;
    int             hash[LV_HASH_SIZE];  /* name -> tensor index + 1 (0 = empty) */
} lv_model;

/* Load hparams + all F32 weights from a GGUF file. Returns 0 on success. */
int lv_model_load(const char *path, lv_model *m, int verbose);
void lv_model_free(lv_model *m);

/* Look up a weight by name (O(1) hash). Returns NULL if absent. */
lv_tensor *lv_model_weight(const lv_model *m, const char *name);
void lv_model_build_index(lv_model *m);

#endif /* LV_MODEL_H */
