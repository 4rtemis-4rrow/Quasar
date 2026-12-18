#ifndef SATANIC_ARENA_H
#define SATANIC_ARENA_H

#include <stddef.h>
#include <stdint.h>

#define ARENA_BLOCK_SIZE 65536
#define ARENA_ALIGNMENT 8

typedef struct ArenaBlock {
    uint8_t data[ARENA_BLOCK_SIZE];
    size_t used;
    struct ArenaBlock* next;
} ArenaBlock;

typedef struct Arena {
    ArenaBlock* current;
    ArenaBlock* first;
    size_t total_allocated;
    size_t total_blocks;
} Arena;

/* Initialize a new arena */
Arena* arena_create(void);

/* Allocate memory from arena */
void* arena_alloc(Arena* arena, size_t size);

/* Allocate aligned memory */
void* arena_alloc_aligned(Arena* arena, size_t size, size_t alignment);

/* Reset arena (keep blocks, reset pointers) */
void arena_reset(Arena* arena);

/* Destroy arena and free all blocks */
void arena_destroy(Arena* arena);

/* Get current memory usage stats */
typedef struct {
    size_t bytes_used;
    size_t bytes_allocated;
    size_t num_blocks;
} ArenaStats;

ArenaStats arena_stats(Arena* arena);

#endif /* SATANIC_ARENA_H */
