"""Route blueprints for modular application organization"""

from typing import Callable, Optional, List, Dict, Any, Union
from .graph import Graph, Node
from .routing import Predicate


class Blueprint:
    """
    Blueprint for organizing routes into modules.
    
    Similar to Flask blueprints but with quasar's execution graphs.
    """
    
    def __init__(
        self,
        name: str,
        url_prefix: str = "",
        graph: Optional[Graph] = None,
        predicate: Optional[Predicate] = None,
    ):
        self.name = name
        self.url_prefix = url_prefix.rstrip('/')
        self.base_graph = graph
        self.base_predicate = predicate
        
        self._routes: List[Dict[str, Any]] = []
        self._before_request: List[Callable] = []
        self._after_request: List[Callable] = []
        self._error_handlers: Dict[type, Callable] = {}
        self._nested_blueprints: List['Blueprint'] = []
    
    def route(
        self,
        pattern: str,
        handler: Optional[Callable] = None,
        methods: Optional[List[str]] = None,
        graph: Optional[Graph] = None,
        when: Optional[Predicate] = None,
        **kwargs
    ):
        """Register a route"""
        def decorator(func: Callable):
            # Combine URL prefix with pattern
            full_pattern = self.url_prefix + pattern
            
            # Combine graphs
            combined_graph = None
            if self.base_graph and graph:
                # Chain: base_graph >> route_graph
                from .graph import Graph as GraphClass
                combined_graph = GraphClass(self.base_graph.nodes + graph.nodes)
            elif self.base_graph:
                combined_graph = self.base_graph
            elif graph:
                combined_graph = graph
            
            # Combine predicates
            combined_predicate = None
            if self.base_predicate and when:
                combined_predicate = self.base_predicate & when
            elif self.base_predicate:
                combined_predicate = self.base_predicate
            elif when:
                combined_predicate = when
            
            self._routes.append({
                'pattern': full_pattern,
                'handler': func,
                'methods': methods or ['GET'],
                'graph': combined_graph,
                'predicate': combined_predicate,
                **kwargs
            })
            
            return func
        
        if handler is not None:
            return decorator(handler)
        return decorator
    
    def get(self, pattern: str, **kwargs):
        """Register GET route"""
        return self.route(pattern, methods=['GET'], **kwargs)
    
    def post(self, pattern: str, **kwargs):
        """Register POST route"""
        return self.route(pattern, methods=['POST'], **kwargs)
    
    def put(self, pattern: str, **kwargs):
        """Register PUT route"""
        return self.route(pattern, methods=['PUT'], **kwargs)
    
    def delete(self, pattern: str, **kwargs):
        """Register DELETE route"""
        return self.route(pattern, methods=['DELETE'], **kwargs)
    
    def patch(self, pattern: str, **kwargs):
        """Register PATCH route"""
        return self.route(pattern, methods=['PATCH'], **kwargs)
    
    def before_request(self, func: Callable):
        """Register before request handler"""
        self._before_request.append(func)
        return func
    
    def after_request(self, func: Callable):
        """Register after request handler"""
        self._after_request.append(func)
        return func
    
    def error_handler(self, exception: type):
        """Register error handler for exception type"""
        def decorator(func: Callable):
            self._error_handlers[exception] = func
            return func
        return decorator
    
    def register_blueprint(self, blueprint: 'Blueprint', url_prefix: str = ""):
        """Register nested blueprint"""
        # Combine URL prefixes
        blueprint.url_prefix = self.url_prefix + url_prefix + blueprint.url_prefix
        
        # Combine base graphs
        if self.base_graph and blueprint.base_graph:
            from .graph import Graph as GraphClass
            blueprint.base_graph = GraphClass(
                self.base_graph.nodes + blueprint.base_graph.nodes
            )
        elif self.base_graph:
            blueprint.base_graph = self.base_graph
        
        # Combine predicates
        if self.base_predicate and blueprint.base_predicate:
            blueprint.base_predicate = self.base_predicate & blueprint.base_predicate
        elif self.base_predicate:
            blueprint.base_predicate = self.base_predicate
        
        self._nested_blueprints.append(blueprint)
    
    def _collect_routes(self) -> List[Dict[str, Any]]:
        """Collect all routes including nested blueprints"""
        routes = list(self._routes)
        
        for nested in self._nested_blueprints:
            routes.extend(nested._collect_routes())
        
        return routes
    
    def _apply_hooks(self, app: Any) -> None:
        """Apply before/after request hooks to app"""
        # Convert hooks to graph nodes
        if self._before_request:
            for hook in self._before_request:
                # This would be integrated into the app's execution graph
                pass
        
        if self._after_request:
            for hook in self._after_request:
                # This would be integrated into the app's pipeline
                pass
        
        # Apply nested blueprint hooks
        for nested in self._nested_blueprints:
            nested._apply_hooks(app)


class BlueprintGroup:
    """
    Group of blueprints with shared configuration.
    
    Useful for API versioning or feature modules.
    """
    
    def __init__(
        self,
        name: str,
        url_prefix: str = "",
        graph: Optional[Graph] = None,
    ):
        self.name = name
        self.url_prefix = url_prefix
        self.base_graph = graph
        self.blueprints: List[Blueprint] = []
    
    def add_blueprint(self, blueprint: Blueprint) -> None:
        """Add blueprint to group"""
        # Apply group prefix and graph
        blueprint.url_prefix = self.url_prefix + blueprint.url_prefix
        
        if self.base_graph:
            if blueprint.base_graph:
                from .graph import Graph as GraphClass
                blueprint.base_graph = GraphClass(
                    self.base_graph.nodes + blueprint.base_graph.nodes
                )
            else:
                blueprint.base_graph = self.base_graph
        
        self.blueprints.append(blueprint)
    
    def register_to_app(self, app: Any) -> None:
        """Register all blueprints to app"""
        for blueprint in self.blueprints:
            app.register_blueprint(blueprint)


# Convenience function for creating API blueprint groups
def create_api_blueprint(
    name: str,
    version: str = "v1",
    graph: Optional[Graph] = None
) -> Blueprint:
    """
    Create API blueprint with versioning.
    
    Example:
        api_v1 = create_api_blueprint("api", version="v1", graph=auth_graph)
        
        @api_v1.get("/users")
        async def list_users():
            return {"users": [...]}
    """
    return Blueprint(
        name=f"{name}_{version}",
        url_prefix=f"/api/{version}",
        graph=graph
    )