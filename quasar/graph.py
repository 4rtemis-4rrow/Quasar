"""Improved execution graphs with DAG and parallel execution"""

from typing import Callable, List, Optional, Any, Dict, Set
from dataclasses import dataclass, field
import inspect
import asyncio
from collections import defaultdict, deque


@dataclass
class Node:
    """
    Executable node in a graph.
    
    Now supports inputs from other nodes.
    """
    
    handler: Callable
    name: Optional[str] = None
    inputs: List[str] = field(default_factory=list)  # Names of input nodes
    output_key: Optional[str] = None  # Key to store output in context
    
    def __post_init__(self):
        if self.name is None:
            self.name = getattr(self.handler, '__name__', repr(self.handler))
        
        if self.output_key is None:
            self.output_key = self.name
        
        # Check if async
        self.is_async = inspect.iscoroutinefunction(self.handler)
    
    async def execute(self, req, ctx, inputs: Dict[str, Any] = None):
        """Execute this node with inputs from dependencies"""
        inputs = inputs or {}
        
        # Build kwargs from inputs
        sig = inspect.signature(self.handler)
        kwargs = {}
        
        for param_name in sig.parameters:
            if param_name == 'req':
                kwargs['req'] = req
            elif param_name == 'ctx':
                kwargs['ctx'] = ctx
            elif param_name in inputs:
                kwargs[param_name] = inputs[param_name]
        
        # Execute
        if self.is_async:
            result = await self.handler(**kwargs)
        else:
            result = self.handler(**kwargs)
        
        # Store in context if output key is set
        if self.output_key and result is not None:
            ctx[self.output_key] = result
        
        return result
    
    def __rshift__(self, other: 'Node') -> 'Graph':
        """Create graph with >> operator"""
        if isinstance(other, Graph):
            return Graph(nodes=[self] + other.nodes, edges=other.edges)
        return Graph(nodes=[self, other], edges=[(self.name, other.name)])
    
    def __repr__(self) -> str:
        return f"Node({self.name})"


class Graph:
    """
    Directed acyclic graph of nodes with parallel execution.
    
    Automatically executes independent nodes in parallel.
    """
    
    def __init__(
        self,
        nodes: List[Node] = None,
        edges: List[tuple] = None
    ):
        self.nodes = nodes or []
        self.edges = edges or []
        
        # Build adjacency list
        self._adjacency: Dict[str, List[str]] = defaultdict(list)
        self._reverse_adjacency: Dict[str, List[str]] = defaultdict(list)
        self._node_map: Dict[str, Node] = {}
        
        self._compiled = False
        self._execution_plan: List[Set[str]] = []
    
    def add_node(self, node: Node):
        """Add node to graph"""
        if self._compiled:
            raise RuntimeError("Cannot modify compiled graph")
        
        self.nodes.append(node)
        self._node_map[node.name] = node
        
        # Add edges based on node inputs
        for input_name in node.inputs:
            self.add_edge(input_name, node.name)
    
    def add_edge(self, from_node: str, to_node: str):
        """Add edge between nodes"""
        if self._compiled:
            raise RuntimeError("Cannot modify compiled graph")
        
        if (from_node, to_node) not in self.edges:
            self.edges.append((from_node, to_node))
    
    def compile(self) -> None:
        """
        Compile graph into optimized execution plan.
        
        - Validates DAG (no cycles)
        - Topological sort
        - Identifies parallelizable stages
        """
        if self._compiled:
            return
        
        # Build node map
        for node in self.nodes:
            self._node_map[node.name] = node
        
        # Build adjacency lists
        for from_node, to_node in self.edges:
            self._adjacency[from_node].append(to_node)
            self._reverse_adjacency[to_node].append(from_node)
        
        # Validate DAG (no cycles)
        if not self._is_dag():
            raise ValueError("Graph contains cycles")
        
        # Build execution plan using topological sort
        self._execution_plan = self._build_execution_plan()
        
        self._compiled = True
    
    def _is_dag(self) -> bool:
        """Check if graph is a DAG (no cycles)"""
        visited = set()
        rec_stack = set()
        
        def has_cycle(node: str) -> bool:
            visited.add(node)
            rec_stack.add(node)
            
            for neighbor in self._adjacency.get(node, []):
                if neighbor not in visited:
                    if has_cycle(neighbor):
                        return True
                elif neighbor in rec_stack:
                    return True
            
            rec_stack.remove(node)
            return False
        
        for node in self._node_map:
            if node not in visited:
                if has_cycle(node):
                    return False
        
        return True
    
    def _build_execution_plan(self) -> List[Set[str]]:
        """
        Build execution plan with parallel stages.
        
        Returns list of sets, where each set contains nodes
        that can be executed in parallel.
        """
        # Calculate in-degree for each node
        in_degree = {node: 0 for node in self._node_map}
        for node in self._node_map:
            in_degree[node] = len(self._reverse_adjacency.get(node, []))
        
        # Find nodes with no dependencies (in-degree 0)
        queue = deque([node for node in self._node_map if in_degree[node] == 0])
        
        plan = []
        
        while queue:
            # All nodes in queue can be executed in parallel
            current_level = set()
            
            for _ in range(len(queue)):
                node = queue.popleft()
                current_level.add(node)
                
                # Decrease in-degree of neighbors
                for neighbor in self._adjacency.get(node, []):
                    in_degree[neighbor] -= 1
                    if in_degree[neighbor] == 0:
                        queue.append(neighbor)
            
            if current_level:
                plan.append(current_level)
        
        return plan
    
    async def execute(self, req, ctx):
        """
        Execute the graph with parallel execution.
        
        Nodes at the same level are executed concurrently.
        """
        if not self._compiled:
            self.compile()
        
        # Store results from each node
        results = {}
        
        # Execute each level
        for level in self._execution_plan:
            # Execute all nodes in this level in parallel
            tasks = []
            node_names = []
            
            for node_name in level:
                node = self._node_map[node_name]
                
                # Gather inputs from dependencies
                inputs = {}
                for dep_name in self._reverse_adjacency.get(node_name, []):
                    if dep_name in results:
                        inputs[dep_name] = results[dep_name]
                
                # Create task
                task = node.execute(req, ctx, inputs)
                tasks.append(task)
                node_names.append(node_name)
            
            # Execute in parallel
            if tasks:
                level_results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Store results
                for node_name, result in zip(node_names, level_results):
                    if isinstance(result, Exception):
                        raise result
                    
                    results[node_name] = result
                    
                    # Check for early exit (Response returned)
                    if result is not None and hasattr(result, 'status'):
                        # Response object - short circuit
                        return result
        
        # Return final result (if any)
        if self.nodes and self.nodes[-1].name in results:
            return results[self.nodes[-1].name]
        
        return None
    
    def __rshift__(self, other: 'Node') -> 'Graph':
        """Chain graphs with >> operator"""
        if isinstance(other, Graph):
            # Merge graphs
            new_nodes = self.nodes + other.nodes
            new_edges = self.edges + other.edges
            
            # Connect last nodes of self to first nodes of other
            self_final = {n.name for n in self.nodes if n.name not in [e[0] for e in self.edges]}
            other_initial = {n.name for n in other.nodes if n.name not in [e[1] for e in other.edges]}
            
            for sf in self_final:
                for oi in other_initial:
                    new_edges.append((sf, oi))
            
            return Graph(nodes=new_nodes, edges=new_edges)
        
        # Add node and connect
        new_nodes = self.nodes + [other]
        new_edges = list(self.edges)
        
        # Connect last nodes to new node
        final_nodes = {n.name for n in self.nodes if n.name not in [e[0] for e in self.edges]}
        for fn in final_nodes:
            new_edges.append((fn, other.name))
        
        return Graph(nodes=new_nodes, edges=new_edges)
    
    def visualize(self) -> str:
        """Generate DOT graph for visualization"""
        lines = ["digraph G {"]
        lines.append("  rankdir=LR;")
        
        # Add nodes
        for node in self.nodes:
            lines.append(f'  "{node.name}" [shape=box];')
        
        # Add edges
        for from_node, to_node in self.edges:
            lines.append(f'  "{from_node}" -> "{to_node}";')
        
        # Show execution plan if compiled
        if self._compiled:
            for i, level in enumerate(self._execution_plan):
                level_nodes = " ".join(f'"{n}"' for n in level)
                lines.append(f'  // Level {i}: {level_nodes}')
        
        lines.append("}")
        return "\n".join(lines)
    
    def __repr__(self) -> str:
        return f"Graph({len(self.nodes)} nodes, {len(self.edges)} edges, compiled={self._compiled})"


