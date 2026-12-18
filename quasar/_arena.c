#include "_arena.h"
#include <stdlib.h>
#include <string.h>
 
static inline size_t align_up(size_t n, size_t alignment) {
    return (n + alignment - 1) & ~(alignment - 1);
}
 
Arena* arena_create(void) {
    Arena* arena = (Arena*)malloc(sizeof(Arena));
    if (!arena) return NULL;
    
    ArenaBlock* block = (ArenaBlock*)malloc(sizeof(ArenaBlock));
    if (!block) {
        free(arena);
        return NULL;
    }
    
    block->used = 0;
    block->next = NULL;
    
    arena->current = block;
    arena->first = block;
    arena->total_allocated = ARENA_BLOCK_SIZE;
    arena->total_blocks = 1;
    
    return arena;
}
 
void* arena_alloc(Arena* arena, size_t size) {
    return arena_alloc_aligned(arena, size, ARENA_ALIGNMENT);
}
 
void* arena_alloc_aligned(Arena* arena, size_t size, size_t alignment) {
    if (!arena || size == 0) return NULL;
    
    ArenaBlock* block = arena->current;
    size_t aligned_used = align_up(block->used, alignment);
    
    /* Check if current block has enough space */
    if (aligned_used + size <= ARENA_BLOCK_SIZE) {
        void* ptr = block->data + aligned_used;
        block->used = aligned_used + size;
        return ptr;
    }
    
    /* Need a new block */
    if (size > ARENA_BLOCK_SIZE) {
        /* Allocation too large for standard block */
        return NULL;
    }
    
    ArenaBlock* new_block = (ArenaBlock*)malloc(sizeof(ArenaBlock));
    if (!new_block) return NULL;
    
    new_block->used = size;
    new_block->next = NULL;
    
    block->next = new_block;
    arena->current = new_block;
    arena->total_allocated += ARENA_BLOCK_SIZE;
    arena->total_blocks++;
    
    return new_block->data;
}
 
void arena_reset(Arena* arena) {
    if (!arena) return;
    
    ArenaBlock* block = arena->first;
    while (block) {
        block->used = 0;
        block = block->next;
    }
    
    arena->current = arena->first;
}
 
void arena_destroy(Arena* arena) {
    if (!arena) return;
    
    ArenaBlock* block = arena->first;
    while (block) {
        ArenaBlock* next = block->next;
        free(block);
        block = next;
    }
    
    free(arena);
}
 
ArenaStats arena_stats(Arena* arena) {
    ArenaStats stats = {0, 0, 0};
    if (!arena) return stats;
    
    stats.bytes_allocated = arena->total_allocated;
    stats.num_blocks = arena->total_blocks;
    
    ArenaBlock* block = arena->first;
    while (block) {
        stats.bytes_used += block->used;
        block = block->next;
    }
    
    return stats;
}
 
