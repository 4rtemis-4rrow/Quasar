# quasar - Complete Build and Usage Guide

## Directory Structure

```
quasar/
├── README.md                 # Main documentation
├── BUILD_GUIDE.md           # This file
├── setup.py                 # Build configuration
├── pyproject.toml           # Project metadata
│
├── quasar/                 # Main package
│   ├── __init__.py          # Package exports
│   ├── app.py               # Main App class (ASGI)
│   ├── request.py           # Request object
│   ├── response.py          # Response objects
│   ├── context.py           # Request context
│   ├── graph.py             # Execution graphs
│   ├── routing.py           # Predicate routing
│   ├── native.py            # Native extensions
│   │
│   ├── _core.pyx            # Cython implementation
│   ├── _core.pxd            # Cython declarations
│   │
│   ├── _arena.h             # Arena allocator header
│   ├── _arena.c             # Arena allocator implementation
│   ├── _router.h            # DFA router header
│   ├── _router.c            # DFA router implementation
│   ├── _http.h              # HTTP parser header
│   ├── _http.c              # HTTP parser implementation
│   │
│   └── py.typed             # PEP 561 marker
│
├── examples/
│   └── full_example.py      # Comprehensive example
│
└── tests/
    └── test_basic.py        # Basic tests
```

## Prerequisites

### System Requirements

1. **Python 3.8+**
```bash
python --version  # Should be 3.8 or higher
```

2. **C Compiler** (GCC or Clang)
```bash
# On Ubuntu/Debian
sudo apt-get install build-essential

# On macOS (Xcode Command Line Tools)
xcode-select --install

# On Windows
# Install Microsoft Visual C++ Build Tools
```

3. **Cython**
```bash
pip install cython
```

### Optional Dependencies

```bash
# For faster JSON (recommended)
pip install orjson

# For development
pip install pytest pytest-asyncio httpx uvicorn
```

## Building quasar

### Method 1: Development Install (Recommended)

```bash
# Clone or create the project directory
cd quasar/

# Install in development mode
pip install -e .

# Or with all extras
pip install -e ".[orjson,dev]"
```

This compiles the C extensions and installs the package in editable mode.

### Method 2: Production Build

```bash
# Build wheel
python setup.py bdist_wheel

# Install wheel
pip install dist/quasar-0.1.0-*.whl
```

### Verify Installation

```python
python -c "import quasar; print(quasar.__version__)"
# Should print: 0.1.0

python -c "from quasar._core import CArena, CRouter; print('C extensions loaded')"
# Should print: C extensions loaded
```

## Running the Examples

### Basic Example

```python
# Create file: simple.py
from quasar import App

app = App()

@app.get("/")
async def index():
    return "hello"

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

Run it:
```bash
python simple.py
```

Visit: http://localhost:8000/

### Full Example

```bash
cd examples/
python full_example.py
```

This demonstrates ALL features:
- Path routing with types
- Execution graphs
- Predicate routing
- Context usage
- Multiple HTTP methods
- JSON handling
- And more!

### Test Endpoints

```bash
# Basic routes
curl http://localhost:8000/
curl http://localhost:8000/json
curl http://localhost:8000/html

# Path parameters
curl http://localhost:8000/users/123
curl http://localhost:8000/posts/1/comments/5

# Query parameters
curl "http://localhost:8000/search?q=test&limit=5"

# Request info
curl http://localhost:8000/request-info

# Protected route (requires auth header)
curl -H "Authorization: Bearer mytoken" http://localhost:8000/protected

# POST with JSON
curl -X POST http://localhost:8000/users \
  -H "Content-Type: application/json" \
  -d '{"name": "Alice", "email": "alice@example.com", "age": 30}'

# PUT
curl -X PUT http://localhost:8000/items/123 \
  -H "Content-Type: application/json" \
  -d '{"name": "Widget", "price": 19.99}'

# DELETE
curl -X DELETE http://localhost:8000/items/123

# Arena stats
curl http://localhost:8000/arena-stats

# Health check
curl http://localhost:8000/health
```

## Running Tests

```bash
# Install test dependencies
pip install pytest pytest-asyncio httpx

