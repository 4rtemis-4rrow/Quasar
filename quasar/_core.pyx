# cython: language_level=3
# cython: boundscheck=False
# cython: wraparound=False
# cython: cdivision=True
# cython: initializedcheck=False

"""
Cython-accelerated core operations.

Offloads CPU-intensive operations to optimized C code.
"""

from libc.stdlib cimport malloc, free
from libc.string cimport memcpy, memcmp, strlen, strchr
from cpython cimport PyBytes_FromStringAndSize, PyUnicode_DecodeUTF8

cdef extern from "Python.h":
    object PyDict_New()
    int PyDict_SetItem(object, object, object)
    object PyDict_GetItem(object, object)


cdef class FastDict:
    """
    Optimized dictionary for HTTP headers.
    
    Uses Cython for faster lookups and case-insensitive keys.
    """
    cdef dict _data
    cdef dict _lower_keys
    
    def __init__(self):
        self._data = {}
        self._lower_keys = {}
    
    cpdef void set(self, str key, str value):
        """Set header (case-insensitive)"""
        cdef str lower_key = key.lower()
        self._data[lower_key] = value
        self._lower_keys[key] = lower_key
    
    cpdef str get(self, str key, str default=None):
        """Get header (case-insensitive)"""
        cdef str lower_key = key.lower()
        return self._data.get(lower_key, default)
    
    cpdef bint contains(self, str key):
        """Check if key exists"""
        return key.lower() in self._data
    
    def items(self):
        return self._data.items()
    
    def __getitem__(self, key):
        return self.get(key)
    
    def __setitem__(self, key, value):
        self.set(key, value)
    
    def __contains__(self, key):
        return self.contains(key)


cdef class HTTPRequestParser:
    """
    Fast HTTP request parser in Cython.
    
    Optimized for common case: well-formed requests.
    """
    cdef bytes _buffer
    cdef int _pos
    cdef public str method
    cdef public str path
    cdef public str query_string
    cdef public dict headers
    cdef public bytes body
    cdef int _content_length
    
    def __init__(self):
        self.headers = {}
        self._pos = 0
        self._content_length = 0
    
    cpdef bint parse(self, bytes data):
        """
        Parse HTTP request.
        
        Returns True if successful.
        """
        self._buffer = data
        self._pos = 0
        
        cdef const char* buf = data
        cdef int length = len(data)
        cdef int i = 0
        cdef int start
        cdef bytes path_bytes
        cdef bytes name
        cdef bytes value
        cdef str name_str
        cdef str value_str
        cdef int query_pos
        
        # Find first space (method)
        while i < length and buf[i] != b' ':
            i += 1
        
        if i >= length:
            return False
        
        self.method = PyUnicode_DecodeUTF8(buf, i, NULL)
        i += 1  # Skip space
        
        # Find second space (path)
        start = i
        while i < length and buf[i] != b' ':
            i += 1
        
        if i >= length:
            return False
        
        path_bytes = PyBytes_FromStringAndSize(&buf[start], i - start)
        
        # Parse query string
        query_pos = path_bytes.find(b'?')
        if query_pos >= 0:
            self.path = path_bytes[:query_pos].decode('utf-8')
            self.query_string = path_bytes[query_pos + 1:].decode('utf-8')
        else:
            self.path = path_bytes.decode('utf-8')
            self.query_string = ''
        
        i += 1  # Skip space
        
        # Skip version
        while i < length and buf[i] != b'\r':
            i += 1
        
        if i + 1 >= length or buf[i + 1] != b'\n':
            return False
        
        i += 2  # Skip \r\n
        
        # Parse headers
        while i < length:
            # Check for end of headers
            if i + 1 < length and buf[i] == b'\r' and buf[i + 1] == b'\n':
                i += 2
                break
            
            # Find colon
            start = i
            while i < length and buf[i] != b':':
                i += 1
            
            if i >= length:
                return False
            
            name = PyBytes_FromStringAndSize(&buf[start], i - start)
            name_str = name.decode('utf-8').lower()
            
            i += 1  # Skip colon
            
            # Skip whitespace
            while i < length and (buf[i] == b' ' or buf[i] == b'\t'):
                i += 1
            
            # Find end of line
            start = i
            while i < length and buf[i] != b'\r':
                i += 1
            
            value = PyBytes_FromStringAndSize(&buf[start], i - start)
            value_str = value.decode('utf-8')
            
            self.headers[name_str] = value_str
            
            # Track content-length
            if name_str == 'content-length':
                try:
                    self._content_length = int(value_str)
                except ValueError:
                    return False
            
            if i + 1 >= length or buf[i + 1] != b'\n':
                return False
            
            i += 2  # Skip \r\n
        
        # Extract body
        if i < length:
            self.body = PyBytes_FromStringAndSize(&buf[i], length - i)
        else:
            self.body = b''
        
        return True