class GraphBuilder:
    """Helper for building complex graphs"""
    
    def __init__(self):
        self.nodes: List[Node] = []
        self.edges: List[tuple] = []
    
    def add(
        self,
        handler: Callable,
        name: Optional[str] = None,
        inputs: List[str] = None,
        output_key: Optional[str] = None
    ) -> 'GraphBuilder':
        """Add a node"""
        node = Node(
            handler=handler,
            name=name,
            inputs=inputs or [],
            output_key=output_key
        )
        self.nodes.append(node)
        return self
    
    def connect(self, from_node: str, to_node: str) -> 'GraphBuilder':
        """Add edge"""
        self.edges.append((from_node, to_node))
        return self
    
    def build(self) -> Graph:
        """Build the graph"""
        return Graph(nodes=self.nodes, edges=self.edges)


# Middleware-style helper
class Middleware:
    """Middleware as a graph node"""
    
    def __init__(self, handler: Callable, name: str = None):
        self.handler = handler
        self.name = name or handler.__name__
    
    async def __call__(self, req, ctx, next: Callable):
        """Execute middleware"""
        if asyncio.iscoroutinefunction(self.handler):
            return await self.handler(req, ctx, next)
        else:
            return self.handler(req, ctx, next)
    
    def to_node(self) -> Node:
        """Convert to graph node"""
        return Node(self.handler, name=self.name)


# Example usage:
"""
# Define nodes
async def auth(req, ctx):
    token = req.headers.get("authorization")
    ctx.user = decode_token(token)

async def load_data(req, ctx):
    data = await db.query("SELECT * FROM items")
    return data

async def transform(req, ctx, load_data):
    # Uses output from load_data
    return [item.upper() for item in load_data]

async def respond(req, ctx, transform):
    return {"items": transform}

# Build graph with parallel execution
graph = Graph(
    nodes=[
        Node(auth, name="auth"),
        Node(load_data, name="load_data", inputs=["auth"]),
        Node(transform, name="transform", inputs=["load_data"]),
        Node(respond, name="respond", inputs=["transform"])
    ]
)

# Or use builder
builder = GraphBuilder()
builder.add(auth, name="auth")
builder.add(load_data, name="load_data", inputs=["auth"])
builder.add(transform, name="transform", inputs=["load_data"])
builder.add(respond, name="respond", inputs=["transform"])
graph = builder.build()

# Or use >> operator
graph = Node(auth) >> Node(load_data) >> Node(transform) >> Node(respond)
"""
