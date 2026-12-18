# quasar — Architecture

This document explains in detail how quasar works internally: the compilation model, the C/Cython native layer, the request lifecycle from socket to response, and every major subsystem.

```
┌─────────────────────────────────────────────────────────────────────┐
│                            Python layer                             │
│                                                                     │
│  App ──► Pipeline ──► CRequest.parse ──► Router.match               │
│   │         │              │                   │                    │
│   │         │              │                   ▼                    │
│   │         │              │            Route (graph | handler)     │
│   │         │              │                   │                    │
│   │         ▼              ▼                   ▼                    │
│   │     Phases:      SIMD HTTP parser     Execution Graph (DAG)     │
│   │     RECEIVE→SEND   (C, SSE4.2)        parallel level execution  │
│   │                                                                 │
│   └─► Hooks, DI container, Concurrency Executor, Mode validator    │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│                          Cython layer (_core.pyx)                   │
│   CArena  CRouter  CRequest  FastDict  HTTPRequestParser            │
├─────────────────────────────────────────────────────────────────────┤
│                            C layer                                  │
│   _arena.c   _router.c   _http.c   _simd/{_http_simd,_cpuinfo}.c    │
├─────────────────────────────────────────────────────────────────────┤
│                  Native server (_server.pyx + _server_impl.c)       │
│            epoll event loops · worker threads · connection pool     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 1. Core philosophy: servers as compiled programs

quasar treats a web application like a compiler treats a program. There are two distinct periods:

**Build time (startup)** — `App.compile()` runs once. It:

1. Assigns each registered route a numeric `route_id`.
2. Inserts every route pattern into the C DFA router (`CRouter.add_route`).
3. Generates a request `Schema` from each handler's type hints (`Schema.from_function`).
4. Compiles each route's execution `Graph` into a level-based parallel plan.
5. Wraps each handler with its concurrency model (`HandlerExecutor.wrap`) producing a uniform `compiled_handler`.
6. Compiles the DFA router (`router_compile`).
7. **Code-generates the request pipeline**: `Pipeline.compile()` builds Python source text for a single `execute_pipeline(scope, receive, send, app)` function with all registered phase handlers inlined, then `exec()`s it. The result is one flat async function per app — no per-request dispatch through phase lists.
8. Freezes the app: `self._compiled = True; self._frozen = True`. Any later mutation (adding routes, modifying the pipeline or a graph) raises `RuntimeError`.

**Run time** — after compilation, *no user-defined structure is ever mutated*. Every request walks one precomputed path:

```
socket → epoll worker → receive body → build HTTP bytes → CRequest.parse (SIMD)
       → router DFA match → predicate check → graph/handler execution
       → normalize_response → serialized send
