"""Schema generation and validation - compile-time type checking"""

from typing import Any, Dict, Callable, get_type_hints, get_origin, get_args, Union
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
import inspect


class ValidationError(Exception):
    """Schema validation failed"""
    pass


@dataclass
class Field:
    """Field descriptor"""
    name: str
    type: type
    required: bool = True
    default: Any = None


class Schema:
    """
    Compiled schema for request body decoding.
    
    Generated at startup from handler type hints.
    """
    
    __slots__ = ('fields', '_validator', '_decoder')
    
    def __init__(self, fields: Dict[str, Field]):
        self.fields = fields
        self._validator = self._compile_validator()
        self._decoder = self._compile_decoder()
    
    def _compile_validator(self) -> Callable:
        """Compile validator function at startup"""
        # Build validation logic
        validators = []
        
        for name, field in self.fields.items():
            if field.required:
                validators.append(
                    f"if '{name}' not in data: raise ValidationError('Missing required field: {name}')"
                )
            
            # Type checking
            type_check = self._get_type_check(field.type, f"data['{name}']")
            if type_check:
                validators.append(
                    f"if '{name}' in data and not ({type_check}): "
                    f"raise ValidationError('Invalid type for {name}')"
                )
        
        code = "\n    ".join(validators) if validators else "pass"
        
        # Compile function
        func_code = f"""
def validate(data):
    {code}
    return True
"""
        
        namespace = {'ValidationError': ValidationError}
        exec(func_code, namespace)
        return namespace['validate']
    
    def _get_type_check(self, typ: type, var: str) -> str:
        """Generate type check expression"""
        origin = get_origin(typ)
        
        if origin is Union:
            # Optional[T] or Union types
            args = get_args(typ)
            checks = [self._get_type_check(arg, var) for arg in args if arg is not type(None)]
            if checks:
                return f"({' or '.join(checks)})"
            return ""
        
        if typ is int:
            return f"(isinstance({var}, int) and not isinstance({var}, bool)) or isinstance({var}, str)"
        elif typ is float:
            return f"(isinstance({var}, (int, float)) and not isinstance({var}, bool)) or isinstance({var}, str)"
        elif typ is str:
            return f"isinstance({var}, str) or isinstance({var}, (int, float))"
        elif typ is bool:
            return f"isinstance({var}, bool) or isinstance({var}, str)"
        elif typ is list:
            return f"isinstance({var}, list)"
        elif typ is dict:
            return f"isinstance({var}, dict)"
        
        return f"isinstance({var}, {typ.__name__})"
    
    def _compile_decoder(self) -> Callable:
        """Compile decoder function"""
        # Build decoding logic
        decoders = []
        
        for name, field in self.fields.items():
            if field.required:
                decoders.append(
                    f"result['{name}'] = self._convert_type(data['{name}'], {field.type.__name__})"
                )
            else:
                if field.default is None:
                    default_repr = "None"
                elif isinstance(field.default, str):
                    default_repr = repr(field.default)
                else:
                    try:
                        default_repr = repr(field.default)
                        # Validate default_repr compiles to valid Python
                        compile(default_repr, '<string>', 'eval')
                    except SyntaxError:
                        default_repr = repr(str(field.default))
                decoders.append(
                    f"result['{name}'] = self._convert_type(data.get('{name}', {default_repr}), {field.type.__name__}) "
                    f"if '{name}' in data else {default_repr}"
                )
        
        code = "\n    ".join(decoders) if decoders else "pass"
        
        func_code = f"""
def decode(self, data):
    result = {{}}
    {code}
    return result
"""
        
        namespace = {}
        exec(func_code, namespace)
        return namespace['decode'].__get__(self, Schema)
    
    @staticmethod
    def _convert_type(value: Any, typ: type) -> Any:
        """Convert value to type"""
        if isinstance(value, typ):
            return value
        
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
        return self._validator(data)
    
    def decode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Decode and validate data"""
        try:
            self.validate(data)
        except ValidationError:
            raise
        try:
            return self._decoder(data)
        except (ValueError, TypeError) as e:
            raise ValidationError(f"Type conversion failed: {e}")
    
    @classmethod
    def from_function(cls, func: Callable) -> 'Schema':
        """
        Generate schema from function signature.
        
        Analyzes type hints to build validation schema.
        """
        sig = inspect.signature(func)
        hints = get_type_hints(func)
        
        fields = {}
        
        for param_name, param in sig.parameters.items():
            # Skip special params
            if param_name in ('self', 'cls', 'req', 'ctx'):
                continue
            
            # Get type hint
            if param_name in hints:
                typ = hints[param_name]
            else:
                typ = Any
            
            # Check if optional
            origin = get_origin(typ)
            if origin is Union:
                args = get_args(typ)
                if type(None) in args:
                    # Optional type
                    actual_type = next(arg for arg in args if arg is not type(None))
                    fields[param_name] = Field(
                        name=param_name,
                        type=actual_type,
                        required=False,
                        default=param.default if param.default is not inspect.Parameter.empty else None
                    )
                    continue
            
            # Required field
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