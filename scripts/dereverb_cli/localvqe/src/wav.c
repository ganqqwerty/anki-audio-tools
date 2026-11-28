#include "wav.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int rd_u32(FILE *f, uint32_t *v) { return fread(v, 1, 4, f) == 4; }
static int rd_u16(FILE *f, uint16_t *v) { return fread(v, 1, 2, f) == 2; }

float *wav_load_mono(const char *path, int64_t *n_out, int *sr_out) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "wav: cannot open %s\n", path); return NULL; }

    char riff[4], wave[4];
    uint32_t riff_size;
    if (fread(riff, 1, 4, f) != 4 || memcmp(riff, "RIFF", 4) != 0 ||
        !rd_u32(f, &riff_size) ||
        fread(wave, 1, 4, f) != 4 || memcmp(wave, "WAVE", 4) != 0) {
        fprintf(stderr, "wav: not a RIFF/WAVE file: %s\n", path);
        fclose(f); return NULL;
    }

    uint16_t fmt = 0, channels = 0, bits = 0;
    uint32_t sample_rate = 0;
    int have_fmt = 0;

    /* Walk chunks looking for fmt and data. */
    for (;;) {
        char id[4];
        uint32_t sz;
        if (fread(id, 1, 4, f) != 4 || !rd_u32(f, &sz)) {
            fprintf(stderr, "wav: no data chunk in %s\n", path); fclose(f); return NULL;
        }
        if (memcmp(id, "fmt ", 4) == 0) {
            uint16_t block_align;
            uint32_t byte_rate;
            if (!rd_u16(f, &fmt) || !rd_u16(f, &channels) || !rd_u32(f, &sample_rate) ||
                !rd_u32(f, &byte_rate) || !rd_u16(f, &block_align) || !rd_u16(f, &bits)) {
                fclose(f); return NULL;
            }
            have_fmt = 1;
            long extra = (long)sz - 16;
            if (extra > 0) fseek(f, extra, SEEK_CUR);
        } else if (memcmp(id, "data", 4) == 0) {
            if (!have_fmt) { fprintf(stderr, "wav: data before fmt\n"); fclose(f); return NULL; }
            if (fmt != 1 || bits != 16) {
                fprintf(stderr, "wav: only 16-bit PCM supported (%s: fmt=%u bits=%u)\n",
                        path, fmt, bits);
                fclose(f); return NULL;
            }
            if (channels == 0) { fclose(f); return NULL; }
            int64_t n_total = (int64_t)sz / 2;          /* int16 samples */
            int64_t n_frames = n_total / channels;
            int16_t *raw = (int16_t *)malloc((size_t)n_total * sizeof(int16_t));
            float   *out = (float *)malloc((size_t)n_frames * sizeof(float));
            if (!raw || !out) { free(raw); free(out); fclose(f); return NULL; }
            if (fread(raw, sizeof(int16_t), (size_t)n_total, f) != (size_t)n_total) {
                fprintf(stderr, "wav: short read in %s\n", path);
                free(raw); free(out); fclose(f); return NULL;
            }
            const float scale = 1.0f / 32768.0f;
            for (int64_t i = 0; i < n_frames; i++) {
                float acc = 0.0f;
                for (int c = 0; c < channels; c++) acc += raw[i * channels + c] * scale;
                out[i] = acc / channels;
            }
            free(raw);
            fclose(f);
            if (n_out) *n_out = n_frames;
            if (sr_out) *sr_out = (int)sample_rate;
            return out;
        } else {
            /* skip unknown chunk (chunks are word-aligned) */
            if (fseek(f, (long)sz + (sz & 1), SEEK_CUR) != 0) { fclose(f); return NULL; }
        }
    }
}

int wav_save_mono(const char *path, const float *data, int64_t n, int sample_rate) {
    FILE *f = fopen(path, "wb");
    if (!f) { fprintf(stderr, "wav: cannot write %s\n", path); return -1; }

    uint32_t data_bytes = (uint32_t)(n * 2);
    uint32_t byte_rate = (uint32_t)sample_rate * 2;
    uint16_t block_align = 2, bits = 16, fmt = 1, channels = 1;
    uint32_t fmt_size = 16;
    uint32_t riff_size = 36 + data_bytes;

    fwrite("RIFF", 1, 4, f);
    fwrite(&riff_size, 4, 1, f);
    fwrite("WAVE", 1, 4, f);
    fwrite("fmt ", 1, 4, f);
    fwrite(&fmt_size, 4, 1, f);
    fwrite(&fmt, 2, 1, f);
    fwrite(&channels, 2, 1, f);
    uint32_t sr = (uint32_t)sample_rate;
    fwrite(&sr, 4, 1, f);
    fwrite(&byte_rate, 4, 1, f);
    fwrite(&block_align, 2, 1, f);
    fwrite(&bits, 2, 1, f);
    fwrite("data", 1, 4, f);
    fwrite(&data_bytes, 4, 1, f);

    for (int64_t i = 0; i < n; i++) {
        float v = data[i] * 32768.0f;
        if (v > 32767.0f) v = 32767.0f;
        if (v < -32768.0f) v = -32768.0f;
        int16_t s = (int16_t)(v < 0 ? v - 0.5f : v + 0.5f);
        fwrite(&s, 2, 1, f);
    }
    fclose(f);
    return 0;
}
