# cython: language_level=3

from libc.stdint cimport uint8_t, uint64_t
from libc.stddef cimport size_t

cdef extern from "_arena.h":
    ctypedef struct Arena:
        pass
    
    ctypedef struct ArenaStats:
        size_t bytes_used
        size_t bytes_allocated
        size_t num_blocks
    
    Arena* arena_create()
    void* arena_alloc(Arena* arena, size_t size)
    void arena_reset(Arena* arena)
    void arena_destroy(Arena* arena)
    ArenaStats arena_stats(Arena* arena)

cdef extern from "_router.h":
    ctypedef enum ParamType:
        PARAM_TYPE_STR
        PARAM_TYPE_INT
        PARAM_TYPE_FLOAT
        PARAM_TYPE_PATH
    
    ctypedef struct RouteParam:
        char name[64]
        ParamType type
        const char* value
        size_t value_len
    
    ctypedef struct RouteMatch:
        int route_id
        RouteParam params[16]
        int param_count
    
    ctypedef struct Router:
        pass
    
    Router* router_create()
    int router_add_route(Router* router, const char* pattern, int route_id)
    int router_match(Router* router, const char* path, size_t path_len, RouteMatch* match)
    void router_compile(Router* router)
    void router_destroy(Router* router)

cdef extern from "_http.h":
    ctypedef struct HTTPHeader:
        char name[128]
        char value[8192]
        size_t name_len
        size_t value_len
    
    ctypedef struct HTTPRequest:
        char method[16]
        char path[2048]
        char query[4096]
        int version_major
        int version_minor
        HTTPHeader headers[64]
        int header_count
        const uint8_t* body
        size_t body_len
        int keep_alive
    
    ctypedef enum HTTPParseResult:
        HTTP_PARSE_OK
        HTTP_PARSE_INCOMPLETE
        HTTP_PARSE_ERROR
    
    HTTPParseResult http_parse_request(const uint8_t* buf, size_t len, 
                                       HTTPRequest* req, size_t* consumed)
    const char* http_get_header(const HTTPRequest* req, const char* name)

cdef class CArena:
    cdef Arena* _arena
    cdef object __weakref__
    cpdef bytes alloc(self, size_t size)

cdef class CRouter:
    cdef Router* _router
    cdef dict _route_map
    cdef object __weakref__
    cpdef int add_route(self, str pattern, int route_id, handler=*)
    cpdef tuple match(self, str path)

cdef class CRequest:
    cdef HTTPRequest _req
    cdef bytes _raw_data
    cdef dict _headers_dict
    cdef dict _params_dict
    cdef object __weakref__
    cdef public str method
    cdef public str path
    cdef public str query_string
    cdef public bytes body
    cdef public bint keep_alive
