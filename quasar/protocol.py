"""Protocol abstraction - pluggable protocol layer"""

from typing import Dict, Any, Callable, Optional, Protocol as TypingProtocol
from abc import ABC, abstractmethod
from enum import Enum


class ProtocolType(Enum):
    """Supported protocol types"""
    HTTP_1_1 = "http/1.1"
    HTTP_2 = "http/2"
    WEBSOCKET = "websocket"
    HTTP_3 = "http/3"


class ProtocolHandler(ABC):
    """
    Base class for protocol handlers.
    
    Protocol handlers bridge ASGI scope to internal request representation.
    """
    
    @abstractmethod
    async def receive_request(self, scope: Dict[str, Any], receive: Callable) -> bytes:
        """Receive and buffer complete request"""
        pass
    
    @abstractmethod
    async def send_response(self, response: Any, send: Callable) -> None:
        """Send response to client"""
        pass
    
    @abstractmethod
    def detect(self, scope: Dict[str, Any]) -> bool:
        """Detect if this handler supports the scope"""
        pass
    
    @property
    @abstractmethod
    def protocol_type(self) -> ProtocolType:
        """Get protocol type"""
        pass


class HTTP11Handler(ProtocolHandler):
    """HTTP/1.1 protocol handler"""
    
    async def receive_request(self, scope: Dict[str, Any], receive: Callable) -> bytes:
        """Receive HTTP/1.1 request"""
        # Receive body
        body_parts = []
        while True:
            message = await receive()
            body_parts.append(message.get('body', b''))
            if not message.get('more_body'):
                break
        
        body = b''.join(body_parts)
        
        # Build HTTP/1.1 request from ASGI scope
        method = scope['method']
        path = scope['path']
        query = scope.get('query_string', b'').decode('utf-8')
        headers = scope.get('headers', [])
        
        # Format as HTTP/1.1
        request_line = f"{method} {path}"
        if query:
            request_line += f"?{query}"
        request_line += " HTTP/1.1"
        
        lines = [request_line.encode('utf-8')]
        
        for name, value in headers:
            lines.append(name + b': ' + value)
        
        lines.append(b'')
        lines.append(body)
        
        return b'\r\n'.join(lines)
    
    async def send_response(self, response: Any, send: Callable) -> None:
        """Send HTTP/1.1 response"""
        headers = [
            [name.encode('utf-8'), value.encode('utf-8')]
            for name, value in response.headers.items()
        ]
        
        headers.append([b'content-length', str(len(response.body)).encode('utf-8')])
        
        await send({
            'type': 'http.response.start',
            'status': response.status,
            'headers': headers,
        })
        
        await send({
            'type': 'http.response.body',
            'body': response.body,
        })
    
    def detect(self, scope: Dict[str, Any]) -> bool:
        """Detect HTTP/1.1"""
        return scope.get('type') == 'http' and scope.get('http_version', '1.1') in ('1.0', '1.1')
    
    @property
    def protocol_type(self) -> ProtocolType:
        return ProtocolType.HTTP_1_1


class HTTP2Handler(ProtocolHandler):
    """HTTP/2 protocol handler (placeholder)"""
    
    async def receive_request(self, scope: Dict[str, Any], receive: Callable) -> bytes:
        """Receive HTTP/2 request"""
        # For now, same as HTTP/1.1
        # In production, would handle HTTP/2 frames
        return await HTTP11Handler().receive_request(scope, receive)
    
    async def send_response(self, response: Any, send: Callable) -> None:
        """Send HTTP/2 response"""
        # For now, use ASGI's HTTP/2 handling
        await HTTP11Handler().send_response(response, send)
    
    def detect(self, scope: Dict[str, Any]) -> bool:
        """Detect HTTP/2"""
        return scope.get('type') == 'http' and scope.get('http_version') == '2'
    
    @property
    def protocol_type(self) -> ProtocolType:
        return ProtocolType.HTTP_2


class WebSocketHandler(ProtocolHandler):
    """WebSocket protocol handler"""
    
    async def receive_request(self, scope: Dict[str, Any], receive: Callable) -> bytes:
        """WebSocket doesn't have traditional request/response"""
        raise NotImplementedError("WebSocket uses different lifecycle")
    
    async def send_response(self, response: Any, send: Callable) -> None:
        """WebSocket doesn't have traditional request/response"""
        raise NotImplementedError("WebSocket uses different lifecycle")
    
    def detect(self, scope: Dict[str, Any]) -> bool:
        """Detect WebSocket"""
        return scope.get('type') == 'websocket'
    
    @property
    def protocol_type(self) -> ProtocolType:
        return ProtocolType.WEBSOCKET
    
    async def handle_websocket(self, scope: Dict[str, Any], receive: Callable, send: Callable, handler: Callable):
        """
        Handle WebSocket connection.
        
        This is a separate flow from HTTP.
        """
        # Accept connection
        await send({'type': 'websocket.accept'})
        
        try:
            while True:
                message = await receive()
                
                if message['type'] == 'websocket.disconnect':
                    break
                
                if message['type'] == 'websocket.receive':
                    # Get data
                    data = message.get('text') or message.get('bytes')
                    
                    # Call handler
                    response = await handler(data)
                    
                    # Send response
                    if isinstance(response, str):
                        await send({'type': 'websocket.send', 'text': response})
                    elif isinstance(response, bytes):
                        await send({'type': 'websocket.send', 'bytes': response})
        
        except Exception as e:
            # Close on error
            await send({'type': 'websocket.close', 'code': 1011})


class ProtocolRegistry:
    """
    Registry of protocol handlers.
    
    Routes requests to appropriate protocol handler.
    """
    
    def __init__(self):
        self.handlers: Dict[ProtocolType, ProtocolHandler] = {}
        self._default_handler: Optional[ProtocolHandler] = None
        
        # Register default handlers
        self.register(HTTP11Handler())
        self.register(HTTP2Handler())
        self.register(WebSocketHandler())
        
        # Default to HTTP/1.1
        self._default_handler = self.handlers[ProtocolType.HTTP_1_1]
    
    def register(self, handler: ProtocolHandler) -> None:
        """Register protocol handler"""
        self.handlers[handler.protocol_type] = handler
    
    def get_handler(self, scope: Dict[str, Any]) -> ProtocolHandler:
        """Get handler for scope"""
        for handler in self.handlers.values():
            if handler.detect(scope):
                return handler
        
        # Fallback to default
        return self._default_handler
    
    def supports(self, protocol_type: ProtocolType) -> bool:
        """Check if protocol is supported"""
        return protocol_type in self.handlers