```

`App.__call__(scope, receive, send)` is the ASGI entry point. It lazily compiles on first call (useful under ASGI servers like uvicorn) and asserts the frozen state via the mode `Validator`.

## 2. The request pipeline (`pipeline.py`)

The pipeline models request processing as six explicit phases instead of a middleware stack:

| Phase    | Responsibility                                          |
|----------|---------------------------------------------------------|
| RECEIVE  | Drain ASGI `receive()` messages until `more_body` false |
| DECODE   | Reconstruct HTTP bytes, parse via `CRequest.parse`      |
| ROUTE    | DFA match → route selection                             |
| EXECUTE  | Run route graph / handler                               |
| ENCODE   | Normalize/transform response                            |
| SEND     | Emit `http.response.start` + `http.response.body`       |

Because `compile()` flattens all phases into generated source, custom phase handlers (`@app.phase("DECODE")`) become straight-line calls inside the executor rather than list iterations at request time.

One notable detail: quasar does **not** use ASGI's parsed scope directly for routing. `App._build_http_request()` re-serializes the ASGI scope (method, path, query string, raw headers) into a canonical HTTP/1.1 byte stream, and the entire request is then parsed by the C layer. This keeps exactly one battle-tested parsing path for both the ASGI-embedded mode and the native server mode.

## 3. Native layer (`_core.pyx` / `_core.pxd`)

Cython extension exposing `cdef` classes that wrap the C primitives:

### `CArena` — arena allocator wrapper

- Backed by `_arena.c`: a linked list of fixed 64 KiB blocks (`ARENA_BLOCK_SIZE`), 8-byte aligned bump-pointer allocation (`arena_alloc_aligned`).
- `alloc()` returns a `bytes` view over arena memory — no `malloc`/`free` per object.
- `reset()` walks the block list and zeroes the `used` counters, keeping the memory mapped: a per-request arena is wiped in O(blocks), not freed.
- `App` keeps a pool of up to 100 arenas (`_get_arena` / `_return_arena`): a request checks one out and returns it in a `finally` block. Steady-state request handling performs **zero heap allocations** for C-side memory.

### `CRouter` — compiled DFA router

Backed by `_router.c` (see §4).

### `CRequest` — the SIMD-parsed request

`CRequest.parse(bytes)` calls `http_parse_request()` (which dispatches to the SIMD parser, §5) and materializes a Python object: `method`, `path`, `query_string`, lowercase header dict, `body`, `version`, `keep_alive`. It is also the carrier for route `params` filled in after matching.

### Cython-only fast paths

- `FastDict` — case-insensitive header dict with a lowercase-key index.
- `HTTPRequestParser` — a pure-Cython byte-level HTTP parser (used as the "fast core" alternative when enabled via `use_fast_core`).
- `URLRouter`, `QueryStringParser`, `optimize_json_decode` — auxiliary fast paths.
- `app.py` imports these defensively (`HAS_FAST_CORE`); if the extension is missing, quasar falls back to `CRouter`/`CRequest` or pure Python, so the pure-Python package still runs.

## 4. Routing (`_router.c` + `routing.py`)

Routes are compiled into a **prefix DFA**:

- Each `DFANode` has a 256-slot child table (`CHILD_HASH_SIZE`) for O(1) character transitions plus one `param_child` for parameter segments.
- Patterns support typed parameters: `{id:int}`, `{price:float}`, `{rest:path}`, and UUID. Parameter types are stored on nodes (`ParamType`) and coerced during matching, so a request pays one DFA walk of **O(path length)** — no backtracking, no per-route regex attempts.
- Matches return a `RouteMatch { route_id, params[16], param_count }`; `CRouter.match()` converts it to `(route_id, params_dict)` and resolves the handler from `_route_map`.
- `router_compile()` finalizes the DFA; nodes also track `access_count` for future hot-path optimizations.

On top of the DFA, `routing.py` provides composable **predicates** (`Path`, `Method`, `Header`, `Query`, `Host`, `Scheme`, `Custom`) with boolean algebra (`&`, `|`, `~` → `AndPredicate`/`OrPredicate`/`NotPredicate`). A route's predicate is evaluated after the DFA match and before execution; failure yields `403`, a throwing predicate routes into the error path.

## 5. SIMD HTTP parsing (`_simd/`)

The HTTP parser is SIMD-accelerated with runtime CPU feature detection:

- **`_cpuinfo.c`** — CPUID-based detection of SSE2, SSE4.2, AVX2, AVX512 (with a non-x86 stub). Results are cached in a global `CPUInfo` on first use (`cpu_get_info`).
- **`_http_simd.c`** — the kernels:
  - `simd_find_crlf` — SSE4.2 `PCMPESTRI` (`_mm_cmpistri`, `_SIDD_CMP_EQUAL_ORDERED`) substring search for CRLF, 16 bytes per iteration, scalar tail.
  - `simd_lowercase` — SSE2 vectorized ASCII lowercasing (range compare `A–Z` + `+32` add), 16 bytes per iteration, scalar tail.
  - `simd_header_equals` — SSE2 16-byte compare + `PMOVMSKB` equality check.
  - `simd_http_parse_request` — the full request-line/header parser, identical semantics to the scalar parser: method/path/query extraction, version split, header splitting with SIMD CRLF search, lowercased names via `simd_lowercase`, `Connection: keep-alive` detection via `simd_header_equals`.
- **Dispatch** — `http_parse_request()` in `_http.c` delegates to `simd_http_parse_request()`; each kernel lazily calls `simd_parser_init()` and falls back to scalar code when the CPU lacks the feature or the buffer is < 16 bytes. Compile flags: `-O3 -march=native -ffast-math -msse4.2` (from `setup.py`).

Both `_core` and `_server` extensions link `_http_simd.c` and `_cpuinfo.c`, so ASGI-embedded parsing and the native server's incremental parsing share the same SIMD path.

## 6. Execution graphs (`graph.py`)

Graphs replace middleware. A `Graph` is a DAG of `Node`s:

- A `Node` wraps a handler plus `inputs` (names of upstream nodes) and `output_key` (where its return value is stored in the `Context`; defaults to the node name).
- `compile()` performs a **topological sort into levels** (`_execution_plan: List[Set[str]]`) and validates acyclicity. Independent nodes within a level run concurrently via `asyncio.gather`; levels run sequentially. Compiled graphs reject mutation.
- At execution, each node inspects its handler signature and injects `req`, `ctx`, and any upstream outputs by name — dataflow without globals.
- `Node(a) >> Node(b)` sugar, `GraphBuilder`, DOT export (including compiled level comments), and a `Middleware` adapter are provided.
- Routes may carry a graph; if it produces no response, the route's handler still runs (`result is None` fallback in `App._handle_request`).

## 7. Concurrency model (`concurrency.py`)

Explicit, per-route execution strategies rather than a global asyncio assumption:

| Model     | Behavior                                                        |
|-----------|-----------------------------------------------------------------|
| `async`   | Coroutine execution (default for async handlers)                |
| `thread`  | `loop.run_in_executor` on a shared `ThreadPoolExecutor` (10 workers) — for blocking I/O |
| `process` | `ProcessPoolExecutor` (4 workers) — for CPU-bound work          |
| `native`  | Calls `handler._native_func` (a compiled native implementation), bypassing Python |
| `inline`  | Synchronous call wrapped in async — no scheduling overhead      |

`HandlerExecutor.detect_model()` resolves the model per handler from decorators (`@cpu_bound`, `@io_bound`, `@inline`, `@native.simd(...)`), coroutine-ness, and config defaults. `HandlerExecutor.wrap()` produces a uniform async callable stored as `route.compiled_handler` at compile time — model selection happens once, not per request.

## 8. Request/response objects

- **`Request`** (`request.py`) — immutable view over `CRequest` with `__slots__`. Lazy, cached parsing of query strings; `json()` prefers `orjson`; `get_header` is case-insensitive. `params` are injected by the router after matching.
- **`Context`** (`context.py`) — per-request key/value store bound to an arena. Supports both item and attribute syntax (`ctx.user = ...` ≡ `ctx["user"]`). `reset()` clears data and resets the arena for pool reuse. `stats` exposes arena memory usage.
- **`Response`** family (`response.py`) — `Response`, `JSONResponse`, `HTMLResponse`, `TextResponse`, `RedirectResponse`. `normalize_response()` accepts `Response`, `bytes`, `str`, `dict` (→ JSON), and `tuple` forms `(status, body)` / `(status, headers, body)`, so handlers can return plain Python values.
- **`Schema`** (`schema.py`) — generated from handler type hints at compile time; used to validate and decode JSON bodies for POST/PUT/PATCH routes, and to type-coerce query parameters (raising `ValidationError` → 400).

## 9. Native server (`_server.pyx` + `_server_impl.c`)

quasar ships its own C server as an alternative to running under a generic ASGI server:

- **Event loop**: one epoll instance per worker (`epoll_create1`), listen socket registered for `EPOLLIN`; worker threads (`server_start_workers`) each `accept()` and own a set of connections. The loop is level-triggered with a 1 s timeout so shutdown flags are honored.
- **Connection pooling**: connections are preallocated/reset (`connection_reset`, `connection_pool_release`) rather than malloc'd per accept.
- **Socket tuning**: `TCP_NODELAY`, `TCP_FASTOPEN`, `TCP_DEFER_ACCEPT`, `SO_REUSEPORT`, non-blocking fds.
- **Pipelining**: incremental request parsing (`parse_request_incremental`) consumes buffered bytes with the shared (SIMD) parser; keep-alive and multiple requests per connection are supported.
- **Zero-copy paths**: `sendfile()` support for static payloads; `send_response` writes directly from buffers.
- The C event loop calls back into Python through `handle_connection_wrapper` (Cython bridge in `_server.pyx`) for the application execution phase — everything below the app (accept, read, parse, write) stays in C.

`server.py` wraps this in the `Server` class; `App.run()` calls `run_server()` which compiles the app (if not already) and starts the native server. If the extension was not built, quasar remains fully usable under any ASGI server.

## 10. Protocol layer (`protocol.py`)

`ProtocolRegistry` selects a `ProtocolHandler` per scope:

- `HTTP11Handler` — full receive/send implementation over ASGI messages.
- `HTTP2Handler`, `WebSocketHandler` — registered detection/serialization contract (WebSocket sessions are driven by `websocket.py`'s `WebSocket`/`WebSocketRoute`).

This isolates wire-protocol concerns from the pipeline; the pipeline only sees parsed requests and `Response` objects.

## 11. Modes and dev-time behavior (`mode.py`)

`ModeConfig` switches behavior between:

- **DEV** — `debug=True`, tracebacks in error responses, runtime type/schema validation, permissive mutation checks, optional hot reload (`hotreload.py`: `SimpleFileWatcher` + `HotReloader` with selective recompilation).
- **PROD** — frozen execution plan, `check_frozen` enforcement on every call, optimized paths, sanitized error responses, no reload.

`Validator.check_frozen(app)` is the runtime guard that makes the "compiled program" guarantee explicit.

## 12. Extensibility subsystems

- **Hooks (`hooks.py`)** — event bus with `HookPoint`s across app lifecycle (`APP_STARTUP`, `APP_COMPILED`), request lifecycle (`REQUEST_RECEIVED` → `REQUEST_ROUTED` → `REQUEST_VALIDATED` → `REQUEST_EXECUTED`), response, error, connection, and WebSocket events. `HookContext` supports cancellation. `@app.hooks` decorators register handlers; `App.on_startup/on_shutdown` map to lifespan hooks.
- **Dependency injection (`injection.py`)** — `DependencyContainer` resolves typed handler parameters not satisfied by path/query/req/ctx.
- **Blueprints (`blueprint.py`)** — modular route groups (`Blueprint`, `BlueprintGroup`, `create_api_blueprint`) that merge into the app before compilation.
- **Streaming (`streaming.py`)** — `StreamingResponse` (async-iterator bodies with backpressure via `BackpressureStream`), `StreamingJSONArray` (incremental JSON emission), `ServerSentEvent`, `StreamChunk`.
- **Multipart (`multipart.py`)** — streaming multipart/form parser with constant-memory `StreamingFileUpload`, `UploadedFile`, chunked field delivery.
- **GraphQL (`graphql/`)** — self-contained implementation: a hand-written query `GraphQLParser` (queries, fragments, directives, variables), a type system (`types.py`: scalars, objects, inputs, enums, interfaces, unions, lists, non-null; dataclass/enum conversion), `GraphQLSchema`/`SchemaBuilder`, a recursive `GraphQLExecutor` with `ExecutionContext`, batching via `DataLoader`/`DataLoaderRegistry`, and `create_graphql_handler` to mount it on a route.
- **CLI (`cli/`)** — project scaffolding, dev server, and tooling exposed via the `quasar` console script.

## 13. Request lifecycle (end to end)

1. **Accept/read** — native server worker accepts a connection from its epoll loop, reads into the connection's pooled buffer (or ASGI `receive()` delivers body chunks).
2. **RECEIVE phase** — body accumulated until `more_body` is false.
3. **DECODE phase** — `_build_http_request` canonicalizes ASGI scope to HTTP bytes; `CRequest.parse` runs the SIMD parser; a `Request` view is wrapped around it.
4. **ROUTE phase** — DFA walk yields `(route_id, params)`; params are typed during matching and attached to the request; `404` on miss, `405` on method mismatch, `403` on predicate failure.
5. **EXECUTE phase** — an arena is checked out; hooks fire (`REQUEST_RECEIVED`, `REQUEST_ROUTED`); the route's compiled graph runs (level-parallel), then the handler via its concurrency wrapper with DI and schema validation; errors traverse route-level then app-level `@error_handler`s, then the mode fallback.
6. **ENCODE phase** — `normalize_response` converts the result to a `Response`.
7. **SEND phase** — headers are encoded, `content-length` appended, `http.response.start`/`body` (or vectored C-side write in native mode) is emitted.
8. **Teardown** — hooks fire (`RESPONSE_SENT`), the arena is reset and returned to the pool. No per-request teardown cost beyond clearing block counters.

## 14. Build system (`setup.py`)

Two Cython/C extensions are compiled with `-O3 -march=native -ffast-math -msse4.2`:

- `quasar._core` — `_core.pyx` + `_arena.c` + `_router.c` + `_http.c` + `_simd/_http_simd.c` + `_simd/_cpuinfo.c`
- `quasar._server` — `_server.pyx` + `_server_impl.c` + the same C sources

Both link the SIMD parser so parsing behavior is identical regardless of the serving mode. Cython directives disable bounds checks, wraparound, and initialization checks on the hot paths. Everything degrades gracefully: a pure-Python (no-extension) install still serves requests, just without the C fast paths.

## 15. Design invariants (summary)

1. **Compile once, run frozen** — all routing, graphs, pipelines, schemas, and concurrency wrappers are immutable after `App.compile()`.
2. **No hidden middleware** — cross-cutting behavior is either an explicit graph node, a registered pipeline phase, or a named hook point.
3. **Zero-overhead hot paths** — parsing (SIMD), routing (DFA), and memory (arena pool) never touch Python object machinery in their inner loops.
4. **Explicit concurrency** — every handler's execution model is resolved at compile time, not guessed at request time.
5. **Wholesale memory reclamation** — per-request state lives in arenas that are reset, not freed; pools bound allocation churn.
