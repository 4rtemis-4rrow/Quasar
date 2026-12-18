#include "_http_simd.h"
#include "_cpuinfo.h"
#include <string.h>
#include <ctype.h>
 
#ifdef __x86_64__
#include <immintrin.h>
#include <emmintrin.h>
#include <smmintrin.h>
#endif
 
static const CPUInfo* cpu_info = NULL;
 
void simd_parser_init(void) {
    cpu_info = cpu_get_info();
}
 
/* SIMD find CRLF */
const uint8_t* simd_find_crlf(const uint8_t* data, size_t len) {
    if (!cpu_info) simd_parser_init();
    
#ifdef __x86_64__
    if (cpu_info->has_sse4_2 && len >= 16) {
        /* Use SSE4.2 string instructions */
        __m128i crlf = _mm_set_epi8(0, 0, 0, 0, 0, 0, 0, 0, 
                                     0, 0, 0, 0, 0, 0, '\n', '\r');
        
        size_t i = 0;
        for (; i + 16 <= len; i += 16) {
            __m128i chunk = _mm_loadu_si128((const __m128i*)(data + i));
            
            /* Search for \r */
            int idx = _mm_cmpistri(crlf, chunk, 
                                   _SIDD_CMP_EQUAL_ORDERED | 
                                   _SIDD_UBYTE_OPS);
            
            if (idx < 16) {
                /* Found \r, check if followed by \n */
                if (i + idx + 1 < len && data[i + idx + 1] == '\n') {
                    return data + i + idx;
                }
            }
        }
        
        /* Handle remainder with scalar */
        for (; i < len - 1; i++) {
            if (data[i] == '\r' && data[i + 1] == '\n') {
                return data + i;
            }
        }
        
        return NULL;
    }
#endif
    
    /* Fallback: scalar search */
    for (size_t i = 0; i < len - 1; i++) {
        if (data[i] == '\r' && data[i + 1] == '\n') {
            return data + i;
        }
    }
    
    return NULL;
}
 
/* SIMD lowercase */
void simd_lowercase(char* str, size_t len) {
    if (!cpu_info) simd_parser_init();
    
#ifdef __x86_64__
    if (cpu_info->has_sse2 && len >= 16) {
        __m128i A = _mm_set1_epi8('A');
        __m128i Z = _mm_set1_epi8('Z');
        __m128i to_lower = _mm_set1_epi8(32); /* 'a' - 'A' */
        
        size_t i = 0;
        for (; i + 16 <= len; i += 16) {
            __m128i chunk = _mm_loadu_si128((const __m128i*)(str + i));
            
            /* Check if bytes are in [A-Z] */
            __m128i ge_A = _mm_cmpgt_epi8(chunk, _mm_sub_epi8(A, _mm_set1_epi8(1)));
            __m128i le_Z = _mm_cmpgt_epi8(_mm_add_epi8(Z, _mm_set1_epi8(1)), chunk);
            __m128i mask = _mm_and_si128(ge_A, le_Z);
            
            /* Add 32 to uppercase letters */
            __m128i lower_add = _mm_and_si128(mask, to_lower);
            __m128i result = _mm_add_epi8(chunk, lower_add);
            
            _mm_storeu_si128((__m128i*)(str + i), result);
        }
        
        /* Handle remainder */
        for (; i < len; i++) {
            if (str[i] >= 'A' && str[i] <= 'Z') {
                str[i] += 32;
            }
        }
        
        return;
    }
#endif
    
    /* Fallback */
    for (size_t i = 0; i < len; i++) {
        str[i] = tolower((unsigned char)str[i]);
    }
}
 
/* SIMD header comparison */
int simd_header_equals(const char* a, const char* b, size_t len) {
    if (!cpu_info) simd_parser_init();
    
#ifdef __x86_64__
    if (cpu_info->has_sse2 && len >= 16) {
        size_t i = 0;
        for (; i + 16 <= len; i += 16) {
            __m128i va = _mm_loadu_si128((const __m128i*)(a + i));
            __m128i vb = _mm_loadu_si128((const __m128i*)(b + i));
            __m128i cmp = _mm_cmpeq_epi8(va, vb);
            
            int mask = _mm_movemask_epi8(cmp);
            if (mask != 0xFFFF) {
                return 0;
            }
        }
        
        /* Check remainder */
        for (; i < len; i++) {
            if (a[i] != b[i]) return 0;
        }
        
        return 1;
    }
#endif
    
    return memcmp(a, b, len) == 0;
}
 
