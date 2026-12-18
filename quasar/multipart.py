"""Streaming multipart/form-data parser"""

from typing import AsyncIterator, Optional, Callable, Dict, Any
import re
import tempfile
import os
from dataclasses import dataclass


@dataclass
class FormField:
    """Single form field"""
    name: str
    filename: Optional[str] = None
    content_type: Optional[str] = None
    headers: Optional[Dict[str, str]] = None


@dataclass
class FileChunk:
    """Chunk of file data"""
    field: FormField
    data: bytes
    is_final: bool = False


class MultipartParser:
    """
    Streaming multipart/form-data parser.
    
    Parses without buffering entire files in memory.
    """
    
    def __init__(
        self,
        boundary: bytes,
        max_field_size: int = 1024 * 1024,  # 1MB
        temp_file_threshold: int = 10 * 1024,  # 10KB
    ):
        self.boundary = boundary
        self.delimiter = b'--' + boundary
        self.delimiter_end = self.delimiter + b'--'
        self.max_field_size = max_field_size
        self.temp_file_threshold = temp_file_threshold
        
        self.buffer = b''
        self.current_field: Optional[FormField] = None
        self.field_data = b''
    
    @classmethod
    def from_content_type(cls, content_type: str, **kwargs) -> 'MultipartParser':
        """Create parser from Content-Type header"""
        # Extract boundary from content-type
        match = re.search(r'boundary=([^;]+)', content_type)
        if not match:
            raise ValueError("No boundary found in Content-Type")
        
        boundary = match.group(1).strip('"').encode('utf-8')
        return cls(boundary, **kwargs)
    
    def parse_headers(self, header_bytes: bytes) -> FormField:
        """Parse field headers"""
        headers = {}
        lines = header_bytes.decode('utf-8').strip().split('\r\n')
        
        for line in lines:
            if ':' in line:
                key, value = line.split(':', 1)
                headers[key.strip().lower()] = value.strip()
        
        # Parse Content-Disposition
        disposition = headers.get('content-disposition', '')
        name_match = re.search(r'name="([^"]+)"', disposition)
        filename_match = re.search(r'filename="([^"]+)"', disposition)
        
        field = FormField(
            name=name_match.group(1) if name_match else 'unknown',
            filename=filename_match.group(1) if filename_match else None,
            content_type=headers.get('content-type'),
            headers=headers
        )
        
        return field
    
    async def parse_stream(
        self,
        stream: AsyncIterator[bytes]
    ) -> AsyncIterator[FileChunk]:
        """
        Parse multipart stream.
        
        Yields FileChunk objects as data arrives.
        """
        async for chunk in stream:
            self.buffer += chunk
            
            # Process buffer
            while True:
                if self.current_field is None:
                    # Look for field boundary
                    idx = self.buffer.find(self.delimiter)
                    
                    if idx == -1:
                        # Need more data
                        break
                    
                    # Check for end delimiter
                    if self.buffer[idx:idx + len(self.delimiter_end)] == self.delimiter_end:
                        # End of multipart
                        return
                    
                    # Skip delimiter and CRLF
                    start = idx + len(self.delimiter) + 2
                    
                    # Find end of headers (double CRLF)
                    headers_end = self.buffer.find(b'\r\n\r\n', start)
                    
                    if headers_end == -1:
                        # Need more data
                        break
                    
                    # Parse headers
                    header_bytes = self.buffer[start:headers_end]
                    self.current_field = self.parse_headers(header_bytes)
                    
                    # Move buffer past headers
                    self.buffer = self.buffer[headers_end + 4:]
                    self.field_data = b''
                
                else:
                    # Reading field data
                    # Look for next boundary
                    boundary_idx = self.buffer.find(b'\r\n' + self.delimiter)
                    
                    if boundary_idx == -1:
                        # No boundary yet - yield buffered data
                        # Keep some data in buffer in case boundary is split
                        if len(self.buffer) > len(self.delimiter) + 10:
                            chunk_size = len(self.buffer) - len(self.delimiter) - 10
                            chunk_data = self.buffer[:chunk_size]
                            self.buffer = self.buffer[chunk_size:]
                            
                            yield FileChunk(
                                field=self.current_field,
                                data=chunk_data,
                                is_final=False
                            )
                        
                        break
                    else:
                        # Found boundary - field complete
                        final_data = self.buffer[:boundary_idx]
                        
                        yield FileChunk(
                            field=self.current_field,
                            data=final_data,
                            is_final=True
                        )
                        
                        # Move past boundary
                        self.buffer = self.buffer[boundary_idx + 2:]
                        self.current_field = None


