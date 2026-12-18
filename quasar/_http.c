#include "_http.h"
#include "_http_simd.h"
#include <string.h>
#include <ctype.h>
 
void http_normalize_header_name(char* name, size_t len) {
    for (size_t i = 0; i < len && name[i]; i++) {
        name[i] = tolower((unsigned char)name[i]);
    }
}
 
static const uint8_t* find_crlf(const uint8_t* buf, size_t len) __attribute__((unused));
static const uint8_t* find_crlf(const uint8_t* buf, size_t len) {
    /* Guard against len == 0 or len == 1: no room for a CRLF pair.
     * Note: `len - 1` with size_t would underflow when len == 0. */
    if (len < 2) {
        return NULL;
    }
    for (size_t i = 0; i < len - 1; i++) {
        if (buf[i] == '\r' && buf[i+1] == '\n') {
            return buf + i;
        }
    }
    return NULL;
}
 
HTTPParseResult http_parse_request(const uint8_t* buf, size_t len, HTTPRequest* req, size_t* bytes_consumed) {
    if (!buf || !req || !bytes_consumed) return HTTP_PARSE_ERROR;

    /* SIMD-accelerated fast path: dispatches to SSE4.2/SSE2 kernels when
     * the CPU supports them (runtime-detected), with a scalar fallback
     * otherwise. See quasar/_simd/_http_simd.c. */
    return simd_http_parse_request(buf, len, req, bytes_consumed);
}

const char* http_get_header(const HTTPRequest* req, const char* name) {
    if (!req || !name) return NULL;
    
    char normalized[MAX_HEADER_NAME_LEN];
    size_t name_len = strlen(name);
    if (name_len >= MAX_HEADER_NAME_LEN) return NULL;
    
    memcpy(normalized, name, name_len + 1);
    http_normalize_header_name(normalized, name_len);
    
    for (int i = 0; i < req->header_count; i++) {
        if (strcmp(req->headers[i].name, normalized) == 0) {
            return req->headers[i].value;
        }
    }
    
    return NULL;
}
