#ifndef LV_GGUF_H
#define LV_GGUF_H

/*
 * Minimal GGUF v3 reader. Parses metadata key/value pairs (all value
 * types are consumed so the stream stays aligned; scalars are queryable)
 * and tensor infos, and reads F32 tensor data on demand. No quantized
 * types — the LocalVQE F32 GGUFs are all this loader needs.
 */

#include <stdint.h>

typedef struct gguf_file gguf_file;

gguf_file *gguf_open(const char *path);
void       gguf_close(gguf_file *g);

/* Metadata scalar accessors. Return 1 if the key exists (and has a
 * compatible type), 0 otherwise; *out is only written on success. */
int gguf_key_u32(const gguf_file *g, const char *key, uint32_t *out);
int gguf_key_i32(const gguf_file *g, const char *key, int32_t *out);
int gguf_key_f32(const gguf_file *g, const char *key, float *out);
int gguf_key_bool(const gguf_file *g, const char *key, int *out);
const char *gguf_key_str(const gguf_file *g, const char *key);  /* NULL if absent */

/* Tensors. */
int         gguf_n_tensors(const gguf_file *g);
const char *gguf_tensor_name(const gguf_file *g, int i);
int         gguf_find_tensor(const gguf_file *g, const char *name);  /* -1 if absent */
/* Fills ne[0..3] (padded with 1) and *n_dims. Returns 1 on success. */
int         gguf_tensor_shape(const gguf_file *g, int i, int64_t ne[4], int *n_dims);
int         gguf_tensor_is_f32(const gguf_file *g, int i);
int64_t     gguf_tensor_nelements(const gguf_file *g, int i);
/* Reads n F32 elements of tensor i into dst. Returns 0 on success. */
int         gguf_tensor_read_f32(gguf_file *g, int i, float *dst, int64_t n);

#endif /* LV_GGUF_H */