class StreamingFileUpload:
    """
    Handle streaming file upload.
    
    Automatically writes large files to temp storage.
    """
    
    def __init__(
        self,
        field: FormField,
        temp_dir: Optional[str] = None,
        temp_threshold: int = 10 * 1024
    ):
        self.field = field
        self.temp_dir = temp_dir
        self.temp_threshold = temp_threshold
        
        self.size = 0
        self.buffer = b''
        self.temp_file: Optional[Any] = None
        self.temp_path: Optional[str] = None
    
    async def write(self, data: bytes) -> None:
        """Write chunk of data"""
        self.size += len(data)
        
        if self.temp_file:
            # Already using temp file
            self.temp_file.write(data)
        elif self.size > self.temp_threshold:
            # Switch to temp file
            self.temp_file = tempfile.NamedTemporaryFile(
                mode='wb',
                delete=False,
                dir=self.temp_dir
            )
            self.temp_path = self.temp_file.name
            
            # Write buffered data
            if self.buffer:
                self.temp_file.write(self.buffer)
                self.buffer = b''
            
            # Write new data
            self.temp_file.write(data)
        else:
            # Buffer in memory
            self.buffer += data
    
    async def finalize(self) -> 'UploadedFile':
        """Finalize upload and return file object"""
        if self.temp_file:
            self.temp_file.close()
        
        return UploadedFile(
            filename=self.field.filename or 'upload',
            content_type=self.field.content_type,
            size=self.size,
            temp_path=self.temp_path,
            data=self.buffer if not self.temp_file else None
        )


@dataclass
class UploadedFile:
    """Uploaded file reference"""
    filename: str
    content_type: Optional[str]
    size: int
    temp_path: Optional[str] = None
    data: Optional[bytes] = None
    
    async def read(self) -> bytes:
        """Read file contents"""
        if self.data is not None:
            return self.data
        
        if self.temp_path:
            with open(self.temp_path, 'rb') as f:
                return f.read()
        
        return b''
    
    async def save(self, path: str) -> None:
        """Save to permanent location"""
        if self.temp_path:
            # Move temp file
            os.rename(self.temp_path, path)
            self.temp_path = None
        else:
            # Write from memory
            with open(path, 'wb') as f:
                f.write(self.data or b'')
    
    def cleanup(self) -> None:
        """Delete temporary file"""
        if self.temp_path and os.path.exists(self.temp_path):
            os.unlink(self.temp_path)
            self.temp_path = None


async def parse_multipart(
    content_type: str,
    stream: AsyncIterator[bytes],
    on_field: Optional[Callable[[str, str], None]] = None,
    on_file: Optional[Callable[[UploadedFile], None]] = None,
    temp_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parse multipart form data.
    
    Args:
        content_type: Content-Type header value
        stream: Async iterator of request body chunks
        on_field: Callback for text fields
        on_file: Callback for file fields
        temp_dir: Directory for temp files
    
    Returns:
        Dictionary of fields and files
    """
    parser = MultipartParser.from_content_type(content_type)
    
    fields = {}
    files = {}
    current_upload: Optional[StreamingFileUpload] = None
    
    async for chunk in parser.parse_stream(stream):
        if chunk.field.filename:
            # File field
            if current_upload is None or current_upload.field.name != chunk.field.name:
                # Start new file
                if current_upload:
                    uploaded = await current_upload.finalize()
                    files[current_upload.field.name] = uploaded
                    if on_file:
                        on_file(uploaded)
                
                current_upload = StreamingFileUpload(chunk.field, temp_dir=temp_dir)
            
            await current_upload.write(chunk.data)
            
            if chunk.is_final and current_upload:
                uploaded = await current_upload.finalize()
                files[current_upload.field.name] = uploaded
                if on_file:
                    on_file(uploaded)
                current_upload = None
        else:
            # Text field
            if chunk.field.name not in fields:
                fields[chunk.field.name] = b''
            
            fields[chunk.field.name] += chunk.data
            
            if chunk.is_final:
                value = fields[chunk.field.name].decode('utf-8')
                fields[chunk.field.name] = value
                if on_field:
                    on_field(chunk.field.name, value)
    
    return {'fields': fields, 'files': files}