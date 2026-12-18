#ifndef SATANIC_HTTP_SIMD_H
#define SATANIC_HTTP_SIMD_H

#include <stddef.h>
#include <stdint.h>
#include "_http.h"

/* SIMD-accelerated HTTP parsing functions */

/* Find CRLF using SIMD */
const uint8_t* simd_find_crlf(const uint8_t* data, size_t len);

/* Lowercase header name in-place using SIMD */
void simd_lowercase(char* str, size_t len);

/* Fast header name comparison */
int simd_header_equals(const char* a, const char* b, size_t len);

/* Parse HTTP request with SIMD acceleration */
HTTPParseResult simd_http_parse_request(
    const uint8_t* buf,
    size_t len,
    HTTPRequest* req,
    size_t* bytes_consumed
);

/* Initialize SIMD parser (detects CPU features) */
void simd_parser_init(void);

#endif /* SATANIC_HTTP_SIMD_H */