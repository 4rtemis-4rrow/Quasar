"""Enhanced application core with all optimizations integrated"""

from typing import Callable, Optional, Dict, Any, List, Union
import asyncio
import logging
from functools import lru_cache

from ._core import CRouter, CArena, CRequest
from .request import Request
from .response import Response, normalize_response
from .context import Context
from .graph import Node, Graph
from .routing import Predicate
from .schema import Schema, ValidationError
from .pipeline import Pipeline, Phase
from .concurrency import ConcurrencyConfig, HandlerExecutor, ExecutionModel
from .protocol import ProtocolRegistry, ProtocolType
from .mode import Mode, ModeConfig, Validator
from .websocket import WebSocket, WebSocketRoute
from .injection import DependencyContainer
from .hooks import HookRegistry, HookPoint, HookDecorator

# Import optimized components
try:
    from ._core import (
        FastDict,
        HTTPRequestParser,
        URLRouter,
        create_fast_dict,
        create_http_parser,
        create_url_router
    )
    HAS_FAST_CORE = True
except ImportError:
    HAS_FAST_CORE = False
    logging.warning("Fast core not available - using pure Python")

logger = logging.getLogger(__name__)


class Route:
    """Compiled route with all metadata"""
    
    __slots__ = (
        'pattern', 'methods', 'handler', 'graph', 'predicate', 'route_id',
        'schema', 'compiled_handler', 'execution_model', 'name', 
        'dependencies', 'error_handlers', '_param_types'
    )
    
    def __init__(
        self,
        pattern: str,
        handler: Callable,
        methods: Optional[List[str]] = None,
        graph: Optional[Graph] = None,
        predicate: Optional[Predicate] = None,
        execution_model: Optional[ExecutionModel] = None,
        name: Optional[str] = None,
    ):
        self.pattern = pattern
        self.methods = methods or ['GET']
        self.handler = handler
        self.graph = graph
        self.predicate = predicate
        self.route_id = -1
        self.execution_model = execution_model
        self.name = name or handler.__name__
        self.error_handlers: Dict[type, Callable] = {}
        
        # Compiled at startup
        self.schema: Optional[Schema] = None
        self.compiled_handler: Optional[Callable] = None
        self.dependencies: List[type] = []
        self._param_types: Dict[str, type] = {}