# Run tests
pytest tests/ -v

# Run with coverage
pip install pytest-cov
pytest tests/ --cov=quasar --cov-report=html
```

## Performance Testing

### Basic Benchmark

```python
# benchmark.py
from quasar import App
import asyncio
import time

app = App()

@app.get("/")
async def index():
    return b"OK"

app.compile()

async def bench():
    # Simulate requests
    start = time.time()
    iterations = 100_000
    
    for _ in range(iterations):
        # Simulate minimal request
        scope = {
            'type': 'http',
            'method': 'GET',
            'path': '/',
            'headers': [],
        }
        
        async def receive():
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        
        responses = []
        async def send(msg):
            responses.append(msg)
        
        await app(scope, receive, send)
    
    elapsed = time.time() - start
    rps = iterations / elapsed
    
    print(f"Requests: {iterations}")
    print(f"Time: {elapsed:.2f}s")
    print(f"RPS: {rps:,.0f}")

if __name__ == "__main__":
    asyncio.run(bench())
```

### Load Testing with wrk

```bash
# Install wrk
# Ubuntu: sudo apt-get install wrk
# macOS: brew install wrk

# Start server
python examples/full_example.py &

# Run load test
wrk -t4 -c100 -d30s http://localhost:8000/health
```

## Common Issues

### Issue: "fatal error: Python.h: No such file or directory"

**Solution**: Install Python development headers
```bash
# Ubuntu/Debian
sudo apt-get install python3-dev

# macOS (usually included)
# Windows: Reinstall Python with dev tools
```

### Issue: "gcc: command not found"

**Solution**: Install C compiler (see Prerequisites)

### Issue: Cython compilation fails

**Solution**: 
```bash
pip install --upgrade cython
pip install --upgrade setuptools wheel
```

### Issue: Import error for _core

**Solution**: Rebuild extensions
```bash
pip uninstall quasar
pip install -e . --no-cache-dir
```

## Development Workflow

### Making Changes to C Code

```bash
# Edit _arena.c, _router.c, or _http.c

# Rebuild
pip install -e . --no-cache-dir

# Test
python -c "from quasar._core import CArena; a = CArena(); print(a.stats())"
```

### Making Changes to Cython Code

```bash
# Edit _core.pyx

# Rebuild
pip install -e . --no-cache-dir

# Test
python -c "from quasar._core import CRequest; print('OK')"
```

### Making Changes to Python Code

```bash
# Edit Python files (app.py, request.py, etc.)
# No rebuild needed - changes take effect immediately in dev mode

# Test
python examples/full_example.py
```

## Production Deployment

### With uvicorn

```bash
# Single worker
uvicorn examples.full_example:app --host 0.0.0.0 --port 8000

# Multiple workers
uvicorn examples.full_example:app --host 0.0.0.0 --port 8000 --workers 4

# With auto-reload (dev only)
uvicorn examples.full_example:app --reload
```

### With gunicorn

```bash
pip install gunicorn uvicorn

gunicorn examples.full_example:app \
  -w 4 \
  -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000
```

### With hypercorn

```bash
pip install hypercorn

hypercorn examples.full_example:app --bind 0.0.0.0:8000
```

## Docker Deployment

```dockerfile
FROM python:3.11-slim

# Install build dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy source
COPY . .

# Install
RUN pip install --no-cache-dir -e ".[orjson]"

# Run
CMD ["uvicorn", "examples.full_example:app", "--host", "0.0.0.0", "--port", "8000"]
```

Build and run:
```bash
docker build -t quasar-app .
docker run -p 8000:8000 quasar-app
```

## Next Steps

1. Read the [README.md](README.md) for architectural details
2. Explore [examples/full_example.py](examples/full_example.py) for all features
3. Run tests: `pytest tests/ -v`
4. Build your first quasar app!

## Support

For issues, questions, or contributions:
- GitHub Issues: [your-repo-url]
- Documentation: [your-docs-url]

---

**Remember**: quasar assumes competence. It gives you power and speed, not guardrails.
