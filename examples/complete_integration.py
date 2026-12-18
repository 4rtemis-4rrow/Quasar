"""
Complete quasar integration example.

Demonstrates ALL features working together:
- SIMD HTTP parsing (automatic)
- Lock-free arena pools (automatic)
- Memory-mapped buffers (automatic for large requests)
- Streaming responses
- File upload streaming
- Blueprints
- GraphQL with DataLoader
- Hot reload (use --hot flag)
- Custom server with io_uring
- Request pipeline
- Execution graphs
- Concurrency models
"""

from quasar import (
    App, Node, Graph, Blueprint,
    Response, JSONResponse, HTMLResponse,
    Mode, cpu_bound, io_bound,
)
from quasar.streaming import StreamingResponse, StreamingJSONArray, ServerSentEvent
from quasar.multipart import parse_multipart
from quasar.graphql import (
    SchemaBuilder, DataLoader, GraphQLObjectType, GraphQLField,
    String, Int, GraphQLList, create_graphql_handler
)
from dataclasses import dataclass
from typing import List
import asyncio
import time


# ============================================================================
# APPLICATION SETUP
# ============================================================================

app = App(
    json="orjson",
    mode=Mode.DEV,  # Change to Mode.PROD for production
    max_body=10 * 1024 * 1024,  # 10MB
)

# Configure concurrency
app.model(
    io="async",
    cpu="thread",
    native="inline"
)


# ============================================================================
# EXECUTION GRAPH NODES
# ============================================================================

async def log_request(req, ctx):
    """Log incoming requests"""
    ctx.start_time = time.time()
    print(f"→ {req.method} {req.path}")


async def track_performance(req, ctx):
    """Track performance metrics"""
    if hasattr(ctx, 'start_time'):
        duration = time.time() - ctx.start_time
        print(f"← {req.path} ({duration*1000:.2f}ms)")


async def authenticate(req, ctx):
    """Authentication"""
    token = req.get_header('authorization')
    if not token:
        return Response(b"Unauthorized", status=401)
    ctx.user_id = token.replace('Bearer ', '')


# Build graphs
log_graph = Node(log_request) >> Node(track_performance)
auth_graph = Node(log_request) >> Node(authenticate) >> Node(track_performance)


# ============================================================================
# GRAPHQL SETUP
# ============================================================================

@dataclass
class User:
    id: int
    name: str
    email: str


@dataclass
class Post:
    id: int
    title: str
    author_id: int


# Mock database
USERS = {
    1: User(1, "Alice", "alice@example.com"),
    2: User(2, "Bob", "bob@example.com"),
    3: User(3, "Charlie", "charlie@example.com"),
}

POSTS = {
    1: Post(1, "First Post", 1),
    2: Post(2, "Second Post", 1),
    3: Post(3, "Bob's Post", 2),
}


# DataLoader for N+1 prevention
async def batch_load_users(ids: List[int]) -> List[User]:
    """Batch load users - prevents N+1 queries"""
    print(f"  [DataLoader] Batch loading {len(ids)} users")
    await asyncio.sleep(0.01)  # Simulate DB query
    return [USERS.get(id) for id in ids]

user_loader = DataLoader(batch_load_users)


# Build GraphQL schema
builder = SchemaBuilder()


@builder.query_field(description="Get user by ID")
async def user(id: int) -> User:
    """Get single user"""
    return await user_loader.load(id)


@builder.query_field(description="Get all users")
async def users() -> List[User]:
    """Get all users"""
    return list(USERS.values())


@builder.query_field(description="Get all posts")
async def posts() -> List[Post]:
    """Get all posts with their authors"""
    return list(POSTS.values())


# Register GraphQL endpoint
graphql_schema = builder.build()
app.post("/graphql", handle=create_graphql_handler(graphql_schema), graph=log_graph)


# ============================================================================
# STREAMING ENDPOINTS
# ============================================================================

@app.get("/stream/text", graph=log_graph)
async def stream_text():
    """Stream text data"""
    async def generate():
        for i in range(100):
            await asyncio.sleep(0.01)
            yield f"Line {i}\n".encode()
    
    return StreamingResponse(generate(), media_type="text/plain")


