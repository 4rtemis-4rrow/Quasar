"""GraphQL type system"""

from typing import Any, Dict, List, Optional, Callable, Type, get_type_hints, get_origin, get_args
from dataclasses import dataclass, is_dataclass, fields as dataclass_fields
from enum import Enum
import inspect


class GraphQLType:
    """Base GraphQL type"""
    
    def __init__(self, name: str, description: Optional[str] = None):
        self.name = name
        self.description = description
    
    def to_schema(self) -> str:
        """Convert to GraphQL schema string"""
        raise NotImplementedError


class GraphQLScalar(GraphQLType):
    """Scalar type (Int, String, Float, Boolean, ID)"""
    
    def __init__(
        self,
        name: str,
        serialize: Optional[Callable] = None,
        parse_value: Optional[Callable] = None,
        parse_literal: Optional[Callable] = None,
    ):
        super().__init__(name)
        self.serialize = serialize or (lambda x: x)
        self.parse_value = parse_value or (lambda x: x)
        self.parse_literal = parse_literal or (lambda x: x)
    
    def to_schema(self) -> str:
        return f"scalar {self.name}"


# Built-in scalars
Int = GraphQLScalar("Int", serialize=int, parse_value=int)
Float = GraphQLScalar("Float", serialize=float, parse_value=float)
String = GraphQLScalar("String", serialize=str, parse_value=str)
Boolean = GraphQLScalar("Boolean", serialize=bool, parse_value=bool)
ID = GraphQLScalar("ID", serialize=str, parse_value=str)


class GraphQLField:
    """Field in an object type"""
    
    def __init__(
        self,
        type: GraphQLType,
        args: Optional[Dict[str, 'GraphQLArgument']] = None,
        resolve: Optional[Callable] = None,
        description: Optional[str] = None,
        deprecation_reason: Optional[str] = None,
    ):
        self.type = type
        self.args = args or {}
        self.resolve = resolve
        self.description = description
        self.deprecation_reason = deprecation_reason
    
    def to_schema(self, name: str) -> str:
        """Convert field to schema string"""
        args_str = ""
        if self.args:
            arg_strs = [
                f"{arg_name}: {arg.type.name}{'!' if arg.required else ''}"
                for arg_name, arg in self.args.items()
            ]
            args_str = f"({', '.join(arg_strs)})"
        
        type_str = self.type.name
        if isinstance(self.type, GraphQLList):
            type_str = f"[{self.type.of_type.name}]"
        elif isinstance(self.type, GraphQLNonNull):
            type_str = f"{self.type.of_type.name}!"
        
        result = f"{name}{args_str}: {type_str}"
        
        if self.deprecation_reason:
            result += f" @deprecated(reason: \"{self.deprecation_reason}\")"
        
        return result


@dataclass
class GraphQLArgument:
    """Field argument"""
    type: GraphQLType
    default_value: Any = None
    description: Optional[str] = None
    
    @property
    def required(self) -> bool:
        return self.default_value is None and not isinstance(self.type, GraphQLNonNull)


class GraphQLObjectType(GraphQLType):
    """Object type"""
    
    def __init__(
        self,
        name: str,
        fields: Dict[str, GraphQLField],
        interfaces: Optional[List['GraphQLInterfaceType']] = None,
        description: Optional[str] = None,
    ):
        super().__init__(name, description)
        self.fields = fields
        self.interfaces = interfaces or []
    
    def to_schema(self) -> str:
        """Convert to schema string"""
        lines = []
        
        if self.description:
            lines.append(f'"""{self.description}"""')
        
        implements = ""
        if self.interfaces:
            implements = " implements " + " & ".join(i.name for i in self.interfaces)
        
        lines.append(f"type {self.name}{implements} {{")
        
        for field_name, field in self.fields.items():
            if field.description:
                lines.append(f'  """{field.description}"""')
            lines.append(f"  {field.to_schema(field_name)}")
        
        lines.append("}")
        
        return "\n".join(lines)


