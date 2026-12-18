# Quasar

An unopinionated, high-performance backend framework... in theory

note: Quasar is not intended to be used in production, it is HIGHLY unstable at the moment as is mostly an experiment for now

## Philosophy

- After startup, **no user-defined structure is mutated**
- The execution plan is **compiled at startup** into an immutable graph
- Request handling follows **explicit, predictable paths**
- Critical paths are implemented in **C for zero-overhead parsing**
- Memory is managed with **arena allocators** - destroyed wholesale per request

## Key Features

### C-Class Performance
- Zero-copy HTTP parsing in C
- Arena allocators for per-request memory
- Compiled DFA routing with O(path_length) matching
- Hot paths bypass Python entirely

### Compiled Execution Plans
- Routes compile into immutable execution graphs
- Automatic node deduplication
- Schema generation from type hints
- Pipeline compilation

### Explicit Control
- No hidden middleware
- Execution graphs replace middleware stacks
- Explicit concurrency models
- Predictable request phases

### Protocol Agnostic
- HTTP/1.1 ✓
- HTTP/2 ✓
- WebSocket ✓
- Custom protocols supported

### Type Safe
- Automatic schema generation
- Type-safe parameter injection
- Compile-time validation (dev mode)
- Runtime validation (optional)

## Installation

### Requirements
- Python 3.8+
- Cython
- C compiler (GCC/Clang)

```bash
python setup.py install # run as root or with sudo
```

## Quick Start

```python
from Quasar import App

app = App()

@app.get("/")
async def index():
    return "hello from Quasar"

@app.get("/users/{id:int}")
async def get_user(id: int):
    return {"user_id": id}

if __name__ == "__main__":
    app.run()
```

## Core Concepts

### 1. Execution Graphs

**Replace middleware with explicit DAGs:**

```python
from Quasar import App, Node

async def authenticate(req, ctx):
    if not req.get_header('authorization'):
        return 401, b"Unauthorized"
    ctx.user = "alice"

async def rate_limit(req, ctx):
    # Check rate limit
    ctx.rate_remaining = 100

async def handler(req, ctx):
    return {"user": ctx.user}

# Build graph with >> operator
auth = Node(authenticate)
rate = Node(rate_limit)
handle = Node(handler)

app.route("/api", graph=auth >> rate >> handle)
```

**Benefits:**
- Explicit execution order
- Shared nodes automatically deduplicated
- Compiled at startup, no runtime lookup
- Short-circuit on response

### 2. Compiled Routing

**DFA-based routing with type conversion:**

```python
@app.get("/users/{id:int}/posts/{post_id:int}")
async def get_post(id: int, post_id: int):
    return {"user_id": id, "post_id": post_id}
```

Supported types:
- `{id:int}` - Integer
- `{id:float}` - Float
- `{id:str}` - String (default)
- `{path:path}` - Catch-all

### 3. Predicate Routing

**Boolean expression trees compiled into routing automaton:**

```python
from Quasar.routing import Path, Method, Header, Query

app.route(
    when=Path("/admin") & Method("GET") & Header("x-role", "admin"),
    handle=admin_handler
)

app.route(
    when=Path("/api") & Query("version", "2"),
    handle=api_v2_handler
)
```

Predicates:
- `Path(pattern)` - Match path
- `Method(method)` - Match HTTP method
- `Header(name, value)` - Match header
- `Query(name, value)` - Match query param
- `Host(pattern)` - Match host
- `Custom(func)` - Custom predicate

Operators: `&` (AND), `|` (OR), `~` (NOT)

### 4. Schema Generation

**Automatic schema generation from type hints:**

```python
@app.post("/users")
async def create_user(name: str, email: str, age: int = None):
    # Schema generated at compile time
    # JSON validated before handler is called
    return {"created": True, "user": {"name": name, "email": email}}
```

**Or use dataclasses:**

```python
from dataclasses import dataclass

@dataclass
class User:
    name: str
    email: str
    age: int = None

schema = Schema.from_dataclass(User)
```

### 5. Request Pipeline

**Explicit request processing phases:**

```python
from Quasar import Phase

@app.phase("decode")
async def custom_decode(buf):
    # Custom HTTP parsing
    pass

@app.phase("execute")
async def track_request(req, ctx):
    # Track every request
    ctx.tracked = True
```

Phases:
1. **RECEIVE** - Receive bytes
2. **DECODE** - Parse HTTP
3. **ROUTE** - Match route
4. **EXECUTE** - Run graph
5. **ENCODE** - Serialize response
6. **SEND** - Send bytes

### 6. Concurrency Models

**Explicit execution strategies:**

```python
from Quasar import cpu_bound, io_bound, inline

@app.get("/async")
@io_bound
async def async_handler():
    await asyncio.sleep(1)
    return {"type": "async"}

@app.get("/cpu")
@cpu_bound
def cpu_handler():
    # Runs in thread pool
    result = sum(i*i for i in range(1000000))
    return {"result": result}

@app.get("/fast")
@inline
def fast_handler():
    # No concurrency overhead
    return {"fast": True}
```

Configure globally:

```python
app.model(
    io="async",        # Async I/O
    cpu="thread",  # Thread pool for CPU
    native="inline"    # Native inline
)
```

### 7. Request Context

**Arena-backed per-request storage:**

```python
@app.get("/demo")
async def demo(req, ctx):
    # Store data in arena
    ctx.user = "alice"
    ctx.timestamp = time.time()
    
    # Access arena stats
    stats = ctx.stats
    
    # Context destroyed after response
    return {"user": ctx.user}
```

### 8. Dev vs Production Modes

**Different behavior in dev and prod:**