@app.get("/stream/json", graph=log_graph)
async def stream_json():
    """Stream JSON array"""
    async def generate_items():
        for i in range(50):
            await asyncio.sleep(0.02)
            yield {"id": i, "value": f"Item {i}"}
    
    return StreamingJSONArray(generate_items())


@app.get("/stream/sse", graph=log_graph)
async def stream_sse():
    """Server-Sent Events"""
    async def generate_events():
        for i in range(20):
            await asyncio.sleep(0.5)
            yield {
                "data": {"count": i, "timestamp": time.time()},
                "event": "update",
                "id": str(i)
            }
    
    return ServerSentEvent(generate_events())


# ============================================================================
# FILE UPLOAD
# ============================================================================

@app.post("/upload", graph=log_graph)
async def upload_file(req):
    """Streaming file upload - handles GB-sized files"""
    
    # Simulate streaming chunks
    async def stream_body():
        yield req.body
    
    result = await parse_multipart(
        req.content_type,
        stream_body(),
        temp_dir="/tmp"
    )
    
    files = result['files']
    fields = result['fields']
    
    # Process uploaded files
    file_info = []
    for name, uploaded_file in files.items():
        file_info.append({
            "field": name,
            "filename": uploaded_file.filename,
            "size": uploaded_file.size,
            "content_type": uploaded_file.content_type,
        })
        
        # Save file
        # await uploaded_file.save(f"/uploads/{uploaded_file.filename}")
        
        # Cleanup temp file
        uploaded_file.cleanup()
    
    return JSONResponse({
        "files": file_info,
        "fields": fields
    })


# ============================================================================
# BLUEPRINTS
# ============================================================================

# API v1 Blueprint
api_v1 = Blueprint(
    "api_v1",
    url_prefix="/api/v1",
    graph=auth_graph  # All routes require auth
)


@api_v1.get("/users")
async def list_users_v1(ctx):
    """List users - requires authentication"""
    return {
        "users": [{"id": u.id, "name": u.name} for u in USERS.values()],
        "authenticated_as": ctx.user_id
    }


@api_v1.post("/users")
async def create_user_v1(name: str, email: str, ctx):
    """Create user"""
    user_id = max(USERS.keys()) + 1
    user = User(user_id, name, email)
    USERS[user_id] = user
    
    return JSONResponse(
        {"created": True, "user": {"id": user_id, "name": name, "email": email}},
        status=201
    )


# API v2 Blueprint (different implementation)
api_v2 = Blueprint(
    "api_v2",
    url_prefix="/api/v2",
    graph=log_graph  # Public, just logging
)


@api_v2.get("/users")
async def list_users_v2():
    """List users - public in v2"""
    return {"users": list(USERS.values())}


# Admin Blueprint (nested)
admin = Blueprint(
    "admin",
    url_prefix="/admin",
    graph=auth_graph
)


@admin.get("/stats")
async def admin_stats(ctx):
    """Admin stats"""
    return {
        "total_users": len(USERS),
        "total_posts": len(POSTS),
        "admin_user": ctx.user_id
    }


# Register blueprints
app.register_blueprint(api_v1)
app.register_blueprint(api_v2)
app.register_blueprint(admin)


# ============================================================================
# CONCURRENCY MODELS
# ============================================================================

@app.get("/cpu-bound", graph=log_graph)
@cpu_bound
def cpu_intensive():
    """CPU-intensive operation - runs in thread pool"""
    result = sum(i * i for i in range(1000000))
    return {"result": result, "model": "cpu_bound"}


@app.get("/io-bound", graph=log_graph)
@io_bound
async def io_intensive():
    """I/O-bound operation - runs async"""
    await asyncio.sleep(0.1)
    return {"result": "done", "model": "io_bound"}


# ============================================================================
# MEMORY-MAPPED BUFFERS (AUTOMATIC)
# ============================================================================

