#ifndef SATANIC_CPUINFO_H
#define SATANIC_CPUINFO_H

#include <stdint.h>

typedef enum {
    SIMD_NONE = 0,
    SIMD_SSE2 = 1 << 0,
    SIMD_SSE4_2 = 1 << 1,
    SIMD_AVX2 = 1 << 2,
    SIMD_AVX512 = 1 << 3,
} SIMDFeatures;

typedef struct {
    SIMDFeatures features;
    int has_sse2;
    int has_sse4_2;
    int has_avx2;
    int has_avx512;
} CPUInfo;

/* Detect CPU features at runtime */
CPUInfo cpu_detect_features(void);

/* Get global CPU info (cached) */
const CPUInfo* cpu_get_info(void);

#endif /* SATANIC_CPUINFO_H */