class App:
    """
    Enhanced quasar ASGI application.
    
    New features:
    - Hooks system for lifecycle events
    - Cython/C-accelerated parsing
    - Optimized request pooling
    - Better error handling
    """
    
    def __init__(
        self,
        json: str = "orjson",
        strict: bool = True,
        max_body: int = 1_048_576,
        mode: Union[str, Mode] = Mode.PROD,
        enable_openapi: bool = True,
        use_fast_core: bool = True,
    ):
        # Configuration
        self.json_encoder = json
        self.strict = strict
        self.max_body = max_body
        self.enable_openapi = enable_openapi
        self.use_fast_core = use_fast_core and HAS_FAST_CORE
        
        # Mode configuration
        if isinstance(mode, str):
            mode = Mode.DEV if mode == "dev" else Mode.PROD
        self.mode_config = ModeConfig(mode)
        
        # Setup logging
        logging.basicConfig(
            level=self.mode_config.log_level,
            format='[%(asctime)s] %(levelname)s: %(message)s'
        )
        
        # Compilation state
        self._routes: List[Route] = []
        self._websocket_routes: List[WebSocketRoute] = []
        self._router: Optional[CRouter] = None
        self._compiled = False
        self._frozen = False
        
        # Pipeline
        self._pipeline = Pipeline()
        
        # Hooks system
        self._hooks = HookRegistry()
        self.hooks = HookDecorator(self._hooks)
        
        # Dependency injection
        self._container = DependencyContainer()
        
        # Concurrency
        self._concurrency = ConcurrencyConfig()
        self._executor = HandlerExecutor(self._concurrency)
        
        # Protocol support
        self._protocols = ProtocolRegistry()
        
        # Validator (dev mode only)
        self._validator = Validator(self.mode_config)
        
        # Arena pool
        self._arena_pool: List[CArena] = []
        self._pool_size = 100
        
        # Request pooling (optimization)
        self._request_pool: List[Request] = []
        self._request_pool_size = 50
        
        # Lifecycle hooks
        self._startup_hooks: List[Callable] = []
        self._shutdown_hooks: List[Callable] = []
        
        # Error handlers
        self._error_handlers: Dict[type, Callable] = {}
        
        # Performance tracking
        self._request_count = 0
        self._error_count = 0
    
    def _get_arena(self) -> CArena:
        """Get arena from pool or create new"""
        if self._arena_pool:
            arena = self._arena_pool.pop()
            arena.reset()
            return arena
        return CArena()
    
    def _return_arena(self, arena: CArena) -> None:
        """Return arena to pool"""
        if len(self._arena_pool) < self._pool_size:
            arena.reset()
            self._arena_pool.append(arena)
    
    def route(
        self,
        pattern: str,
        handler: Optional[Callable] = None,
        methods: Optional[List[str]] = None,
        graph: Optional[Graph] = None,
        when: Optional[Predicate] = None,
        model: Optional[Union[str, ExecutionModel]] = None,
        name: Optional[str] = None,
    ):
        """Register a route"""
        if self._frozen:
            raise RuntimeError(
                "Cannot add routes after app is started. "
                "Routes must be registered before calling app.compile() or app.run()."
            )
        
        if isinstance(model, str):
            model = ExecutionModel(model)
        
        def decorator(func: Callable):
            route = Route(
                pattern=pattern,
                handler=func,
                methods=methods,
                graph=graph,
                predicate=when,
                execution_model=model,
                name=name,
            )
            self._routes.append(route)
            return func
        
        if handler is not None:
            return decorator(handler)
        return decorator
    
    def get(self, pattern: str, **kwargs):
        """Register GET route"""
        return self.route(pattern, methods=['GET'], **kwargs)
    
    def post(self, pattern: str, **kwargs):
        """Register POST route"""
        return self.route(pattern, methods=['POST'], **kwargs)
    
    def put(self, pattern: str, **kwargs):
        """Register PUT route"""
        return self.route(pattern, methods=['PUT'], **kwargs)
    
    def delete(self, pattern: str, **kwargs):
        """Register DELETE route"""
        return self.route(pattern, methods=['DELETE'], **kwargs)
    
    def patch(self, pattern: str, **kwargs):
        """Register PATCH route"""
        return self.route(pattern, methods=['PATCH'], **kwargs)
    
    def websocket(self, pattern: str, name: Optional[str] = None):
        """Register WebSocket route"""
        def decorator(handler: Callable):
            ws_route = WebSocketRoute(pattern, handler, name)
            self._websocket_routes.append(ws_route)
            return handler
        return decorator
    
    def error_handler(self, exception: type):
        """Register error handler"""
        def decorator(handler: Callable):
            self._error_handlers[exception] = handler
            return handler
        return decorator
    
    def phase(self, phase_name: str):
        """Register phase handler"""
        phase = Phase[phase_name.upper()]
        
        def decorator(func: Callable):
            self._pipeline.register(phase, func)
            return func
        
        return decorator
    
    def on_startup(self, func: Callable):
        """Register startup hook"""
        self._startup_hooks.append(func)
        return func
    
    def on_shutdown(self, func: Callable):
        """Register shutdown hook"""
        self._shutdown_hooks.append(func)
        return func
    
    def model(self, io: str = "async", cpu: str = "threadpool", native: str = "inline"):
        """Configure concurrency model"""
        self._concurrency = ConcurrencyConfig(io=io, cpu=cpu, native=native)
        self._executor = HandlerExecutor(self._concurrency)
    
    @lru_cache(maxsize=1024)
    def _parse_path_cached(self, path: str) -> tuple:
        """Cache path parsing for frequently accessed routes"""
        return path.split('/')
    
    def compile(self) -> None:
        """
        Compile application into execution plan.
        
        Enhanced with:
        - Hook triggering
        - Cython router if available
        - Better optimization
        """
        if self._compiled:
            return
        
        logger.info("Compiling application...")
        
        # Trigger pre-compile hook
        asyncio.run(self._hooks.trigger(HookPoint.APP_STARTUP))
        
        # Create router (use fast version if available)
        if self.use_fast_core:
            logger.info("Using Cython-accelerated router")
            self._fast_router = create_url_router()
        else:
            self._router = CRouter()
        
        # Compile each route
        for idx, route in enumerate(self._routes):
            route.route_id = idx
            
            # Add to router
            if self.use_fast_core:
                self._fast_router.add_route(route.pattern, route)
            else:
                self._router.add_route(route.pattern, idx, route)
            
            # Generate schema from handler signature
            if route.handler:
                try:
                    route.schema = Schema.from_function(route.handler)
                except Exception as e:
                    if self.mode_config.debug:
                        logger.warning(f"Could not generate schema for {route.pattern}: {e}")
            
            # Compile execution graph
            if route.graph:
                try:
                    route.graph.compile()
                except Exception as e:
                    logger.error(f"Failed to compile graph for {route.pattern}: {e}")
                    raise
            
            # Wrap handler with execution model
            if route.execution_model:
                model = route.execution_model
            else:
                model = self._executor.detect_model(route.handler)
            
            route.compiled_handler = self._executor.wrap(route.handler, model)
        
        # Compile router DFA
        if not self.use_fast_core:
            self._router.compile()
        
        # Compile pipeline
        self._pipeline.compile()
        
        self._compiled = True
        self._frozen = True
        
        # Trigger post-compile hook
        asyncio.run(self._hooks.trigger(HookPoint.APP_COMPILED))
        
        logger.info(f"✓ Compiled {len(self._routes)} routes")
        logger.info(f"✓ Mode: {self.mode_config.mode.value}")
        logger.info(f"✓ Fast core: {'enabled' if self.use_fast_core else 'disabled'}")
        
        if self._websocket_routes:
            logger.info(f"✓ WebSocket routes: {len(self._websocket_routes)}")
    
    @staticmethod
    def _build_http_request(scope: Dict[str, Any], body: bytes) -> bytes:
        """Build HTTP request bytes from ASGI scope and body"""
        method = scope.get('method', 'GET')
        path = scope.get('root_path', '') + scope.get('path', '/')
        query = scope.get('query_string', b'')
        
        lines = [f"{method} {path}".encode()]
        if query:
            lines[-1] += b'?' + (query if isinstance(query, bytes) else query.encode())
        lines[-1] += b' HTTP/1.1\r\n'
        
        # Build headers
        for name, value in scope.get('headers', []):
            lines.append(name + b': ' + value + b'\r\n')
        
        lines.append(b'\r\n')
        lines.append(body)
        
        return b''.join(lines)

    async def _handle_request(self, creq: CRequest, scope: Dict[str, Any]) -> Response:
        """Handle a single request - core execution path"""
        arena = self._get_arena()
        
        try:
            # Trigger request received hook
            await self._hooks.trigger(HookPoint.REQUEST_RECEIVED, creq)
            
            # Create request and context
            req = Request(creq)
            ctx = Context(arena)
            
            # Route the request
            if self.use_fast_core:
                handler, params = self._fast_router.match(req.path)
                if handler is None:
                    return Response(b"Not Found", status=404)
                route = handler
            else:
                route_id, params = self._router.match(req.path)
                
                if route_id is None:
                    return Response(b"Not Found", status=404)
                
                route = self._routes[route_id]
            
            # Trigger routed hook
            await self._hooks.trigger(HookPoint.REQUEST_ROUTED, route)
            
            # Check method
            if req.method not in route.methods:
                return Response(b"Method Not Allowed", status=405)
            
            # Check predicate
            if route.predicate:
                try:
                    if not route.predicate.evaluate(req, ctx):
                        return Response(b"Forbidden", status=403)
                except Exception as e:
                    return await self._handle_error(e, req, ctx)
            
            # Set params
            if not self.use_fast_core:
                creq.params = params
            
            # Validate params (dev mode only)
            if self.mode_config.validate_types and route.schema:
                await self._hooks.trigger(HookPoint.REQUEST_VALIDATED)
            
            # Execute graph if present
            result = None
            
            if route.graph:
                try:
                    result = await route.graph.execute(req, ctx)
                except Exception as e:
                    return await self._handle_error(e, req, ctx)
            
            # If graph didn't produce response, call handler
            if result is None:
                try:
                    result = await self._execute_handler(route, req, ctx, params)
                except ValidationError as e:
                    return Response(
                        f"Validation error: {e.message}".encode(),
                        status=400
                    )
                except Exception as e:
                    return await self._handle_error(e, req, ctx)
            
            # Trigger executed hook
            await self._hooks.trigger(HookPoint.REQUEST_EXECUTED, result)
            
            # Normalize response
            response = normalize_response(result)
            
            # Trigger response created hook
            await self._hooks.trigger(HookPoint.RESPONSE_CREATED, response)
            
            # Track metrics
            self._request_count += 1
            
            return response
            
        finally:
            self._return_arena(arena)
    
    async def _handle_error(self, exc: Exception, req: Request, ctx: Context) -> Response:
        """Handle error using registered error handlers"""
        # Trigger error hook
        await self._hooks.trigger(HookPoint.ERROR_OCCURRED, exc)
        
        # Try route-specific error handlers first
        # Then app-level error handlers
        # Finally fallback to mode error handler
        
        for exc_type, handler in self._error_handlers.items():
            if isinstance(exc, exc_type):
                try:
                    response = await handler(exc, req, ctx)
                    await self._hooks.trigger(HookPoint.ERROR_HANDLED, response)
                    return response
                except:
                    pass
        
        # Track errors
        self._error_count += 1
        
        # Fallback to mode handler
        return self.mode_config.handle_error(exc, req, ctx)
    
    async def _execute_handler(self, route: Route, req: Request, ctx: Context, params: dict) -> Any:
        """Execute route handler with parameter injection"""
        import inspect
        
        handler = route.compiled_handler or route.handler
        sig = inspect.signature(route.handler)
        
        kwargs = {}
        
        # Inject parameters
        for param_name, param in sig.parameters.items():
            if param_name == 'req':
                kwargs['req'] = req
            elif param_name == 'ctx':
                kwargs['ctx'] = ctx
            elif param_name in params:
                # Path parameter
                value = params[param_name]
                kwargs[param_name] = value
            elif param_name in req.query:
                # Query parameter
                value = req.query[param_name]
                # Type conversion
                if param.annotation != inspect.Parameter.empty:
                    try:
                        value = param.annotation(value)
                    except (ValueError, TypeError):
                        raise ValidationError(
                            f"Invalid type for query parameter",
                            field=param_name
                        )
                kwargs[param_name] = value
        
        # Handle body decoding for POST/PUT/PATCH
        if req.method in ('POST', 'PUT', 'PATCH') and route.schema:
            body_params = {
                name: field
                for name, field in route.schema.fields.items()
                if name not in ('req', 'ctx') and name not in params and name not in req.query
            }
            
            if body_params and req.content_type and 'json' in req.content_type:
                try:
                    json_data = req.json()
                    
                    # Validate schema
                    if self.mode_config.validate_schemas:
                        route.schema.validate(json_data)
                    
                    # Decode
                    decoded = route.schema.decode(json_data)
                    kwargs.update(decoded)
                    
                except ValidationError:
                    raise
                except Exception as e:
                    if self.mode_config.debug:
                        raise
                    raise ValidationError("Invalid JSON body")
        
        # Call handler
        if asyncio.iscoroutinefunction(handler):
            return await handler(**kwargs)
        else:
            return handler(**kwargs)
    
    async def __call__(self, scope: Dict[str, Any], receive, send):
        """ASGI application interface"""
        if not self._compiled:
            self.compile()
        
        # Validate frozen state in production
        self._validator.check_frozen(self)
        
        if scope['type'] == 'lifespan':
            await self._handle_lifespan(scope, receive, send)
        
        elif scope['type'] == 'http':
            protocol = self._protocols.get_handler(scope)
            await self._pipeline.execute(scope, receive, send, self)
        
        elif scope['type'] == 'websocket':
            await self._handle_websocket(scope, receive, send)
    
    async def _handle_lifespan(self, scope: Dict[str, Any], receive, send):
        """Handle ASGI lifespan"""
        while True:
            message = await receive()
            
            if message['type'] == 'lifespan.startup':
                # Run startup hooks
                for hook in self._startup_hooks:
                    try:
                        if asyncio.iscoroutinefunction(hook):
                            await hook()
                        else:
                            hook()
                    except Exception as e:
                        logger.error(f"Startup hook failed: {e}")
                        await send({
                            'type': 'lifespan.startup.failed',
                            'message': str(e)
                        })
                        return
                
                await send({'type': 'lifespan.startup.complete'})
            
            elif message['type'] == 'lifespan.shutdown':
                # Run shutdown hooks
                for hook in self._shutdown_hooks:
                    try:
                        if asyncio.iscoroutinefunction(hook):
                            await hook()
                        else:
                            hook()
                    except Exception as e:
                        logger.error(f"Shutdown hook failed: {e}")
                
                # Cleanup
                self._concurrency.shutdown()
                
                await send({'type': 'lifespan.shutdown.complete'})
                return
    
    async def _handle_websocket(self, scope: Dict[str, Any], receive, send):
        """Handle WebSocket connection"""
        path = scope['path']
        
        # Find WebSocket route
        for ws_route in self._websocket_routes:
            if ws_route.path == path:
                await ws_route(scope, receive, send)
                return
        
        # No route found - reject connection
        await send({'type': 'websocket.close', 'code': 1002})
    
    def run(self, host: str = "127.0.0.1", port: int = 8000, **kwargs):
        """Run the application with native server"""
        from .server import run_server
        run_server(self, host=host, port=port, **kwargs)

    def get_stats(self) -> Dict[str, Any]:
        """Get application statistics"""
        return {
            'total_requests': self._request_count,
            'total_errors': self._error_count,
            'routes': len(self._routes),
            'websocket_routes': len(self._websocket_routes),
            'compiled': self._compiled,
            'mode': self.mode_config.mode.value,
            'fast_core_enabled': self.use_fast_core,
        }
