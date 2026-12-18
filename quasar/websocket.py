"""Complete WebSocket implementation for quasar"""

from typing import Callable, Optional, Any, Dict, List, Union
import asyncio
import json
import enum
from dataclasses import dataclass


class WebSocketState(enum.Enum):
    """WebSocket connection state"""
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTING = "disconnecting"
    DISCONNECTED = "disconnected"


class WebSocketDisconnect(Exception):
    """WebSocket disconnected"""
    def __init__(self, code: int = 1000, reason: str = ""):
        self.code = code
        self.reason = reason
        super().__init__(f"WebSocket disconnected: {code} {reason}")


@dataclass
class WebSocketMessage:
    """WebSocket message"""
    data: Union[str, bytes]
    is_text: bool
    
    def text(self) -> str:
        """Get message as text"""
        if isinstance(self.data, bytes):
            return self.data.decode('utf-8')
        return self.data
    
    def bytes(self) -> bytes:
        """Get message as bytes"""
        if isinstance(self.data, str):
            return self.data.encode('utf-8')
        return self.data
    
    def json(self) -> Any:
        """Parse message as JSON"""
        return json.loads(self.text())


class WebSocket:
    """
    WebSocket connection wrapper.
    
    Provides high-level API for WebSocket communication.
    """
    
    def __init__(self, scope: Dict[str, Any], receive: Callable, send: Callable):
        self.scope = scope
        self._receive = receive
        self._send = send
        self.state = WebSocketState.CONNECTING
        
        # Connection info
        self.client = scope.get('client')
        self.path = scope.get('path', '/')
        self.query_string = scope.get('query_string', b'').decode('utf-8')
        self.headers = dict(scope.get('headers', []))
        
        # Message queue for buffering
        self._message_queue: asyncio.Queue = asyncio.Queue()
        self._receive_task: Optional[asyncio.Task] = None
        
        # Extensions
        self.subprotocol: Optional[str] = None
        self.extensions: List[str] = []
    
    async def accept(
        self,
        subprotocol: Optional[str] = None,
        headers: Optional[List[tuple]] = None
    ):
        """Accept WebSocket connection"""
        if self.state != WebSocketState.CONNECTING:
            raise RuntimeError("WebSocket already accepted")
        
        message = {'type': 'websocket.accept'}
        
        if subprotocol:
            message['subprotocol'] = subprotocol
            self.subprotocol = subprotocol
        
        if headers:
            message['headers'] = headers
        
        await self._send(message)
        self.state = WebSocketState.CONNECTED
        
        # Start background receive task
        self._receive_task = asyncio.create_task(self._receive_loop())
    
    async def receive(self) -> WebSocketMessage:
        """Receive message from client"""
        if self.state != WebSocketState.CONNECTED:
            raise RuntimeError("WebSocket not connected")
        
        # Get from queue (populated by background task)
        message = await self._message_queue.get()
        
        if isinstance(message, Exception):
            raise message
        
        return message
    
    async def _receive_loop(self):
        """Background task to receive messages"""
        try:
            while self.state == WebSocketState.CONNECTED:
                message = await self._receive()
                
                if message['type'] == 'websocket.disconnect':
                    code = message.get('code', 1000)
                    reason = message.get('reason', '')
                    await self._message_queue.put(
                        WebSocketDisconnect(code, reason)
                    )
                    self.state = WebSocketState.DISCONNECTED
                    break
                
                elif message['type'] == 'websocket.receive':
                    if 'text' in message:
                        await self._message_queue.put(
                            WebSocketMessage(message['text'], is_text=True)
                        )
                    elif 'bytes' in message:
                        await self._message_queue.put(
                            WebSocketMessage(message['bytes'], is_text=False)
                        )
        except Exception as e:
            await self._message_queue.put(e)
    
    async def send_text(self, data: str):
        """Send text message"""
        if self.state != WebSocketState.CONNECTED:
            raise RuntimeError("WebSocket not connected")
        
        await self._send({
            'type': 'websocket.send',
            'text': data
        })
    
    async def send_bytes(self, data: bytes):
        """Send binary message"""
        if self.state != WebSocketState.CONNECTED:
            raise RuntimeError("WebSocket not connected")
        
        await self._send({
            'type': 'websocket.send',
            'bytes': data
        })
    
    async def send_json(self, data: Any):
        """Send JSON message"""
        await self.send_text(json.dumps(data))
    
    async def close(self, code: int = 1000, reason: str = ""):
        """Close WebSocket connection"""
        if self.state == WebSocketState.DISCONNECTED:
            return
        
        self.state = WebSocketState.DISCONNECTING
        
        await self._send({
            'type': 'websocket.close',
            'code': code,
            'reason': reason
        })
        
        self.state = WebSocketState.DISCONNECTED
        
        # Cancel receive task
        if self._receive_task and not self._receive_task.done():
            self._receive_task.cancel()
    
    async def __aenter__(self):
        """Context manager entry"""
        await self.accept()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        if self.state == WebSocketState.CONNECTED:
            if exc_type:
                await self.close(1011, "Internal error")
            else:
                await self.close()
    
    def __aiter__(self):
        """Async iterator"""
        return self
    
    async def __anext__(self) -> WebSocketMessage:
        """Async iterator next"""
        try:
            return await self.receive()
        except WebSocketDisconnect:
            raise StopAsyncIteration