cdef class URLRouter:
    """
    Fast URL routing using Cython.
    
    Optimized trie-based router.
    """
    cdef dict _routes
    cdef list _patterns
    
    def __init__(self):
        self._routes = {}
        self._patterns = []
    
    cpdef void add_route(self, str pattern, object handler):
        """Add route to router"""
        self._routes[pattern] = handler
        self._patterns.append(pattern)
    
    cpdef tuple match(self, str path):
        """
        Match path to route.
        
        Returns (handler, params) or (None, None)
        """
        # Try exact match first
        if path in self._routes:
            return (self._routes[path], {})
        
        # Try pattern matching
        cdef str pattern
        cdef dict params
        
        for pattern in self._patterns:
            params = self._match_pattern(path, pattern)
            if params is not None:
                return (self._routes[pattern], params)
        
        return (None, None)
    
    cdef dict _match_pattern(self, str path, str pattern):
        """Match path against pattern with parameters"""
        cdef list path_parts = path.split('/')
        cdef list pattern_parts = pattern.split('/')
        
        if len(path_parts) != len(pattern_parts):
            return None
        
        cdef dict params = {}
        cdef int i
        cdef str path_part, pattern_part
        
        for i in range(len(path_parts)):
            path_part = path_parts[i]
            pattern_part = pattern_parts[i]
            
            if pattern_part.startswith('{') and pattern_part.endswith('}'):
                # Parameter
                param_name = pattern_part[1:-1]
                
                # Check for type hint
                if ':' in param_name:
                    param_name, type_hint = param_name.split(':', 1)
                    
                    # Validate type
                    if type_hint == 'int':
                        try:
                            params[param_name] = int(path_part)
                        except ValueError:
                            return None
                    elif type_hint == 'float':
                        try:
                            params[param_name] = float(path_part)
                        except ValueError:
                            return None
                    else:
                        params[param_name] = path_part
                else:
                    params[param_name] = path_part
            elif path_part != pattern_part:
                return None
        
        return params


cdef class QueryStringParser:
    """Fast query string parser"""
    
    @staticmethod
    def parse(str query_string):
        """Parse query string into dict"""
        if not query_string:
            return {}
        
        cdef dict result = {}
        cdef list pairs = query_string.split('&')
        cdef str pair, key, value
        
        for pair in pairs:
            if '=' in pair:
                key, value = pair.split('=', 1)
                # URL decode would go here
                result[key] = value
            else:
                result[pair] = ''
        
        return result


def optimize_json_decode(bytes data):
    """
    Fast path JSON decoder for common cases.
    
    Falls back to standard library for complex JSON.
    """
    # Try fast path for simple objects
    cdef const char* buf = data
    cdef int length = len(data)
    
    # Check if it's a simple object
    if length < 2:
        return None
    
    if buf[0] != b'{' or buf[length - 1] != b'}':
        # Not an object - use standard library
        import json
        return json.loads(data)
    
    # Try simple parser
    # For now, fall back to standard library
    # TODO: Implement fast path for common patterns
    import json
    return json.loads(data)


# Wrapper classes for C structs (declared in _core.pxd)

