"""Development vs Production modes"""

from typing import Optional, Callable, Any
from enum import Enum
import sys
import traceback
import logging


class Mode(Enum):
    """Application mode"""
    DEV = "dev"
    PROD = "prod"


class ModeConfig:
    """
    Mode-specific configuration.
    
    Dev: Auto-reload, tracebacks, safety checks
    Prod: Frozen plan, optimized paths, no debug
    """
    
    __slots__ = (
        'mode',
        'debug',
        'auto_reload',
        'show_traceback',
        'validate_types',
        'validate_schemas',
        'log_level',
        'error_handler',
    )
    
    def __init__(self, mode: Mode = Mode.PROD):
        self.mode = mode
        
        if mode == Mode.DEV:
            # Development settings
            self.debug = True
            self.auto_reload = True
            self.show_traceback = True
            self.validate_types = True
            self.validate_schemas = True
            self.log_level = logging.DEBUG
            self.error_handler = self._dev_error_handler
        else:
            # Production settings
            self.debug = False
            self.auto_reload = False
            self.show_traceback = False
            self.validate_types = False
            self.validate_schemas = False
            self.log_level = logging.WARNING
            self.error_handler = self._prod_error_handler
    
    @staticmethod
    def _dev_error_handler(exc: Exception, req: Any, ctx: Any) -> Any:
        """Development error handler - verbose output"""
        from quasar.response import HTMLResponse
        
        # Format traceback
        tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
        tb_html = ''.join(tb_lines).replace('\n', '<br>').replace(' ', '&nbsp;')
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Error: {type(exc).__name__}</title>
            <style>
                body {{
                    font-family: monospace;
                    background: #1e1e1e;
                    color: #d4d4d4;
                    padding: 20px;
                }}
                .error {{
                    background: #3c1e1e;
                    border: 2px solid #d73027;
                    border-radius: 5px;
                    padding: 20px;
                    margin: 20px 0;
                }}
                .error-type {{
                    color: #d73027;
                    font-size: 24px;
                    font-weight: bold;
                }}
                .error-message {{
                    color: #ffffff;
                    font-size: 16px;
                    margin: 10px 0;
                }}
                .traceback {{
                    background: #2d2d2d;
                    border-left: 3px solid #d73027;
                    padding: 15px;
                    margin: 20px 0;
                    overflow-x: auto;
                }}
                .request-info {{
                    background: #2d2d2d;
                    border-left: 3px solid #4a9eff;
                    padding: 15px;
                    margin: 20px 0;
                }}
            </style>
        </head>
        <body>
            <h1>🔥 quasar development error</h1>
            
            <div class="error">
                <div class="error-type">{type(exc).__name__}</div>
                <div class="error-message">{str(exc)}</div>
            </div>
            
            <h2>Traceback</h2>
            <div class="traceback">
                {tb_html}
            </div>
            
            <h2>Request Info</h2>
            <div class="request-info">
                <strong>Method:</strong> {req.method}<br>
                <strong>Path:</strong> {req.path}<br>
                <strong>Headers:</strong> {dict(req.headers)}<br>
            </div>
        </body>
        </html>
        """
        
        return HTMLResponse(html, status=500)
    
    @staticmethod
    def _prod_error_handler(exc: Exception, req: Any, ctx: Any) -> Any:
        """Production error handler - minimal output"""
        from quasar.response import Response
        
        # Log error (don't expose details)
        logging.error(f"Request error: {type(exc).__name__}: {exc}", exc_info=True)
        
        # Generic response
        return Response(b"Internal Server Error", status=500)
    
    def handle_error(self, exc: Exception, req: Any = None, ctx: Any = None) -> Any:
        """Handle error according to mode"""
        return self.error_handler(exc, req, ctx)
    
    @classmethod
    def from_env(cls) -> 'ModeConfig':
        """Create config from environment"""
        import os
        
        mode_str = os.getenv('SATANIC_MODE', 'prod').lower()
        mode = Mode.DEV if mode_str in ('dev', 'development') else Mode.PROD
        
        return cls(mode)


class Validator:
    """
    Runtime validation (dev mode only).
    
    In production, validation is skipped for performance.
    """
    
    def __init__(self, config: ModeConfig):
        self.config = config
    
    def validate_route_params(self, params: dict, expected: dict) -> None:
        """Validate route parameters"""
        if not self.config.validate_types:
            return
        
        for name, value in params.items():
            if name in expected:
                expected_type = expected[name]
                if not isinstance(value, expected_type):
                    raise TypeError(
                        f"Route parameter '{name}' expected {expected_type.__name__}, "
                        f"got {type(value).__name__}"
                    )
    
    def validate_schema(self, data: dict, schema: Any) -> None:
        """Validate data against schema"""
        if not self.config.validate_schemas:
            return
        
        schema.validate(data)
    
    def check_frozen(self, app: Any) -> None:
        """Check app is frozen in production"""
        if self.config.mode == Mode.PROD and not app._frozen:
            raise RuntimeError(
                "Application must be compiled before running in production mode. "
                "Call app.compile() before starting server."
            )


class DevServer:
    """Development server"""
    
    def __init__(self, app: Any, host: str = "127.0.0.1", port: int = 8000):
        self.app = app
        self.host = host
        self.port = port
    
    def run(self):
        """Run server"""
        from .server import run_server
        
        print(f"""
╔══════════════════════════════════════════════════════════╗
║                   quasar development mode               ║
╠══════════════════════════════════════════════════════════╣
║  Tracebacks:  ENABLED                                    ║
║  Validation:  ENABLED                                    ║
║                                                          ║
║  Server:      http://{self.host}:{self.port}                    ║
╚══════════════════════════════════════════════════════════╝
        """)
        
        run_server(self.app, host=self.host, port=self.port, workers=1)


class ProdServer:
    """Production server"""
    
    def __init__(self, app: Any, host: str = "0.0.0.0", port: int = 8000, workers: int = 4):
        self.app = app
        self.host = host
        self.port = port
        self.workers = workers
    
    def run(self):
        """Run server"""
        from .server import run_server
        
        # Ensure compiled
        if not self.app._compiled:
            print("Compiling application...")
            self.app.compile()
            print(f"✓ Compiled {len(self.app._routes)} routes")
        
        print(f"""
╔══════════════════════════════════════════════════════════╗
║                  quasar production mode                 ║
╠══════════════════════════════════════════════════════════╣
║  Compiled:    ✓                                          ║
║  Workers:     {self.workers}                                               ║
║  Debug:       DISABLED                                   ║
║                                                          ║
║  Server:      http://{self.host}:{self.port}                     ║
╚══════════════════════════════════════════════════════════╝
        """)
        
        run_server(self.app, host=self.host, port=self.port, workers=self.workers)
