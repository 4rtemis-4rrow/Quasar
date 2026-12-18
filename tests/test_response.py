"""Tests for response types and normalization"""

import json as json_module
import pytest
from quasar import (
    Response, JSONResponse, HTMLResponse, TextResponse,
    RedirectResponse, normalize_response
)


class TestResponse:
    """Test base Response class"""

    def test_response_defaults(self):
        """Test default response values"""
        r = Response()
        assert r.status == 200
        assert r.body == b''
        assert r.headers == {}

    def test_response_with_body(self):
        """Test response with body"""
        r = Response(b"hello")
        assert r.body == b"hello"
        assert r.status == 200

    def test_response_with_string_body(self):
        """Test response auto-encodes string body"""
        r = Response("hello")
        assert r.body == b"hello"
        assert r.headers.get('content-type') == 'text/plain; charset=utf-8'

    def test_response_with_status(self):
        """Test response with custom status"""
        r = Response(b"Not Found", status=404)
        assert r.status == 404
        assert r.body == b"Not Found"

    def test_response_with_headers(self):
        """Test response with custom headers"""
        r = Response(b"data", headers={"x-custom": "value"})
        assert r.headers["x-custom"] == "value"

    def test_response_repr(self):
        """Test response repr"""
        r = Response(b"hello")
        assert repr(r) == "<Response 200 5 bytes>"


class TestJSONResponse:
    """Test JSONResponse class"""

    def test_json_response_dict(self):
        """Test JSON response from dict"""
        r = JSONResponse({"key": "value"})
        assert r.status == 200
        assert r.headers.get('content-type') == 'application/json'
        json = json_module.loads(r.body)
        assert json == {"key": "value"}

    def test_json_response_list(self):
        """Test JSON response from list"""
        r = JSONResponse([1, 2, 3])
        json = json_module.loads(r.body)
        assert json == [1, 2, 3]

    def test_json_response_custom_status(self):
        """Test JSON response with custom status"""
        r = JSONResponse({"error": "bad"}, status=400)
        assert r.status == 400

    def test_json_response_custom_headers(self):
        """Test JSON response with custom headers"""
        r = JSONResponse({}, headers={"x-request-id": "abc"})
        assert r.headers.get("x-request-id") == "abc"

    def test_json_response_none(self):
        """Test JSON response with None"""
        r = JSONResponse(None)
        assert r.body is not None


class TestHTMLResponse:
    """Test HTMLResponse class"""

    def test_html_response(self):
        """Test HTML response"""
        r = HTMLResponse("<h1>Hello</h1>")
        assert r.status == 200
        assert r.body == b"<h1>Hello</h1>"
        assert r.headers.get('content-type') == 'text/html; charset=utf-8'

    def test_html_response_custom_status(self):
        """Test HTML response with custom status"""
        r = HTMLResponse("<h1>Error</h1>", status=500)
        assert r.status == 500


class TestTextResponse:
    """Test TextResponse class"""

    def test_text_response(self):
        """Test text response"""
        r = TextResponse("Hello, World!")
        assert r.status == 200
        assert r.body == b"Hello, World!"
        assert r.headers.get('content-type') == 'text/plain; charset=utf-8'

    def test_text_response_custom_status(self):
        """Test text response with custom status"""
        r = TextResponse("Not Found", status=404)
        assert r.status == 404


class TestRedirectResponse:
    """Test RedirectResponse class"""

    def test_redirect_response(self):
        """Test redirect response"""
        r = RedirectResponse("/new-location")
        assert r.status == 307
        assert r.headers.get('location') == '/new-location'

    def test_redirect_response_custom_status(self):
        """Test redirect with custom status"""
        r = RedirectResponse("/permanent", status=301)
        assert r.status == 301

    def test_redirect_response_external(self):
        """Test redirect to external URL"""
        r = RedirectResponse("https://example.com")
        assert r.headers.get('location') == 'https://example.com'


class TestNormalizeResponse:
    """Test response normalization"""

    def test_normalize_response_object(self):
        """Test normalizing a Response object returns it as-is"""
        r = Response(b"data")
        result = normalize_response(r)
        assert result is r

    def test_normalize_bytes(self):
        """Test normalizing bytes"""
        r = normalize_response(b"hello")
        assert isinstance(r, Response)
        assert r.body == b"hello"

    def test_normalize_string(self):
        """Test normalizing string"""
        r = normalize_response("hello")
        assert isinstance(r, Response)
        assert r.body == b"hello"

    def test_normalize_dict(self):
        """Test normalizing dict returns JSONResponse"""
        r = normalize_response({"key": "value"})
        assert isinstance(r, JSONResponse)

    def test_normalize_tuple_2_status_body(self):
        """Test normalizing (status, body) tuple"""
        r = normalize_response((404, b"Not Found"))
        assert r.status == 404
        assert r.body == b"Not Found"

    def test_normalize_tuple_2_status_dict(self):
        """Test normalizing (status, dict) tuple"""
        r = normalize_response((201, {"id": 1}))
        assert r.status == 201
        assert isinstance(r, JSONResponse)

    def test_normalize_tuple_3_status_headers_body(self):
        """Test normalizing (status, headers, body) tuple"""
        r = normalize_response((200, {"x-custom": "v"}, b"data"))
        assert r.status == 200
        assert r.headers.get("x-custom") == "v"
        assert r.body == b"data"

    def test_normalize_tuple_3_status_headers_dict(self):
        """Test normalizing (status, headers, dict) tuple"""
        r = normalize_response((200, {"x-custom": "v"}, {"key": "val"}))
        assert isinstance(r, JSONResponse)
        assert r.headers.get("x-custom") == "v"

    def test_normalize_integer(self):
        """Test normalizing integer (stringified)"""
        r = normalize_response(42)
        assert r.body == b"42"

    def test_normalize_none(self):
        """Test normalizing None"""
        r = normalize_response(None)
        assert r.body == b"None"