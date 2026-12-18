"""
COMPLETE quasar framework demonstration.

This example shows EVERY feature:
1. Route compilation and DFA routing
2. Execution graphs (middleware replacement)
3. Predicate-based routing
4. Schema generation and validation
5. Request pipeline phases
6. Concurrency models (async, thread, process)
7. Protocol support (HTTP/1.1, HTTP/2, WebSocket)
8. Dev vs Production modes
9. Native extensions
10. Type-safe parameter injection
11. Arena memory management
12. Lifecycle hooks
"""

from quasar import (
    App,
    Node,
    Graph,
    Path,
    Method,
    Header,
    Query,
    Response,
    JSONResponse,
    HTMLResponse,
    TextResponse,
    RedirectResponse,
    Schema,
    Phase,
    ExecutionModel,
    cpu_bound,
    io_bound,
    inline,
    Mode,
    native,
)
from dataclasses import dataclass
import time
import asyncio


# ============================================================================
# 1. CREATE APP WITH MODE
# ============================================================================

# Use "dev" mode for development, "prod" for production
app = App(
    json="orjson",
    strict=True,
    max_body=1_048_576,
    mode="dev",  # Try changing to "prod" to see differences
)


# ============================================================================
# 2. CONFIGURE CONCURRENCY MODEL
# ============================================================================

app.model(
    io="async",         # Async for I/O operations
    cpu="thread",   # Thread pool for CPU-bound work
    native="inline",    # Native code runs inline
)


# ============================================================================
# 3. EXECUTION GRAPH NODES
# ============================================================================

async def log_start(req, ctx):
    """Log request start"""
    ctx.start_time = time.time()
    ctx.request_id = f"{req.method}-{int(time.time() * 1000)}"
    print(f"[{ctx.request_id}] START {req.method} {req.path}")
    return None


async def authenticate(req, ctx):
    """Authentication node - checks token"""
    token = req.get_header('authorization')
    
    if not token:
        return Response(b"Unauthorized: No token provided", status=401)
    
    # Store user in context
    ctx.user = token.replace('Bearer ', '')
    ctx.authenticated = True
    return None


async def rate_limit(req, ctx):
    """Rate limiting node"""
    # In production, would check Redis/Memcached
    ctx.rate_limit_remaining = 100
    ctx.rate_limit_reset = int(time.time()) + 3600
    return None


async def log_end(req, ctx):
    """Log request completion"""
    if hasattr(ctx, 'start_time'):
        duration = time.time() - ctx.start_time
        print(f"[{ctx.request_id}] END {duration*1000:.2f}ms")
    return None


# Create nodes
log_start_node = Node(log_start, name="log_start")
auth_node = Node(authenticate, name="auth")
rate_node = Node(rate_limit, name="rate_limit")
log_end_node = Node(log_end, name="log_end")

# Compose graphs using >> operator
public_graph = log_start_node >> log_end_node
protected_graph = log_start_node >> auth_node >> rate_node >> log_end_node


# ============================================================================
# 4. LIFECYCLE HOOKS
# ============================================================================

@app.on_startup
async def startup():
    """Run on application startup"""
    print("\n" + "="*60)
    print("🔥 quasar application starting...")
    print("="*60 + "\n")


@app.on_shutdown
async def shutdown():
    """Run on application shutdown"""
    print("\n" + "="*60)
    print("👋 quasar application shutting down...")
    print("="*60 + "\n")


# ============================================================================
# 5. PHASE HOOKS
# ============================================================================

@app.phase("execute")
async def track_execution(req, ctx):
    """Hook into execution phase"""
    ctx.execution_tracked = True


@app.phase("encode")
async def add_headers(response):
    """Add custom headers to all responses"""
    response.headers['X-Powered-By'] = 'quasar'
    response.headers['X-Response-Time'] = str(time.time())
    return response


# ============================================================================
# 6. BASIC ROUTES
# ============================================================================

@app.get("/")
async def index():
    """Simple root endpoint"""
    return "🔥 quasar is running"


@app.get("/health")
@inline  # Mark as inline execution (no concurrency overhead)
async def health():
    """Health check - ultra-fast"""
    return 204, b""


# ============================================================================
# 7. TYPED PATH PARAMETERS
# ============================================================================

@app.get("/users/{id:int}")
async def get_user(id: int):
    """Path parameter with automatic int conversion"""
    return JSONResponse({
        "user_id": id,
        "name": f"User {id}",
        "type": "path_param_demo"
    })


@app.get("/files/{path:path}")
async def serve_file(path: str):
    """Catch-all path parameter"""
    return {"file_path": path, "type": "catch_all"}


@app.get("/posts/{post_id:int}/comments/{comment_id:int}")
async def get_comment(post_id: int, comment_id: int):
    """Multiple path parameters"""
    return {
        "post_id": post_id,
        "comment_id": comment_id,
        "type": "multi_param"
    }


