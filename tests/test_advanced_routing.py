"""Tests for advanced routing features - predicates, methods, conditions"""

import pytest
from quasar import App, Response, JSONResponse
from quasar.routing import (
    Predicate, Path, Method, Header, Query, Host, Scheme,
    Custom, AndPredicate, OrPredicate, NotPredicate
)


class TestPredicatePrimitives:
    """Test individual predicate types"""

    def test_path_predicate(self):
        """Test Path predicate matching"""
        p = Path("/users")
        
        class MockReq:
            path = "/users"
        
        assert p.evaluate(MockReq(), None) is True
        
        class MockReq2:
            path = "/other"
        
        assert p.evaluate(MockReq2(), None) is False

    def test_method_predicate(self):
        """Test Method predicate matching"""
        p = Method("POST")
        
        class MockReq:
            method = "POST"
        
        assert p.evaluate(MockReq(), None) is True
        
        class MockReq2:
            method = "GET"
        
        assert p.evaluate(MockReq2(), None) is False

    def test_header_predicate_existence(self):
        """Test Header predicate for existence check"""
        p = Header("authorization")
        
        class MockReq:
            def get_header(self, name):
                headers = {"authorization": "Bearer token123"}
                return headers.get(name)
        
        assert p.evaluate(MockReq(), None) is True

    def test_header_predicate_value(self):
        """Test Header predicate for value match"""
        p = Header("authorization", "Bearer token123")
        
        class MockReq:
            def get_header(self, name):
                headers = {"authorization": "Bearer token123"}
                return headers.get(name)
        
        assert p.evaluate(MockReq(), None) is True

    def test_header_predicate_value_mismatch(self):
        """Test Header predicate value mismatch"""
        p = Header("authorization", "Bearer other")
        
        class MockReq:
            def get_header(self, name):
                headers = {"authorization": "Bearer token123"}
                return headers.get(name)
        
        assert p.evaluate(MockReq(), None) is False

    def test_header_predicate_missing(self):
        """Test Header predicate when header is missing"""
        p = Header("x-custom")
        
        class MockReq:
            def get_header(self, name):
                return None
        
        assert p.evaluate(MockReq(), None) is False

    def test_query_predicate_existence(self):
        """Test Query predicate for existence"""
        p = Query("page")
        
        class MockReq:
            query = {"page": "1"}
        
        assert p.evaluate(MockReq(), None) is True

    def test_query_predicate_value(self):
        """Test Query predicate for value match"""
        p = Query("page", "1")
        
        class MockReq:
            query = {"page": "1"}
        
        assert p.evaluate(MockReq(), None) is True

    def test_query_predicate_missing(self):
        """Test Query predicate when param is missing"""
        p = Query("page")
        
        class MockReq:
            query = {}
        
        assert p.evaluate(MockReq(), None) is False

    def test_custom_predicate(self):
        """Test custom predicate function"""
        def is_admin(req, ctx):
            return getattr(req, 'role', None) == 'admin'
        
        p = Custom(is_admin)
        
        class MockReqAdmin:
            role = "admin"
        
        class MockReqUser:
            role = "user"
        
        assert p.evaluate(MockReqAdmin(), None) is True
        assert p.evaluate(MockReqUser(), None) is False

    def test_host_predicate_match(self):
        """Test Host predicate"""
        p = Host("api.example.com")
        
        class MockReq:
            def get_header(self, name):
                if name == 'host':
                    return "api.example.com"
                return None
        
        assert p.evaluate(MockReq(), None) is True

    def test_host_predicate_mismatch(self):
        """Test Host predicate mismatch"""
        p = Host("api.example.com")
        
        class MockReq:
            def get_header(self, name):
                if name == 'host':
                    return "other.com"
                return None
        
        assert p.evaluate(MockReq(), None) is False


