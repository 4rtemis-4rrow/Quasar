"""Concurrency model - explicit execution strategies"""

from typing import Callable, Any, Awaitable
from enum import Enum
import asyncio
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import functools


class ExecutionModel(Enum):
    """Execution models for handlers"""
    ASYNC = "async"          # Async I/O (coroutines)
    THREAD = "thread"        # Thread pool (blocking I/O)
    PROCESS = "process"      # Process pool (CPU-bound)
    NATIVE = "native"        # Native code (bypass Python)
    INLINE = "inline"        # Inline execution (no concurrency)


class ConcurrencyConfig:
    """
    Concurrency configuration.
    
    Defines execution strategy for different workload types.
    """
    
    __slots__ = ('io_model', 'cpu_model', 'native_model', 'thread_pool', 'process_pool')
    
    def __init__(
        self,
        io: str = "async",
        cpu: str = "thread",
        native: str = "inline"
    ):
        self.io_model = ExecutionModel(io)
        self.cpu_model = ExecutionModel(cpu)
        self.native_model = ExecutionModel(native)
        
        # Lazy-init pools
        self.thread_pool: ThreadPoolExecutor = None
        self.process_pool: ProcessPoolExecutor = None
    
    def get_thread_pool(self) -> ThreadPoolExecutor:
        """Get or create thread pool"""
        if self.thread_pool is None:
            self.thread_pool = ThreadPoolExecutor(max_workers=10)
        return self.thread_pool
    
    def get_process_pool(self) -> ProcessPoolExecutor:
        """Get or create process pool"""
        if self.process_pool is None:
            self.process_pool = ProcessPoolExecutor(max_workers=4)
        return self.process_pool
    
    def shutdown(self) -> None:
        """Shutdown executor pools"""
        if self.thread_pool:
            self.thread_pool.shutdown(wait=True)
        if self.process_pool:
            self.process_pool.shutdown(wait=True)


class HandlerExecutor:
    """
    Execute handlers according to their declared concurrency model.
    
    Wraps handlers to run in appropriate execution context.
    """
    
    def __init__(self, config: ConcurrencyConfig):
        self.config = config
    
    def wrap(self, handler: Callable, model: ExecutionModel) -> Callable:
        """
        Wrap handler to execute in specified model.
        
        Returns async callable regardless of model.
        """
        if model == ExecutionModel.ASYNC:
            # Already async
            if asyncio.iscoroutinefunction(handler):
                return handler
            
            # Make it async
            @functools.wraps(handler)
            async def async_wrapper(*args, **kwargs):
                return handler(*args, **kwargs)
            
            return async_wrapper
        
        elif model == ExecutionModel.THREAD:
            # Run in thread pool
            @functools.wraps(handler)
            async def thread_wrapper(*args, **kwargs):
                loop = asyncio.get_event_loop()
                pool = self.config.get_thread_pool()
                return await loop.run_in_executor(
                    pool,
                    functools.partial(handler, *args, **kwargs)
                )
            
            return thread_wrapper
        
        elif model == ExecutionModel.PROCESS:
            # Run in process pool
            @functools.wraps(handler)
            async def process_wrapper(*args, **kwargs):
                loop = asyncio.get_event_loop()
                pool = self.config.get_process_pool()
                return await loop.run_in_executor(
                    pool,
                    functools.partial(handler, *args, **kwargs)
                )
            
            return process_wrapper
        
        elif model == ExecutionModel.NATIVE:
            # Native code - execute inline (assumes fast)
            if hasattr(handler, '_native_func'):
                # Use compiled native version
                native_func = handler._native_func
                
                @functools.wraps(handler)
                async def native_wrapper(*args, **kwargs):
                    return native_func(*args, **kwargs)
                
                return native_wrapper
            
            # Fallback to async
            return self.wrap(handler, ExecutionModel.ASYNC)
        
        elif model == ExecutionModel.INLINE:
            # Execute inline (synchronously)
            @functools.wraps(handler)
            async def inline_wrapper(*args, **kwargs):
                return handler(*args, **kwargs)
            
            return inline_wrapper
        
        else:
            raise ValueError(f"Unknown execution model: {model}")
    
    def detect_model(self, handler: Callable) -> ExecutionModel:
        """
        Auto-detect appropriate execution model.
        
        Based on handler attributes and characteristics.
        """
        # Check for explicit hint
        if hasattr(handler, '_execution_model'):
            return handler._execution_model
        
        # Check if native
        if hasattr(handler, '_native_func'):
            return self.config.native_model
        
        # Check if async
        if asyncio.iscoroutinefunction(handler):
            return self.config.io_model
        
        # Check for CPU-bound hints
        if hasattr(handler, '_cpu_bound'):
            return self.config.cpu_model
        
        # Default to async
        return ExecutionModel.ASYNC


def cpu_bound(func: Callable) -> Callable:
    """
    Decorator to mark function as CPU-bound.
    
    Will execute in thread/process pool.
    """
    func._cpu_bound = True
    func._execution_model = ExecutionModel.THREAD
    return func


def io_bound(func: Callable) -> Callable:
    """
    Decorator to mark function as I/O-bound.
    
    Will execute async.
    """
    func._execution_model = ExecutionModel.ASYNC
    return func


def inline(func: Callable) -> Callable:
    """
    Decorator to mark function for inline execution.
    
    No concurrency overhead.
    """
    func._execution_model = ExecutionModel.INLINE
    return func