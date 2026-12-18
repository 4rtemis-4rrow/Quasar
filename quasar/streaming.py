"""Streaming response support with backpressure"""

from typing import AsyncIterator, Iterator, Union, Optional, Callable, Any
import asyncio
from dataclasses import dataclass


class StreamingResponse:
    """
    Streaming response with chunked encoding.
    
    Supports both sync and async generators.
    """
    
    def __init__(
        self,
        content: Union[AsyncIterator[bytes], Iterator[bytes], Callable],
        status: int = 200,
        headers: Optional[dict] = None,
        media_type: str = "text/plain",
    ):
        self.content = content
        self.status = status
        self.headers = headers or {}
        self.media_type = media_type
        
        # Set chunked encoding
        self.headers.setdefault("transfer-encoding", "chunked")
        self.headers.setdefault("content-type", media_type)
    
    async def __call__(self, send: Callable) -> None:
        """Stream response to ASGI send"""
        # Send headers
        await send({
            'type': 'http.response.start',
            'status': self.status,
            'headers': [
                [k.encode(), v.encode()]
                for k, v in self.headers.items()
            ]
        })
        
        # Stream body
        if asyncio.iscoroutinefunction(self.content):
            # Async generator
            async for chunk in self.content():
                if isinstance(chunk, str):
                    chunk = chunk.encode('utf-8')
                
                await send({
                    'type': 'http.response.body',
                    'body': chunk,
                    'more_body': True
                })
        elif hasattr(self.content, '__aiter__'):
            # Async iterator
            async for chunk in self.content:
                if isinstance(chunk, str):
                    chunk = chunk.encode('utf-8')
                
                await send({
                    'type': 'http.response.body',
                    'body': chunk,
                    'more_body': True
                })
        elif hasattr(self.content, '__iter__'):
            # Sync iterator - run in executor
            for chunk in self.content:
                if isinstance(chunk, str):
                    chunk = chunk.encode('utf-8')
                
                await send({
                    'type': 'http.response.body',
                    'body': chunk,
                    'more_body': True
                })
        else:
            raise ValueError("Content must be an iterator or async iterator")
        
        # Send final empty chunk
        await send({
            'type': 'http.response.body',
            'body': b'',
            'more_body': False
        })


class StreamingJSONArray:
    """
    Stream JSON array elements one at a time.
    
    Useful for large datasets.
    """
    
    def __init__(
        self,
        items: Union[AsyncIterator[Any], Iterator[Any]],
        status: int = 200,
        headers: Optional[dict] = None,
    ):
        self.items = items
        self.status = status
        self.headers = headers or {}
        self.headers['content-type'] = 'application/json'
        self.headers['transfer-encoding'] = 'chunked'
    
    async def _stream_json(self) -> AsyncIterator[bytes]:
        """Stream JSON array"""
        import json
        
        yield b'['
        
        first = True
        
        if hasattr(self.items, '__aiter__'):
            async for item in self.items:
                if not first:
                    yield b','
                first = False
                
                yield json.dumps(item).encode('utf-8')
        else:
            for item in self.items:
                if not first:
                    yield b','
                first = False
                
                yield json.dumps(item).encode('utf-8')
        
        yield b']'
    
    async def __call__(self, send: Callable) -> None:
        """Stream to ASGI send"""
        response = StreamingResponse(
            self._stream_json(),
            status=self.status,
            headers=self.headers,
            media_type='application/json'
        )
        await response(send)


class ServerSentEvent:
    """
    Server-Sent Events (SSE) response.
    
    Maintains persistent connection for real-time updates.
    """
    
    def __init__(
        self,
        generator: Union[AsyncIterator[dict], Callable],
        headers: Optional[dict] = None,
    ):
        self.generator = generator
        self.headers = headers or {}
        self.headers['content-type'] = 'text/event-stream'
        self.headers['cache-control'] = 'no-cache'
        self.headers['connection'] = 'keep-alive'
    
    @staticmethod
    def format_event(
        data: Any,
        event: Optional[str] = None,
        id: Optional[str] = None,
        retry: Optional[int] = None
    ) -> bytes:
        """Format SSE event"""
        import json
        
        lines = []
        
        if id:
            lines.append(f'id: {id}')
        
        if event:
            lines.append(f'event: {event}')
        
        if retry:
            lines.append(f'retry: {retry}')
        
        if isinstance(data, (dict, list)):
            data = json.dumps(data)
        
        lines.append(f'data: {data}')
        lines.append('')  # Empty line to signal end
        
        return '\n'.join(lines).encode('utf-8')
    
    async def __call__(self, send: Callable) -> None:
        """Stream SSE to client"""
        await send({
            'type': 'http.response.start',
            'status': 200,
            'headers': [
                [k.encode(), v.encode()]
                for k, v in self.headers.items()
            ]
        })
        
        if asyncio.iscoroutinefunction(self.generator):
            async for event_data in self.generator():
                chunk = self.format_event(**event_data)
                
                await send({
                    'type': 'http.response.body',
                    'body': chunk,
                    'more_body': True
                })
        elif hasattr(self.generator, '__aiter__'):
            async for event_data in self.generator:
                chunk = self.format_event(**event_data)
                
                await send({
                    'type': 'http.response.body',
                    'body': chunk,
                    'more_body': True
                })


@dataclass
class StreamChunk:
    """Individual stream chunk with metadata"""
    data: bytes
    more: bool = True
    flush: bool = False


class BackpressureStream:
    """
    Stream with backpressure support.
    
    Allows producer to check if consumer is ready.
    """
    
    def __init__(self, max_buffered: int = 10):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=max_buffered)
        self.finished = False
    
    async def write(self, chunk: Union[bytes, str]) -> None:
        """Write chunk with backpressure"""
        if isinstance(chunk, str):
            chunk = chunk.encode('utf-8')
        
        await self.queue.put(StreamChunk(data=chunk, more=True))
    
    async def finish(self) -> None:
        """Signal end of stream"""
        await self.queue.put(StreamChunk(data=b'', more=False))
        self.finished = True
    
    async def __aiter__(self):
        """Iterate over stream chunks"""
        while True:
            chunk = await self.queue.get()
            yield chunk.data
            
            if not chunk.more:
                break
    
    def to_response(self, status: int = 200, headers: Optional[dict] = None) -> StreamingResponse:
        """Convert to streaming response"""
        return StreamingResponse(
            self,
            status=status,
            headers=headers
        )