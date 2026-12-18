"""Dependency injection system for quasar"""

from typing import Callable, Any, Dict, TypeVar, get_type_hints, Optional
import inspect
import asyncio
from dataclasses import dataclass
from functools import wraps


T = TypeVar('T')


class DependencyError(Exception):
    """Dependency resolution failed"""
    pass


@dataclass
class Dependency:
    """Dependency descriptor"""
    factory: Callable
    scope: str = "request"  # request, singleton, transient
    use_cache: bool = True
    
    async def resolve(self, req, ctx, container: 'DependencyContainer'):
        """Resolve dependency"""
        if self.scope == "singleton":
            # Check singleton cache
            cache_key = id(self.factory)
            if cache_key in container._singleton_cache:
                return container._singleton_cache[cache_key]
            
            # Create and cache
            instance = await self._call_factory(req, ctx, container)
            container._singleton_cache[cache_key] = instance
            return instance
        
        elif self.scope == "request":
            # Check request cache
            cache_key = id(self.factory)
            if cache_key in ctx._dependency_cache:
                return ctx._dependency_cache[cache_key]
            
            # Create and cache
            instance = await self._call_factory(req, ctx, container)
            ctx._dependency_cache[cache_key] = instance
            return instance
        
        else:  # transient
            # Always create new
            return await self._call_factory(req, ctx, container)
    
    async def _call_factory(self, req, ctx, container):
        """Call factory function with dependency injection"""
        sig = inspect.signature(self.factory)
        kwargs = {}
        
        for param_name, param in sig.parameters.items():
            if param_name == 'req':
                kwargs['req'] = req
            elif param_name == 'ctx':
                kwargs['ctx'] = ctx
            elif param.annotation != inspect.Parameter.empty:
                # Resolve nested dependency
                dep = container.get_dependency(param.annotation)
                if dep:
                    kwargs[param_name] = await dep.resolve(req, ctx, container)
        
        if asyncio.iscoroutinefunction(self.factory):
            return await self.factory(**kwargs)
        else:
            return self.factory(**kwargs)


class DependencyContainer:
    """Container for dependency resolution"""
    
    def __init__(self):
        self._dependencies: Dict[type, Dependency] = {}
        self._singleton_cache: Dict[int, Any] = {}
    
    def register(
        self,
        interface: type,
        factory: Callable,
        scope: str = "request"
    ):
        """Register dependency"""
        self._dependencies[interface] = Dependency(
            factory=factory,
            scope=scope
        )
    
    def singleton(self, interface: type):
        """Register singleton dependency"""
        def decorator(factory: Callable):
            self.register(interface, factory, scope="singleton")
            return factory
        return decorator
    
    def request_scoped(self, interface: type):
        """Register request-scoped dependency"""
        def decorator(factory: Callable):
            self.register(interface, factory, scope="request")
            return factory
        return decorator
    
    def transient(self, interface: type):
        """Register transient dependency"""
        def decorator(factory: Callable):
            self.register(interface, factory, scope="transient")
            return factory
        return decorator
    
    def get_dependency(self, interface: type) -> Optional[Dependency]:
        """Get dependency by interface"""
        return self._dependencies.get(interface)
    
    async def resolve(self, interface: type, req, ctx) -> Any:
        """Resolve dependency"""
        # Add dependency cache to context if not present
        if not hasattr(ctx, '_dependency_cache'):
            ctx._dependency_cache = {}
        
        dep = self.get_dependency(interface)
        if not dep:
            raise DependencyError(f"No dependency registered for {interface}")
        
        return await dep.resolve(req, ctx, self)


class Depends:
    """Dependency marker for route handlers"""
    
    def __init__(self, dependency: Callable = None, *, use_cache: bool = True):
        self.dependency = dependency
        self.use_cache = use_cache
    
    def __call__(self, dependency: Callable):
        self.dependency = dependency
        return self


def inject_dependencies(container: DependencyContainer):
    """Decorator to inject dependencies into route handler"""
    def decorator(handler: Callable):
        @wraps(handler)
        async def wrapper(req, ctx, **kwargs):
            # Add dependency cache to context
            if not hasattr(ctx, '_dependency_cache'):
                ctx._dependency_cache = {}
            
            # Get handler signature
            sig = inspect.signature(handler)
            hints = get_type_hints(handler)
            
            # Resolve dependencies
            for param_name, param in sig.parameters.items():
                if param_name in ('req', 'ctx') or param_name in kwargs:
                    continue
                
                # Check if parameter is a Depends
                if param.default != inspect.Parameter.empty:
                    if isinstance(param.default, Depends):
                        # Resolve dependency
                        dep_factory = param.default.dependency
                        if dep_factory is None and param_name in hints:
                            # Try to resolve by type
                            dep_type = hints[param_name]
                            dep = container.get_dependency(dep_type)
                            if dep:
                                kwargs[param_name] = await dep.resolve(req, ctx, container)
                        elif dep_factory:
                            # Call dependency factory
                            if asyncio.iscoroutinefunction(dep_factory):
                                kwargs[param_name] = await dep_factory(req, ctx)
                            else:
                                kwargs[param_name] = dep_factory(req, ctx)
            
            # Call handler
            if asyncio.iscoroutinefunction(handler):
                return await handler(req, ctx, **kwargs)
            else:
                return handler(req, ctx, **kwargs)
        
        return wrapper
    
    return decorator


# Example usage:
"""
from quasar import App, Depends
from typing import Protocol

# Define interfaces
class Database(Protocol):
    async def query(self, sql: str): ...

class UserService(Protocol):
    async def get_user(self, user_id: int): ...

# Create container
container = DependencyContainer()

# Register dependencies
@container.singleton(Database)
async def create_database(ctx):
    db = await connect_to_db()
    return db

@container.request_scoped(UserService)
async def create_user_service(db: Database):
    return UserService(db)

# Use in routes
app = App()

@app.get("/users/{user_id}")
@inject_dependencies(container)
async def get_user(
    user_id: int,
    req,
    ctx,
    user_service: UserService = Depends()
):
    user = await user_service.get_user(user_id)
    return {"user": user}

# Or with explicit factory
def get_current_user(req, ctx):
    token = req.headers.get("authorization")
    return decode_token(token)

@app.get("/me")
async def get_me(
    req,
    ctx,
    current_user = Depends(get_current_user)
):
    return {"user": current_user}
"""
