"""Hot reload system for development mode"""

import sys
import os
import time
import importlib
from typing import Set, Dict, Any, Optional, Callable
from pathlib import Path
import asyncio


try:
    from watchfiles import awatch
    HAS_WATCHFILES = True
except ImportError:
    HAS_WATCHFILES = False
    print("Warning: watchfiles not installed. Hot reload disabled.")
    print("Install with: pip install watchfiles")


class HotReloader:
    """
    Hot reload system for development.
    
    Watches Python files and selectively reloads changed routes
    without restarting the server.
    """
    
    def __init__(
        self,
        app: Any,
        watch_dirs: Optional[list[str]] = None,
        reload_delay: float = 0.3,
    ):
        self.app = app
        self.watch_dirs = watch_dirs or ["."]
        self.reload_delay = reload_delay
        
        self._modules_mtimes: Dict[str, float] = {}
        self._route_modules: Dict[int, str] = {}  # route_id -> module_name
        self._watching = False
    
    async def start(self):
        """Start watching for file changes"""
        if not HAS_WATCHFILES:
            print("Hot reload not available - watchfiles not installed")
            return
        
        self._watching = True
        
        print(f"🔥 Hot reload enabled - watching: {', '.join(self.watch_dirs)}")
        
        async for changes in awatch(*self.watch_dirs, stop_event=None):
            if not self._watching:
                break
            
            # Debounce
            await asyncio.sleep(self.reload_delay)
            
            # Process changes
            changed_files = set()
            
            for change_type, file_path in changes:
                file_path = str(file_path)
                
                if file_path.endswith('.py') and '__pycache__' not in file_path:
                    changed_files.add(file_path)
            
            if changed_files:
                await self._reload_changed_files(changed_files)
    
    def stop(self):
        """Stop watching"""
        self._watching = False
    
    async def _reload_changed_files(self, changed_files: Set[str]):
        """Reload changed Python files"""
        print(f"\n📝 Files changed: {', '.join(os.path.basename(f) for f in changed_files)}")
        
        # Find affected modules
        affected_modules = set()
        
        for file_path in changed_files:
            module_name = self._file_to_module(file_path)
            if module_name:
                affected_modules.add(module_name)
        
        if not affected_modules:
            return
        
        print(f"🔄 Reloading modules: {', '.join(affected_modules)}")
        
        # Reload modules
        reloaded_routes = []
        
        for module_name in affected_modules:
            try:
                # Reload module
                if module_name in sys.modules:
                    module = sys.modules[module_name]
                    importlib.reload(module)
                    print(f"  ✓ Reloaded {module_name}")
                    
                    # Find routes defined in this module
                    for route_id, route_module in self._route_modules.items():
                        if route_module == module_name:
                            reloaded_routes.append(route_id)
                
            except Exception as e:
                print(f"  ✗ Error reloading {module_name}: {e}")
        
        # Recompile affected routes
        if reloaded_routes:
            await self._recompile_routes(reloaded_routes)
        
        print(f"✓ Hot reload complete\n")
    
    async def _recompile_routes(self, route_ids: list[int]):
        """Recompile specific routes"""
        print(f"🔧 Recompiling {len(route_ids)} routes...")
        
        for route_id in route_ids:
            if route_id < len(self.app._routes):
                route = self.app._routes[route_id]
                
                try:
                    # Regenerate schema
                    if route.handler:
                        from .schema import Schema
                        route.schema = Schema.from_function(route.handler)
                    
                    # Recompile graph
                    if route.graph:
                        route.graph.compile()
                    
                    # Re-wrap handler
                    if route.execution_model:
                        from .concurrency import HandlerExecutor
                        executor = HandlerExecutor(self.app._concurrency)
                        route.compiled_handler = executor.wrap(
                            route.handler,
                            route.execution_model
                        )
                    
                    print(f"  ✓ Recompiled route: {route.pattern}")
                
                except Exception as e:
                    print(f"  ✗ Error recompiling {route.pattern}: {e}")
    
    def _file_to_module(self, file_path: str) -> Optional[str]:
        """Convert file path to module name"""
        # Get absolute path
        abs_path = os.path.abspath(file_path)
        
        # Find in sys.path
        for path_entry in sys.path:
            if abs_path.startswith(os.path.abspath(path_entry)):
                # Convert to module name
                rel_path = os.path.relpath(abs_path, path_entry)
                
                # Remove .py extension
                if rel_path.endswith('.py'):
                    rel_path = rel_path[:-3]
                
                # Convert path separators to dots
                module_name = rel_path.replace(os.sep, '.')
                
                return module_name
        
        return None
    
    def track_route_module(self, route_id: int, handler: Callable):
        """Track which module a route handler is defined in"""
        module = handler.__module__
        self._route_modules[route_id] = module


class SimpleFileWatcher:
    """
    Simple file watcher fallback when watchfiles is not available.
    
    Uses polling instead of OS events.
    """
    
    def __init__(self, watch_dirs: list[str], callback: Callable):
        self.watch_dirs = watch_dirs
        self.callback = callback
        self._file_mtimes: Dict[str, float] = {}
        self._watching = False
    
    async def start(self):
        """Start watching (polling)"""
        self._watching = True
        
        while self._watching:
            changed = set()
            
            for watch_dir in self.watch_dirs:
                for root, dirs, files in os.walk(watch_dir):
                    # Skip __pycache__
                    if '__pycache__' in root:
                        continue
                    
                    for file in files:
                        if not file.endswith('.py'):
                            continue
                        
                        file_path = os.path.join(root, file)
                        
                        try:
                            mtime = os.path.getmtime(file_path)
                            
                            if file_path in self._file_mtimes:
                                if mtime != self._file_mtimes[file_path]:
                                    changed.add(file_path)
                            
                            self._file_mtimes[file_path] = mtime
                        
                        except OSError:
                            pass
            
            if changed:
                await self.callback(changed)
            
            await asyncio.sleep(1.0)  # Poll every second
    
    def stop(self):
        """Stop watching"""
        self._watching = False
