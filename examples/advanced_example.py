"""
Advanced quasar patterns demonstrating:
- Complex graph composition and optimization
- Shared node deduplication
- Multi-stage validation pipelines
- Custom protocol handlers
- Advanced schema validation
- Performance optimization techniques
"""

from quasar import (
    App, Node, Graph, GraphBuilder,
    Schema, Field, ValidationError,
    Response, JSONResponse,
    cpu_bound, Mode
)
from dataclasses import dataclass
from typing import Optional, List
import time


# ============================================================================
# PRODUCTION-OPTIMIZED APP
# ============================================================================

app = App(
    json="orjson",
    strict=True,
    max_body=5_242_880,  # 5MB
    mode=Mode.PROD,  # Production mode
)


# ============================================================================
# ADVANCED GRAPH PATTERNS
# ============================================================================

# Shared nodes - automatically deduplicated
async def metrics_collector(req, ctx):
    """Collect request metrics"""
    if not hasattr(ctx, 'metrics'):
        ctx.metrics = {}
    ctx.metrics['collected_at'] = time.time()


async def security_check(req, ctx):
    """Security validation"""
    # Check for suspicious patterns
    user_agent = req.get_header('user-agent', '')
    if 'bot' in user_agent.lower() and 'googlebot' not in user_agent.lower():
        ctx.metrics['suspicious'] = True


async def auth_jwt(req, ctx):
    """JWT authentication"""
    token = req.get_header('authorization', '').replace('Bearer ', '')
    if not token:
        return Response(b"Unauthorized", status=401)
    
    # In production: verify JWT
    ctx.user_id = "user_123"
    ctx.scopes = ["read", "write"]


async def auth_api_key(req, ctx):
    """API Key authentication"""
    api_key = req.get_header('x-api-key', '')
    if not api_key:
        return Response(b"Forbidden", status=403)
    
    # In production: validate against database
    ctx.api_client = "client_abc"
    ctx.scopes = ["read"]


async def check_quota(req, ctx):
    """Check rate limit quota"""
    # In production: check Redis
    ctx.quota_remaining = 1000
    ctx.quota_reset = int(time.time()) + 3600


async def log_access(req, ctx):
    """Log access for audit"""
    print(f"Access: {ctx.user_id if hasattr(ctx, 'user_id') else 'anonymous'} -> {req.path}")


async def validate_json_schema(req, ctx):
    """Validate JSON body against schema"""
    if req.method in ('POST', 'PUT', 'PATCH'):
        if not req.content_type or 'json' not in req.content_type:
            return Response(b"Content-Type must be application/json", status=400)


async def compress_response(req, ctx):
    """Response compression"""
    # Check Accept-Encoding
    encoding = req.get_header('accept-encoding', '')
    if 'gzip' in encoding:
        ctx.compress = 'gzip'


# Create nodes
metrics = Node(metrics_collector, name="metrics")
security = Node(security_check, name="security")
jwt_auth = Node(auth_jwt, name="jwt_auth")
apikey_auth = Node(auth_api_key, name="apikey_auth")
quota = Node(check_quota, name="quota")
audit = Node(log_access, name="audit")
validate_json = Node(validate_json_schema, name="validate_json")
compress = Node(compress_response, name="compress")


# ============================================================================
# COMPLEX GRAPH COMPOSITION
# ============================================================================

# Base graph shared by all routes
base_graph = metrics >> security >> compress

# Public API graph
public_api_graph = base_graph >> audit

# Authenticated API graph (JWT)
auth_api_graph = base_graph >> jwt_auth >> quota >> audit

# Partner API graph (API key)
partner_api_graph = base_graph >> apikey_auth >> quota >> audit

# Admin graph with extra validation
admin_graph = base_graph >> jwt_auth >> validate_json >> quota >> audit


# ============================================================================
# ADVANCED SCHEMA VALIDATION
# ============================================================================

class AdvancedSchema(Schema):
    """
    Extended schema with custom validators.
    """
    
    def __init__(self, fields, validators=None):
        super().__init__(fields)
        self.custom_validators = validators or []
    
    def validate(self, data):
        """Validate with custom rules"""
        # Standard validation
        super().validate(data)
        
        # Custom validators
        for validator in self.custom_validators:
            validator(data)
        
        return True


def validate_email(data):
    """Custom email validator"""
    if 'email' in data:
        email = data['email']
        if '@' not in email or '.' not in email:
            raise ValidationError(f"Invalid email: {email}")


def validate_password_strength(data):
    """Custom password validator"""
    if 'password' in data:
        password = data['password']
        if len(password) < 8:
            raise ValidationError("Password must be at least 8 characters")
        if not any(c.isupper() for c in password):
            raise ValidationError("Password must contain uppercase letter")


# Create advanced schema
user_schema = AdvancedSchema(
    fields={
        'email': Field('email', str, required=True),
        'password': Field('password', str, required=True),
        'name': Field('name', str, required=True),
        'age': Field('age', int, required=False, default=None),
    },
    validators=[validate_email, validate_password_strength]
)


# ============================================================================
# ROUTES WITH DIFFERENT GRAPHS
# ============================================================================

@app.get("/", graph=public_api_graph)
async def index(ctx):
    """Public endpoint"""
    return {
        "service": "quasar-advanced",
        "version": "1.0.0",
        "metrics": ctx.metrics if hasattr(ctx, 'metrics') else None
    }


@app.get("/api/public/items", graph=public_api_graph)
async def public_items():
    """Public API - no auth required"""
    return {
        "items": [
            {"id": 1, "name": "Item 1", "public": True},
            {"id": 2, "name": "Item 2", "public": True},
        ]
    }