/* SIMD-accelerated HTTP parsing */
HTTPParseResult simd_http_parse_request(
    const uint8_t* buf,
    size_t len,
    HTTPRequest* req,
    size_t* bytes_consumed
) {
    if (!cpu_info) simd_parser_init();
    
    memset(req, 0, sizeof(HTTPRequest));
    *bytes_consumed = 0;
    
    const uint8_t* p = buf;
    const uint8_t* end = buf + len;
    
    /* Parse request line using SIMD CRLF search */
    const uint8_t* line_end = simd_find_crlf(p, end - p);
    if (!line_end) return HTTP_PARSE_INCOMPLETE;
    
    /* Extract method */
    const uint8_t* space1 = (const uint8_t*)memchr(p, ' ', line_end - p);
    if (!space1) return HTTP_PARSE_BAD_METHOD;
    
    size_t method_len = space1 - p;
    if (method_len >= sizeof(req->method)) return HTTP_PARSE_BAD_METHOD;
    memcpy(req->method, p, method_len);
    req->method[method_len] = '\0';
    
    p = space1 + 1;
    
    /* Extract path */
    const uint8_t* space2 = (const uint8_t*)memchr(p, ' ', line_end - p);
    if (!space2) return HTTP_PARSE_BAD_PATH;
    
    const uint8_t* query_start = (const uint8_t*)memchr(p, '?', space2 - p);
    size_t path_len;
    
    if (query_start) {
        path_len = query_start - p;
        size_t query_len = space2 - query_start - 1;
        if (query_len >= sizeof(req->query)) return HTTP_PARSE_BAD_PATH;
        memcpy(req->query, query_start + 1, query_len);
        req->query[query_len] = '\0';
    } else {
        path_len = space2 - p;
        req->query[0] = '\0';
    }
    
    if (path_len >= sizeof(req->path)) return HTTP_PARSE_BAD_PATH;
    memcpy(req->path, p, path_len);
    req->path[path_len] = '\0';
    
    p = space2 + 1;
    
    /* Parse HTTP version */
    if (line_end - p < 8) return HTTP_PARSE_BAD_VERSION;
    if (memcmp(p, "HTTP/", 5) != 0) return HTTP_PARSE_BAD_VERSION;
    
    req->version_major = p[5] - '0';
    req->version_minor = p[7] - '0';
    
    p = line_end + 2;
    
    /* Parse headers using SIMD */
    while (p < end) {
        line_end = simd_find_crlf(p, end - p);
        if (!line_end) return HTTP_PARSE_INCOMPLETE;
        
        /* Empty line = end of headers */
        if (line_end == p) {
            p += 2;
            break;
        }
        
        if (req->header_count >= MAX_HEADERS) return HTTP_PARSE_BAD_HEADER;
        
        const uint8_t* colon = (const uint8_t*)memchr(p, ':', line_end - p);
        if (!colon) return HTTP_PARSE_BAD_HEADER;
        
        HTTPHeader* header = &req->headers[req->header_count++];
        
        /* Header name */
        header->name_len = colon - p;
        if (header->name_len >= MAX_HEADER_NAME_LEN) return HTTP_PARSE_BAD_HEADER;
        memcpy(header->name, p, header->name_len);
        header->name[header->name_len] = '\0';
        
        /* Lowercase header name with SIMD */
        simd_lowercase(header->name, header->name_len);
        
        /* Skip colon and whitespace */
        const uint8_t* value_start = colon + 1;
        while (value_start < line_end && (*value_start == ' ' || *value_start == '\t')) {
            value_start++;
        }
        
        /* Header value */
        header->value_len = line_end - value_start;
        if (header->value_len >= MAX_HEADER_VALUE_LEN) return HTTP_PARSE_BAD_HEADER;
        memcpy(header->value, value_start, header->value_len);
        header->value[header->value_len] = '\0';
        
        /* Check for Connection: keep-alive */
        if (simd_header_equals(header->name, "connection", 10)) {
            if (strstr(header->value, "keep-alive") != NULL) {
                req->keep_alive = 1;
            }
        }
        
        p = line_end + 2;
    }
    
    /* Body */
    req->body = p;
    req->body_len = end - p;
    
    *bytes_consumed = p - buf;
    
    return HTTP_PARSE_OK;
}
