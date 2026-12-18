"""Tests for request context"""

import pytest
from quasar import Context


class TestContext:
    """Test Context class"""

    @pytest.fixture
    def ctx(self):
        """Create context with mock arena"""
        class MockArena:
            def reset(self):
                pass
            
            def stats(self):
                return {"bytes_used": 0, "bytes_allocated": 0, "num_blocks": 0}
        
        return Context(MockArena())

    def test_context_set_get_item(self, ctx):
        """Test setting and getting context items"""
        ctx["key"] = "value"
        assert ctx["key"] == "value"

    def test_context_get_method(self, ctx):
        """Test context get method with default"""
        ctx["key"] = "value"
        assert ctx.get("key") == "value"
        assert ctx.get("missing") is None
        assert ctx.get("missing", "default") == "default"

    def test_context_contains(self, ctx):
        """Test context contains operator"""
        ctx["key"] = "value"
        assert "key" in ctx
        assert "missing" not in ctx

    def test_context_attr_access(self, ctx):
        """Test context attribute access"""
        ctx.value = "test"
        assert ctx.value == "test"

    def test_context_attr_set(self, ctx):
        """Test context attribute setting"""
        ctx.number = 42
        assert ctx.number == 42

    def test_context_missing_attr_raises(self, ctx):
        """Test accessing missing attribute raises"""
        with pytest.raises(AttributeError):
            _ = ctx.nonexistent

    def test_context_reset(self, ctx):
        """Test context reset"""
        ctx.value = "test"
        ctx.number = 42
        ctx.reset()
        
        assert "value" not in ctx
        assert "number" not in ctx

    def test_context_stats(self, ctx):
        """Test context stats"""
        stats = ctx.stats
        assert "bytes_used" in stats
        assert "bytes_allocated" in stats

    def test_context_multiple_values(self, ctx):
        """Test context with multiple values"""
        ctx.a = 1
        ctx.b = "two"
        ctx.c = [3, 4, 5]
        
        assert ctx.a == 1
        assert ctx.b == "two"
        assert ctx.c == [3, 4, 5]

    def test_context_private_attr(self, ctx):
        """Test private attribute access"""
        with pytest.raises(AttributeError):
            _ = ctx._private