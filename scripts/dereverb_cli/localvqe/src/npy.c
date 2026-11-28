#include "npy.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

float *npy_load_f32(const char *path, int64_t *n_out) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "npy: cannot open %s\n", path); return NULL; }
    unsigned char magic[6];
    if (fread(magic, 1, 6, f) != 6 || memcmp(magic, "\x93NUMPY", 6) != 0) {
        fprintf(stderr, "npy: bad magic %s\n", path); fclose(f); return NULL;
    }
    unsigned char ver[2];
    if (fread(ver, 1, 2, f) != 2) { fclose(f); return NULL; }
    uint32_t header_len = 0;
    if (ver[0] == 1) {
        uint16_t hl; if (fread(&hl, 2, 1, f) != 1) { fclose(f); return NULL; }
        header_len = hl;
    } else {
        if (fread(&header_len, 4, 1, f) != 1) { fclose(f); return NULL; }
    }
    char *header = (char *)malloc(header_len + 1);
    if (fread(header, 1, header_len, f) != header_len) { free(header); fclose(f); return NULL; }
    header[header_len] = '\0';
    if (!strstr(header, "'<f4'") && !strstr(header, "'float32'")) {
        fprintf(stderr, "npy: expected float32: %s\n", path); free(header); fclose(f); return NULL;
    }
    /* parse shape: product of integers inside (...) */
    char *sp = strstr(header, "'shape'");
    char *lp = sp ? strchr(sp, '(') : NULL;
    char *rp = lp ? strchr(lp, ')') : NULL;
    int64_t n = 1; int any = 0;
    for (char *p = lp ? lp + 1 : NULL; p && p < rp; ) {
        while (p < rp && (*p == ' ' || *p == ',')) p++;
        if (p >= rp || (*p < '0' || *p > '9')) break;
        int64_t v = 0;
        while (p < rp && *p >= '0' && *p <= '9') { v = v * 10 + (*p - '0'); p++; }
        n *= v; any = 1;
    }
    free(header);
    if (!any) n = 0;
    float *data = (float *)malloc((size_t)n * sizeof(float));
    if (fread(data, sizeof(float), (size_t)n, f) != (size_t)n) {
        fprintf(stderr, "npy: short read %s\n", path); free(data); fclose(f); return NULL;
    }
    fclose(f);
    if (n_out) *n_out = n;
    return data;
}

int npy_save_f32_1d(const char *path, const float *data, int64_t n) {
    FILE *f = fopen(path, "wb");
    if (!f) { fprintf(stderr, "npy: cannot write %s\n", path); return -1; }
    char dict[128];
    int dlen = snprintf(dict, sizeof(dict),
                        "{'descr': '<f4', 'fortran_order': False, 'shape': (%lld,), }",
                        (long long)n);
    size_t preamble = 6 + 1 + 1 + 2;
    size_t total = preamble + (size_t)dlen + 1;
    size_t pad = (64 - (total % 64)) % 64;
    char hdr[256];
    memcpy(hdr, dict, dlen);
    memset(hdr + dlen, ' ', pad);
    hdr[dlen + pad] = '\n';
    uint16_t header_len = (uint16_t)(dlen + pad + 1);

    fwrite("\x93NUMPY", 1, 6, f);
    unsigned char ver[2] = { 1, 0 };
    fwrite(ver, 1, 2, f);
    fwrite(&header_len, 2, 1, f);
    fwrite(hdr, 1, header_len, f);
    fwrite(data, sizeof(float), (size_t)n, f);
    fclose(f);
    return 0;
}
