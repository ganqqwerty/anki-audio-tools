/*
 * LocalVQE pure-C CLI.
 *
 *   localvqe <model.gguf> --in-wav mic.wav ref.wav [--out-wav enhanced.wav]
 *   localvqe <model.gguf> --in-npy mic.npy ref.npy [--output enhanced.npy]
 */

#include "localvqe.h"
#include "wav.h"
#include "npy.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int ends_with(const char *s, const char *suf) {
    size_t ls = strlen(s), lf = strlen(suf);
    return ls >= lf && strcmp(s + ls - lf, suf) == 0;
}

int main(int argc, char **argv) {
    const char *model_path = NULL, *mic_path = NULL, *ref_path = NULL;
    const char *out_path = "enhanced.npy";
    int wav_mode = 0;

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if ((!strcmp(a, "--in-npy") || !strcmp(a, "--input-npy") || !strcmp(a, "--in-wav")) && i + 2 < argc) {
            wav_mode = !strcmp(a, "--in-wav");
            mic_path = argv[++i];
            ref_path = argv[++i];
        } else if ((!strcmp(a, "--output") || !strcmp(a, "--out-wav")) && i + 1 < argc) {
            out_path = argv[++i];
            if (!strcmp(a, "--out-wav")) wav_mode = 1;
        } else if (!strcmp(a, "-h") || !strcmp(a, "--help")) {
            fprintf(stderr,
                "Usage: localvqe <model.gguf> --in-wav mic.wav ref.wav [--out-wav enhanced.wav]\n"
                "       localvqe <model.gguf> --in-npy mic.npy ref.npy [--output enhanced.npy]\n");
            return 0;
        } else if (!model_path) {
            model_path = a;
        } else {
            fprintf(stderr, "Unknown arg: %s\n", a);
            return 1;
        }
    }
    if (!model_path || !mic_path || !ref_path) {
        fprintf(stderr,
            "Usage: localvqe <model.gguf> --in-wav mic.wav ref.wav [--out-wav enhanced.wav]\n"
            "       localvqe <model.gguf> --in-npy mic.npy ref.npy [--output enhanced.npy]\n");
        return 1;
    }

    float *mic = NULL, *ref = NULL;
    int64_t n_mic = 0, n_ref = 0;
    int sr = 16000;
    if (wav_mode) {
        mic = wav_load_mono(mic_path, &n_mic, &sr);
        ref = wav_load_mono(ref_path, &n_ref, &sr);
    } else {
        mic = npy_load_f32(mic_path, &n_mic);
        ref = npy_load_f32(ref_path, &n_ref);
    }
    if (!mic || !ref) { free(mic); free(ref); return 1; }

    int64_t n = n_mic < n_ref ? n_mic : n_ref;
    if (n_mic != n_ref)
        fprintf(stderr, "Warning: mic (%lld) and ref (%lld) differ; truncating to %lld\n",
                (long long)n_mic, (long long)n_ref, (long long)n);
    printf("Input: %lld samples (%.2f s)\n", (long long)n, (double)n / 16000.0);

    localvqe_ctx *ctx = localvqe_new(model_path);
    if (!ctx) { fprintf(stderr, "Error: failed to load model: %s\n", model_path); free(mic); free(ref); return 1; }

    float *out = (float *)calloc((size_t)n, sizeof(float));
    int ret = localvqe_process_f32(ctx, mic, ref, (int)n, out);
    if (ret != 0) {
        fprintf(stderr, "Error: process returned %d: %s\n", ret, localvqe_last_error(ctx));
        localvqe_free(ctx); free(mic); free(ref); free(out); return 1;
    }

    if (wav_mode || ends_with(out_path, ".wav")) {
        if (wav_save_mono(out_path, out, n, 16000) != 0) { ret = 1; }
    } else {
        if (npy_save_f32_1d(out_path, out, n) != 0) { ret = 1; }
    }
    if (ret == 0) printf("Saved enhanced to: %s\n", out_path);

    localvqe_free(ctx); free(mic); free(ref); free(out);
    return ret;
}