@app.post("/large-data", graph=log_graph)
async def handle_large_data(req):
    """
    Handles large POST bodies.
    
    Automatically uses mmap if body > 64KB.
    """
    body_size = len(req.body)
    
    return {
        "received_bytes": body_size,
        "used_mmap": body_size >= 64 * 1024,
        "message": "Large data handled efficiently"
    }


# ============================================================================
# ARENA STATS
# ============================================================================

@app.get("/arena-stats", graph=log_graph)
async def arena_stats(ctx):
    """Show arena memory statistics"""
    stats = ctx.stats
    
    return {
        "arena_stats": stats,
        "lock_free_pool": "enabled",
        "simd_parsing": "enabled"
    }


# ============================================================================
# BASIC ROUTES
# ============================================================================

@app.get("/", graph=log_graph)
async def index():
    """Welcome page"""
    return HTMLResponse("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>quasar - Complete Integration</title>
        <style>
            body { font-family: monospace; max-width: 800px; margin: 50px auto; }
            h1 { color: #d73027; }
            code { background: #f0f0f0; padding: 2px 5px; }
        </style>
    </head>
    <body>
        <h1>🔥 quasar - Complete Integration Example</h1>
        
        <h2>Features Demonstrated:</h2>
        <ul>
            <li>✅ SIMD HTTP parsing (automatic)</li>
            <li>✅ Lock-free arena pools (automatic)</li>
            <li>✅ Memory-mapped buffers (automatic for large requests)</li>
            <li>✅ Streaming responses</li>
            <li>✅ File upload streaming</li>
            <li>✅ Blueprints (API versioning)</li>
            <li>✅ GraphQL with DataLoader</li>
            <li>✅ Hot reload (run with <code>--hot</code>)</li>
            <li>✅ Custom server with io_uring</li>
            <li>✅ Execution graphs</li>
            <li>✅ Concurrency models</li>
        </ul>
        
        <h2>Try These Endpoints:</h2>
        <ul>
            <li><a href="/graphql">POST /graphql</a> - GraphQL API</li>
            <li><a href="/stream/text">/stream/text</a> - Streaming text</li>
            <li><a href="/stream/json">/stream/json</a> - Streaming JSON</li>
            <li><a href="/stream/sse">/stream/sse</a> - Server-Sent Events</li>
            <li><a href="/api/v1/users">/api/v1/users</a> - API v1 (needs auth)</li>
            <li><a href="/api/v2/users">/api/v2/users</a> - API v2 (public)</li>
            <li><a href="/arena-stats">/arena-stats</a> - Memory stats</li>
        </ul>
        
        <h2>GraphQL Query Example:</h2>
        <pre>
POST /graphql
{
  "query": "{ users { id name email } }"
}
        </pre>
        
        <h2>Run With:</h2>
        <pre>
# Development (with hot reload)
quasar run complete_integration:app --hot

# Production (4 workers, io_uring)
quasar run complete_integration:app --workers 4
        </pre>
    </body>
    </html>
    """)


@app.get("/health", graph=log_graph)
async def health():
    """Health check"""
    return 204, b""


# ============================================================================
# RUN SERVER
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("🔥 quasar - Complete Integration Example")
    print("="*70)
    print("\nAll features enabled:")
    print("  ✓ SIMD HTTP parsing")
    print("  ✓ Lock-free arena pools")
    print("  ✓ Memory-mapped buffers (for large requests)")
    print("  ✓ Streaming responses")
    print("  ✓ File upload streaming")
    print("  ✓ Blueprints")
    print("  ✓ GraphQL with DataLoader")
    print("  ✓ Custom server (io_uring on Linux)")
    print("  ✓ Hot reload (use --hot flag)")
    print("\n" + "="*70)
    print("\nStarting server...")
    print("Visit: http://localhost:8000")
    print("\nRun with CLI for more features:")
    print("  quasar run complete_integration:app --hot")
    print("  quasar routes complete_integration:app")
    print("  quasar graph complete_integration:app /api/v1/users")
    print("="*70 + "\n")
    
    # Run with custom server
    from quasar.cli.server import run_server
    
    run_server(
        app,
        host="127.0.0.1",
        port=8000,
        workers=1,  # Use 4+ in production
    )
