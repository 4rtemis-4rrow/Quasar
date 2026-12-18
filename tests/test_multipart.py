"""Tests for multipart form data parsing"""

import pytest
from quasar import (
    MultipartParser, StreamingFileUpload, UploadedFile,
    FormField, FileChunk, parse_multipart
)


class TestFormField:
    """Test FormField dataclass"""

    def test_form_field_basic(self):
        """Test basic form field"""
        field = FormField(name="username")
        assert field.name == "username"
        assert field.filename is None
        assert field.content_type is None

    def test_form_field_with_file(self):
        """Test form field with file metadata"""
        field = FormField(
            name="avatar",
            filename="photo.jpg",
            content_type="image/jpeg",
            headers={"content-type": "image/jpeg"}
        )
        assert field.filename == "photo.jpg"
        assert field.content_type == "image/jpeg"


class TestFileChunk:
    """Test FileChunk dataclass"""

    def test_file_chunk_basic(self):
        """Test basic file chunk"""
        field = FormField(name="file")
        chunk = FileChunk(field=field, data=b"partial_data")
        assert chunk.field.name == "file"
        assert chunk.data == b"partial_data"
        assert chunk.is_final is False

    def test_file_chunk_final(self):
        """Test final file chunk"""
        field = FormField(name="file")
        chunk = FileChunk(field=field, data=b"complete", is_final=True)
        assert chunk.is_final is True


class TestMultipartParser:
    """Test MultipartParser"""

    def test_parser_from_content_type(self):
        """Test creating parser from content type"""
        parser = MultipartParser.from_content_type(
            "multipart/form-data; boundary=----WebKitFormBoundary"
        )
        assert parser.boundary == b"----WebKitFormBoundary"
        assert parser.delimiter == b"------WebKitFormBoundary"

    def test_parser_from_content_type_no_boundary(self):
        """Test creating parser without boundary raises"""
        with pytest.raises(ValueError, match="No boundary"):
            MultipartParser.from_content_type("multipart/form-data")

    def test_parse_headers_simple(self):
        """Test parsing simple field headers"""
        parser = MultipartParser(b"boundary")
        header_bytes = (
            'Content-Disposition: form-data; name="username"\r\n'
            'Content-Type: text/plain\r\n'
        ).encode()
        
        field = parser.parse_headers(header_bytes)
        assert field.name == "username"
        assert field.filename is None

    def test_parse_headers_with_filename(self):
        """Test parsing field headers with filename"""
        parser = MultipartParser(b"boundary")
        header_bytes = (
            'Content-Disposition: form-data; name="avatar"; filename="photo.jpg"\r\n'
            'Content-Type: image/jpeg\r\n'
        ).encode()
        
        field = parser.parse_headers(header_bytes)
        assert field.name == "avatar"
        assert field.filename == "photo.jpg"
        assert field.content_type == "image/jpeg"

    @pytest.mark.asyncio
    async def test_parse_stream_simple_field(self):
        """Test parsing a simple text field from stream"""
        boundary = b"----TestBoundary"
        parser = MultipartParser(boundary)
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="username"\r\n'
            b'\r\n'
            b'john_doe\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        chunks = []
        async for chunk in parser.parse_stream(stream()):
            chunks.append(chunk)
        
        assert len(chunks) == 1
        assert chunks[0].field.name == "username"
        assert chunks[0].data == b"john_doe"
        assert chunks[0].is_final is True

    @pytest.mark.asyncio
    async def test_parse_stream_file_field(self):
        """Test parsing a file field from stream"""
        boundary = b"----TestBoundary"
        parser = MultipartParser(boundary)
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="file"; filename="test.txt"\r\n'
            b'Content-Type: text/plain\r\n'
            b'\r\n'
            b'file contents here\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        chunks = []
        async for chunk in parser.parse_stream(stream()):
            chunks.append(chunk)
        
        assert len(chunks) == 1
        assert chunks[0].field.name == "file"
        assert chunks[0].field.filename == "test.txt"
        assert chunks[0].field.content_type == "text/plain"
        assert b"file contents" in chunks[0].data
        assert chunks[0].is_final is True

    @pytest.mark.asyncio
    async def test_parse_stream_multiple_fields(self):
        """Test parsing multiple fields from stream"""
        boundary = b"----TestBoundary"
        parser = MultipartParser(boundary)
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="field1"\r\n'
            b'\r\n'
            b'value1\r\n'
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="field2"\r\n'
            b'\r\n'
            b'value2\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        chunks = []
        async for chunk in parser.parse_stream(stream()):
            chunks.append(chunk)
        
        assert len(chunks) == 2
        assert chunks[0].field.name == "field1"
        assert chunks[1].field.name == "field2"

    @pytest.mark.asyncio
    async def test_parse_stream_chunked(self):
        """Test parsing stream that arrives in chunks"""
        boundary = b"----TestBoundary"
        parser = MultipartParser(boundary)
        
        part1 = b'------TestBoundary\r\n'
        part2 = b'Content-Disposition: form-data; name="data"\r\n'
        part3 = b'\r\n'
        part4 = b'chunked_value\r\n'
        part5 = b'------TestBoundary--\r\n'
        
        async def stream():
            yield part1
            yield part2
            yield part3
            yield part4
            yield part5
        
        chunks = []
        async for chunk in parser.parse_stream(stream()):
            chunks.append(chunk)
        
        assert len(chunks) == 1
        assert chunks[0].field.name == "data"
        assert chunks[0].data == b"chunked_value"


