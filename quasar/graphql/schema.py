"""GraphQL schema generation from Python types"""

from typing import Dict, Any, Callable, Optional, Type, get_type_hints
from dataclasses import is_dataclass
from .types import *
import inspect


class GraphQLSchema:
    """
    GraphQL schema.
    
    Automatically generated from Python types.
    """
    
    def __init__(
        self,
        query: Optional[GraphQLObjectType] = None,
        mutation: Optional[GraphQLObjectType] = None,
        subscription: Optional[GraphQLObjectType] = None,
    ):
        self.query = query
        self.mutation = mutation
        self.subscription = subscription
        self.types: Dict[str, GraphQLType] = {}
        
        # Register built-in types
        self._register_type(Int)
        self._register_type(Float)
        self._register_type(String)
        self._register_type(Boolean)
        self._register_type(ID)
        
        # Register operation types
        if query:
            self._register_type(query)
        if mutation:
            self._register_type(mutation)
        if subscription:
            self._register_type(subscription)
    
    def _register_type(self, gql_type: GraphQLType):
        """Register type in schema"""
        self.types[gql_type.name] = gql_type
        
        # Register nested types
        if isinstance(gql_type, GraphQLObjectType):
            for field in gql_type.fields.values():
                if field.type.name not in self.types:
                    self._register_type(field.type)
    
    def to_schema_string(self) -> str:
        """Generate GraphQL schema SDL"""
        lines = []
        
        # Schema definition
        if self.query or self.mutation or self.subscription:
            lines.append("schema {")
            if self.query:
                lines.append(f"  query: {self.query.name}")
            if self.mutation:
                lines.append(f"  mutation: {self.mutation.name}")
            if self.subscription:
                lines.append(f"  subscription: {self.subscription.name}")
            lines.append("}")
            lines.append("")
        
        # Type definitions
        for type_name, gql_type in self.types.items():
            if type_name not in ["Int", "Float", "String", "Boolean", "ID"]:
                lines.append(gql_type.to_schema())
                lines.append("")
        
        return "\n".join(lines)
    
    def get_type(self, name: str) -> Optional[GraphQLType]:
        """Get type by name"""
        return self.types.get(name)


class SchemaBuilder:
    """
    Builder for creating GraphQL schemas from Python code.
    
    Example:
        builder = SchemaBuilder()
        
        @builder.query_field
        def hello(name: str) -> str:
            return f"Hello, {name}!"
        
        schema = builder.build()
    """
    
    def __init__(self):
        self.query_fields: Dict[str, GraphQLField] = {}
        self.mutation_fields: Dict[str, GraphQLField] = {}
        self.subscription_fields: Dict[str, GraphQLField] = {}
        self.types: Dict[str, GraphQLType] = {}
    
    def query_field(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ):
        """Register query field"""
        def decorator(func: Callable):
            field_name = name or func.__name__
            field = self._function_to_field(func, description)
            self.query_fields[field_name] = field
            return func
        return decorator
    
    def mutation_field(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ):
        """Register mutation field"""
        def decorator(func: Callable):
            field_name = name or func.__name__
            field = self._function_to_field(func, description)
            self.mutation_fields[field_name] = field
            return func
        return decorator
    
    def subscription_field(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ):
        """Register subscription field"""
        def decorator(func: Callable):
            field_name = name or func.__name__
            field = self._function_to_field(func, description)
            self.subscription_fields[field_name] = field
            return func
        return decorator
    
    def type(self, python_type: Type, name: Optional[str] = None):
        """Register custom type"""
        if is_dataclass(python_type):
            gql_type = dataclass_to_graphql_type(python_type, name)
            self.types[gql_type.name] = gql_type
            return gql_type
        elif isinstance(python_type, type) and issubclass(python_type, Enum):
            gql_type = enum_to_graphql_type(python_type, name)
            self.types[gql_type.name] = gql_type
            return gql_type
        else:
            raise ValueError(f"Unsupported type: {python_type}")
    
    def _function_to_field(
        self,
        func: Callable,
        description: Optional[str] = None,
    ) -> GraphQLField:
        """Convert Python function to GraphQL field"""
        # Get type hints
        hints = get_type_hints(func)
        sig = inspect.signature(func)
        
        # Determine return type
        return_type = hints.get('return', String)
        gql_return_type = python_type_to_graphql(return_type)
        
        # Extract arguments
        args = {}
        for param_name, param in sig.parameters.items():
            if param_name in ('self', 'cls', 'info', 'context'):
                continue
            
            param_type = hints.get(param_name, String)
            gql_param_type = python_type_to_graphql(param_type)
            
            args[param_name] = GraphQLArgument(
                type=gql_param_type,
                default_value=param.default if param.default != inspect.Parameter.empty else None
            )
        
        return GraphQLField(
            type=gql_return_type,
            args=args,
            resolve=func,
            description=description or func.__doc__
        )
    
    def build(self) -> GraphQLSchema:
        """Build final schema"""
        query = None
        if self.query_fields:
            query = GraphQLObjectType("Query", self.query_fields)
        
        mutation = None
        if self.mutation_fields:
            mutation = GraphQLObjectType("Mutation", self.mutation_fields)
        
        subscription = None
        if self.subscription_fields:
            subscription = GraphQLObjectType("Subscription", self.subscription_fields)
        
        schema = GraphQLSchema(
            query=query,
            mutation=mutation,
            subscription=subscription
        )
        
        # Register custom types
        for gql_type in self.types.values():
            schema._register_type(gql_type)
        
        return schema


# Decorator-based schema building
def object_type(name: Optional[str] = None):
    """Convert class to GraphQL object type"""
    def decorator(cls):
        fields = {}
        
        # Get methods as fields
        for attr_name in dir(cls):
            if attr_name.startswith('_'):
                continue
            
            attr = getattr(cls, attr_name)
            if callable(attr):
                # Convert method to field
                hints = get_type_hints(attr)
                return_type = hints.get('return', String)
                gql_return_type = python_type_to_graphql(return_type)
                
                fields[attr_name] = GraphQLField(
                    type=gql_return_type,
                    resolve=attr
                )
        
        type_name = name or cls.__name__
        cls._graphql_type = GraphQLObjectType(type_name, fields)
        
        return cls
    
    return decorator


def field(
    type: Optional[GraphQLType] = None,
    args: Optional[Dict[str, GraphQLArgument]] = None,
    description: Optional[str] = None,
):
    """Mark method as GraphQL field"""
    def decorator(func: Callable):
        func._graphql_field = GraphQLField(
            type=type or String,
            args=args or {},
            resolve=func,
            description=description
        )
        return func
    
    return decorator
