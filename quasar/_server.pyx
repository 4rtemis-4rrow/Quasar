# cython: language_level=3
# cython: boundscheck=False
# cython: wraparound=False

from libc.stdint cimport uint8_t, uint16_t, uint32_t, uint64_t
from libc.stdlib cimport malloc, free
from libc.string cimport memcpy
from cpython.ref cimport PyObject
from cpython.pystate cimport PyGILState_Ensure, PyGILState_Release, PyGILState_STATE
import asyncio
import signal
import sys

cdef extern from "_server_impl.h":
    ctypedef struct ServerConfig:
        char host[256]
        uint16_t port
        int workers
        int backlog
        int tcp_nodelay
        int tcp_fastopen
        int tcp_defer_accept
        int so_reuseport
        int connection_timeout
        int keepalive_timeout
        int header_timeout
        int max_connections
        int max_header_size
        int max_body_size
        int enable_pipelining
        int enable_sendfile
        int preallocate_connections
    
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
        int keep_alive
        const uint8_t* body
        size_t body_len
    
    ctypedef struct Connection:
        int fd
        HTTPRequest request
        int request_complete
    
    ctypedef struct Server:
        ServerConfig config
        int listen_fd
        int shutdown
        void* py_app
        uint64_t total_requests
        uint64_t total_connections
        uint64_t active_connections
    
    Server* server_create(ServerConfig* config)
    int server_bind_and_listen(Server* server)
    int server_start_workers(Server* server)
    void server_shutdown(Server* server)
    void server_destroy(Server* server)
    
    int send_response(Connection* conn, const uint8_t* data, size_t len)
    int send_error_response(Connection* conn, int status_code)
    
    const char* http_get_header(const HTTPRequest* req, const char* name)


cdef class QuasarServer:
    """Native high-performance server"""
    
    cdef Server* _server
    cdef object _app
    cdef object _loop
    cdef int _running
    
    def __init__(self, app, host="0.0.0.0", port=8000, **kwargs):
        """Initialize server"""
        self._app = app
        self._running = 0
        
        # Create config
        cdef ServerConfig config
        
        # Set host/port
        host_bytes = host.encode('utf-8')
        if len(host_bytes) >= 256:
            raise ValueError("Host too long")
        memcpy(config.host, <char*>host_bytes, len(host_bytes))
        config.host[len(host_bytes)] = 0
        config.port = port
        
        # Set defaults
        config.workers = kwargs.get('workers', 4)
        config.backlog = kwargs.get('backlog', 4096)
        config.tcp_nodelay = kwargs.get('tcp_nodelay', 1)
        config.tcp_fastopen = kwargs.get('tcp_fastopen', 1)
        config.tcp_defer_accept = kwargs.get('tcp_defer_accept', 1)
        config.so_reuseport = kwargs.get('so_reuseport', 1)
        config.connection_timeout = kwargs.get('connection_timeout', 30000)
        config.keepalive_timeout = kwargs.get('keepalive_timeout', 5000)
        config.header_timeout = kwargs.get('header_timeout', 10000)
        config.max_connections = kwargs.get('max_connections', 10000)
        config.max_header_size = kwargs.get('max_header_size', 8192)
        config.max_body_size = kwargs.get('max_body_size', 10 * 1024 * 1024)
        config.enable_pipelining = kwargs.get('enable_pipelining', 1)
        config.enable_sendfile = kwargs.get('enable_sendfile', 1)
        config.preallocate_connections = kwargs.get('preallocate_connections', 1)
        
        # Create server
        self._server = server_create(&config)
        if self._server == NULL:
            raise RuntimeError("Failed to create server")
        
        # Store Python app reference
        self._server.py_app = <void*><PyObject*>app
    
    def __dealloc__(self):
        """Cleanup"""
        if self._server != NULL:
            server_destroy(self._server)
    
    def bind_and_listen(self):
        """Bind to address and start listening"""
        if server_bind_and_listen(self._server) < 0:
            raise RuntimeError(f"Failed to bind to {self._server.config.host}:{self._server.config.port}")
    
    def start(self):
        """Start server workers"""
        # Compile app if needed
        if hasattr(self._app, 'compile') and not self._app._compiled:
            print("Compiling application...")
            self._app.compile()
        
        # Print banner
        self._print_banner()
        
        # Bind and listen
        self.bind_and_listen()
        
        # Start workers
        if server_start_workers(self._server) < 0:
            raise RuntimeError("Failed to start workers")
        
        self._running = 1
        
        # Setup signal handlers
        def signal_handler(signum, frame):
            print("\nShutting down server...")
            self.shutdown()
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        # Wait for shutdown
        try:
            signal.pause()
        except KeyboardInterrupt:
            pass
    
    def shutdown(self):
        """Shutdown server"""
        if self._running:
            server_shutdown(self._server)
            self._running = 0
    
    def _print_banner(self):
        """Print startup banner"""
        config = self._server.config
        
        print(f"""
======================================================
|                 quasar native server                 |
|=====================+=================================|
|  Listening:  {config.host.decode('utf-8')}:{config.port}                                       |
|  Workers:    {config.workers}                                              |
|  Backend:    C/epoll (native)                            |
|                                                         |
|  Optimizations:                                         |
|    - Zero-copy I/O                                       |
|    - Connection pooling                                  |
|    - HTTP pipelining                                     |
|    - TCP Fast Open                                       |
|    - SO_REUSEPORT                                        |
|    - Arena allocators                                    |
======================================================
""")
    
    def get_stats(self):
        """Get server statistics"""
        return {
            'total_requests': self._server.total_requests,
            'total_connections': self._server.total_connections,
            'active_connections': self._server.active_connections,
        }