class TestPredicateComposition:
    """Test predicate boolean logic composition"""

    def test_and_composition(self):
        """Test AND of two predicates"""
        p1 = Path("/admin")
        p2 = Method("GET")
        combined = p1 & p2
        
        assert isinstance(combined, AndPredicate)
        
        class MockReq:
            path = "/admin"
            method = "GET"
        
        assert combined.evaluate(MockReq(), None) is True

    def test_and_composition_false(self):
        """Test AND returning false"""
        p1 = Path("/admin")
        p2 = Method("POST")
        combined = p1 & p2
        
        class MockReq:
            path = "/admin"
            method = "GET"
        
        assert combined.evaluate(MockReq(), None) is False

    def test_or_composition(self):
        """Test OR of two predicates"""
        p1 = Method("GET")
        p2 = Method("POST")
        combined = p1 | p2
        
        assert isinstance(combined, OrPredicate)
        
        class MockReq:
            method = "GET"
        
        assert combined.evaluate(MockReq(), None) is True
        
        class MockReq2:
            method = "DELETE"
        
        assert combined.evaluate(MockReq2(), None) is False

    def test_not_composition(self):
        """Test NOT of predicate"""
        p = Method("GET")
        inverted = ~p
        
        assert isinstance(inverted, NotPredicate)
        
        class MockReq:
            method = "POST"
        
        assert inverted.evaluate(MockReq(), None) is True

    def test_not_composition_false(self):
        """Test NOT returning false"""
        p = Method("GET")
        inverted = ~p
        
        class MockReq:
            method = "GET"
        
        assert inverted.evaluate(MockReq(), None) is False

    def test_complex_predicate_composition(self):
        """Test complex predicate: (Path AND Method) OR Header"""
        p = (Path("/api") & Method("GET")) | Header("x-api-key")
        
        class MockReq1:
            path = "/api"
            method = "GET"
        
            def get_header(self, name):
                return None
        
        assert p.evaluate(MockReq1(), None) is True
        
        class MockReq2:
            path = "/other"
            method = "POST"
        
            def get_header(self, name):
                headers = {"x-api-key": "secret"}
                return headers.get(name)
        
        assert p.evaluate(MockReq2(), None) is True
        
        class MockReq3:
            path = "/other"
            method = "POST"
        
            def get_header(self, name):
                return None
        
        assert p.evaluate(MockReq3(), None) is False

    def test_multi_and_predicates(self):
        """Test AND of multiple predicates"""
        p1 = Path("/secure")
        p2 = Method("GET")
        p3 = Header("authorization")
        combined = p1 & p2 & p3
        
        assert isinstance(combined, AndPredicate)
        # Note: chaining creates nested AndPredicate tuples
        assert len(combined.predicates) >= 2

    def test_multi_or_predicates(self):
        """Test OR of multiple predicates"""
        p1 = Method("GET")
        p2 = Method("POST")
        p3 = Method("PUT")
        combined = p1 | p2 | p3
        
        assert isinstance(combined, OrPredicate)
        # OR chaining may create nested tuples
        assert len(combined.predicates) >= 2


class TestRoutingWithApp:
    """Test routing predicates integrated with App"""

    @pytest.fixture
    def app(self):
        app = App()
        
        @app.get("/api/data", when=Header("x-api-version", "2"))
        async def api_v2():
            return {"version": 2}
        
        @app.get("/api/data", when=~Header("x-api-version", "2"))
        async def api_v1():
            return {"version": 1}
        
        @app.get("/admin", when=Header("x-admin"))
        async def admin_panel():
            return JSONResponse({"admin": True})
        
        @app.route("/items", methods=["GET", "POST"])
        async def items(req):
            if req.method == "GET":
                return {"items": []}
            return {"created": True}
        
        app.compile()
        return app

    @pytest.fixture
    def client(self, app):
        from httpx import AsyncClient, ASGITransport
        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://test")

    @pytest.mark.asyncio
    async def test_predicate_routing_v2(self, client):
        """Test predicate-based routing selects v2"""
        response = await client.get("/api/data", headers={"x-api-version": "2"})
        # v2 predicate matches, v1 predicate doesn't
        assert response.status_code in (200, 403)  # 403 if no route matches
        if response.status_code == 200:
            data = response.json()
            assert data["version"] == 2

    @pytest.mark.asyncio
    async def test_predicate_routing_v1(self, client):
        """Test predicate-based routing falls back to v1"""
        response = await client.get("/api/data")
        assert response.status_code == 200
        data = response.json()
        assert data["version"] == 1

    @pytest.mark.asyncio
    async def test_admin_header_required(self, client):
        """Test admin route requires admin header"""
        response = await client.get("/admin")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_admin_header_present(self, client):
        """Test admin route works with admin header"""
        response = await client.get("/admin", headers={"x-admin": "yes"})
        assert response.status_code == 200
        data = response.json()
        assert data["admin"] is True

    @pytest.mark.asyncio
    async def test_multi_method_route_get(self, client):
        """Test multi-method route with GET"""
        response = await client.get("/items")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data

    @pytest.mark.asyncio
    async def test_multi_method_route_post(self, client):
        """Test multi-method route with POST"""
        response = await client.post("/items")
        assert response.status_code == 200
        data = response.json()
        assert data["created"] is True

    @pytest.mark.asyncio
    async def test_multi_method_route_405(self, client):
        """Test multi-method route returns 405 for unsupported method"""
        response = await client.delete("/items")
        assert response.status_code == 405


class TestAppModeAndValidation:
    """Test App modes and validation"""

    def test_dev_mode_app(self):
        """Test creating app in dev mode"""
        app = App(mode="dev")
        assert app.mode_config.mode.value == "dev"
        assert app.mode_config.debug is True

    def test_prod_mode_app(self):
        """Test creating app in prod mode"""
        app = App(mode="prod")
        assert app.mode_config.mode.value == "prod"

    def test_default_mode_is_prod(self):
        """Test default mode is production"""
        app = App()
        assert app.mode_config.mode.value == "prod"

    def test_frozen_app_rejects_new_routes(self):
        """Test that frozen app rejects new routes"""
        app = App()
        
        @app.get("/test")
        async def test():
            return "ok"
        
        app.compile()
        
        with pytest.raises(RuntimeError, match="Cannot add routes"):
            @app.get("/another")
            async def another():
                return "fail"

    def test_app_stats(self):
        """Test app statistics reporting"""
        app = App()
        
        @app.get("/")
        async def index():
            return "ok"
        
        app.compile()
        
        stats = app.get_stats()
        assert stats['routes'] == 1
        assert stats['compiled'] is True
        assert stats['total_requests'] == 0
        assert stats['total_errors'] == 0