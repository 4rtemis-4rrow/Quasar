"""Middleware system for quasar"""

from typing import Callable, List, Any, Optional
import asyncio
import time
from functools import wraps


class Middleware:
    """Base middleware class"""
    
    def __init__(self, handler: Callable, name: Optional[str] = None):
        self.handler = handler
        self.name = name or handler.__name__
        self.is_async = asyncio.iscoroutinefunction(handler)
    
    async def __call__(self, req, ctx, next: Callable):
        """Execute middleware"""
        if self.is_async:
            return await self.handler(req, ctx, next)
        else:
            return self.handler(req, ctx, next)
    
    def __repr__(self):
        return f"Middleware({self.name})"


class MiddlewareStack:
    """
    Stack of middleware with pre/post execution.
    
    Middleware can run before handler (pre) or after handler (post).
    """
    
    def __init__(self):
        self._middleware: List[Middleware] = []
        self._compiled = False
    
    def add(self, middleware: Middleware):
        """Add middleware to stack"""
        if self._compiled:
            raise RuntimeError("Cannot modify compiled middleware stack")
        
        self._middleware.append(middleware)
    
    def compile(self):
        """Compile middleware stack"""
        # In future, could optimize execution order
        self._compiled = True
    
    async def execute_pre(self, req, ctx):
        """Execute middleware before request handling"""
        for mw in self._middleware:
            # Create no-op next function for pre-execution
            result = await mw(req, ctx, lambda r, c: None)
            
            # If middleware returns a response, short-circuit
            if result is not None:
                return result
    
    async def execute_post(self, req, ctx, response):
        """Execute middleware after request handling"""
        # Execute in reverse order for post-processing
        for mw in reversed(self._middleware):
            result = await mw(req, ctx, lambda r, c: response)
            if result is not None:
                response = result
        
        return response


# Built-in middleware

class CORSMiddleware(Middleware):
    """CORS middleware"""
    
    def __init__(
        self,
        allow_origins: List[str] = None,
        allow_methods: List[str] = None,
        allow_headers: List[str] = None,
        allow_credentials: bool = False,
        max_age: int = 600
    ):
        self.allow_origins = allow_origins or ["*"]
        self.allow_methods = allow_methods or ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
        self.allow_headers = allow_headers or ["*"]
        self.allow_credentials = allow_credentials
        self.max_age = max_age
        
        super().__init__(self._handle_cors, name="CORS")
    
    async def _handle_cors(self, req, ctx, next):
        # Handle preflight
        if req.method == "OPTIONS":
            from quasar import Response
            return Response(
                b"",
                status=200,
                headers=self._get_cors_headers(req)
            )
        
        # Add CORS headers to response
        response = await next(req, ctx)
        
        if response:
            for key, value in self._get_cors_headers(req).items():
                response.headers[key] = value
        
        return response
    
    def _get_cors_headers(self, req):
        """Get CORS headers"""
        headers = {}
        
        origin = req.get_header("origin")
        if origin and (self.allow_origins == ["*"] or origin in self.allow_origins):
            headers["access-control-allow-origin"] = origin
        elif self.allow_origins == ["*"]:
            headers["access-control-allow-origin"] = "*"
        
        headers["access-control-allow-methods"] = ", ".join(self.allow_methods)
        headers["access-control-allow-headers"] = ", ".join(self.allow_headers)
        headers["access-control-max-age"] = str(self.max_age)
        
        if self.allow_credentials:
            headers["access-control-allow-credentials"] = "true"
        
        return headers


class CompressionMiddleware(Middleware):
    """Gzip compression middleware"""
    
    def __init__(self, minimum_size: int = 500):
        self.minimum_size = minimum_size
        super().__init__(self._compress, name="Compression")
    
    async def _compress(self, req, ctx, next):
        response = await next(req, ctx)
        
        if not response:
            return response
        
        # Check if client accepts gzip
        accept_encoding = req.get_header("accept-encoding", "")
        if "gzip" not in accept_encoding:
            return response
        
        # Check if response is large enough to compress
        if len(response.body) < self.minimum_size:
            return response
        
        # Check if already compressed
        if "content-encoding" in response.headers:
            return response
        
        # Compress
        import gzip
        compressed = gzip.compress(response.body)
        
        # Only use if compression helped
        if len(compressed) < len(response.body):
            response.body = compressed
            response.headers["content-encoding"] = "gzip"
            response.headers["content-length"] = str(len(compressed))
        
        return response


