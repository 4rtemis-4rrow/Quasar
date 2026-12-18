"""GraphQL support for quasar"""

from .types import (
    GraphQLType,
    GraphQLScalar,
    GraphQLField,
    GraphQLObjectType,
    GraphQLInputObjectType,
    GraphQLEnumType,
    GraphQLInterfaceType,
    GraphQLUnionType,
    GraphQLList,
    GraphQLNonNull,
    GraphQLArgument,
    Int, Float, String, Boolean, ID,
    python_type_to_graphql,
    dataclass_to_graphql_type,
    enum_to_graphql_type,
)

from .schema import (
    GraphQLSchema,
    SchemaBuilder,
    object_type,
    field,
)

from .parser import (
    GraphQLParser,
    GraphQLQuery,
    Selection,
    Fragment,
    Directive,
)

from .executor import (
    GraphQLExecutor,
    ExecutionContext,
)

from .dataloader import (
    DataLoader,
    DataLoaderRegistry,
    dataloader,
)

__all__ = [
    # Types
    'GraphQLType',
    'GraphQLScalar',
    'GraphQLField',
    'GraphQLObjectType',
    'GraphQLInputObjectType',
    'GraphQLEnumType',
    'GraphQLInterfaceType',
    'GraphQLUnionType',
    'GraphQLList',
    'GraphQLNonNull',
    'GraphQLArgument',
    'Int', 'Float', 'String', 'Boolean', 'ID',
    'python_type_to_graphql',
    'dataclass_to_graphql_type',
    'enum_to_graphql_type',
    
    # Schema
    'GraphQLSchema',
    'SchemaBuilder',
    'object_type',
    'field',
    
    # Parser
    'GraphQLParser',
    'GraphQLQuery',
    'Selection',
    'Fragment',
    'Directive',
    
    # Executor
    'GraphQLExecutor',
    'ExecutionContext',
    
    # DataLoader
    'DataLoader',
    'DataLoaderRegistry',
    'dataloader',
]


# Helper function to create GraphQL endpoint
def create_graphql_handler(schema: GraphQLSchema):
    """
    Create ASGI handler for GraphQL endpoint.
    
    Handles both GET (introspection) and POST (queries).
    """
    executor = GraphQLExecutor(schema)
    
    async def graphql_handler(req, ctx):
        from ..response import JSONResponse
        
        if req.method == "POST":
            # Execute query from POST body
            body = req.json()
            
            query = body.get("query")
            variables = body.get("variables")
            operation_name = body.get("operationName")
            
            if not query:
                return JSONResponse(
                    {"errors": [{"message": "Missing query"}]},
                    status=400
                )
            
            result = await executor.execute(
                query=query,
                variables=variables,
                operation_name=operation_name,
                context_value=ctx
            )
            
            return JSONResponse(result)
        
        elif req.method == "GET":
            # Return schema for introspection
            return JSONResponse({
                "data": {
                    "__schema": {
                        "queryType": {"name": schema.query.name if schema.query else None},
                        "mutationType": {"name": schema.mutation.name if schema.mutation else None},
                        "subscriptionType": {"name": schema.subscription.name if schema.subscription else None},
                    }
                }
            })
        
        else:
            return JSONResponse(
                {"errors": [{"message": "Method not allowed"}]},
                status=405
            )
    
    return graphql_handler
