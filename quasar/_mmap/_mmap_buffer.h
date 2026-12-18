#ifndef SATANIC_MMAP_BUFFER_H
#define SATANIC_MMAP_BUFFER_H

#include <stddef.h>
#include <stdint.h>

#define MMAP_THRESHOLD (64 * 1024)  /* Use mmap for buffers > 64KB */

typedef struct {
    uint8_t* data;
    size_t size;
    size_t capacity;
    int is_mmap;
    int fd;  /* For file-backed mmap */
} MMapBuffer;

/* Create buffer (uses mmap if size > threshold) */
MMapBuffer* mmap_buffer_create(size_t initial_size);

/* Resize buffer */
int mmap_buffer_resize(MMapBuffer* buf, size_t new_size);

/* Append data to buffer */
int mmap_buffer_append(MMapBuffer* buf, const uint8_t* data, size_t len);

/* Get read-only view of buffer */
const uint8_t* mmap_buffer_data(const MMapBuffer* buf);

/* Get buffer size */
size_t mmap_buffer_size(const MMapBuffer* buf);

/* Clear buffer (keeps allocation) */
void mmap_buffer_clear(MMapBuffer* buf);

/* Destroy buffer */
void mmap_buffer_destroy(MMapBuffer* buf);

/* Advise kernel on access pattern */
void mmap_buffer_advise_sequential(MMapBuffer* buf);
void mmap_buffer_advise_random(MMapBuffer* buf);

#endif /* SATANIC_MMAP_BUFFER_H */