# ============================================================================
# 8. QUERY PARAMETERS WITH TYPES
# ============================================================================

@app.get("/search")
async def search(q: str, limit: int = 10, offset: int = 0, sort: str = "relevance"):
    """Query parameters with defaults and type conversion"""
    return {
        "query": q,
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "results": [f"Result {i}" for i in range(limit)]
    }


# ============================================================================
# 9. SCHEMA VALIDATION (POST with typed body)
# ============================================================================

@dataclass
class CreateUserRequest:
    """User creation schema"""
    name: str
    email: str
    age: int = None
    active: bool = True


@app.post("/users")
async def create_user(name: str, email: str, age: int = None, active: bool = True):
    """
    POST with automatic JSON schema validation.
    
    Schema is generated from type hints at compile time.
    Validation happens before handler is called.
    """
    return JSONResponse({
        "created": True,
        "user": {
            "name": name,
            "email": email,
            "age": age,
            "active": active,
        }
    }, status=201)


# ============================================================================
# 10. EXECUTION GRAPHS ON ROUTES
# ============================================================================

@app.get("/public/data", graph=public_graph)
async def public_data():
    """Public endpoint with logging"""
    return {"access": "public", "data": [1, 2, 3]}


@app.get("/protected/data", graph=protected_graph)
async def protected_data(ctx):
    """Protected endpoint with auth, rate limiting, and logging"""
    return {
        "access": "protected",
        "user": ctx.user,
        "data": [10, 20, 30],
        "rate_limit": {
            "remaining": ctx.rate_limit_remaining,
            "reset": ctx.rate_limit_reset
        }
    }


# ============================================================================
# 11. PREDICATE ROUTING
# ============================================================================

@app.route(
    "/admin/dashboard",
    when=Path("/admin/dashboard") & Method("GET") & Header("x-role", "admin"),
)
async def admin_dashboard(ctx):
    """
    Only accessible with exact path, GET method, and admin role header.
    
    Try: curl -H "X-Role: admin" http://localhost:8000/admin/dashboard
    """
    return {"dashboard": "admin", "access": "granted"}


@app.route(
    "/api/v1/status",
    when=Path("/api/v1/status") & Query("version", "1"),
)
async def api_v1_status():
    """
    Only matches with ?version=1 query parameter.
    
    Try: http://localhost:8000/api/v1/status?version=1
    """
    return {"api": "v1", "status": "ok"}


# ============================================================================
# 12. CONCURRENCY MODELS
# ============================================================================

@app.get("/async-io")
@io_bound
async def async_io_demo():
    """I/O-bound operation - runs async"""
    await asyncio.sleep(0.1)  # Simulate I/O
    return {"type": "async_io", "completed": True}


@app.get("/cpu-bound")
@cpu_bound
def cpu_intensive():
    """
    CPU-bound operation - runs in thread pool.
    
    Marked with @cpu_bound decorator.
    """
    # Simulate CPU work
    result = sum(i * i for i in range(100000))
    return {"type": "cpu_bound", "result": result}


@app.get("/inline-fast")
@inline
def inline_demo():
    """Inline execution - no concurrency overhead"""
    return {"type": "inline", "fast": True}


# ============================================================================
# 13. EXPLICIT EXECUTION MODEL
# ============================================================================

@app.get("/threadpool-demo", model=ExecutionModel.THREAD)
def threadpool_work():
    """Explicitly run in thread pool"""
    time.sleep(0.05)  # Blocking sleep
    return {"model": "threadpool", "completed": True}


# ============================================================================
# 14. FULL REQUEST AND CONTEXT ACCESS
# ============================================================================

@app.get("/request-info")
async def request_info(req, ctx):
    """Full access to request and context"""
    return {
        "method": req.method,
        "path": req.path,
        "query": dict(req.query),
        "headers": dict(req.headers),
        "version": req.version,
        "keep_alive": req.keep_alive,
        "context_stats": ctx.stats,
        "context_data": {
            "execution_tracked": getattr(ctx, 'execution_tracked', False)
        }
    }


# ============================================================================
# 15. ARENA MEMORY STATS
# ============================================================================

@app.get("/arena-stats")
async def arena_stats(ctx):
    """Show arena allocator statistics"""
    stats = ctx.stats
    return {
        "arena": {
            "bytes_used": stats['bytes_used'],
            "bytes_allocated": stats['bytes_allocated'],
            "num_blocks": stats['num_blocks'],
            "efficiency": f"{stats['bytes_used']/stats['bytes_allocated']*100:.1f}%"
        }
    }


# ============================================================================
# 16. MULTIPLE HTTP METHODS
# ============================================================================

