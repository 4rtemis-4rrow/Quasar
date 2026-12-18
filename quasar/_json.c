/* SIMD-accelerated JSON parser for common cases */
 
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
 
#ifdef __x86_64__
#include <immintrin.h>
#endif
 
#define MAX_JSON_DEPTH 32
#define MAX_STRING_LEN 65536
 
/* Fast path for simple JSON objects */
typedef struct {
    const char* key;
    size_t key_len;
    const char* value;
    size_t value_len;
    int value_type; /* 0=string, 1=number, 2=bool, 3=null */
} FastJSONField;
 
typedef struct {
    FastJSONField fields[64];
    int field_count;
    int is_valid;
} FastJSONObject;
 
/* SIMD string scanning */
#ifdef __x86_64__
static inline const char* simd_find_char(const char* str, size_t len, char target) {
    if (len < 16) {
        /* Scalar fallback */
        for (size_t i = 0; i < len; i++) {
            if (str[i] == target) return str + i;
        }
        return NULL;
    }
    
    __m128i target_vec = _mm_set1_epi8(target);
    size_t i = 0;
    
    for (; i + 16 <= len; i += 16) {
        __m128i chunk = _mm_loadu_si128((const __m128i*)(str + i));
        __m128i cmp = _mm_cmpeq_epi8(chunk, target_vec);
        int mask = _mm_movemask_epi8(cmp);
        
        if (mask) {
            /* Found target */
            int offset = __builtin_ctz(mask);
            return str + i + offset;
        }
    }
    
    /* Check remainder */
    for (; i < len; i++) {
        if (str[i] == target) return str + i;
    }
    
    return NULL;
}
 
static inline int simd_validate_number(const char* str, size_t len) {
    /* Quick validation for simple numbers */
    if (len == 0) return 0;
    
    /* Check for valid number characters using SIMD */
    __m128i zero = _mm_set1_epi8('0');
    __m128i nine = _mm_set1_epi8('9');
    __m128i minus = _mm_set1_epi8('-');
    __m128i dot = _mm_set1_epi8('.');
    __m128i e_lower = _mm_set1_epi8('e');
    __m128i e_upper = _mm_set1_epi8('E');
    __m128i plus = _mm_set1_epi8('+');
    
    size_t i = 0;
    for (; i + 16 <= len; i += 16) {
        __m128i chunk = _mm_loadu_si128((const __m128i*)(str + i));
        
        /* Check if all chars are digits, minus, dot, e, or plus */
        __m128i is_digit = _mm_and_si128(
            _mm_cmpgt_epi8(chunk, _mm_sub_epi8(zero, _mm_set1_epi8(1))),
            _mm_cmpgt_epi8(_mm_add_epi8(nine, _mm_set1_epi8(1)), chunk)
        );
        
        __m128i is_special = _mm_or_si128(
            _mm_or_si128(_mm_cmpeq_epi8(chunk, minus), _mm_cmpeq_epi8(chunk, dot)),
            _mm_or_si128(
                _mm_or_si128(_mm_cmpeq_epi8(chunk, e_lower), _mm_cmpeq_epi8(chunk, e_upper)),
                _mm_cmpeq_epi8(chunk, plus)
            )
        );
        
        __m128i valid = _mm_or_si128(is_digit, is_special);
        int mask = _mm_movemask_epi8(valid);
        
        if (mask != 0xFFFF) {
            return 0; /* Invalid character found */
        }
    }
    
    return 1;
}
#else
static inline const char* simd_find_char(const char* str, size_t len, char target) {
    const char* result = memchr(str, target, len);
    return result;
}
 
static inline int simd_validate_number(const char* str, size_t len) {
    for (size_t i = 0; i < len; i++) {
        char c = str[i];
        if (!((c >= '0' && c <= '9') || c == '-' || c == '.' || 
              c == 'e' || c == 'E' || c == '+')) {
            return 0;
        }
    }
    return 1;
}
#endif
 
