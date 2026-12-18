#ifndef SATANIC_ATOMIC_H
#define SATANIC_ATOMIC_H

#include <stdint.h>
#include <stdatomic.h>

/* Atomic pointer type */
typedef _Atomic(void*) atomic_ptr;
typedef _Atomic(uintptr_t) atomic_uintptr;
typedef _Atomic(uint64_t) atomic_uint64;
typedef _Atomic(uint32_t) atomic_uint32;

/* Memory ordering */
#define ATOMIC_RELAXED memory_order_relaxed
#define ATOMIC_ACQUIRE memory_order_acquire
#define ATOMIC_RELEASE memory_order_release
#define ATOMIC_ACQ_REL memory_order_acq_rel
#define ATOMIC_SEQ_CST memory_order_seq_cst

/* Atomic operations */
static inline void* atomic_load_ptr(atomic_ptr* ptr, memory_order order) {
    return atomic_load_explicit(ptr, order);
}

static inline void atomic_store_ptr(atomic_ptr* ptr, void* val, memory_order order) {
    atomic_store_explicit(ptr, val, order);
}

static inline int atomic_cas_ptr(atomic_ptr* ptr, void** expected, void* desired, 
                                  memory_order succ, memory_order fail) {
    return atomic_compare_exchange_weak_explicit(ptr, expected, desired, succ, fail);
}

static inline int atomic_cas_ptr_strong(atomic_ptr* ptr, void** expected, void* desired,
                                         memory_order succ, memory_order fail) {
    return atomic_compare_exchange_strong_explicit(ptr, expected, desired, succ, fail);
}

static inline uint64_t atomic_fetch_add_u64(atomic_uint64* ptr, uint64_t val, memory_order order) {
    return atomic_fetch_add_explicit(ptr, val, order);
}

static inline uint32_t atomic_fetch_add_u32(atomic_uint32* ptr, uint32_t val, memory_order order) {
    return atomic_fetch_add_explicit(ptr, val, order);
}

/* Compiler fence */
#define compiler_fence() __asm__ __volatile__("" ::: "memory")

/* CPU pause for spinlocks */
static inline void cpu_pause(void) {
#ifdef __x86_64__
    __asm__ __volatile__("pause" ::: "memory");
#elif defined(__aarch64__)
    __asm__ __volatile__("yield" ::: "memory");
#else
    compiler_fence();
#endif
}

#endif /* SATANIC_ATOMIC_H */