# Global handler for processing requests
cdef int handle_connection(Connection* conn, Server* server):
    """Handle a connection - called from C event loop on a raw pthread.

    The calling thread has NO Python thread state and does NOT hold the GIL,
    so we must acquire it (PyGILState_Ensure registers the thread on first
    use) before touching any Python API. Skipping this is an immediate
    segfault on the first request.
    """
    cdef PyGILState_STATE gil_state
    cdef int result

    gil_state = PyGILState_Ensure()
    try:
        result = _handle_connection_gil(conn, server)
    finally:
        PyGILState_Release(gil_state)
    return result


cdef int _handle_connection_gil(Connection* conn, Server* server):
    """Handle a connection with the GIL already held."""
    cdef HTTPRequest* req = &conn.request

    # Get Python app
    cdef object app = <object><PyObject*>server.py_app
    
    # Build minimal request data
    method = req.method[:16].decode('utf-8').rstrip('\x00')
    path = req.path[:2048].decode('utf-8').rstrip('\x00')
    query = req.query[:4096].decode('utf-8').rstrip('\x00')
    
    # Extract headers from C struct
    headers_list = []
    cdef char* header_name
    cdef char* header_value
    cdef size_t name_len
    cdef size_t value_len
    for i in range(req.header_count):
        header_name = req.headers[i].name
        header_value = req.headers[i].value
        name_len = req.headers[i].name_len
        value_len = req.headers[i].value_len
        name = header_name[:name_len].decode('utf-8')
        value = header_value[:value_len].decode('utf-8')
        headers_list.append((name.encode('utf-8'), value.encode('utf-8')))
    
    # Get body
    body = req.body[:req.body_len] if req.body_len > 0 else b''
    
    # Build response using app's internal handler
    try:
        # Create minimal request object
        from quasar._core import CRequest
        
        # Build proper HTTP request bytes with all headers
        request_line = f"{method} {path}".encode('utf-8')
        if query:
            request_line += b'?' + query.encode('utf-8')
        request_line += b" HTTP/1.1\r\n"
        
        # Build headers string
        headers_str = b''
        for name, value in headers_list:
            headers_str += name + b': ' + value + b'\r\n'
        
        # Add Content-Length if not present and we have a body
        if body and not any(name.lower() == b'content-length' for name, value in headers_list):
            headers_str += f"Content-Length: {len(body)}\r\n".encode('utf-8')
        
        # Add Host header if not present
        if not any(name.lower() == b'host' for name, value in headers_list):
            headers_str += b"Host: localhost\r\n"
        
        headers_str += b"\r\n"
        
        request_bytes = request_line + headers_str + body
        
        creq = CRequest.parse(request_bytes)
        
        # Build scope
        scope = {
            'type': 'http',
            'method': method,
            'path': path,
            'query_string': query.encode('utf-8') if query else b'',
            'headers': headers_list,
        }
        
        # Process request synchronously (we're in worker thread)
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            response = loop.run_until_complete(app._handle_request(creq, scope))
        finally:
            loop.close()
        
        # Build proper HTTP response
        status_line = f"HTTP/1.1 {response.status} OK\r\n".encode('utf-8')
        
        headers_bytes = b''
        for name, value in response.headers.items():
            headers_bytes += f"{name}: {value}\r\n".encode('utf-8')
        
        headers_bytes += f"Content-Length: {len(response.body)}\r\n".encode('utf-8')
        headers_bytes += b"Connection: close\r\n"
        headers_bytes += b"\r\n"
        
        response_bytes = status_line + headers_bytes + response.body
        
        # Send response
        send_response(conn, <const uint8_t*>response_bytes, len(response_bytes))
        
        return 0
        
    except Exception as e:
        print(f"Error handling request: {e}")
        import traceback
        traceback.print_exc()
        
        send_error_response(conn, 500)
        return -1


# Export C callback
cdef public int handle_connection_wrapper(Connection* conn, Server* server):
    return handle_connection(conn, server)