class GraphQLInputObjectType(GraphQLType):
    """Input object type"""
    
    def __init__(
        self,
        name: str,
        fields: Dict[str, GraphQLType],
        description: Optional[str] = None,
    ):
        super().__init__(name, description)
        self.fields = fields
    
    def to_schema(self) -> str:
        lines = []
        
        if self.description:
            lines.append(f'"""{self.description}"""')
        
        lines.append(f"input {self.name} {{")
        
        for field_name, field_type in self.fields.items():
            lines.append(f"  {field_name}: {field_type.name}")
        
        lines.append("}")
        
        return "\n".join(lines)


class GraphQLEnumType(GraphQLType):
    """Enum type"""
    
    def __init__(
        self,
        name: str,
        values: Dict[str, Any],
        description: Optional[str] = None,
    ):
        super().__init__(name, description)
        self.values = values
    
    def to_schema(self) -> str:
        lines = []
        
        if self.description:
            lines.append(f'"""{self.description}"""')
        
        lines.append(f"enum {self.name} {{")
        
        for value_name in self.values:
            lines.append(f"  {value_name}")
        
        lines.append("}")
        
        return "\n".join(lines)


class GraphQLInterfaceType(GraphQLType):
    """Interface type"""
    
    def __init__(
        self,
        name: str,
        fields: Dict[str, GraphQLField],
        description: Optional[str] = None,
    ):
        super().__init__(name, description)
        self.fields = fields
    
    def to_schema(self) -> str:
        lines = []
        
        if self.description:
            lines.append(f'"""{self.description}"""')
        
        lines.append(f"interface {self.name} {{")
        
        for field_name, field in self.fields.items():
            lines.append(f"  {field.to_schema(field_name)}")
        
        lines.append("}")
        
        return "\n".join(lines)


class GraphQLUnionType(GraphQLType):
    """Union type"""
    
    def __init__(
        self,
        name: str,
        types: List[GraphQLObjectType],
        description: Optional[str] = None,
    ):
        super().__init__(name, description)
        self.types = types
    
    def to_schema(self) -> str:
        type_names = " | ".join(t.name for t in self.types)
        result = f"union {self.name} = {type_names}"
        
        if self.description:
            result = f'"""{self.description}"""\n{result}'
        
        return result


class GraphQLList:
    """List type wrapper"""
    
    def __init__(self, of_type: GraphQLType):
        self.of_type = of_type
        self.name = f"[{of_type.name}]"


class GraphQLNonNull:
    """Non-null type wrapper"""
    
    def __init__(self, of_type: GraphQLType):
        self.of_type = of_type
        self.name = f"{of_type.name}!"


def python_type_to_graphql(py_type: Type) -> GraphQLType:
    """Convert Python type to GraphQL type"""
    # Handle Optional
    origin = get_origin(py_type)
    
    if origin is list or origin is List:
        args = get_args(py_type)
        if args:
            return GraphQLList(python_type_to_graphql(args[0]))
        return GraphQLList(String)
    
    # Basic types
    if py_type is int:
        return Int
    elif py_type is float:
        return Float
    elif py_type is str:
        return String
    elif py_type is bool:
        return Boolean
    
    # Default to String
    return String


def dataclass_to_graphql_type(
    dc: Type,
    name: Optional[str] = None,
    is_input: bool = False
) -> GraphQLType:
    """Convert dataclass to GraphQL type"""
    if not is_dataclass(dc):
        raise ValueError(f"{dc} is not a dataclass")
    
    type_name = name or dc.__name__
    fields_dict = {}
    
    for field in dataclass_fields(dc):
        field_type = python_type_to_graphql(field.type)
        
        if is_input:
            fields_dict[field.name] = field_type
        else:
            fields_dict[field.name] = GraphQLField(field_type)
    
    if is_input:
        return GraphQLInputObjectType(type_name, fields_dict)
    else:
        return GraphQLObjectType(type_name, fields_dict)


def enum_to_graphql_type(enum_class: Type[Enum], name: Optional[str] = None) -> GraphQLEnumType:
    """Convert Python Enum to GraphQL enum"""
    type_name = name or enum_class.__name__
    values = {member.name: member.value for member in enum_class}
    
    return GraphQLEnumType(type_name, values)
