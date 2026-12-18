#include "_mmap_buffer.h"
#include <stdlib.h>
#include <string.h>
 
#ifdef __linux__
#include <sys/mman.h>
#include <unistd.h>
#include <fcntl.h>
 
static size_t get_page_size(void) {
    static size_t page_size = 0;
    if (page_size == 0) {
        page_size = sysconf(_SC_PAGESIZE);
    }
    return page_size;
}
 
static size_t round_up_to_page(size_t size) {
    size_t page_size = get_page_size();
    return ((size + page_size - 1) / page_size) * page_size;
}
 
MMapBuffer* mmap_buffer_create(size_t initial_size) {
    MMapBuffer* buf = (MMapBuffer*)malloc(sizeof(MMapBuffer));
    if (!buf) return NULL;
    
    buf->size = 0;
    buf->fd = -1;
    
    if (initial_size >= MMAP_THRESHOLD) {
        /* Use mmap for large buffers */
        size_t map_size = round_up_to_page(initial_size);
        
        void* ptr = mmap(NULL, map_size, PROT_READ | PROT_WRITE,
                        MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        
        if (ptr == MAP_FAILED) {
            free(buf);
            return NULL;
        }
        
        buf->data = (uint8_t*)ptr;
        buf->capacity = map_size;
        buf->is_mmap = 1;
        
        /* Advise kernel about access pattern */
        madvise(ptr, map_size, MADV_SEQUENTIAL);
    } else {
        /* Use malloc for small buffers */
        buf->data = (uint8_t*)malloc(initial_size);
        if (!buf->data) {
            free(buf);
            return NULL;
        }
        
        buf->capacity = initial_size;
        buf->is_mmap = 0;
    }
    
    return buf;
}
 
int mmap_buffer_resize(MMapBuffer* buf, size_t new_size) {
    if (!buf) return -1;
    
    if (new_size <= buf->capacity) {
        return 0;  /* Already large enough */
    }
    
    if (buf->is_mmap) {
        /* Remap to larger size */
        size_t new_map_size = round_up_to_page(new_size);
        
        void* new_ptr = mremap(buf->data, buf->capacity, new_map_size, MREMAP_MAYMOVE);
        
        if (new_ptr == MAP_FAILED) {
            return -1;
        }
        
        buf->data = (uint8_t*)new_ptr;
        buf->capacity = new_map_size;
    } else {
        /* Check if we should switch to mmap */
        if (new_size >= MMAP_THRESHOLD) {
            /* Switch from malloc to mmap */
            size_t map_size = round_up_to_page(new_size);
            
            void* ptr = mmap(NULL, map_size, PROT_READ | PROT_WRITE,
                           MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            
            if (ptr == MAP_FAILED) {
                return -1;
            }
            
            /* Copy existing data */
            memcpy(ptr, buf->data, buf->size);
            
            free(buf->data);
            buf->data = (uint8_t*)ptr;
            buf->capacity = map_size;
            buf->is_mmap = 1;
            
            madvise(ptr, map_size, MADV_SEQUENTIAL);
        } else {
            /* Regular realloc */
            uint8_t* new_data = (uint8_t*)realloc(buf->data, new_size);
            if (!new_data) return -1;
            
            buf->data = new_data;
            buf->capacity = new_size;
        }
    }
    
    return 0;
}
 
int mmap_buffer_append(MMapBuffer* buf, const uint8_t* data, size_t len) {
    if (!buf || !data) return -1;
    
    if (buf->size + len > buf->capacity) {
        /* Need to resize */
        size_t new_capacity = buf->capacity * 2;
        if (new_capacity < buf->size + len) {
            new_capacity = buf->size + len;
        }
        
        if (mmap_buffer_resize(buf, new_capacity) != 0) {
            return -1;
        }
    }
    
    memcpy(buf->data + buf->size, data, len);
    buf->size += len;
    
    return 0;
}
 
const uint8_t* mmap_buffer_data(const MMapBuffer* buf) {
    return buf ? buf->data : NULL;
}
 
size_t mmap_buffer_size(const MMapBuffer* buf) {
    return buf ? buf->size : 0;
}
 
void mmap_buffer_clear(MMapBuffer* buf) {
    if (buf) {
        buf->size = 0;
    }
}
 
void mmap_buffer_destroy(MMapBuffer* buf) {
    if (!buf) return;
    
    if (buf->is_mmap) {
        munmap(buf->data, buf->capacity);
    } else {
        free(buf->data);
    }
    
    if (buf->fd >= 0) {
        close(buf->fd);
    }
    
    free(buf);
}
 
void mmap_buffer_advise_sequential(MMapBuffer* buf) {
    if (buf && buf->is_mmap) {
        madvise(buf->data, buf->capacity, MADV_SEQUENTIAL);
    }
}
 
void mmap_buffer_advise_random(MMapBuffer* buf) {
    if (buf && buf->is_mmap) {
        madvise(buf->data, buf->capacity, MADV_RANDOM);
    }
}
 
#else
/* Non-Linux platforms - use malloc fallback */
 
MMapBuffer* mmap_buffer_create(size_t initial_size) {
    MMapBuffer* buf = (MMapBuffer*)malloc(sizeof(MMapBuffer));
    if (!buf) return NULL;
    
    buf->data = (uint8_t*)malloc(initial_size);
    if (!buf->data) {
        free(buf);
        return NULL;
    }
    
    buf->size = 0;
    buf->capacity = initial_size;
    buf->is_mmap = 0;
    buf->fd = -1;
    
    return buf;
}
 
int mmap_buffer_resize(MMapBuffer* buf, size_t new_size) {
    if (!buf || new_size <= buf->capacity) return 0;
    
    uint8_t* new_data = (uint8_t*)realloc(buf->data, new_size);
    if (!new_data) return -1;
    
    buf->data = new_data;
    buf->capacity = new_size;
    return 0;
}
 
int mmap_buffer_append(MMapBuffer* buf, const uint8_t* data, size_t len) {
    if (!buf || !data) return -1;
    
    if (buf->size + len > buf->capacity) {
        size_t new_capacity = buf->capacity * 2;
        if (new_capacity < buf->size + len) {
            new_capacity = buf->size + len;
        }
        
        if (mmap_buffer_resize(buf, new_capacity) != 0) {
            return -1;
        }
    }
    
    memcpy(buf->data + buf->size, data, len);
    buf->size += len;
    return 0;
}
 
const uint8_t* mmap_buffer_data(const MMapBuffer* buf) {
    return buf ? buf->data : NULL;
}
 
size_t mmap_buffer_size(const MMapBuffer* buf) {
    return buf ? buf->size : 0;
}
 
void mmap_buffer_clear(MMapBuffer* buf) {
    if (buf) buf->size = 0;
}
 
void mmap_buffer_destroy(MMapBuffer* buf) {
    if (!buf) return;
    free(buf->data);
    free(buf);
}
 
void mmap_buffer_advise_sequential(MMapBuffer* buf) { (void)buf; }
void mmap_buffer_advise_random(MMapBuffer* buf) { (void)buf; }
 
#endif
