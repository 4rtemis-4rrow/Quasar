#ifndef SATANIC_ARENA_POOL_H
#define SATANIC_ARENA_POOL_H

#include "_arena.h"
#include "_atomic.h"
#include <stddef.h>

#define ARENA_POOL_MAX_SIZE 1024
#define ARENA_CACHE_SIZE 16

/* Lock-free stack node */
typedef struct ArenaNode {
    Arena* arena;
    struct ArenaNode* next;
    uint64_t tag;  /* ABA prevention */
} ArenaNode;

/* Thread-local cache */
typedef struct {
    Arena* arenas[ARENA_CACHE_SIZE];
    size_t count;
} ArenaCache;

/* Global arena pool */
typedef struct {
    atomic_ptr head;      /* Lock-free stack head */
    atomic_uint64 size;   /* Current pool size */
    atomic_uint64 stats_gets;
    atomic_uint64 stats_puts;
    atomic_uint64 stats_creates;
    size_t max_size;
} ArenaPool;

/* Initialize global pool */
ArenaPool* arena_pool_create(size_t max_size);

/* Get arena from pool (lock-free) */
Arena* arena_pool_get(ArenaPool* pool);

/* Return arena to pool (lock-free) */
void arena_pool_put(ArenaPool* pool, Arena* arena);

/* Destroy pool */
void arena_pool_destroy(ArenaPool* pool);

/* Get pool statistics */
typedef struct {
    uint64_t total_gets;
    uint64_t total_puts;
    uint64_t total_creates;
    uint64_t current_size;
} ArenaPoolStats;

ArenaPoolStats arena_pool_stats(ArenaPool* pool);

/* Thread-local cache functions */
ArenaCache* arena_cache_init(void);
Arena* arena_cache_get(ArenaCache* cache, ArenaPool* pool);
void arena_cache_put(ArenaCache* cache, ArenaPool* pool, Arena* arena);
void arena_cache_destroy(ArenaCache* cache, ArenaPool* pool);

#endif /* SATANIC_ARENA_POOL_H */