@app.get("/api/items", graph=auth_api_graph)
async def authenticated_items(ctx):
    """Authenticated API - requires JWT"""
    return {
        "items": [
            {"id": 1, "name": "Item 1", "owner": ctx.user_id},
            {"id": 2, "name": "Item 2", "owner": ctx.user_id},
        ],
        "quota": {
            "remaining": ctx.quota_remaining,
            "reset": ctx.quota_reset
        }
    }


@app.post("/api/items", graph=admin_graph)
async def create_item(ctx, name: str, description: str, price: float):
    """Create item - requires auth and validation"""
    return JSONResponse({
        "created": True,
        "item": {
            "name": name,
            "description": description,
            "price": price,
            "owner": ctx.user_id
        }
    }, status=201)


@app.get("/partner/data", graph=partner_api_graph)
async def partner_data(ctx):
    """Partner API - requires API key"""
    return {
        "data": "sensitive_partner_data",
        "client": ctx.api_client,
        "quota": {
            "remaining": ctx.quota_remaining,
            "reset": ctx.quota_reset
        }
    }


# ============================================================================
# CPU-INTENSIVE OPERATIONS
# ============================================================================

@cpu_bound
def complex_calculation(n: int) -> dict:
    """CPU-intensive calculation - runs in thread pool"""
    # Simulate heavy computation
    result = 0
    for i in range(n):
        result += sum(j * j for j in range(1000))
    
    return {
        "computation": "prime_factorization",
        "iterations": n,
        "result": result % 1000000
    }


@app.get("/compute/{iterations:int}", graph=auth_api_graph)
async def compute_endpoint(iterations: int, ctx):
    """
    CPU-intensive endpoint.
    
    Automatically runs in thread pool due to @cpu_bound.
    """
    result = complex_calculation(min(iterations, 100))  # Limit iterations
    result['user'] = ctx.user_id
    return result


# ============================================================================
# BATCH OPERATIONS
# ============================================================================

@dataclass
class BatchRequest:
    """Batch operation request"""
    operations: List[dict]
    transaction: bool = False


@app.post("/api/batch", graph=admin_graph)
async def batch_operations(ctx, req):
    """
    Execute multiple operations in batch.
    
    Advanced use case showing complex request handling.
    """
    data = req.json()
    
    operations = data.get('operations', [])
    results = []
    
    for op in operations:
        # Simulate operation
        results.append({
            "operation": op.get('type'),
            "status": "success",
            "result": op.get('data')
        })
    
    return {
        "batch_id": f"batch_{int(time.time())}",
        "total": len(operations),
        "results": results,
        "user": ctx.user_id
    }


# ============================================================================
# STREAMING-LIKE RESPONSE (Chunked)
# ============================================================================

@app.get("/api/large-dataset", graph=auth_api_graph)
async def large_dataset(ctx, limit: int = 100):
    """
    Large dataset endpoint.
    
    In production, would stream chunks.
    """
    # Simulate large dataset
    items = [
        {"id": i, "data": f"Item {i}"}
        for i in range(min(limit, 1000))
    ]
    
    return {
        "total": len(items),
        "items": items,
        "user": ctx.user_id,
        "note": "In production, this would stream chunks"
    }


# ============================================================================
# GRAPH COMPOSITION DEMONSTRATION
# ============================================================================

@app.get("/graph-info")
async def graph_info():
    """Show graph compilation information"""
    
    graphs = {
        "base": {
            "nodes": [n.name for n in base_graph.nodes],
            "compiled": base_graph._compiled
        },
        "public_api": {
            "nodes": [n.name for n in public_api_graph.nodes],
            "compiled": public_api_graph._compiled
        },
        "auth_api": {
            "nodes": [n.name for n in auth_api_graph.nodes],
            "compiled": auth_api_graph._compiled
        },
        "partner_api": {
            "nodes": [n.name for n in partner_api_graph.nodes],
            "compiled": partner_api_graph._compiled
        },
        "admin": {
            "nodes": [n.name for n in admin_graph.nodes],
            "compiled": admin_graph._compiled
        }
    }
    
    return {
        "graphs": graphs,
        "note": "Shared nodes are automatically deduplicated during compilation"
    }


# ============================================================================
# PERFORMANCE MONITORING
# ============================================================================

@app.get("/metrics")
async def metrics_endpoint(ctx):
    """Expose metrics"""
    return {
        "arena": ctx.stats,
        "request_metrics": ctx.metrics if hasattr(ctx, 'metrics') else None,
        "app": {
            "compiled": app._compiled,
            "frozen": app._frozen,
            "routes": len(app._routes),
            "mode": app.mode_config.mode.value
        }
    }


# ============================================================================
# RUN APPLICATION
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("🔥 SATANIC - Advanced Patterns")
    print("="*70)
    print("\nFeatures demonstrated:")
    print("  ✓ Complex graph composition")
    print("  ✓ Shared node deduplication")
    print("  ✓ Multi-authentication strategies")
    print("  ✓ Advanced schema validation")
    print("  ✓ CPU-intensive operations")
    print("  ✓ Batch operations")
    print("  ✓ Production optimization")
    print("\n" + "="*70)
    print("\nTry these endpoints:")
    print("  GET  http://localhost:8000/")
    print("  GET  http://localhost:8000/api/public/items")
    print("  GET  http://localhost:8000/api/items")
    print("       (header: Authorization: Bearer token)")
    print("  GET  http://localhost:8000/partner/data")
    print("       (header: X-API-Key: your-key)")
    print("  GET  http://localhost:8000/compute/50")
    print("       (header: Authorization: Bearer token)")
    print("  GET  http://localhost:8000/graph-info")
    print("  GET  http://localhost:8000/metrics")
    print("\n" + "="*70 + "\n")
    
    app.run(host="127.0.0.1", port=8000, workers=4)
