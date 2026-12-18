#include "_arena_pool.h"
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
 
/* Thread-local cache key */
static pthread_key_t tls_cache_key;
static pthread_once_t tls_key_once = PTHREAD_ONCE_INIT;
 
static void make_tls_key(void) {
    pthread_key_create(&tls_cache_key, NULL);
}
 
ArenaPool* arena_pool_create(size_t max_size) {
    ArenaPool* pool = (ArenaPool*)malloc(sizeof(ArenaPool));
    if (!pool) return NULL;
    
    atomic_store_ptr(&pool->head, NULL, ATOMIC_RELAXED);
    atomic_store_explicit(&pool->size, 0, ATOMIC_RELAXED);
    atomic_store_explicit(&pool->stats_gets, 0, ATOMIC_RELAXED);
    atomic_store_explicit(&pool->stats_puts, 0, ATOMIC_RELAXED);
    atomic_store_explicit(&pool->stats_creates, 0, ATOMIC_RELAXED);
    pool->max_size = max_size;
    
    pthread_once(&tls_key_once, make_tls_key);
    
    return pool;
}
 
Arena* arena_pool_get(ArenaPool* pool) {
    atomic_fetch_add_u64(&pool->stats_gets, 1, ATOMIC_RELAXED);
    
    /* Try to pop from lock-free stack */
    while (1) {
        ArenaNode* head = (ArenaNode*)atomic_load_ptr(&pool->head, ATOMIC_ACQUIRE);
        
        if (!head) {
            /* Stack is empty, create new arena */
            atomic_fetch_add_u64(&pool->stats_creates, 1, ATOMIC_RELAXED);
            Arena* arena = arena_create();
            return arena;
        }
        
        ArenaNode* next = head->next;
        
        /* Try to CAS head to next */
        void* expected = head;
        if (atomic_cas_ptr(&pool->head, &expected, next, ATOMIC_ACQ_REL, ATOMIC_ACQUIRE)) {
            /* Successfully popped */
            Arena* arena = head->arena;
            free(head);
            
            atomic_fetch_add_u64(&pool->size, -1, ATOMIC_RELAXED);
            
            /* Reset arena */
            arena_reset(arena);
            
            return arena;
        }
        
        /* CAS failed, retry */
        cpu_pause();
    }
}
 
void arena_pool_put(ArenaPool* pool, Arena* arena) {
    atomic_fetch_add_u64(&pool->stats_puts, 1, ATOMIC_RELAXED);
    
    /* Check if pool is full */
    uint64_t current_size = atomic_load_explicit(&pool->size, ATOMIC_RELAXED);
    if (current_size >= pool->max_size) {
        /* Pool full, destroy arena */
        arena_destroy(arena);
        return;
    }
    
    /* Create new node */
    ArenaNode* node = (ArenaNode*)malloc(sizeof(ArenaNode));
    if (!node) {
        arena_destroy(arena);
        return;
    }
    
    /* Reset arena before returning to pool */
    arena_reset(arena);
    
    node->arena = arena;
    
    /* Push onto lock-free stack */
    while (1) {
        ArenaNode* head = (ArenaNode*)atomic_load_ptr(&pool->head, ATOMIC_ACQUIRE);
        node->next = head;
        node->tag = head ? head->tag + 1 : 0;  /* ABA prevention */
        
        void* expected = head;
        if (atomic_cas_ptr(&pool->head, &expected, node, ATOMIC_RELEASE, ATOMIC_RELAXED)) {
            /* Successfully pushed */
            atomic_fetch_add_u64(&pool->size, 1, ATOMIC_RELAXED);
            return;
        }
        
        /* CAS failed, retry */
        cpu_pause();
    }
}
 
void arena_pool_destroy(ArenaPool* pool) {
    if (!pool) return;
    
    /* Pop and destroy all arenas */
    ArenaNode* node = (ArenaNode*)atomic_load_ptr(&pool->head, ATOMIC_ACQUIRE);
    while (node) {
        ArenaNode* next = node->next;
        arena_destroy(node->arena);
        free(node);
        node = next;
    }
    
    free(pool);
}
 
ArenaPoolStats arena_pool_stats(ArenaPool* pool) {
    ArenaPoolStats stats;
    stats.total_gets = atomic_load_explicit(&pool->stats_gets, ATOMIC_RELAXED);
    stats.total_puts = atomic_load_explicit(&pool->stats_puts, ATOMIC_RELAXED);
    stats.total_creates = atomic_load_explicit(&pool->stats_creates, ATOMIC_RELAXED);
    stats.current_size = atomic_load_explicit(&pool->size, ATOMIC_RELAXED);
    return stats;
}
 
/* Thread-local cache implementation */
 
ArenaCache* arena_cache_init(void) {
    ArenaCache* cache = (ArenaCache*)malloc(sizeof(ArenaCache));
    if (!cache) return NULL;
    
    memset(cache, 0, sizeof(ArenaCache));
    pthread_setspecific(tls_cache_key, cache);
    
    return cache;
}
 
static ArenaCache* get_thread_cache(void) {
    pthread_once(&tls_key_once, make_tls_key);
    ArenaCache* cache = (ArenaCache*)pthread_getspecific(tls_cache_key);
    
    if (!cache) {
        cache = arena_cache_init();
    }
    
    return cache;
}
 
Arena* arena_cache_get(ArenaCache* cache, ArenaPool* pool) {
    if (!cache) cache = get_thread_cache();
    if (!cache) return arena_pool_get(pool);
    
    /* Try to get from thread-local cache first */
    if (cache->count > 0) {
        return cache->arenas[--cache->count];
    }
    
    /* Cache empty, get from global pool */
    return arena_pool_get(pool);
}
 
void arena_cache_put(ArenaCache* cache, ArenaPool* pool, Arena* arena) {
    if (!cache) cache = get_thread_cache();
    
    /* Try to put in thread-local cache */
    if (cache && cache->count < ARENA_CACHE_SIZE) {
        arena_reset(arena);
        cache->arenas[cache->count++] = arena;
        return;
    }
    
    /* Cache full, return to global pool */
    arena_pool_put(pool, arena);
}
 
void arena_cache_destroy(ArenaCache* cache, ArenaPool* pool) {
    if (!cache) return;
    
    /* Return all cached arenas to pool */
    for (size_t i = 0; i < cache->count; i++) {
        arena_pool_put(pool, cache->arenas[i]);
    }
    
    free(cache);
}
 
