"""Response objects - immutable response structures"""

from typing import Dict, Union, Optional, Any


class Response:
    """Immutable HTTP response"""
    
    __slots__ = ('status', 'headers', 'body')
    
    def __init__(
        self,
        body: Union[bytes, str] = b'',
        status: int = 200,
        headers: Optional[Dict[str, str]] = None
    ):
        self.status = status
        self.headers = headers or {}
        
        if isinstance(body, str):
            self.body = body.encode('utf-8')
            if 'content-type' not in self.headers:
                self.headers['content-type'] = 'text/plain; charset=utf-8'
        else:
            self.body = body
    
    def __repr__(self) -> str:
        return f"<Response {self.status} {len(self.body)} bytes>"


class JSONResponse(Response):
    """JSON response"""
    
    def __init__(
        self,
        data: Any,
        status: int = 200,
        headers: Optional[Dict[str, str]] = None,
        encoder=None
    ):
        if encoder is None:
            try:
                import orjson
                body = orjson.dumps(data)
            except ImportError:
                import json
                body = json.dumps(data).encode('utf-8')
        else:
            body = encoder(data)
        
        hdrs = {'content-type': 'application/json'}
        if headers:
            hdrs.update(headers)
        
        super().__init__(body=body, status=status, headers=hdrs)


class HTMLResponse(Response):
    """HTML response"""
    
    def __init__(
        self,
        html: str,
        status: int = 200,
        headers: Optional[Dict[str, str]] = None
    ):
        hdrs = {'content-type': 'text/html; charset=utf-8'}
        if headers:
            hdrs.update(headers)
        
        super().__init__(body=html, status=status, headers=hdrs)


class TextResponse(Response):
    """Plain text response"""
    
    def __init__(
        self,
        text: str,
        status: int = 200,
        headers: Optional[Dict[str, str]] = None
    ):
        hdrs = {'content-type': 'text/plain; charset=utf-8'}
        if headers:
            hdrs.update(headers)
        
        super().__init__(body=text, status=status, headers=hdrs)


class RedirectResponse(Response):
    """HTTP redirect"""
    
    def __init__(
        self,
        url: str,
        status: int = 307,
        headers: Optional[Dict[str, str]] = None
    ):
        hdrs = {'location': url}
        if headers:
            hdrs.update(headers)
        
        super().__init__(body=b'', status=status, headers=hdrs)


def normalize_response(value: Any) -> Response:
    """
    Normalize handler return value to Response.
    
    Accepts:
        - Response objects
        - bytes
        - str
        - (status, body)
        - (status, headers, body)
        - dict (converted to JSON)
    """
    if isinstance(value, Response):
        return value
    
    if isinstance(value, (bytes, str)):
        return Response(value)
    
    if isinstance(value, dict):
        return JSONResponse(value)
    
    if isinstance(value, tuple):
        if len(value) == 2:
            status, body = value
            if isinstance(body, dict):
                return JSONResponse(body, status=status)
            return Response(body, status=status)
        elif len(value) == 3:
            status, headers, body = value
            if isinstance(body, dict):
                return JSONResponse(body, status=status, headers=headers)
            return Response(body, status=status, headers=headers)
    
    # Default: stringify
    return Response(str(value))


class StreamingResponse:
    """Streaming response (not yet implemented)"""
    
    def __init__(self, content):
        raise NotImplementedError("Streaming not yet implemented")
