"""Basic tests for quasar framework"""

import pytest
from quasar import App, Node, Graph, Response, JSONResponse
from quasar.routing import Path, Method, Header


@pytest.fixture
def app():
    """Create test app"""
    app = App()
    
    @app.get("/")
    async def index():
        return "hello"
    
    @app.get("/users/{id:int}")
    async def get_user(id: int):
        return {"user_id": id}
    
    @app.post("/users")
    async def create_user(name: str):
        return {"name": name}
    
    app.compile()
    return app


@pytest.fixture
def client(app):
    """Create test client"""
    from httpx import AsyncClient, ASGITransport
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_basic_route(client):
    """Test basic GET route"""
    response = await client.get("/")
    assert response.status_code == 200
    assert response.text == "hello"


@pytest.mark.asyncio
async def test_path_params(client):
    """Test path parameter extraction and type conversion"""
    response = await client.get("/users/123")
    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == 123


@pytest.mark.asyncio
async def test_post_json(client):
    """Test POST with JSON body"""
    response = await client.post("/users", json={"name": "Alice"})
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Alice"


@pytest.mark.asyncio
async def test_404(client):
    """Test 404 for non-existent route"""
    response = await client.get("/nonexistent")
    assert response.status_code == 404


def test_graph_composition():
    """Test execution graph composition"""
    async def node1(req, ctx):
        ctx.value = 1
    
    async def node2(req, ctx):
        ctx.value += 1
    
    n1 = Node(node1)
    n2 = Node(node2)
    
    graph = n1 >> n2
    assert len(graph.nodes) == 2


def test_predicate_composition():
    """Test predicate boolean logic"""
    p1 = Path("/test")
    p2 = Method("GET")
    
    combined = p1 & p2
    assert isinstance(combined, type(p1 & p2))


def test_response_normalization():
    """Test response type normalization"""
    from quasar.response import normalize_response
    
    # Bytes
    r = normalize_response(b"hello")
    assert r.body == b"hello"
    
    # String
    r = normalize_response("hello")
    assert r.body == b"hello"
    
    # Dict
    r = normalize_response({"key": "value"})
    assert isinstance(r, JSONResponse)
    
    # Tuple (status, body)
    r = normalize_response((404, b"Not Found"))
    assert r.status == 404
    assert r.body == b"Not Found"


def test_app_compilation():
    """Test app compilation"""
    app = App()
    
    @app.get("/test")
    async def test():
        return "ok"
    
    assert not app._compiled
    app.compile()
    assert app._compiled
    assert app._frozen


def test_context():
    """Test request context"""
    from quasar._core import CArena
    from quasar import Context
    
    arena = CArena()
    ctx = Context(arena)
    
    ctx.value = "test"
    ctx.number = 123
    
    assert ctx.value == "test"
    assert ctx.number == 123
    assert ctx.get("value") == "test"
    assert ctx.get("missing", "default") == "default"


def test_router():
    """Test C router"""
    from quasar._core import CRouter
    
    router = CRouter()
    
    # Add routes
    router.add_route("/users/{id:int}", 0, lambda: "handler1")
    router.add_route("/posts/{id:int}/comments/{cid:int}", 1, lambda: "handler2")
    router.compile()
    
    # Match routes
    route_id, params = router.match("/users/123")
    assert route_id == 0
    assert params["id"] == "123"
    
    route_id, params = router.match("/posts/456/comments/789")
    assert route_id == 1
    assert params["id"] == "456"
    assert params["cid"] == "789"
    
    # No match
    route_id, params = router.match("/nonexistent")
    assert route_id is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
