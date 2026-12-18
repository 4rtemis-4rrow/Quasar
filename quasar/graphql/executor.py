"""GraphQL query executor"""

from typing import Any, Dict, List, Optional
import asyncio
from .parser import GraphQLParser, GraphQLQuery, Selection
from .schema import GraphQLSchema
from .types import GraphQLObjectType, GraphQLList
from .dataloader import DataLoader


class ExecutionContext:
    """Context for query execution"""
    
    def __init__(
        self,
        schema: GraphQLSchema,
        query: GraphQLQuery,
        root_value: Any = None,
        context_value: Any = None,
        data_loaders: Optional[Dict[str, DataLoader]] = None,
    ):
        self.schema = schema
        self.query = query
        self.root_value = root_value
        self.context_value = context_value
        self.data_loaders = data_loaders or {}
        self.errors: List[Dict[str, Any]] = []
    
    def add_error(self, message: str, path: Optional[List[str]] = None):
        """Add execution error"""
        error = {"message": message}
        if path:
            error["path"] = path
        self.errors.append(error)


class GraphQLExecutor:
    """
    Execute GraphQL queries.
    
    Resolves fields and returns data.
    """
    
    def __init__(self, schema: GraphQLSchema):
        self.schema = schema
    
    async def execute(
        self,
        query: str,
        variables: Optional[Dict[str, Any]] = None,
        operation_name: Optional[str] = None,
        root_value: Any = None,
        context_value: Any = None,
    ) -> Dict[str, Any]:
        """
        Execute GraphQL query.
        
        Returns: {"data": {...}, "errors": [...]}
        """
        # Parse query
        parser = GraphQLParser()
        parsed_query = parser.parse(query, variables)
        
        # Create execution context
        ctx = ExecutionContext(
            schema=self.schema,
            query=parsed_query,
            root_value=root_value,
            context_value=context_value
        )
        
        # Get root type based on operation
        if parsed_query.operation_type == "query":
            root_type = self.schema.query
        elif parsed_query.operation_type == "mutation":
            root_type = self.schema.mutation
        elif parsed_query.operation_type == "subscription":
            root_type = self.schema.subscription
        else:
            return {"errors": [{"message": f"Unknown operation: {parsed_query.operation_type}"}]}
        
        if not root_type:
            return {"errors": [{"message": f"Schema does not support {parsed_query.operation_type}"}]}
        
        # Execute selection set
        try:
            data = await self._execute_selection_set(
                ctx,
                parsed_query.selections,
                root_type,
                root_value,
                []
            )
            
            result = {"data": data}
            
            if ctx.errors:
                result["errors"] = ctx.errors
            
            return result
        
        except Exception as e:
            return {"errors": [{"message": str(e)}]}
    
    async def _execute_selection_set(
        self,
        ctx: ExecutionContext,
        selections: List[Selection],
        parent_type: GraphQLObjectType,
        parent_value: Any,
        path: List[str],
    ) -> Dict[str, Any]:
        """Execute selection set"""
        result = {}
        
        # Group fields for batching
        fields_to_execute = []
        
        for selection in selections:
            # Handle directives
            if self._should_skip(selection, ctx.query.variables):
                continue
            
            fields_to_execute.append(selection)
        
        # Execute fields (potentially in parallel)
        tasks = []
        field_names = []
        
        for selection in fields_to_execute:
            field_name = selection.alias or selection.name
            field_names.append(field_name)
            
            task = self._execute_field(
                ctx,
                parent_type,
                parent_value,
                selection,
                path + [field_name]
            )
            
            tasks.append(task)
        
        # Wait for all fields
        values = await asyncio.gather(*tasks, return_exceptions=True)
        
        for field_name, value in zip(field_names, values):
            if isinstance(value, Exception):
                ctx.add_error(str(value), path + [field_name])
                result[field_name] = None
            else:
                result[field_name] = value
        
        return result
    
    async def _execute_field(
        self,
        ctx: ExecutionContext,
        parent_type: GraphQLObjectType,
        parent_value: Any,
        selection: Selection,
        path: List[str],
    ) -> Any:
        """Execute single field"""
        field_name = selection.name
        
        # Get field definition
        if field_name not in parent_type.fields:
            raise ValueError(f"Field '{field_name}' not found on type '{parent_type.name}'")
        
        field_def = parent_type.fields[field_name]
        
        # Resolve field arguments
        args = {}
        for arg_name, arg_value in selection.arguments.items():
            args[arg_name] = self._resolve_argument_value(arg_value, ctx.query.variables)
        
        # Execute resolver
        if field_def.resolve:
            # Custom resolver
            if asyncio.iscoroutinefunction(field_def.resolve):
                field_value = await field_def.resolve(parent_value, **args, context=ctx.context_value)
            else:
                field_value = field_def.resolve(parent_value, **args, context=ctx.context_value)
        else:
            # Default resolver: get attribute
            if isinstance(parent_value, dict):
                field_value = parent_value.get(field_name)
            else:
                field_value = getattr(parent_value, field_name, None)
        
        # Complete field value
        return await self._complete_value(
            ctx,
            field_def.type,
            field_value,
            selection.selections,
            path
        )
    
    async def _complete_value(
        self,
        ctx: ExecutionContext,
        field_type: Any,
        field_value: Any,
        selections: List[Selection],
        path: List[str],
    ) -> Any:
        """Complete field value (handle lists, objects, etc)"""
        # Handle null
        if field_value is None:
            return None
        
        # Handle lists
        if isinstance(field_type, GraphQLList):
            if not isinstance(field_value, (list, tuple)):
                raise ValueError(f"Expected list, got {type(field_value)}")
            
            tasks = []
            for i, item in enumerate(field_value):
                task = self._complete_value(
                    ctx,
                    field_type.of_type,
                    item,
                    selections,
                    path + [str(i)]
                )
                tasks.append(task)
            
            return await asyncio.gather(*tasks)
        
        # Handle objects
        if isinstance(field_type, GraphQLObjectType):
            if not selections:
                raise ValueError(f"Selection set required for object type '{field_type.name}'")
            
            return await self._execute_selection_set(
                ctx,
                selections,
                field_type,
                field_value,
                path
            )
        
        # Handle scalars
        return field_value
    
    def _resolve_argument_value(self, value: Any, variables: Dict[str, Any]) -> Any:
        """Resolve argument value (handle variables)"""
        if isinstance(value, dict) and "$variable" in value:
            var_name = value["$variable"]
            return variables.get(var_name)
        
        if isinstance(value, list):
            return [self._resolve_argument_value(item, variables) for item in value]
        
        if isinstance(value, dict):
            return {
                k: self._resolve_argument_value(v, variables)
                for k, v in value.items()
            }
        
        return value
    
    def _should_skip(self, selection: Selection, variables: Dict[str, Any]) -> bool:
        """Check if selection should be skipped based on directives"""
        for directive in selection.directives:
            if directive.name == "skip":
                if_arg = directive.arguments.get("if", False)
                if self._resolve_argument_value(if_arg, variables):
                    return True
            
            elif directive.name == "include":
                if_arg = directive.arguments.get("if", True)
                if not self._resolve_argument_value(if_arg, variables):
                    return True
        
        return False