/* Fast path JSON parser - handles simple flat objects */
int fast_parse_json_object(const char* json, size_t len, FastJSONObject* out) {
    memset(out, 0, sizeof(FastJSONObject));
    
    /* Skip whitespace */
    const char* p = json;
    const char* end = json + len;
    
    while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) {
        p++;
    }
    
    if (p >= end || *p != '{') {
        out->is_valid = 0;
        return -1;
    }
    
    p++; /* Skip '{' */
    
    while (p < end) {
        /* Skip whitespace */
        while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) {
            p++;
        }
        
        if (p >= end) break;
        
        /* Check for end of object */
        if (*p == '}') {
            out->is_valid = 1;
            return out->field_count;
        }
        
        /* Skip comma */
        if (*p == ',') {
            p++;
            continue;
        }
        
        /* Parse key (must be string) */
        if (*p != '"') {
            out->is_valid = 0;
            return -1;
        }
        
        p++; /* Skip opening quote */
        const char* key_start = p;
        
        /* Find closing quote using SIMD */
        const char* key_end = simd_find_char(p, end - p, '"');
        if (!key_end) {
            out->is_valid = 0;
            return -1;
        }
        
        size_t key_len = key_end - key_start;
        p = key_end + 1;
        
        /* Skip whitespace and colon */
        while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) {
            p++;
        }
        
        if (p >= end || *p != ':') {
            out->is_valid = 0;
            return -1;
        }
        
        p++; /* Skip ':' */
        
        /* Skip whitespace */
        while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) {
            p++;
        }
        
        if (p >= end) {
            out->is_valid = 0;
            return -1;
        }
        
        /* Parse value */
        const char* value_start = p;
        const char* value_end;
        int value_type;
        
        if (*p == '"') {
            /* String value */
            p++;
            value_start = p;
            value_end = simd_find_char(p, end - p, '"');
            if (!value_end) {
                out->is_valid = 0;
                return -1;
            }
            p = value_end + 1;
            value_type = 0;
        } else if (*p == 't' || *p == 'f') {
            /* Boolean */
            if (*p == 't' && p + 4 <= end && memcmp(p, "true", 4) == 0) {
                value_end = p + 4;
                value_type = 2;
            } else if (*p == 'f' && p + 5 <= end && memcmp(p, "false", 5) == 0) {
                value_end = p + 5;
                value_type = 2;
            } else {
                out->is_valid = 0;
                return -1;
            }
            p = value_end;
        } else if (*p == 'n') {
            /* Null */
            if (p + 4 <= end && memcmp(p, "null", 4) == 0) {
                value_end = p + 4;
                value_type = 3;
                p = value_end;
            } else {
                out->is_valid = 0;
                return -1;
            }
        } else if (*p == '-' || (*p >= '0' && *p <= '9')) {
            /* Number - find end */
            while (p < end && ((*p >= '0' && *p <= '9') || *p == '-' || 
                   *p == '.' || *p == 'e' || *p == 'E' || *p == '+')) {
                p++;
            }
            value_end = p;
            value_type = 1;
        } else if (*p == '[' || *p == '{') {
            /* Nested object/array - not supported in fast path */
            out->is_valid = 0;
            return -1;
        } else {
            out->is_valid = 0;
            return -1;
        }
        
        /* Store field */
        if (out->field_count >= 64) {
            out->is_valid = 0;
            return -1;
        }
        
        FastJSONField* field = &out->fields[out->field_count++];
        field->key = key_start;
        field->key_len = key_len;
        field->value = value_start;
        field->value_len = value_end - value_start;
        field->value_type = value_type;
    }
    
    out->is_valid = 0;
    return -1;
}
 
/* Get field value by key */
const FastJSONField* fast_json_get_field(
    const FastJSONObject* obj,
    const char* key,
    size_t key_len
) {
    for (int i = 0; i < obj->field_count; i++) {
        if (obj->fields[i].key_len == key_len &&
            memcmp(obj->fields[i].key, key, key_len) == 0) {
            return &obj->fields[i];
        }
    }
    return NULL;
}
 
