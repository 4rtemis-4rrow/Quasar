"""Routing predicates - compiled boolean expressions"""

from typing import Callable, Any, Optional, List
from abc import ABC, abstractmethod


class Predicate(ABC):
    """
    Base class for routing predicates.
    
    Predicates form boolean expression trees that compile into
    a single routing automaton.
    """
    
    @abstractmethod
    def evaluate(self, req, ctx) -> bool:
        """Evaluate predicate against request"""
        pass
    
    def __and__(self, other: 'Predicate') -> 'AndPredicate':
        """Combine with AND"""
        return AndPredicate(self, other)
    
    def __or__(self, other: 'Predicate') -> 'OrPredicate':
        """Combine with OR"""
        return OrPredicate(self, other)
    
    def __invert__(self) -> 'NotPredicate':
        """Negate"""
        return NotPredicate(self)


class AndPredicate(Predicate):
    """Logical AND of predicates"""
    
    def __init__(self, *predicates: Predicate):
        self.predicates = predicates
    
    def evaluate(self, req, ctx) -> bool:
        return all(p.evaluate(req, ctx) for p in self.predicates)
    
    def __repr__(self) -> str:
        return f"({' & '.join(repr(p) for p in self.predicates)})"


class OrPredicate(Predicate):
    """Logical OR of predicates"""
    
    def __init__(self, *predicates: Predicate):
        self.predicates = predicates
    
    def evaluate(self, req, ctx) -> bool:
        return any(p.evaluate(req, ctx) for p in self.predicates)
    
    def __repr__(self) -> str:
        return f"({' | '.join(repr(p) for p in self.predicates)})"


class NotPredicate(Predicate):
    """Logical NOT of predicate"""
    
    def __init__(self, predicate: Predicate):
        self.predicate = predicate
    
    def evaluate(self, req, ctx) -> bool:
        return not self.predicate.evaluate(req, ctx)
    
    def __repr__(self) -> str:
        return f"~{repr(self.predicate)}"


class Path(Predicate):
    """Match request path"""
    
    def __init__(self, pattern: str):
        self.pattern = pattern
    
    def evaluate(self, req, ctx) -> bool:
        return req.path == self.pattern
    
    def __repr__(self) -> str:
        return f"Path({self.pattern!r})"


class Method(Predicate):
    """Match HTTP method"""
    
    def __init__(self, method: str):
        self.method = method.upper()
    
    def evaluate(self, req, ctx) -> bool:
        return req.method == self.method
    
    def __repr__(self) -> str:
        return f"Method({self.method!r})"


class Header(Predicate):
    """Match header value"""
    
    def __init__(self, name: str, value: Optional[str] = None):
        self.name = name.lower()
        self.value = value
    
    def evaluate(self, req, ctx) -> bool:
        header_value = req.get_header(self.name)
        if self.value is None:
            return header_value is not None
        return header_value == self.value
    
    def __repr__(self) -> str:
        if self.value is None:
            return f"Header({self.name!r})"
        return f"Header({self.name!r}, {self.value!r})"


class Query(Predicate):
    """Match query parameter"""
    
    def __init__(self, name: str, value: Optional[str] = None):
        self.name = name
        self.value = value
    
    def evaluate(self, req, ctx) -> bool:
        query_value = req.query.get(self.name)
        if self.value is None:
            return query_value is not None
        return str(query_value) == self.value
    
    def __repr__(self) -> str:
        if self.value is None:
            return f"Query({self.name!r})"
        return f"Query({self.name!r}, {self.value!r})"


class Custom(Predicate):
    """Custom predicate from callable"""
    
    def __init__(self, func: Callable[[Any, Any], bool], name: Optional[str] = None):
        self.func = func
        self.name = name or getattr(func, '__name__', 'custom')
    
    def evaluate(self, req, ctx) -> bool:
        return self.func(req, ctx)
    
    def __repr__(self) -> str:
        return f"Custom({self.name})"


class Host(Predicate):
    """Match Host header"""
    
    def __init__(self, pattern: str):
        self.pattern = pattern.lower()
    
    def evaluate(self, req, ctx) -> bool:
        host = req.get_header('host')
        if not host:
            return False
        return host.lower() == self.pattern
    
    def __repr__(self) -> str:
        return f"Host({self.pattern!r})"


class Scheme(Predicate):
    """Match URL scheme (http/https)"""
    
    def __init__(self, scheme: str):
        self.scheme = scheme.lower()
    
    def evaluate(self, req, ctx) -> bool:
        # In ASGI, scheme comes from scope
        return False  # Placeholder
    
    def __repr__(self) -> str:
        return f"Scheme({self.scheme!r})"
