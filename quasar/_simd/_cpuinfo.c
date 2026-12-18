#include "_cpuinfo.h"
#include <string.h>
 
#ifdef __x86_64__
#include <cpuid.h>
 
static void cpuid(uint32_t eax, uint32_t ecx, uint32_t *regs) {
    __cpuid_count(eax, ecx, regs[0], regs[1], regs[2], regs[3]);
}
 
CPUInfo cpu_detect_features(void) {
    CPUInfo info;
    memset(&info, 0, sizeof(info));
    
    uint32_t regs[4];
    
    /* Get max CPUID level */
    cpuid(0, 0, regs);
    uint32_t max_level = regs[0];
    
    if (max_level >= 1) {
        cpuid(1, 0, regs);
        
        /* EDX register */
        if (regs[3] & (1 << 26)) {
            info.has_sse2 = 1;
            info.features |= SIMD_SSE2;
        }
        
        /* ECX register */
        if (regs[2] & (1 << 20)) {
            info.has_sse4_2 = 1;
            info.features |= SIMD_SSE4_2;
        }
    }
    
    if (max_level >= 7) {
        cpuid(7, 0, regs);
        
        /* EBX register */
        if (regs[1] & (1 << 5)) {
            info.has_avx2 = 1;
            info.features |= SIMD_AVX2;
        }
        
        if (regs[1] & (1 << 16)) {
            info.has_avx512 = 1;
            info.features |= SIMD_AVX512;
        }
    }
    
    return info;
}
 
#else
/* Non-x86 platforms */
CPUInfo cpu_detect_features(void) {
    CPUInfo info;
    memset(&info, 0, sizeof(info));
    return info;
}
#endif
 
static CPUInfo g_cpu_info;
static int g_cpu_info_initialized = 0;
 
const CPUInfo* cpu_get_info(void) {
    if (!g_cpu_info_initialized) {
        g_cpu_info = cpu_detect_features();
        g_cpu_info_initialized = 1;
    }
    return &g_cpu_info;
}
