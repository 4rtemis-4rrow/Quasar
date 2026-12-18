"""Tests for concurrency models and execution strategies"""

import pytest
from quasar import (
    ExecutionModel, ConcurrencyConfig, HandlerExecutor,
    cpu_bound, io_bound, inline
)


class TestExecutionModel:
    """Test ExecutionModel enum"""

    def test_execution_model_values(self):
        """Test execution model enum values"""
        assert ExecutionModel.ASYNC.value == "async"
        assert ExecutionModel.THREAD.value == "thread"
        assert ExecutionModel.PROCESS.value == "process"
        assert ExecutionModel.NATIVE.value == "native"
        assert ExecutionModel.INLINE.value == "inline"

    def test_execution_model_from_string(self):
        """Test creating execution model from string"""
        assert ExecutionModel("async") == ExecutionModel.ASYNC
        assert ExecutionModel("thread") == ExecutionModel.THREAD
        assert ExecutionModel("process") == ExecutionModel.PROCESS


class TestConcurrencyConfig:
    """Test ConcurrencyConfig"""

    def test_default_config(self):
        """Test default concurrency config"""
        config = ConcurrencyConfig()
        assert config.io_model == ExecutionModel.ASYNC
        assert config.cpu_model == ExecutionModel.THREAD
        assert config.native_model == ExecutionModel.INLINE

    def test_custom_config(self):
        """Test custom concurrency config"""
        config = ConcurrencyConfig(io="thread", cpu="process", native="inline")
        assert config.io_model == ExecutionModel.THREAD
        assert config.cpu_model == ExecutionModel.PROCESS
        assert config.native_model == ExecutionModel.INLINE

    def test_thread_pool_lazy_init(self):
        """Test thread pool is lazily initialized"""
        config = ConcurrencyConfig()
        assert config.thread_pool is None
        pool = config.get_thread_pool()
        assert pool is not None
        assert config.thread_pool is pool

    def test_process_pool_lazy_init(self):
        """Test process pool is lazily initialized"""
        config = ConcurrencyConfig()
        assert config.process_pool is None
        pool = config.get_process_pool()
        assert pool is not None
        assert config.process_pool is pool

    def test_shutdown(self):
        """Test shutdown cleans up pools"""
        config = ConcurrencyConfig()
        config.get_thread_pool()
        config.get_process_pool()
        config.shutdown()
        # Should not raise


class TestHandlerExecutor:
    """Test HandlerExecutor wrapping"""

    @pytest.fixture
    def executor(self):
        config = ConcurrencyConfig()
        return HandlerExecutor(config)

    @pytest.mark.asyncio
    async def test_wrap_async_handler(self, executor):
        """Test wrapping async handler"""
        async def handler():
            return "async_result"
        
        wrapped = executor.wrap(handler, ExecutionModel.ASYNC)
        result = await wrapped()
        assert result == "async_result"

    @pytest.mark.asyncio
    async def test_wrap_sync_handler_async(self, executor):
        """Test wrapping sync handler as async"""
        def handler():
            return "sync_result"
        
        wrapped = executor.wrap(handler, ExecutionModel.ASYNC)
        result = await wrapped()
        assert result == "sync_result"

    @pytest.mark.asyncio
    async def test_wrap_inline_handler(self, executor):
        """Test wrapping handler for inline execution"""
        def handler():
            return "inline_result"
        
        wrapped = executor.wrap(handler, ExecutionModel.INLINE)
        result = await wrapped()
        assert result == "inline_result"

    @pytest.mark.asyncio
    async def test_wrap_thread_handler(self, executor):
        """Test wrapping handler for thread pool execution"""
        import threading
        
        def handler():
            return f"thread_{threading.get_ident()}"
        
        wrapped = executor.wrap(handler, ExecutionModel.THREAD)
        result = await wrapped()
        assert result.startswith("thread_")

    def test_detect_model_async(self, executor):
        """Test auto-detection of async handler"""
        async def handler():
            pass
        
        model = executor.detect_model(handler)
        assert model == ExecutionModel.ASYNC

    def test_detect_model_sync(self, executor):
        """Test auto-detection of sync handler"""
        def handler():
            pass
        
        model = executor.detect_model(handler)
        assert model == ExecutionModel.ASYNC  # Default

    def test_detect_model_cpu_bound(self, executor):
        """Test auto-detection of CPU-bound handler"""
        @cpu_bound
        def handler():
            pass
        
        model = executor.detect_model(handler)
        assert model == ExecutionModel.THREAD

    def test_detect_model_io_bound(self, executor):
        """Test auto-detection of I/O-bound handler"""
        @io_bound
        def handler():
            pass
        
        model = executor.detect_model(handler)
        assert model == ExecutionModel.ASYNC

    def test_detect_model_inline(self, executor):
        """Test auto-detection of inline handler"""
        @inline
        def handler():
            pass
        
        model = executor.detect_model(handler)
        assert model == ExecutionModel.INLINE

    def test_unknown_model_raises(self, executor):
        """Test unknown execution model raises"""
        def handler():
            pass
        
        with pytest.raises(ValueError, match="Unknown execution model"):
            executor.wrap(handler, "unknown")


class TestDecorators:
    """Test concurrency decorators"""

    def test_cpu_bound_decorator(self):
        """Test cpu_bound decorator sets attributes"""
        @cpu_bound
        def process_data():
            return "processed"
        
        assert hasattr(process_data, '_cpu_bound')
        assert hasattr(process_data, '_execution_model')
        assert process_data._execution_model == ExecutionModel.THREAD

    def test_io_bound_decorator(self):
        """Test io_bound decorator sets attributes"""
        @io_bound
        async def fetch_data():
            return "fetched"
        
        assert hasattr(fetch_data, '_execution_model')
        assert fetch_data._execution_model == ExecutionModel.ASYNC

    def test_inline_decorator(self):
        """Test inline decorator sets attributes"""
        @inline
        def fast_func():
            return "fast"
        
        assert hasattr(fast_func, '_execution_model')
        assert fast_func._execution_model == ExecutionModel.INLINE

    @pytest.mark.asyncio
    async def test_cpu_bound_execution(self):
        """Test CPU-bound function executes in thread pool"""
        @cpu_bound
        def heavy_computation():
            return 42
        
        config = ConcurrencyConfig()
        executor = HandlerExecutor(config)
        wrapped = executor.wrap(heavy_computation, ExecutionModel.THREAD)
        result = await wrapped()
        assert result == 42
