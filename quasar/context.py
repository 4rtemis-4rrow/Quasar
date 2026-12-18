"""Request context with arena-backed storage"""

from typing import Any, Dict
from ._core import CArena


class Context:
    """
    Per-request context with arena-backed memory.
    
    Destroyed wholesale after response is sent.
    """
    
    __slots__ = ('_data', '_arena')
    
    def __init__(self, arena: CArena):
        self._arena = arena
        self._data: Dict[str, Any] = {}
    
    def __getitem__(self, key: str) -> Any:
        return self._data[key]
    
    def __setitem__(self, key: str, value: Any) -> None:
        self._data[key] = value
    
    def __contains__(self, key: str) -> bool:
        return key in self._data
    
    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)
    
    def __getattr__(self, name: str) -> Any:
        if name.startswith('_'):
            raise AttributeError(name)
        try:
            return self._data[name]
        except KeyError:
            raise AttributeError(name)
    
    def __setattr__(self, name: str, value: Any) -> None:
        if name in ('_data', '_arena'):
            object.__setattr__(self, name, value)
        else:
            self._data[name] = value
    
    def reset(self) -> None:
        """Reset context for next request"""
        self._data.clear()
        self._arena.reset()
    
    @property
    def stats(self) -> Dict[str, int]:
        """Get memory statistics"""
        return self._arena.stats()
