"""quasar CLI - Command line interface"""

import sys
import argparse
import importlib
from pathlib import Path


def import_app(app_path: str):
    """Import app from module:app format"""
    if ':' not in app_path:
        app_path = f"{app_path}:app"
    
    module_path, app_name = app_path.split(':', 1)
    
    # Add current directory to path
    sys.path.insert(0, str(Path.cwd()))
    
    # Import module
    module = importlib.import_module(module_path)
    
    # Get app
    app = getattr(module, app_name)
    
    return app

def cmd_run(args):
    """Run quasar server"""
    app = import_app(args.app)
    
    from ..server import run_server
    
    run_server(
        app,
        host=args.host,
        port=args.port,
        workers=args.workers,
    )

def cmd_compile(args):
    """Compile application"""
    app = import_app(args.app)
    
    print("Compiling application...")
    app.compile()
    print(f"✓ Compiled {len(app._routes)} routes")
    
    if args.stats:
        print("\nRoute Statistics:")
        for route in app._routes:
            graph_nodes = len(route.graph.nodes) if route.graph else 0
            print(f"  {route.pattern}: {len(route.methods)} methods, {graph_nodes} nodes")


def cmd_routes(args):
    """List all routes"""
    app = import_app(args.app)
    
    print("\n" + "="*70)
    print("Routes")
    print("="*70 + "\n")
    
    for route in app._routes:
        methods = ", ".join(route.methods)
        print(f"{methods:10} {route.pattern}")
        
        if args.verbose and route.graph:
            nodes = " → ".join(n.name for n in route.graph.nodes)
            print(f"           Graph: {nodes}")
    
    print(f"\nTotal: {len(app._routes)} routes\n")


def cmd_graph(args):
    """Visualize execution graph for route"""
    app = import_app(args.app)
    
    # Find route
    route = None
    for r in app._routes:
        if r.pattern == args.route:
            route = r
            break
    
    if not route:
        print(f"Route not found: {args.route}")
        return
    
    print(f"\nExecution Graph: {route.pattern}")
    print("="*70 + "\n")
    
    if route.graph:
        for i, node in enumerate(route.graph.nodes):
            print(f"{i+1}. {node.name}")
    else:
        print("(no graph)")
    
    print()


def cmd_new(args):
    """Create new quasar project"""
    from .scaffold import create_project
    
    create_project(
        name=args.name,
        template=args.template,
        directory=args.directory
    )


def cmd_openapi(args):
    """Generate OpenAPI specification"""
    app = import_app(args.app)
    
    # Generate OpenAPI spec
    spec = {
        "openapi": "3.0.0",
        "info": {
            "title": args.title or "quasar API",
            "version": args.version or "1.0.0",
        },
        "paths": {}
    }
    
    for route in app._routes:
        if route.pattern not in spec["paths"]:
            spec["paths"][route.pattern] = {}
        
        for method in route.methods:
            spec["paths"][route.pattern][method.lower()] = {
                "responses": {
                    "200": {"description": "Success"}
                }
            }
    
    import json
    print(json.dumps(spec, indent=2))


def cmd_profile(args):
    """Profile route performance"""
    print("Route profiling not yet implemented")
    print("Use: quasar run --profile")


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        prog='quasar',
        description='quasar - High-performance ASGI framework'
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Run command
    run_parser = subparsers.add_parser('run', help='Run server')
    run_parser.add_argument('app', help='Application path (module:app)')
    run_parser.add_argument('--host', default='127.0.0.1', help='Host to bind')
    run_parser.add_argument('--port', type=int, default=8000, help='Port to bind')
    run_parser.add_argument('--workers', type=int, default=1, help='Number of workers')
    run_parser.add_argument('--hot', action='store_true', help='Enable hot reload')
    run_parser.set_defaults(func=cmd_run)
    
    # Compile command
    compile_parser = subparsers.add_parser('compile', help='Compile application')
    compile_parser.add_argument('app', help='Application path')
    compile_parser.add_argument('--stats', action='store_true', help='Show statistics')
    compile_parser.set_defaults(func=cmd_compile)
    
    # Routes command
    routes_parser = subparsers.add_parser('routes', help='List routes')
    routes_parser.add_argument('app', help='Application path')
    routes_parser.add_argument('-v', '--verbose', action='store_true', help='Verbose output')
    routes_parser.set_defaults(func=cmd_routes)
    
    # Graph command
    graph_parser = subparsers.add_parser('graph', help='Show execution graph')
    graph_parser.add_argument('app', help='Application path')
    graph_parser.add_argument('route', help='Route pattern')
    graph_parser.set_defaults(func=cmd_graph)
    
    # New command
    new_parser = subparsers.add_parser('new', help='Create new project')
    new_parser.add_argument('name', help='Project name')
    new_parser.add_argument('--template', default='minimal', choices=['minimal', 'api', 'full'])
    new_parser.add_argument('--directory', help='Output directory')
    new_parser.set_defaults(func=cmd_new)
    
    # OpenAPI command
    openapi_parser = subparsers.add_parser('openapi', help='Generate OpenAPI spec')
    openapi_parser.add_argument('app', help='Application path')
    openapi_parser.add_argument('--title', help='API title')
    openapi_parser.add_argument('--version', help='API version')
    openapi_parser.set_defaults(func=cmd_openapi)
    
    # Profile command
    profile_parser = subparsers.add_parser('profile', help='Profile routes')
    profile_parser.add_argument('app', help='Application path')
    profile_parser.add_argument('route', nargs='?', help='Specific route to profile')
    profile_parser.set_defaults(func=cmd_profile)
    
    # Parse args
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # Execute command
    args.func(args)


if __name__ == '__main__':
    main()
