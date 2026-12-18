"""Request processing pipeline - explicit phases"""

from typing import Callable, List, Optional, Any, Dict
from enum import Enum
import asyncio


class Phase(Enum):
    """Request processing phases"""
    RECEIVE = "receive"      # Receive bytes from transport
    DECODE = "decode"        # Parse HTTP request
    ROUTE = "route"          # Match route
    EXECUTE = "execute"      # Run execution graph
    ENCODE = "encode"        # Serialize response
    SEND = "send"            # Send bytes to transport


class Pipeline:
    """
    Compiled request processing pipeline.
    
    Each phase can have custom handlers registered.
    The pipeline is compiled into a single execution path at startup.
    """
    
    __slots__ = ('phases', '_compiled', '_executor')
    
    def __init__(self):
        self.phases: Dict[Phase, List[Callable]] = {
            Phase.RECEIVE: [],
            Phase.DECODE: [],
            Phase.ROUTE: [],
            Phase.EXECUTE: [],
            Phase.ENCODE: [],
            Phase.SEND: [],
        }
        self._compiled = False
        self._executor: Optional[Callable] = None
    
    def register(self, phase: Phase, handler: Callable) -> None:
        """Register handler for phase"""
        if self._compiled:
            raise RuntimeError("Cannot modify compiled pipeline")
        self.phases[phase].append(handler)
    
    def compile(self) -> None:
        """
        Compile pipeline into optimized executor.
        
        Flattens all phases into single async function.
        """
        if self._compiled:
            return
        
        # Build executor code
        lines = ["async def execute_pipeline(scope, receive, send, app):"]
        lines.append("    # Phase: RECEIVE")
        lines.append("    body_parts = []")
        lines.append("    while True:")
        lines.append("        message = await receive()")
        lines.append("        body_parts.append(message.get('body', b''))")
        
        # Custom RECEIVE handlers
        for idx, handler in enumerate(self.phases[Phase.RECEIVE]):
            lines.append(f"    await _receive_handler_{idx}(message)")
        
        lines.append("        if not message.get('more_body'): break")
        lines.append("    body = b''.join(body_parts)")
        
        lines.append("")
        lines.append("    # Phase: DECODE")
        lines.append("    request_bytes = app._build_http_request(scope, body)")
        
        # Custom DECODE handlers
        for idx, handler in enumerate(self.phases[Phase.DECODE]):
            lines.append(f"    await _decode_handler_{idx}(request_bytes)")
        
        lines.append("    from quasar._core import CRequest")
        lines.append("    creq = CRequest.parse(request_bytes)")
        
        lines.append("")
        lines.append("    # Phase: ROUTE")
        
        # Custom ROUTE handlers
        for idx, handler in enumerate(self.phases[Phase.ROUTE]):
            lines.append(f"    await _route_handler_{idx}(creq)")
        
        lines.append("    response = await app._handle_request(creq, scope)")
        
        lines.append("")
        lines.append("    # Phase: ENCODE")
        
        # Custom ENCODE handlers
        for idx, handler in enumerate(self.phases[Phase.ENCODE]):
            lines.append(f"    response = await _encode_handler_{idx}(response) or response")
        
        lines.append("")
        lines.append("    # Phase: SEND")
        lines.append("    headers = [[name.encode('utf-8'), value.encode('utf-8')] for name, value in response.headers.items()]")
        lines.append("    headers.append([b'content-length', str(len(response.body)).encode('utf-8')])")
        
        # Custom SEND handlers
        for idx, handler in enumerate(self.phases[Phase.SEND]):
            lines.append(f"    await _send_handler_{idx}(response)")
        
        lines.append("    await send({'type': 'http.response.start', 'status': response.status, 'headers': headers})")
        lines.append("    await send({'type': 'http.response.body', 'body': response.body})")
        lines.append("    return response")
        
        code = "\n".join(lines)
        
        # Build namespace with handlers
        namespace = {}
        
        for phase in Phase:
            for idx, handler in enumerate(self.phases[phase]):
                key = f"_{phase.value}_handler_{idx}"
                namespace[key] = handler
        
        # Compile
        exec(code, namespace)
        self._executor = namespace['execute_pipeline']
        self._compiled = True
    
    async def execute(self, scope: Dict[str, Any], receive: Callable, send: Callable, app: Any) -> Any:
        """Execute compiled pipeline"""
        if not self._compiled:
            self.compile()
        
        return await self._executor(scope, receive, send, app)
    
    def __repr__(self) -> str:
        total_handlers = sum(len(handlers) for handlers in self.phases.values())
        return f"Pipeline({total_handlers} handlers, compiled={self._compiled})"


class PhaseContext:
    """Context for phase execution"""
    
    __slots__ = ('scope', 'data', 'metadata')
    
    def __init__(self, scope: Dict[str, Any]):
        self.scope = scope
        self.data: Dict[str, Any] = {}
        self.metadata: Dict[str, Any] = {}
    
    def set(self, key: str, value: Any) -> None:
        """Store data for later phases"""
        self.data[key] = value
    
    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve data from earlier phases"""
        return self.data.get(key, default)