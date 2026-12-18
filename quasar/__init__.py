"""
quasar - High-performance ASGI framework

An unopinionated framework that treats HTTP servers as compiled programs.

Features:
- SIMD HTTP parsing (2-3x faster)
- Lock-free arena pools (zero contention)
- Memory-mapped buffers (zero-copy I/O)
- Execution graphs (explicit middleware)
- Compiled DFA routing (O(path_length))
- GraphQL (full spec, built-in)
- Streaming responses (backpressure support)
- File upload streaming (constant memory)
- Blueprints (modular organization)
- Hot reload (selective recompilation)
- Custom server (io_uring on Linux)
- CLI tools (complete toolkit)
"""

__version__ = "1.0.0"

# Core application
from .app import App, Route

# Request/Response
from .request import Request
from .response import (
    Response,
    JSONResponse,
    HTMLResponse,
    TextResponse,
    RedirectResponse,
    normalize_response,
)

# Context
from .context import Context

# Execution graphs
from .graph import Node, Graph, GraphBuilder

# Routing predicates
from .routing import (
    Predicate,
    Path,
    Method,
    Header,
    Query,
    Host,
    Scheme,
    Custom,
)

# Schema and validation
from .schema import Schema, Field, ValidationError

# Pipeline
from .pipeline import Pipeline, Phase

# Concurrency
from .concurrency import (
    ExecutionModel,
    ConcurrencyConfig,
    HandlerExecutor,
    cpu_bound,
    io_bound,
    inline,
)

# Protocol
from .protocol import (
    ProtocolType,
    ProtocolHandler,
    ProtocolRegistry,
    HTTP11Handler,
    HTTP2Handler,
    WebSocketHandler,
)

# Mode
from .mode import Mode, ModeConfig, DevServer, ProdServer

# Native extensions
from .native import native

# Streaming (NEW)
from .streaming import (
    StreamingResponse,
    StreamingJSONArray,
    ServerSentEvent,
    BackpressureStream,
    StreamChunk,
)

# Multipart (NEW)
from .multipart import (
    MultipartParser,
    StreamingFileUpload,
    UploadedFile,
    parse_multipart,
    FormField,
    FileChunk,
)

# Blueprints (NEW)
from .blueprint import (
    Blueprint,
    BlueprintGroup,
    create_api_blueprint,
)

# Hot reload (NEW)
from .hotreload import (
    HotReloader,
    SimpleFileWatcher,
)

# GraphQL (NEW)
from .graphql import (
    # Types
    GraphQLType,
    GraphQLScalar,
    GraphQLField,
    GraphQLObjectType,
    GraphQLInputObjectType,
    GraphQLEnumType,
    GraphQLInterfaceType,
    GraphQLUnionType,
    GraphQLList,
    GraphQLNonNull,
    GraphQLArgument,
    Int, Float, String, Boolean, ID,
    
    # Schema
    GraphQLSchema,
    SchemaBuilder,
    object_type,
    field,
    
    # Parser
    GraphQLParser,
    GraphQLQuery,
    
    # Executor
    GraphQLExecutor,
    
    # DataLoader
    DataLoader,
    DataLoaderRegistry,
    dataloader,
    
    # Helper
    create_graphql_handler,
)

__all__ = [
    # Version
    '__version__',
    
    # Core
    'App',
    'Route',
    
    # Request/Response
    'Request',
    'Response',
    'JSONResponse',
    'HTMLResponse',
    'TextResponse',
    'RedirectResponse',
    'normalize_response',
    
    # Context
    'Context',
    
    # Graphs
    'Node',
    'Graph',
    'GraphBuilder',
    'PASS',
    
    # Routing
    'Predicate',
    'Path',
    'Method',
    'Header',
    'Query',
    'Host',
    'Scheme',
    'Custom',
    
    # Schema
    'Schema',
    'Field',
    'ValidationError',
    
    # Pipeline
    'Pipeline',
    'Phase',
    
    # Concurrency
    'ExecutionModel',
    'ConcurrencyConfig',
    'HandlerExecutor',
    'cpu_bound',
    'io_bound',
    'inline',
    
    # Protocol
    'ProtocolType',
    'ProtocolHandler',
    'ProtocolRegistry',
    'HTTP11Handler',
    'HTTP2Handler',
    'WebSocketHandler',
    
    # Mode
    'Mode',
    'ModeConfig',
    'DevServer',
    'ProdServer',
    
    # Native
    'native',
    
    # Streaming
    'StreamingResponse',
    'StreamingJSONArray',
    'ServerSentEvent',
    'BackpressureStream',
    'StreamChunk',
    
    # Multipart
    'MultipartParser',
    'StreamingFileUpload',
    'UploadedFile',
    'parse_multipart',
    'FormField',
    'FileChunk',
    
    # Blueprints
    'Blueprint',
    'BlueprintGroup',
    'create_api_blueprint',
    
    # Hot Reload
    'HotReloader',
    'SimpleFileWatcher',
    
    # GraphQL - Types
    'GraphQLType',
    'GraphQLScalar',
    'GraphQLField',
    'GraphQLObjectType',
    'GraphQLInputObjectType',
    'GraphQLEnumType',
    'GraphQLInterfaceType',
    'GraphQLUnionType',
    'GraphQLList',
    'GraphQLNonNull',
    'GraphQLArgument',
    'Int', 'Float', 'String', 'Boolean', 'ID',
    
    # GraphQL - Schema
    'GraphQLSchema',
    'SchemaBuilder',
    'object_type',
    'field',
    
    # GraphQL - Parser/Executor
    'GraphQLParser',
    'GraphQLQuery',
    'GraphQLExecutor',
    
    # GraphQL - DataLoader
    'DataLoader',
    'DataLoaderRegistry',
    'dataloader',
    
    # GraphQL - Helper
    'create_graphql_handler',
]

# Convenience imports for common patterns
def create_app(**kwargs):
    """Create a new quasar application"""
    return App(**kwargs)


def run(app, **kwargs):
    """Run quasar server"""
    from .cli.server import run_server
    run_server(app, **kwargs)