class WebSocketRoute:
    """WebSocket route handler"""
    
    def __init__(
        self,
        path: str,
        handler: Callable,
        name: Optional[str] = None
    ):
        self.path = path
        self.handler = handler
        self.name = name or handler.__name__
    
    async def __call__(self, scope: Dict[str, Any], receive: Callable, send: Callable):
        """Handle WebSocket connection"""
        websocket = WebSocket(scope, receive, send)
        
        try:
            # Call handler
            if asyncio.iscoroutinefunction(self.handler):
                await self.handler(websocket)
            else:
                self.handler(websocket)
        
        except WebSocketDisconnect:
            # Normal disconnect
            pass
        
        except Exception as e:
            # Error - close with error code
            if websocket.state == WebSocketState.CONNECTED:
                await websocket.close(1011, f"Error: {str(e)}")
            raise
        
        finally:
            # Ensure closed
            if websocket.state != WebSocketState.DISCONNECTED:
                await websocket.close()


class WebSocketManager:
    """
    Manage WebSocket connections.
    
    Useful for pub/sub, broadcasting, etc.
    """
    
    def __init__(self):
        self.connections: Dict[str, List[WebSocket]] = {}
        self._lock = asyncio.Lock()
    
    async def connect(self, room: str, websocket: WebSocket):
        """Add connection to room"""
        async with self._lock:
            if room not in self.connections:
                self.connections[room] = []
            self.connections[room].append(websocket)
    
    async def disconnect(self, room: str, websocket: WebSocket):
        """Remove connection from room"""
        async with self._lock:
            if room in self.connections:
                if websocket in self.connections[room]:
                    self.connections[room].remove(websocket)
                
                # Clean up empty rooms
                if not self.connections[room]:
                    del self.connections[room]
    
    async def broadcast(self, room: str, message: Union[str, dict]):
        """Broadcast message to all connections in room"""
        if room not in self.connections:
            return
        
        # Convert dict to JSON
        if isinstance(message, dict):
            message = json.dumps(message)
        
        # Send to all connections
        tasks = []
        for ws in self.connections[room]:
            if ws.state == WebSocketState.CONNECTED:
                tasks.append(ws.send_text(message))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def send_to(self, room: str, websocket: WebSocket, message: Union[str, dict]):
        """Send message to specific connection"""
        if isinstance(message, dict):
            message = json.dumps(message)
        
        if websocket.state == WebSocketState.CONNECTED:
            await websocket.send_text(message)
    
    def get_connections(self, room: str) -> List[WebSocket]:
        """Get all connections in room"""
        return self.connections.get(room, [])
    
    def get_connection_count(self, room: str) -> int:
        """Get number of connections in room"""
        return len(self.connections.get(room, []))


# Example usage patterns:

"""
# Basic WebSocket endpoint
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    
    while True:
        try:
            message = await websocket.receive()
            # Echo back
            await websocket.send_text(f"You said: {message.text()}")
        except WebSocketDisconnect:
            break

# JSON WebSocket
@app.websocket("/ws/json")
async def json_endpoint(websocket: WebSocket):
    await websocket.accept()
    
    async for message in websocket:
        data = message.json()
        response = {"echo": data}
        await websocket.send_json(response)

# Chat room with WebSocketManager
manager = WebSocketManager()

@app.websocket("/ws/chat/{room}")
async def chat_room(websocket: WebSocket, room: str):
    await websocket.accept()
    await manager.connect(room, websocket)
    
    try:
        # Send join message
        await manager.broadcast(room, {"type": "join", "client": str(websocket.client)})
        
        # Handle messages
        async for message in websocket:
            await manager.broadcast(room, {
                "type": "message",
                "client": str(websocket.client),
                "text": message.text()
            })
    
    finally:
        await manager.disconnect(room, websocket)
        await manager.broadcast(room, {"type": "leave", "client": str(websocket.client)})

# Context manager pattern
@app.websocket("/ws/context")
async def context_endpoint(websocket: WebSocket):
    async with websocket:
        await websocket.send_text("Connected!")
        
        async for message in websocket:
            await websocket.send_text(f"Echo: {message.text()}")
    # Automatically closes on exit
"""
