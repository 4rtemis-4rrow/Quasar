"""Native high-performance server for quasar framework"""

import os
import sys

# Try to import native server
HAS_NATIVE_SERVER = False
try:
    from ._server import QuasarServer as _NativeServer
    HAS_NATIVE_SERVER = True
except ImportError:
    _NativeServer = None
    print("Warning: Native server not available. Install Cython and recompile.")


class Server:
    """
    High-performance native server.
    
    Features:
    - C/Cython implementation with epoll/kqueue
    - Zero-copy I/O where possible
    - Connection pooling
    - HTTP pipelining support
    - Arena allocators for per-request memory
    - Lock-free data structures
    - SIMD-accelerated parsing
    """
    
    def __init__(
        self,
        app,
        host: str = "0.0.0.0",
        port: int = 8000,
        workers: int = 4,
        **kwargs
    ):
        self.app = app
        self.host = host
        self.port = port
        self.workers = workers
        self.kwargs = kwargs
        
        if not HAS_NATIVE_SERVER:
            raise RuntimeError(
                "Native server not available. "
                "Please install Cython and recompile the extension."
            )
        
        self._server = _NativeServer(
            app,
            host=host,
            port=port,
            workers=workers,
            **kwargs
        )
    
    def run(self):
        """Start the server"""
        # Compile app if needed
        if hasattr(self.app, 'compile') and not self.app._compiled:
            self.app.compile()
        
        # Start native server
        self._server.start()
    
    def shutdown(self):
        """Shutdown server"""
        self._server.shutdown()
    
    def get_stats(self):
        """Get server statistics"""
        return self._server.get_stats()


def run_server(app, host: str = "0.0.0.0", port: int = 8000, **kwargs):
    """
    Run quasar native server.
    
    This is the main entry point for running the server.
    
    Args:
        app: Quasar application
        host: Host to bind to
        port: Port to bind to
        workers: Number of worker threads (default: 4)
        backlog: Listen backlog (default: 4096)
        tcp_nodelay: Enable TCP_NODELAY (default: True)
        tcp_fastopen: Enable TCP Fast Open (default: True)
        tcp_defer_accept: Enable TCP_DEFER_ACCEPT (default: True)
        so_reuseport: Enable SO_REUSEPORT (default: True)
        connection_timeout: Connection timeout in ms (default: 30000)
        keepalive_timeout: Keep-alive timeout in ms (default: 5000)
        header_timeout: Header read timeout in ms (default: 10000)
        max_connections: Max concurrent connections (default: 10000)
        max_header_size: Max header size in bytes (default: 8192)
        max_body_size: Max body size in bytes (default: 10MB)
        enable_pipelining: Enable HTTP pipelining (default: True)
        enable_sendfile: Enable sendfile() for zero-copy (default: True)
        preallocate_connections: Preallocate connection pool (default: True)
    """
    server = Server(app, host, port, **kwargs)
    server.run()


# Backward compatibility
QuasarServer = Server
