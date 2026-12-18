"""Request object - immutable view of HTTP request"""

from typing import Dict, Any, Optional, Tuple
from urllib.parse import parse_qs
from ._core import CRequest


class Request:
    """
    Immutable HTTP request object.
    
    Exposes raw, zero-copy data from C layer.
    """
    
    __slots__ = ('_creq', '_query_dict', '_json_data')
    
    def __init__(self, creq: CRequest):
        self._creq = creq
        self._query_dict: Optional[Dict[str, Any]] = None
        self._json_data: Any = None
    
    @property
    def method(self) -> str:
        """HTTP method (GET, POST, etc)"""
        return self._creq.method
    
    @property
    def path(self) -> str:
        """Request path"""
        return self._creq.path
    
    @property
    def raw_path(self) -> bytes:
        """Raw path bytes"""
        return self._creq.path.encode('utf-8')
    
    @property
    def query_string(self) -> str:
        """Raw query string"""
        return self._creq.query_string
    
    @property
    def query(self) -> Dict[str, Any]:
        """Parsed query parameters"""
        if self._query_dict is None:
            qs = self._creq.query_string
            if qs:
                parsed = parse_qs(qs, keep_blank_values=True)
                # Flatten single-value lists
                self._query_dict = {
                    k: v[0] if len(v) == 1 else v
                    for k, v in parsed.items()
                }
            else:
                self._query_dict = {}
        return self._query_dict
    
    @property
    def headers(self) -> Dict[str, str]:
        """Request headers (case-insensitive keys)"""
        return self._creq.headers
    
    def get_header(self, name: str, default: Optional[str] = None) -> Optional[str]:
        """Get header value (case-insensitive)"""
        name_lower = name.lower()
        value = self._creq.headers.get(name_lower)
        return value if value is not None else default
    
    @property
    def params(self) -> Dict[str, Any]:
        """Path parameters from routing"""
        return self._creq.params
    
    @property
    def body(self) -> bytes:
        """Raw request body"""
        return self._creq.body
    
    @property
    def http_version(self) -> Tuple[int, int]:
        """HTTP version tuple (major, minor)"""
        return self._creq.version
    
    @property
    def is_secure(self) -> bool:
        """Whether request is over HTTPS"""
        # In ASGI, this comes from scope
        return False
    
    @property
    def keep_alive(self) -> bool:
        """Whether connection should be kept alive"""
        return self._creq.keep_alive
    
    @property
    def content_type(self) -> Optional[str]:
        """Content-Type header"""
        return self.get_header('content-type')
    
    @property
    def content_length(self) -> int:
        """Content-Length"""
        try:
            return int(self.get_header('content-length', '0'))
        except ValueError:
            return 0
    
    def json(self, decoder=None):
        """
        Decode JSON body.
        
        Args:
            decoder: JSON decoder (default: orjson if available, else json)
        """
        if self._json_data is not None:
            return self._json_data
        
        if not self.body:
            return None
        
        if decoder is None:
            try:
                import orjson
                self._json_data = orjson.loads(self.body)
            except ImportError:
                import json
                self._json_data = json.loads(self.body)
        else:
            self._json_data = decoder(self.body)
        
        return self._json_data
    
    def __repr__(self) -> str:
        return f"<Request {self.method} {self.path}>"
