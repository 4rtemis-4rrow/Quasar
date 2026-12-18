#ifndef SATANIC_HTTP_H
#define SATANIC_HTTP_H

#include <stddef.h>
#include <stdint.h>

#define MAX_HEADERS 64
#define MAX_HEADER_NAME_LEN 128
#define MAX_HEADER_VALUE_LEN 8192

typedef struct {
    char name[MAX_HEADER_NAME_LEN];
    char value[MAX_HEADER_VALUE_LEN];
    size_t name_len;
    size_t value_len;
} HTTPHeader;

typedef struct {
    char method[16];
    char path[2048];
    char query[4096];
    int version_major;
    int version_minor;
    
    HTTPHeader headers[MAX_HEADERS];
    int header_count;
    
    const uint8_t* body;
    size_t body_len;
    
    int keep_alive;
} HTTPRequest;

typedef enum {
    HTTP_PARSE_OK = 0,
    HTTP_PARSE_INCOMPLETE = 1,
    HTTP_PARSE_ERROR = -1,
    HTTP_PARSE_BAD_METHOD = -2,
    HTTP_PARSE_BAD_PATH = -3,
    HTTP_PARSE_BAD_VERSION = -4,
    HTTP_PARSE_BAD_HEADER = -5,
} HTTPParseResult;

/* Parse HTTP request from buffer */
HTTPParseResult http_parse_request(const uint8_t* buf, size_t len, HTTPRequest* req, size_t* bytes_consumed);

/* Find header value (case-insensitive) */
const char* http_get_header(const HTTPRequest* req, const char* name);

/* Normalize header name to lowercase */
void http_normalize_header_name(char* name, size_t len);

#endif /* SATANIC_HTTP_H */
