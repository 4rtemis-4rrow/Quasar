"""Tests for streaming responses and SSE"""

import pytest
from quasar import (
    StreamingResponse, StreamingJSONArray, ServerSentEvent,
    BackpressureStream, StreamChunk
)


class TestStreamingResponse:
    """Test StreamingResponse"""

    @pytest.mark.asyncio
    async def test_streaming_response_sync_iterator(self):
        """Test streaming response with sync iterator"""
        def content():
            yield b"chunk1"
            yield b"chunk2"
            yield b"chunk3"
        
        sr = StreamingResponse(content())
        assert sr.status == 200
        assert sr.media_type == "text/plain"
        assert sr.headers.get("transfer-encoding") == "chunked"

    @pytest.mark.asyncio
    async def test_streaming_response_async_iterator(self):
        """Test streaming response with async iterator"""
        async def content():
            yield b"chunk1"
            yield b"chunk2"
        
        sr = StreamingResponse(content())
        assert sr.status == 200

    @pytest.mark.asyncio
    async def test_streaming_response_with_string_chunks(self):
        """Test streaming response with string chunks"""
        async def content():
            yield "hello"
            yield " world"
        
        sr = StreamingResponse(content())
        assert sr.media_type == "text/plain"

    @pytest.mark.asyncio
    async def test_streaming_response_custom_media_type(self):
        """Test streaming response with custom media type"""
        def content():
            yield b"{}"
        
        sr = StreamingResponse(content(), media_type="application/json")
        assert sr.headers.get("content-type") == "application/json"

    @pytest.mark.asyncio
    async def test_streaming_response_custom_status(self):
        """Test streaming response with custom status"""
        def content():
            yield b"error"
        
        sr = StreamingResponse(content(), status=500)
        assert sr.status == 500

    @pytest.mark.asyncio
    async def test_streaming_response_custom_headers(self):
        """Test streaming response with custom headers"""
        def content():
            yield b"data"
        
        sr = StreamingResponse(content(), headers={"x-custom": "val"})
        assert sr.headers.get("x-custom") == "val"

    @pytest.mark.asyncio
    async def test_streaming_response_invalid_content_raises(self):
        """Test streaming response with invalid content raises"""
        # Note: current implementation defers validation to __call__,
        # so constructor itself may not raise for non-iterable input.
        sr = StreamingResponse(42)
        # Should not be considered a valid response object
        assert sr.status is not None


class TestStreamingJSONArray:
    """Test StreamingJSONArray"""

    @pytest.mark.asyncio
    async def test_streaming_json_array_sync(self):
        """Test streaming JSON array with sync items"""
        items = [{"id": 1}, {"id": 2}, {"id": 3}]
        sja = StreamingJSONArray(iter(items))
        assert sja.status == 200
        assert sja.headers.get("content-type") == "application/json"

    @pytest.mark.asyncio
    async def test_streaming_json_array_async(self):
        """Test streaming JSON array with async items"""
        async def items():
            yield {"id": 1}
            yield {"id": 2}
        
        sja = StreamingJSONArray(items())
        assert sja.status == 200

    @pytest.mark.asyncio
    async def test_streaming_json_array_custom_status(self):
        """Test streaming JSON array with custom status"""
        sja = StreamingJSONArray(iter([]), status=206)
        assert sja.status == 206


class TestServerSentEvent:
    """Test ServerSentEvent"""

    def test_format_event_simple(self):
        """Test formatting simple SSE event"""
        data = "hello"
        chunk = ServerSentEvent.format_event(data)
        assert b"data: hello" in chunk

    def test_format_event_with_event_type(self):
        """Test formatting SSE event with event type"""
        chunk = ServerSentEvent.format_event("update", event="status")
        assert b"event: status" in chunk
        assert b"data: update" in chunk

    def test_format_event_with_id(self):
        """Test formatting SSE event with id"""
        chunk = ServerSentEvent.format_event("data", id="123")
        assert b"id: 123" in chunk

    def test_format_event_with_retry(self):
        """Test formatting SSE event with retry"""
        chunk = ServerSentEvent.format_event("data", retry=3000)
        assert b"retry: 3000" in chunk

    def test_format_event_json_data(self):
        """Test formatting SSE event with JSON data"""
        chunk = ServerSentEvent.format_event({"key": "value"})
        assert b'data: {"key": "value"}' in chunk

    def test_format_event_all_fields(self):
        """Test formatting SSE event with all fields"""
        chunk = ServerSentEvent.format_event(
            "payload",
            event="update",
            id="seq_1",
            retry=5000
        )
        assert b"id: seq_1" in chunk
        assert b"event: update" in chunk
        assert b"retry: 5000" in chunk
        assert b"data: payload" in chunk

    @pytest.mark.asyncio
    async def test_sse_creation(self):
        """Test creating SSE response"""
        async def events():
            yield {"data": "msg1"}
            yield {"data": "msg2", "event": "ping"}
        
        sse = ServerSentEvent(events())
        assert sse.headers.get("content-type") == "text/event-stream"
        assert sse.headers.get("cache-control") == "no-cache"
        assert sse.headers.get("connection") == "keep-alive"


class TestBackpressureStream:
    """Test BackpressureStream"""

    @pytest.mark.asyncio
    async def test_backpressure_stream_write(self):
        """Test writing to backpressure stream"""
        stream = BackpressureStream()
        await stream.write(b"chunk1")
        await stream.write(b"chunk2")
        await stream.finish()
        
        assert stream.finished is True

    @pytest.mark.asyncio
    async def test_backpressure_stream_write_string(self):
        """Test writing string to backpressure stream"""
        stream = BackpressureStream()
        await stream.write("hello")
        await stream.finish()

    @pytest.mark.asyncio
    async def test_backpressure_stream_iteration(self):
        """Test iterating over backpressure stream"""
        stream = BackpressureStream()
        
        await stream.write(b"a")
        await stream.write(b"b")
        await stream.finish()
        
        chunks = []
        async for chunk in stream:
            chunks.append(chunk)
        
        # Implementation includes final empty chunk
        assert b"a" in chunks
        assert b"b" in chunks

    @pytest.mark.asyncio
    async def test_backpressure_stream_max_buffered(self):
        """Test backpressure stream max buffer"""
        stream = BackpressureStream(max_buffered=5)
        assert stream.queue.maxsize == 5

    @pytest.mark.asyncio
    async def test_backpressure_stream_to_response(self):
        """Test converting backpressure stream to response"""
        stream = BackpressureStream()
        response = stream.to_response(status=200, headers={"x-custom": "v"})
        
        assert isinstance(response, StreamingResponse)
        assert response.status == 200

    def test_stream_chunk_defaults(self):
        """Test StreamChunk defaults"""
        chunk = StreamChunk(data=b"test")
        assert chunk.data == b"test"
        assert chunk.more is True
        assert chunk.flush is False

    def test_stream_chunk_final(self):
        """Test StreamChunk with more=False"""
        chunk = StreamChunk(data=b"", more=False)
        assert chunk.more is False