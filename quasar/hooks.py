"""Lifecycle hooks system - event-driven extensibility"""

from typing import Callable, List, Dict, Any, Optional
from enum import Enum
import asyncio
import inspect
from functools import wraps


class HookPoint(Enum):
    """Hook execution points in request lifecycle"""
    # Application lifecycle
    APP_STARTUP = "app.startup"
    APP_SHUTDOWN = "app.shutdown"
    APP_COMPILED = "app.compiled"
    
    # Request lifecycle
    REQUEST_RECEIVED = "request.received"
    REQUEST_PARSED = "request.parsed"
    REQUEST_ROUTED = "request.routed"
    REQUEST_VALIDATED = "request.validated"
    REQUEST_EXECUTED = "request.executed"
    
    # Response lifecycle
    RESPONSE_CREATED = "response.created"
    RESPONSE_ENCODED = "response.encoded"
    RESPONSE_SENT = "response.sent"
    
    # Error handling
    ERROR_OCCURRED = "error.occurred"
    ERROR_HANDLED = "error.handled"
    
    # Connection lifecycle
    CONNECTION_OPENED = "connection.opened"
    CONNECTION_CLOSED = "connection.closed"
    
    # WebSocket lifecycle
    WEBSOCKET_CONNECTED = "websocket.connected"
    WEBSOCKET_DISCONNECTED = "websocket.disconnected"
    WEBSOCKET_MESSAGE = "websocket.message"


class HookContext:
    """Context passed to hook handlers"""
    
    __slots__ = ('hook_point', 'data', 'metadata', '_cancelled')
    
    def __init__(self, hook_point: HookPoint, data: Any = None):
        self.hook_point = hook_point
        self.data = data
        self.metadata: Dict[str, Any] = {}
        self._cancelled = False
    
    def cancel(self):
        """Cancel further hook execution"""
        self._cancelled = True
    
    @property
    def is_cancelled(self) -> bool:
        return self._cancelled


class Hook:
    """Single hook handler"""
    
    __slots__ = ('handler', 'priority', 'once', 'condition', '_executed')
    
    def __init__(
        self,
        handler: Callable,
        priority: int = 0,
        once: bool = False,
        condition: Optional[Callable[[HookContext], bool]] = None
    ):
        self.handler = handler
        self.priority = priority
        self.once = once
        self.condition = condition
        self._executed = False
    
    async def execute(self, ctx: HookContext) -> Any:
        """Execute hook handler"""
        if self.once and self._executed:
            return None
        
        if self.condition and not self.condition(ctx):
            return None
        
        if asyncio.iscoroutinefunction(self.handler):
            result = await self.handler(ctx)
        else:
            result = self.handler(ctx)
        
        self._executed = True
        return result


class HookRegistry:
    """
    Central hook registry.
    
    Manages all hooks and their execution.
    """
    
    def __init__(self):
        self._hooks: Dict[HookPoint, List[Hook]] = {
            point: [] for point in HookPoint
        }
        self._global_hooks: List[Hook] = []
    
    def register(
        self,
        hook_point: HookPoint,
        handler: Callable,
        priority: int = 0,
        once: bool = False,
        condition: Optional[Callable] = None
    ) -> Hook:
        """Register hook handler"""
        hook = Hook(handler, priority, once, condition)
        self._hooks[hook_point].append(hook)
        # Sort by priority (higher first)
        self._hooks[hook_point].sort(key=lambda h: h.priority, reverse=True)
        return hook
    
    def register_global(
        self,
        handler: Callable,
        priority: int = 0,
        condition: Optional[Callable] = None
    ) -> Hook:
        """Register global hook (runs on all hook points)"""
        hook = Hook(handler, priority, False, condition)
        self._global_hooks.append(hook)
        self._global_hooks.sort(key=lambda h: h.priority, reverse=True)
        return hook
    
    def unregister(self, hook_point: HookPoint, hook: Hook):
        """Unregister specific hook"""
        if hook in self._hooks[hook_point]:
            self._hooks[hook_point].remove(hook)
    
    async def trigger(
        self,
        hook_point: HookPoint,
        data: Any = None,
        propagate: bool = True
    ) -> HookContext:
        """
        Trigger all hooks for a hook point.
        
        Args:
            hook_point: Hook point to trigger
            data: Data to pass to hooks
            propagate: Whether to continue if hook cancels
        
        Returns:
            Hook context with results
        """
        ctx = HookContext(hook_point, data)
        
        # Execute global hooks first
        for hook in self._global_hooks:
            if ctx.is_cancelled and not propagate:
                break
            await hook.execute(ctx)
        
        # Execute point-specific hooks
        for hook in self._hooks[hook_point]:
            if ctx.is_cancelled and not propagate:
                break
            await hook.execute(ctx)
        
        return ctx
    
    async def trigger_many(
        self,
        hook_points: List[HookPoint],
        data: Any = None
    ) -> List[HookContext]:
        """Trigger multiple hook points in sequence"""
        results = []
        for point in hook_points:
            ctx = await self.trigger(point, data)
            results.append(ctx)
            if ctx.is_cancelled:
                break
        return results


