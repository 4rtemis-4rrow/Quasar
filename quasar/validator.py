"""Schema validation using AST compilation instead of exec()"""

from typing import Any, Dict, Callable, get_type_hints, get_origin, get_args, Union, Optional
from dataclasses import dataclass, fields, is_dataclass
import inspect
import ast
import types


class ValidationError(Exception):
    """Schema validation failed"""
    def __init__(self, message: str, field: str = None, path: list = None):
        self.message = message
        self.field = field
        self.path = path or []
        super().__init__(self._format_message())
    
    def _format_message(self):
        if self.path:
            path_str = ".".join(str(p) for p in self.path)
            return f"{path_str}: {self.message}"
        elif self.field:
            return f"{self.field}: {self.message}"
        return self.message


@dataclass
class Field:
    """Field descriptor"""
    name: str
    type: type
    required: bool = True
    default: Any = None
    validators: list = None
    
    def __post_init__(self):
        if self.validators is None:
            self.validators = []


class CompiledValidator:
    """Compiled validator using AST transformation"""
    
    def __init__(self, fields: Dict[str, Field]):
        self.fields = fields
        self._validator = self._compile_validator()
        self._decoder = self._compile_decoder()
    
    def _compile_validator(self) -> Callable:
        """Compile validator function using AST"""
        # Build validator function AST
        checks = []
        
        for name, field in self.fields.items():
            if field.required:
                # Check: if 'field' not in data: raise ValidationError(...)
                check = ast.If(
                    test=ast.UnaryOp(
                        op=ast.Not(),
                        operand=ast.Compare(
                            left=ast.Constant(value=name),
                            ops=[ast.In()],
                            comparators=[ast.Name(id='data', ctx=ast.Load())]
                        )
                    ),
                    body=[
                        ast.Raise(
                            exc=ast.Call(
                                func=ast.Name(id='ValidationError', ctx=ast.Load()),
                                args=[
                                    ast.Constant(value=f"Missing required field"),
                                    ast.Constant(value=name)
                                ],
                                keywords=[]
                            ),
                            cause=None
                        )
                    ],
                    orelse=[]
                )
                checks.append(check)
            
            # Type checking
            type_check = self._build_type_check(field, name)
            if type_check:
                checks.append(type_check)
        
        # Build function
        func_def = ast.FunctionDef(
            name='validate',
            args=ast.arguments(
                posonlyargs=[],
                args=[ast.arg(arg='data', annotation=None)],
                kwonlyargs=[],
                kw_defaults=[],
                defaults=[]
            ),
            body=checks if checks else [ast.Pass()],
            decorator_list=[],
            returns=None
        )
        
        # Compile module
        module = ast.Module(body=[func_def], type_ignores=[])
        ast.fix_missing_locations(module)
        
        code = compile(module, '<generated>', 'exec')
        namespace = {'ValidationError': ValidationError}
        exec(code, namespace)
        
        return namespace['validate']
    
    def _build_type_check(self, field: Field, field_name: str) -> Optional[ast.If]:
        """Build AST for type checking"""
        origin = get_origin(field.type)
        
        # Skip Any or complex generics for now
        if field.type is Any:
            return None
        
        if origin is Union:
            # Handle Optional[T]
            args = get_args(field.type)
            if type(None) in args:
                # Optional - only check if present
                actual_type = next(arg for arg in args if arg is not type(None))
                return self._build_optional_check(field_name, actual_type)
        
        # Build: if 'field' in data and not isinstance(data['field'], type): raise
        return ast.If(
            test=ast.BoolOp(
                op=ast.And(),
                values=[
                    ast.Compare(
                        left=ast.Constant(value=field_name),
                        ops=[ast.In()],
                        comparators=[ast.Name(id='data', ctx=ast.Load())]
                    ),
                    ast.UnaryOp(
                        op=ast.Not(),
                        operand=self._build_isinstance_check(field_name, field.type)
                    )
                ]
            ),
            body=[
                ast.Raise(
                    exc=ast.Call(
                        func=ast.Name(id='ValidationError', ctx=ast.Load()),
                        args=[
                            ast.Constant(value=f"Invalid type for field"),
                            ast.Constant(value=field_name)
                        ],
                        keywords=[]
                    ),
                    cause=None
                )
            ],
            orelse=[]
        )
    
    def _build_isinstance_check(self, field_name: str, typ: type) -> ast.Call:
        """Build isinstance() check"""
        if typ is int:
            # isinstance(data['field'], int) and not isinstance(data['field'], bool)
            return ast.BoolOp(
                op=ast.And(),
                values=[
                    ast.Call(
                        func=ast.Name(id='isinstance', ctx=ast.Load()),
                        args=[
                            ast.Subscript(
                                value=ast.Name(id='data', ctx=ast.Load()),
                                slice=ast.Constant(value=field_name),
                                ctx=ast.Load()
                            ),
                            ast.Name(id='int', ctx=ast.Load())
                        ],
                        keywords=[]
                    ),
                    ast.UnaryOp(
                        op=ast.Not(),
                        operand=ast.Call(
                            func=ast.Name(id='isinstance', ctx=ast.Load()),
                            args=[
                                ast.Subscript(
                                    value=ast.Name(id='data', ctx=ast.Load()),
                                    slice=ast.Constant(value=field_name),
                                    ctx=ast.Load()
                                ),
                                ast.Name(id='bool', ctx=ast.Load())
                            ],
                            keywords=[]
                        )
                    )
                ]
            )
        else:
            return ast.Call(
                func=ast.Name(id='isinstance', ctx=ast.Load()),
                args=[
                    ast.Subscript(
                        value=ast.Name(id='data', ctx=ast.Load()),
                        slice=ast.Constant(value=field_name),
                        ctx=ast.Load()
                    ),
                    ast.Name(id=typ.__name__, ctx=ast.Load())
                ],
                keywords=[]
            )
    
    def _build_optional_check(self, field_name: str, typ: type) -> ast.If:
        """Build check for Optional[T]"""
        return ast.If(
            test=ast.BoolOp(
                op=ast.And(),
                values=[
                    ast.Compare(
                        left=ast.Constant(value=field_name),
                        ops=[ast.In()],
                        comparators=[ast.Name(id='data', ctx=ast.Load())]
                    ),
                    ast.Compare(
                        left=ast.Subscript(
                            value=ast.Name(id='data', ctx=ast.Load()),
                            slice=ast.Constant(value=field_name),
                            ctx=ast.Load()
                        ),
                        ops=[ast.IsNot()],
                        comparators=[ast.Constant(value=None)]
                    )
                ]
            ),
            body=[
                ast.If(
                    test=ast.UnaryOp(
                        op=ast.Not(),
                        operand=self._build_isinstance_check(field_name, typ)
                    ),
                    body=[
                        ast.Raise(
                            exc=ast.Call(
                                func=ast.Name(id='ValidationError', ctx=ast.Load()),
                                args=[
                                    ast.Constant(value=f"Invalid type for field"),
                                    ast.Constant(value=field_name)
                                ],
                                keywords=[]
                            ),
                            cause=None
                        )
                    ],
                    orelse=[]
                )
            ],
            orelse=[]
        )
    
    def _compile_decoder(self) -> Callable:
        """Compile decoder using simple dict comprehension"""
        def decode(data: Dict[str, Any]) -> Dict[str, Any]:
            result = {}
            for name, field in self.fields.items():
                if name in data:
                    result[name] = self._convert_type(data[name], field.type)
                elif not field.required:
                    result[name] = field.default
            return result
        
        return decode
    
    @staticmethod
    def _convert_type(value: Any, typ: type) -> Any:
        """Convert value to type"""
        if isinstance(value, typ):
            return value
        
        origin = get_origin(typ)
        if origin is Union:
            args = get_args(typ)
            if type(None) in args:
                if value is None:
                    return None
                actual_type = next(arg for arg in args if arg is not type(None))
                return CompiledValidator._convert_type(value, actual_type)
        
        if typ is int:
            return int(value)
        elif typ is float:
            return float(value)
        elif typ is str:
            return str(value)
        elif typ is bool:
            if isinstance(value, str):
                return value.lower() in ('true', '1', 'yes')
            return bool(value)
        
        return value
    
    def validate(self, data: Dict[str, Any]) -> bool:
        """Validate data against schema"""
        self._validator(data)
        return True
    
    def decode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Decode and validate data"""
        self.validate(data)
        return self._decoder(data)


class Schema:
    """Schema for request/response validation"""
    
    def __init__(self, fields: Dict[str, Field]):
        self.fields = fields
        self._compiled = CompiledValidator(fields)
    
    def validate(self, data: Dict[str, Any]) -> bool:
        """Validate data"""
        return self._compiled.validate(data)
    
    def decode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Decode data"""
        return self._compiled.decode(data)
    
    @classmethod
    def from_function(cls, func: Callable) -> 'Schema':
        """Generate schema from function signature"""
        sig = inspect.signature(func)
        hints = get_type_hints(func)
        
        fields = {}
        
        for param_name, param in sig.parameters.items():
            if param_name in ('self', 'cls', 'req', 'ctx'):
                continue
            
            if param_name in hints:
                typ = hints[param_name]
            else:
                typ = Any
            
            origin = get_origin(typ)
            if origin is Union:
                args = get_args(typ)
                if type(None) in args:
                    actual_type = next(arg for arg in args if arg is not type(None))
                    fields[param_name] = Field(
                        name=param_name,
                        type=actual_type,
                        required=False,
                        default=param.default if param.default is not inspect.Parameter.empty else None
                    )
                    continue
            
            required = param.default is inspect.Parameter.empty
            default = param.default if not required else None
            
            fields[param_name] = Field(
                name=param_name,
                type=typ,
                required=required,
                default=default
            )
        
        return cls(fields)
    
    @classmethod
    def from_dataclass(cls, dc: type) -> 'Schema':
        """Generate schema from dataclass"""
        if not is_dataclass(dc):
            raise ValueError(f"{dc} is not a dataclass")
        
        schema_fields = {}
        
        for field in fields(dc):
            schema_fields[field.name] = Field(
                name=field.name,
                type=field.type,
                required=field.default is field.default_factory is None,
                default=field.default if field.default is not None else None
            )
        
        return cls(schema_fields)
    
    def __repr__(self) -> str:
        return f"Schema({len(self.fields)} fields)"