class TestStreamingFileUpload:
    """Test StreamingFileUpload"""

    @pytest.mark.asyncio
    async def test_upload_small_file(self):
        """Test uploading small file (stays in memory)"""
        field = FormField(
            name="avatar",
            filename="photo.jpg",
            content_type="image/jpeg"
        )
        upload = StreamingFileUpload(field, temp_threshold=1024 * 1024)
        
        await upload.write(b"small_file_data")
        uploaded = await upload.finalize()
        
        assert uploaded.filename == "photo.jpg"
        assert uploaded.content_type == "image/jpeg"
        assert uploaded.size == len(b"small_file_data")
        assert uploaded.data == b"small_file_data"
        assert uploaded.temp_path is None

    @pytest.mark.asyncio
    async def test_upload_large_file(self):
        """Test uploading large file (switches to temp file)"""
        field = FormField(
            name="large_file",
            filename="big.txt",
            content_type="text/plain"
        )
        upload = StreamingFileUpload(field, temp_threshold=10)
        
        large_data = b"x" * 1000
        await upload.write(large_data)
        uploaded = await upload.finalize()
        
        assert uploaded.filename == "big.txt"
        assert uploaded.size == 1000
        assert uploaded.temp_path is not None
        assert uploaded.data is None
        
        # Clean up
        uploaded.cleanup()

    @pytest.mark.asyncio
    async def test_upload_chunked(self):
        """Test uploading file in chunks"""
        field = FormField(name="file", filename="data.bin")
        upload = StreamingFileUpload(field)
        
        await upload.write(b"chunk1")
        await upload.write(b"chunk2")
        await upload.write(b"chunk3")
        uploaded = await upload.finalize()
        
        assert uploaded.size == len(b"chunk1chunk2chunk3")
        assert uploaded.data == b"chunk1chunk2chunk3"


class TestUploadedFile:
    """Test UploadedFile"""

    @pytest.mark.asyncio
    async def test_uploaded_file_read_memory(self):
        """Test reading file from memory"""
        uf = UploadedFile(
            filename="test.txt",
            content_type="text/plain",
            size=5,
            data=b"hello"
        )
        data = await uf.read()
        assert data == b"hello"

    @pytest.mark.asyncio
    async def test_uploaded_file_save(self, tmp_path):
        """Test saving uploaded file"""
        uf = UploadedFile(
            filename="test.txt",
            content_type="text/plain",
            size=5,
            data=b"hello"
        )
        dest = tmp_path / "saved.txt"
        await uf.save(str(dest))
        
        assert dest.read_bytes() == b"hello"

    def test_uploaded_file_cleanup(self):
        """Test cleanup of uploaded file"""
        uf = UploadedFile(
            filename="test.txt",
            content_type="text/plain",
            size=0,
            data=b""
        )
        uf.cleanup()  # Should not raise


class TestParseMultipart:
    """Test parse_multipart convenience function"""

    @pytest.mark.asyncio
    async def test_parse_multipart_text_fields(self):
        """Test parsing multipart with text fields"""
        boundary = b"----TestBoundary"
        content_type = f"multipart/form-data; boundary=----TestBoundary"
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="name"\r\n'
            b'\r\n'
            b'Alice\r\n'
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="age"\r\n'
            b'\r\n'
            b'30\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        result = await parse_multipart(content_type, stream())
        assert "fields" in result
        assert result["fields"]["name"] == "Alice"
        assert result["fields"]["age"] == "30"

    @pytest.mark.asyncio
    async def test_parse_multipart_with_file(self):
        """Test parsing multipart with file field"""
        boundary = b"----TestBoundary"
        content_type = f"multipart/form-data; boundary=----TestBoundary"
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="file"; filename="doc.txt"\r\n'
            b'Content-Type: text/plain\r\n'
            b'\r\n'
            b'file content\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        result = await parse_multipart(content_type, stream())
        assert "files" in result
        assert "file" in result["files"]
        assert result["files"]["file"].filename == "doc.txt"

    @pytest.mark.asyncio
    async def test_parse_multipart_with_callbacks(self):
        """Test parsing multipart with callbacks"""
        boundary = b"----TestBoundary"
        content_type = f"multipart/form-data; boundary=----TestBoundary"
        
        body = (
            b'------TestBoundary\r\n'
            b'Content-Disposition: form-data; name="name"\r\n'
            b'\r\n'
            b'Bob\r\n'
            b'------TestBoundary--\r\n'
        )
        
        async def stream():
            yield body
        
        fields_received = []
        
        def on_field(name, value):
            fields_received.append((name, value))
        
        result = await parse_multipart(content_type, stream(), on_field=on_field)
        assert len(fields_received) == 1
        assert fields_received[0] == ("name", "Bob")