cdef class CArena:
    """Wrapper around C Arena allocator"""
    def __init__(self):
        self._arena = arena_create()
        if self._arena == NULL:
            raise MemoryError("Failed to create arena")
    
    def __dealloc__(self):
        if self._arena != NULL:
            arena_destroy(self._arena)
    
    cpdef bytes alloc(self, size_t size):
        """Allocate memory from arena"""
        cdef void* ptr = arena_alloc(self._arena, size)
        if ptr == NULL:
            raise MemoryError("Arena allocation failed")
        cdef char* cptr = <char*>ptr
        return cptr[:size]
    
    def reset(self):
        """Reset arena for reuse"""
        arena_reset(self._arena)
    
    @property
    def stats(self):
        """Get arena statistics"""
        cdef ArenaStats s = arena_stats(self._arena)
        return {
            'bytes_used': s.bytes_used,
            'bytes_allocated': s.bytes_allocated,
            'num_blocks': s.num_blocks,
        }


cdef class CRouter:
    """Wrapper around C DFA router"""
    def __init__(self):
        self._router = router_create()
        self._route_map = {}
        if self._router == NULL:
            raise MemoryError("Failed to create router")
    
    def __dealloc__(self):
        if self._router != NULL:
            router_destroy(self._router)
    
    cpdef int add_route(self, str pattern, int route_id, handler=None):
        """Add route with pattern"""
        cdef bytes b_pattern = pattern.encode('utf-8')
        result = router_add_route(self._router, b_pattern, route_id)
        if result == 0:
            self._route_map[route_id] = handler
        return result
    
    cpdef tuple match(self, str path):
        """Match path against routes"""
        cdef bytes b_path = path.encode('utf-8')
        cdef RouteMatch match
        result = router_match(self._router, b_path, len(b_path), &match)
        if result != 0 and match.route_id >= 0:
            # Build params dict
            params = {}
            for i in range(match.param_count):
                name = match.params[i].name
                value = match.params[i].value[:match.params[i].value_len]
                params[name.decode('utf-8')] = value.decode('utf-8')
            return (match.route_id, params)
        return (None, None)
    
    def compile(self):
        """Compile router (DFA construction)"""
        router_compile(self._router)


cdef class CRequest:
    """Wrapper around C HTTP request parser"""
    def __init__(self):
        self._raw_data = b''
        self._headers_dict = {}
        self._params_dict = {}
        self.method = ''
        self.path = ''
        self.query_string = ''
        self.body = b''
        self.keep_alive = False
    
    @property
    def version(self):
        return (self._req.version_major, self._req.version_minor)
    
    @classmethod
    def parse(cls, bytes data):
        """Parse HTTP request from raw bytes"""
        cdef CRequest req = cls.__new__(cls)
        req._raw_data = data
        cdef size_t consumed = 0
        result = http_parse_request(data, len(data), &req._req, &consumed)
        if result != HTTP_PARSE_OK:
            raise ValueError("Failed to parse HTTP request")
        
        # Extract method, path, query
        req.method = req._req.method[:16].decode('utf-8').rstrip('\x00')
        req.path = req._req.path[:2048].decode('utf-8').rstrip('\x00')
        req.query_string = req._req.query[:4096].decode('utf-8').rstrip('\x00')
        
        # Extract headers
        req._headers_dict = {}
        for i in range(req._req.header_count):
            name = req._req.headers[i].name[:req._req.headers[i].name_len].decode('utf-8').lower()
            value = req._req.headers[i].value[:req._req.headers[i].value_len].decode('utf-8')
            req._headers_dict[name] = value
        
        # Body
        if req._req.body_len > 0:
            req.body = req._req.body[:req._req.body_len]
        else:
            req.body = b''

        # Keep-alive flag from C parser (SIMD-accelerated header detection)
        req.keep_alive = bool(req._req.keep_alive)
        
        return req
    
    # Properties
    @property
    def headers(self):
        return self._headers_dict
    
    @headers.setter
    def headers(self, value):
        self._headers_dict = value
    
    @property
    def params(self):
        return self._params_dict
    
    @params.setter
    def params(self, value):
        self._params_dict = value


# Export functions
def create_fast_dict():
    """Create optimized dictionary"""
    return FastDict()


def create_http_parser():
    """Create optimized HTTP parser"""
    return HTTPRequestParser()


def create_url_router():
    """Create optimized URL router"""
    return URLRouter()


def parse_query_string(str query):
    """Parse query string"""
    return QueryStringParser.parse(query)