class HookDecorator:
    """Decorator-based hook registration"""
    
    def __init__(self, registry: HookRegistry):
        self.registry = registry
    
    def on(
        self,
        hook_point: HookPoint,
        priority: int = 0,
        once: bool = False,
        condition: Optional[Callable] = None
    ):
        """Register hook via decorator"""
        def decorator(func: Callable):
            self.registry.register(hook_point, func, priority, once, condition)
            return func
        return decorator
    
    def on_startup(self, priority: int = 0):
        """Shortcut for app startup hook"""
        return self.on(HookPoint.APP_STARTUP, priority=priority)
    
    def on_shutdown(self, priority: int = 0):
        """Shortcut for app shutdown hook"""
        return self.on(HookPoint.APP_SHUTDOWN, priority=priority)
    
    def on_error(self, priority: int = 0):
        """Shortcut for error hook"""
        return self.on(HookPoint.ERROR_OCCURRED, priority=priority)
    
    def on_request(self, priority: int = 0):
        """Shortcut for request received hook"""
        return self.on(HookPoint.REQUEST_RECEIVED, priority=priority)
    
    def on_response(self, priority: int = 0):
        """Shortcut for response created hook"""
        return self.on(HookPoint.RESPONSE_CREATED, priority=priority)


class TimedHook:
    """Hook that executes after a delay"""
    
    def __init__(
        self,
        registry: HookRegistry,
        hook_point: HookPoint,
        handler: Callable,
        delay: float,
        repeat: bool = False
    ):
        self.registry = registry
        self.hook_point = hook_point
        self.handler = handler
        self.delay = delay
        self.repeat = repeat
        self._task: Optional[asyncio.Task] = None
        self._running = False
    
    async def _execute_delayed(self):
        """Execute handler after delay"""
        while self._running:
            await asyncio.sleep(self.delay)
            
            ctx = HookContext(self.hook_point)
            
            if asyncio.iscoroutinefunction(self.handler):
                await self.handler(ctx)
            else:
                self.handler(ctx)
            
            if not self.repeat:
                break
    
    def start(self):
        """Start timed execution"""
        if not self._running:
            self._running = True
            self._task = asyncio.create_task(self._execute_delayed())
    
    def stop(self):
        """Stop timed execution"""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()


# Example usage:
"""
app = App()
hooks = HookRegistry()
hook = HookDecorator(hooks)

# Simple hook
@hook.on(HookPoint.REQUEST_RECEIVED)
async def log_request(ctx: HookContext):
    print(f"Request received: {ctx.data}")

# Priority hook (executes first)
@hook.on(HookPoint.REQUEST_RECEIVED, priority=100)
async def auth_check(ctx: HookContext):
    if not is_authenticated(ctx.data):
        ctx.cancel()  # Stop further processing

# One-time hook
@hook.on(HookPoint.APP_STARTUP, once=True)
async def initialize_db(ctx: HookContext):
    await db.connect()

# Conditional hook
@hook.on(
    HookPoint.ERROR_OCCURRED,
    condition=lambda ctx: isinstance(ctx.data, DatabaseError)
)
async def handle_db_error(ctx: HookContext):
    await db.reconnect()

# Global hook (runs on all hook points)
hooks.register_global(
    lambda ctx: print(f"Hook triggered: {ctx.hook_point}")
)

# Timed hook
timed = TimedHook(
    hooks,
    HookPoint.APP_STARTUP,
    lambda ctx: print("Periodic task"),
    delay=60.0,
    repeat=True
)
timed.start()

# Trigger hooks
await hooks.trigger(HookPoint.REQUEST_RECEIVED, request)
"""
