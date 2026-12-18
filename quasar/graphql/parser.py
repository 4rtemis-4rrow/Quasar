"""GraphQL query parser"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import re


@dataclass
class GraphQLQuery:
    """Parsed GraphQL query"""
    operation_type: str  # query, mutation, subscription
    operation_name: Optional[str]
    selections: List['Selection']
    variables: Dict[str, Any]
    fragments: Dict[str, 'Fragment']


@dataclass
class Selection:
    """Field selection"""
    name: str
    alias: Optional[str]
    arguments: Dict[str, Any]
    selections: List['Selection']
    directives: List['Directive']


@dataclass
class Fragment:
    """Fragment definition"""
    name: str
    type_condition: str
    selections: List[Selection]


@dataclass
class Directive:
    """Directive (e.g., @skip, @include)"""
    name: str
    arguments: Dict[str, Any]


class GraphQLParser:
    """
    GraphQL query parser.
    
    Parses GraphQL queries into AST.
    """
    
    def __init__(self):
        self.pos = 0
        self.text = ""
        self.length = 0
    
    def parse(self, query: str, variables: Optional[Dict[str, Any]] = None) -> GraphQLQuery:
        """Parse GraphQL query string"""
        self.text = query
        self.length = len(query)
        self.pos = 0
        
        self._skip_whitespace()
        
        # Parse fragments first
        fragments = {}
        while self._peek_keyword("fragment"):
            fragment = self._parse_fragment()
            fragments[fragment.name] = fragment
        
        # Parse operation
        operation_type = "query"  # default
        operation_name = None
        
        if self._peek_keyword("query"):
            self._consume_keyword("query")
            operation_type = "query"
            operation_name = self._parse_name() if self._peek_name() else None
        elif self._peek_keyword("mutation"):
            self._consume_keyword("mutation")
            operation_type = "mutation"
            operation_name = self._parse_name() if self._peek_name() else None
        elif self._peek_keyword("subscription"):
            self._consume_keyword("subscription")
            operation_type = "subscription"
            operation_name = self._parse_name() if self._peek_name() else None
        
        # Parse variable definitions
        # For simplicity, skipping for now
        
        # Parse selection set
        selections = self._parse_selection_set()
        
        return GraphQLQuery(
            operation_type=operation_type,
            operation_name=operation_name,
            selections=selections,
            variables=variables or {},
            fragments=fragments
        )
    
    def _skip_whitespace(self):
        """Skip whitespace and comments"""
        while self.pos < self.length:
            char = self.text[self.pos]
            
            if char in ' \t\n\r,':
                self.pos += 1
            elif char == '#':
                # Skip comment
                while self.pos < self.length and self.text[self.pos] != '\n':
                    self.pos += 1
            else:
                break
    
    def _peek_char(self, expected: str) -> bool:
        """Check if next char matches"""
        self._skip_whitespace()
        return self.pos < self.length and self.text[self.pos] == expected
    
    def _consume_char(self, expected: str):
        """Consume expected char"""
        self._skip_whitespace()
        if self.pos >= self.length or self.text[self.pos] != expected:
            raise ValueError(f"Expected '{expected}' at position {self.pos}")
        self.pos += 1
    
    def _peek_keyword(self, keyword: str) -> bool:
        """Check if next token is keyword"""
        self._skip_whitespace()
        end_pos = self.pos + len(keyword)
        
        if end_pos > self.length:
            return False
        
        if self.text[self.pos:end_pos] != keyword:
            return False
        
        # Check that keyword is not part of larger word
        if end_pos < self.length and self.text[end_pos].isalnum():
            return False
        
        return True
    
    def _consume_keyword(self, keyword: str):
        """Consume keyword"""
        if not self._peek_keyword(keyword):
            raise ValueError(f"Expected keyword '{keyword}' at position {self.pos}")
        self.pos += len(keyword)
    
    def _peek_name(self) -> bool:
        """Check if next token is a name"""
        self._skip_whitespace()
        return self.pos < self.length and (self.text[self.pos].isalpha() or self.text[self.pos] == '_')
    
    def _parse_name(self) -> str:
        """Parse name (identifier)"""
        self._skip_whitespace()
        start = self.pos
        
        while self.pos < self.length:
            char = self.text[self.pos]
            if char.isalnum() or char == '_':
                self.pos += 1
            else:
                break
        
        if start == self.pos:
            raise ValueError(f"Expected name at position {self.pos}")
        
        return self.text[start:self.pos]
    
    def _parse_selection_set(self) -> List[Selection]:
        """Parse selection set { ... }"""
        self._consume_char('{')
        
        selections = []
        
        while not self._peek_char('}'):
            if self._peek_keyword("..."):
                # Fragment spread or inline fragment
                self.pos += 3
                
                if self._peek_keyword("on"):
                    # Inline fragment - skip for now
                    self._consume_keyword("on")
                    self._parse_name()  # type condition
                    self._parse_selection_set()  # nested selections
                else:
                    # Fragment spread - skip for now
                    self._parse_name()
            else:
                selections.append(self._parse_field())
        
        self._consume_char('}')
        
        return selections
    
    def _parse_field(self) -> Selection:
        """Parse field selection"""
        # Parse name (possibly with alias)
        name = self._parse_name()
        alias = None
        
        if self._peek_char(':'):
            self._consume_char(':')
            alias = name
            name = self._parse_name()
        
        # Parse arguments
        arguments = {}
        if self._peek_char('('):
            arguments = self._parse_arguments()
        
        # Parse directives
        directives = []
        while self._peek_char('@'):
            directives.append(self._parse_directive())
        
        # Parse nested selections
        selections = []
        if self._peek_char('{'):
            selections = self._parse_selection_set()
        
        return Selection(
            name=name,
            alias=alias,
            arguments=arguments,
            selections=selections,
            directives=directives
        )
    
    def _parse_arguments(self) -> Dict[str, Any]:
        """Parse field arguments"""
        self._consume_char('(')
        
        arguments = {}
        
        while not self._peek_char(')'):
            arg_name = self._parse_name()
            self._consume_char(':')
            arg_value = self._parse_value()
            
            arguments[arg_name] = arg_value
        
        self._consume_char(')')
        
        return arguments
    
    def _parse_value(self) -> Any:
        """Parse value (string, number, boolean, null, list, object)"""
        self._skip_whitespace()
        
        if self.pos >= self.length:
            raise ValueError("Unexpected end of input")
        
        char = self.text[self.pos]
        
        # String
        if char == '"':
            return self._parse_string()
        
        # Number
        if char.isdigit() or char == '-':
            return self._parse_number()
        
        # Boolean/null
        if self._peek_keyword("true"):
            self._consume_keyword("true")
            return True
        
        if self._peek_keyword("false"):
            self._consume_keyword("false")
            return False
        
        if self._peek_keyword("null"):
            self._consume_keyword("null")
            return None
        
        # List
        if char == '[':
            return self._parse_list()
        
        # Object
        if char == '{':
            return self._parse_object()
        
        # Variable
        if char == '$':
            self.pos += 1
            var_name = self._parse_name()
            return {"$variable": var_name}
        
        raise ValueError(f"Unexpected character '{char}' at position {self.pos}")
    
    def _parse_string(self) -> str:
        """Parse string value"""
        self._consume_char('"')
        start = self.pos
        
        while self.pos < self.length and self.text[self.pos] != '"':
            if self.text[self.pos] == '\\':
                self.pos += 2  # Skip escaped char
            else:
                self.pos += 1
        
        value = self.text[start:self.pos]
        self._consume_char('"')
        
        return value
    
    def _parse_number(self) -> float:
        """Parse number value"""
        start = self.pos
        
        if self.text[self.pos] == '-':
            self.pos += 1
        
        while self.pos < self.length and self.text[self.pos].isdigit():
            self.pos += 1
        
        if self.pos < self.length and self.text[self.pos] == '.':
            self.pos += 1
            while self.pos < self.length and self.text[self.pos].isdigit():
                self.pos += 1
        
        value_str = self.text[start:self.pos]
        return float(value_str) if '.' in value_str else int(value_str)
    
    def _parse_list(self) -> List[Any]:
        """Parse list value"""
        self._consume_char('[')
        
        values = []
        
        while not self._peek_char(']'):
            values.append(self._parse_value())
        
        self._consume_char(']')
        
        return values
    
    def _parse_object(self) -> Dict[str, Any]:
        """Parse object value"""
        self._consume_char('{')
        
        obj = {}
        
        while not self._peek_char('}'):
            key = self._parse_name()
            self._consume_char(':')
            value = self._parse_value()
            obj[key] = value
        
        self._consume_char('}')
        
        return obj
    
    def _parse_directive(self) -> Directive:
        """Parse directive"""
        self._consume_char('@')
        name = self._parse_name()
        
        arguments = {}
        if self._peek_char('('):
            arguments = self._parse_arguments()
        
        return Directive(name=name, arguments=arguments)
    
    def _parse_fragment(self) -> Fragment:
        """Parse fragment definition"""
        self._consume_keyword("fragment")
        name = self._parse_name()
        self._consume_keyword("on")
        type_condition = self._parse_name()
        selections = self._parse_selection_set()
        
        return Fragment(
            name=name,
            type_condition=type_condition,
            selections=selections
        )