@app.put("/items/{id:int}")
async def update_item(id: int, name: str, price: float):
    """PUT - full update"""
    return {
        "action": "update",
        "item_id": id,
        "item": {"name": name, "price": price}
    }


@app.patch("/items/{id:int}")
async def patch_item(id: int, req):
    """PATCH - partial update"""
    body = req.json()
    return {
        "action": "patch",
        "item_id": id,
        "updates": body
    }


@app.delete("/items/{id:int}")
async def delete_item(id: int):
    """DELETE"""
    return {"action": "delete", "item_id": id}


# ============================================================================
# 17. RESPONSE TYPES
# ============================================================================

@app.get("/html-page")
async def html_page():
    """HTML response"""
    return HTMLResponse("""
        <!DOCTYPE html>
        <html>
        <head><title>quasar</title></head>
        <body>
            <h1>🔥 quasar framework</h1>
            <p>High-performance ASGI</p>
        </body>
        </html>
    """)


@app.get("/redirect-demo")
async def redirect():
    """Redirect response"""
    return RedirectResponse("/", status=302)


@app.get("/text-response")
async def text():
    """Plain text response"""
    return TextResponse("This is plain text")


@app.get("/tuple-response")
async def tuple_response():
    """Tuple response: (status, headers, body)"""
    return 200, {"X-Custom": "Header"}, {"ok": True}


# ============================================================================
# 18. WEBSOCKET EXAMPLE
# ============================================================================

@app.websocket("/ws")
async def websocket_handler(data):
    """
    WebSocket echo server.
    
    Try: wscat -c ws://localhost:8000/ws
    """
    return f"Echo: {data}"


# ============================================================================
# 19. ERROR HANDLING (Dev mode shows detailed errors)
# ============================================================================

@app.get("/error")
async def trigger_error():
    """Trigger an error to see dev mode error handling"""
    raise ValueError("This is a test error - check the detailed traceback in dev mode!")


@app.get("/404-demo")
async def not_found():
    """Return 404"""
    return Response(b"Not Found", status=404)


# ============================================================================
# 20. NATIVE EXTENSION DEMO (Commented - requires GCC)
# ============================================================================

# Uncomment if you have GCC installed:
"""
@native.c('''
int fibonacci(int n) {
    if (n <= 1) return n;
    return fibonacci(n-1) + fibonacci(n-2);
}
''')
def fibonacci(n):
    # Fallback Python implementation
    if n <= 1:
        return n
    return fibonacci(n-1) + fibonacci(n-2)

@app.get("/native-fib/{n:int}")
async def native_fibonacci(n: int):
    result = fibonacci(min(n, 30))  # Limit to prevent long computation
    return {"n": n, "result": result, "native": True}
"""


# ============================================================================
# 21. COMPILATION INFO
# ============================================================================

@app.get("/compilation-info")
async def compilation_info():
    """Show compilation information"""
    return {
        "compiled": app._compiled,
        "frozen": app._frozen,
        "routes": len(app._routes),
        "mode": app.mode_config.mode.value,
        "debug": app.mode_config.debug,
        "validation_enabled": app.mode_config.validate_schemas,
    }


# ============================================================================
# RUN APPLICATION
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("🔥 SATANIC - Complete Feature Demonstration")
    print("="*70)
    print("\nThis example demonstrates ALL quasar features:")
    print("  ✓ Compiled routing with DFA")
    print("  ✓ Execution graphs (middleware replacement)")
    print("  ✓ Predicate-based routing")
    print("  ✓ Schema generation and validation")
    print("  ✓ Request pipeline phases")
    print("  ✓ Concurrency models (async/thread/process)")
    print("  ✓ Protocol support (HTTP/1.1, HTTP/2, WebSocket)")
    print("  ✓ Dev vs Production modes")
    print("  ✓ Type-safe parameter injection")
    print("  ✓ Arena memory management")
    print("  ✓ Lifecycle hooks")
    print("\n" + "="*70)
    print("\nTry these endpoints:")
    print("  GET  http://localhost:8000/")
    print("  GET  http://localhost:8000/users/123")
    print("  GET  http://localhost:8000/search?q=test&limit=5")
    print("  GET  http://localhost:8000/protected/data")
    print("       (add header: Authorization: Bearer mytoken)")
    print("  POST http://localhost:8000/users")
    print("       (body: {\"name\": \"Alice\", \"email\": \"a@b.com\"})")
    print("  GET  http://localhost:8000/admin/dashboard")
    print("       (add header: X-Role: admin)")
    print("  GET  http://localhost:8000/arena-stats")
    print("  GET  http://localhost:8000/compilation-info")
    print("  GET  http://localhost:8000/error (see dev mode error page)")
    print("\n" + "="*70 + "\n")
    
    # Run the app
    app.run(host="127.0.0.1", port=8000)