class LoggingMiddleware(Middleware):
    """Request logging middleware"""
    
    def __init__(self):
        super().__init__(self._log, name="Logging")
    
    async def _log(self, req, ctx, next):
        start = time.time()
        
        # Log request
        print(f"→ {req.method} {req.path}")
        
        # Execute request
        response = await next(req, ctx)
        
        # Log response
        duration_ms = (time.time() - start) * 1000
        status = response.status if response else "???"
        print(f"← {status} {req.method} {req.path} ({duration_ms:.2f}ms)")
        
        return response


class RateLimitMiddleware(Middleware):
    """Simple rate limiting middleware"""
    
    def __init__(self, requests_per_minute: int = 60):
        self.requests_per_minute = requests_per_minute
        self.requests = {}  # IP -> [timestamps]
        super().__init__(self._rate_limit, name="RateLimit")
    
    async def _rate_limit(self, req, ctx, next):
        # Get client IP (simplified)
        client_ip = req.headers.get("x-forwarded-for", "unknown")
        
        now = time.time()
        minute_ago = now - 60
        
        # Clean old requests
        if client_ip in self.requests:
            self.requests[client_ip] = [
                ts for ts in self.requests[client_ip]
                if ts > minute_ago
            ]
        else:
            self.requests[client_ip] = []
        
        # Check rate limit
        if len(self.requests[client_ip]) >= self.requests_per_minute:
            from quasar import Response
            return Response(
                b"Rate limit exceeded",
                status=429,
                headers={"retry-after": "60"}
            )
        
        # Record request
        self.requests[client_ip].append(now)
        
        return await next(req, ctx)


class AuthenticationMiddleware(Middleware):
    """Authentication middleware"""
    
    def __init__(self, verify_token: Callable):
        self.verify_token = verify_token
        super().__init__(self._authenticate, name="Authentication")
    
    async def _authenticate(self, req, ctx, next):
        # Get token
        auth_header = req.get_header("authorization")
        
        if not auth_header:
            from quasar import Response
            return Response(b"Unauthorized", status=401)
        
        # Verify token
        try:
            if auth_header.startswith("Bearer "):
                token = auth_header[7:]
            else:
                token = auth_header
            
            if asyncio.iscoroutinefunction(self.verify_token):
                user = await self.verify_token(token)
            else:
                user = self.verify_token(token)
            
            # Store user in context
            ctx.user = user
            
            return await next(req, ctx)
        
        except Exception:
            from quasar import Response
            return Response(b"Unauthorized", status=401)


class SecurityHeadersMiddleware(Middleware):
    """Add security headers"""
    
    def __init__(self):
        super().__init__(self._add_security_headers, name="SecurityHeaders")
    
    async def _add_security_headers(self, req, ctx, next):
        response = await next(req, ctx)
        
        if response:
            response.headers.update({
                "x-content-type-options": "nosniff",
                "x-frame-options": "DENY",
                "x-xss-protection": "1; mode=block",
                "strict-transport-security": "max-age=31536000; includeSubDomains"
            })
        
        return response


# Middleware decorators for convenience

def cors(
    allow_origins: List[str] = None,
    allow_methods: List[str] = None,
    **kwargs
):
    """CORS decorator"""
    def decorator(app):
        middleware = CORSMiddleware(allow_origins, allow_methods, **kwargs)
        app.middleware(middleware)
        return app
    return decorator


def compress(minimum_size: int = 500):
    """Compression decorator"""
    def decorator(app):
        middleware = CompressionMiddleware(minimum_size)
        app.middleware(middleware)
        return app
    return decorator


def log_requests():
    """Logging decorator"""
    def decorator(app):
        middleware = LoggingMiddleware()
        app.middleware(middleware)
        return app
    return decorator


def rate_limit(requests_per_minute: int = 60):
    """Rate limiting decorator"""
    def decorator(app):
        middleware = RateLimitMiddleware(requests_per_minute)
        app.middleware(middleware)
        return app
    return decorator


# Example usage:
"""
from quasar import App
from quasar.middleware import (
    CORSMiddleware,
    LoggingMiddleware,
    CompressionMiddleware,
    AuthenticationMiddleware
)

app = App()

# Add middleware
app.middleware(LoggingMiddleware())
app.middleware(CORSMiddleware(allow_origins=["https://example.com"]))
app.middleware(CompressionMiddleware())

# Or use decorators
@cors(allow_origins=["*"])
@log_requests()
@compress()
def create_app():
    app = App()
    
    @app.get("/")
    async def hello():
        return "Hello, World!"
    
    return app

# Custom middleware
@app.middleware
async def custom_middleware(req, ctx, next):
    # Before request
    start = time.time()
    
    # Execute request
    response = await next(req, ctx)
    
    # After request
    duration = time.time() - start
    response.headers["x-response-time"] = str(duration)
    
    return response
"""