```python
app = App(mode="dev")  # Development mode
app = App(mode="prod") # Production mode
```

| Feature | Dev Mode | Prod Mode |
|---------|----------|-----------|
| Auto-reload | ✓ | ✗ |
| Tracebacks | Detailed HTML | Generic error |
| Validation | Runtime checks | Compile-time only |
| Debug logs | Verbose | Minimal |

**Run the app:**

```python
app.run()  # Uses mode configuration
```

Dev mode automatically enables reload, prod mode uses workers.

### 9. Protocol Support

**Pluggable protocol handlers:**

```python
# HTTP/1.1 and HTTP/2 handled automatically

@app.websocket("/ws")
async def ws_handler(data):
    return f"Echo: {data}"
```

### 10. Native Extensions

**Critical paths can bypass Python:**

this one still has issues

```python
from Quasar import native

@native.c("""
int fast_add(int a, int b) {
    return a + b;
}
""")
def fast_add(a, b):
    # Fallback implementation
    return a + b
```

## Advanced Patterns

### Complex Graph Composition

```python
# Shared base graph
metrics = Node(collect_metrics)
security = Node(security_check)
base = metrics >> security

# Extend for different routes
public = base >> audit
private = base >> authenticate >> rate_limit >> audit
admin = base >> authenticate >> validate_admin >> audit

@app.get("/public", graph=public)
async def public_api():
    return {"access": "public"}

@app.get("/private", graph=private)
async def private_api(ctx):
    return {"user": ctx.user}
```

### Custom Schema Validation

```python
from Quasar import Schema, Field, ValidationError

def validate_email(data):
    if '@' not in data['email']:
        raise ValidationError("Invalid email")

schema = Schema(
    fields={
        'email': Field('email', str, required=True),
        'age': Field('age', int, required=False, default=18)
    }
)

schema.validate({"email": "user@example.com"})
```

### Lifecycle Hooks

```python
@app.on_startup
async def startup():
    # Initialize database pool, etc.
    pass

@app.on_shutdown
async def shutdown():
    # Cleanup resources
    pass
```

## Performance

Quasar is designed for:

- **Predictable latency** - No runtime indirection after compilation.. again, in theory
- **Memory efficiency** - Arena allocators, zero-copy parsing
- **CPU efficiency** - Hot paths in C, compiled graphs
- **Scalability** - Immutable plans, no global state

### Benchmarks

this is on an Intel i7 2600k at 3.80 GHz, base CPU usage was averaging 4% before the test and 25% during the test, this was using the full_example.py file

```
╰─❯ wrk -t4 -c100 -d30s http://localhost:8000/health
Running 30s test @ http://localhost:8000/health
  4 threads and 100 connections
  Thread Stats   Avg      Stdev     Max   +/- Stdev
    Latency    72.37ms   44.87ms 290.63ms   69.03%
    Req/Sec   359.05     58.77   570.00     66.42%
  42911 requests in 30.02s, 5.81MB read
Requests/sec:   1429.25
Transfer/sec:    198.20KB
```

it was outperformed by flask...

```
╰─❯ wrk -t4 -c100 -d30s http://localhost:8000/health
Running 30s test @ http://localhost:8000/health
  4 threads and 100 connections
  Thread Stats   Avg      Stdev     Max   +/- Stdev
    Latency    59.30ms    1.46ms  78.30ms   90.38%
    Req/Sec   422.67     38.03   505.00     65.50%
  50520 requests in 30.03s, 7.81MB read
Requests/sec:   1682.21
Transfer/sec:    266.13KB
```

## What Quasar Does NOT Do

- Dependency injection containers
- Global request objects
- Plugin ecosystems
- Implicit background tasks
- Runtime mutation after compilation
- Magic or hidden behavior

## Examples

### Minimal

```python
from Quasar import App

app = App()

@app.get("/")
async def index():
    return "hello"
```

### With Everything

See `examples/full_example.py` for comprehensive demonstration of all features.

### Advanced Patterns

See `examples/advanced_example.py` for:
- Complex graph composition
- Multi-auth strategies
- CPU-intensive operations
- Batch operations

## Architecture

```
┌─────────────────────────────────────┐
│      Internal Serve                 │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│         Quasar App                  │
│                                      │
│  ┌────────────────────────────┐     │
│  │  Compiled Router (C DFA)    │     │
│  └────────────┬───────────────┘     │
│               │                      │
│  ┌────────────▼───────────────┐     │
│  │   Execution Graph           │     │
│  │  (Flattened, Deduplicated)  │     │
│  └────────────┬───────────────┘     │
│               │                      │
│  ┌────────────▼───────────────┐     │
│  │  Request (Zero-Copy)        │     │
│  │  Context (Arena)            │     │
│  └────────────┬───────────────┘     │
│               │                      │
│  ┌────────────▼───────────────┐     │
│  │      Handler                │     │
│  └────────────┬───────────────┘     │
│               │                      │
│  ┌────────────▼───────────────┐     │
│  │  Response (Immutable)       │     │
│  └─────────────────────────────┘     │
└─────────────────────────────────────┘
```

## Deployment

### Docker

```dockerfile
FROM python:3.11-slim
RUN apt-get update && apt-get install -y build-essential
WORKDIR /app
COPY . .
RUN pip install -e ".[orjson]"
CMD ["quasar", "myapp:app", "--host", "0.0.0.0"]
```

## Contributing

Contributions welcome! Areas of interest:

- [ ] HTTP/3 support
- [ ] Streaming responses
- [ ] Additional native extensions
- [ ] Performance benchmarks
- [ ] More protocol handlers

## License

GPL 3.0

