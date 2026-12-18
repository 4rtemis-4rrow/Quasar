"""Tests for execution graphs, node chaining, and parallel execution"""

import pytest
from quasar import Node, Graph, GraphBuilder


class TestNode:
    """Test Node creation and execution"""

    def test_node_creation(self):
        """Test basic node creation"""
        async def handler(req, ctx):
            return "result"
        
        node = Node(handler)
        assert node.name == "handler"
        assert node.is_async is True

    def test_node_with_custom_name(self):
        """Test node with custom name"""
        async def handler(req, ctx):
            return "result"
        
        node = Node(handler, name="my_custom_node")
        assert node.name == "my_custom_node"

    def test_node_with_inputs(self):
        """Test node with declared inputs"""
        async def handler(req, ctx, data):
            return data
        
        node = Node(handler, inputs=["data"])
        assert "data" in node.inputs

    def test_node_with_output_key(self):
        """Test node with custom output key"""
        async def handler(req, ctx):
            return "value"
        
        node = Node(handler, output_key="custom_key")
        assert node.output_key == "custom_key"

    def test_node_sync_handler(self):
        """Test node with sync handler"""
        def handler(req, ctx):
            return "sync_result"
        
        node = Node(handler)
        assert node.is_async is False

    def test_node_auto_name_from_lambda(self):
        """Test node auto-naming"""
        handler = lambda req, ctx: "result"
        node = Node(handler)
        assert node.name is not None


class TestGraphBasics:
    """Test basic graph construction and execution"""

    @pytest.mark.asyncio
    async def test_single_node_graph(self):
        """Test graph with single node"""
        results = {}
        
        async def set_value(req, ctx):
            results['executed'] = True
            return "done"
        
        node = Node(set_value)
        graph = Graph(nodes=[node])
        
        result = await graph.execute(None, {})
        assert results['executed'] is True
        assert result == "done"

    @pytest.mark.asyncio
    async def test_two_node_chain(self):
        """Test chaining two nodes"""
        execution_order = []
        
        async def first(req, ctx):
            execution_order.append('first')
            ctx['value'] = 1
            return 1
        
        async def second(req, ctx, first):
            execution_order.append('second')
            assert first == 1
            return first + 1
        
        n1 = Node(first, name="first")
        n2 = Node(second, name="second", inputs=["first"])
        
        graph = Graph(nodes=[n1, n2], edges=[("first", "second")])
        result = await graph.execute(None, {})
        
        assert execution_order == ['first', 'second']
        assert result == 2

    def test_graph_add_node(self):
        """Test adding node to graph"""
        async def handler(req, ctx):
            pass
        
        node = Node(handler, name="test_node")
        graph = Graph()
        graph.add_node(node)
        
        assert len(graph.nodes) == 1
        assert graph._node_map["test_node"] is node

    def test_graph_add_edge(self):
        """Test adding edge to graph"""
        n1 = Node(lambda req, ctx: None, name="a")
        n2 = Node(lambda req, ctx: None, name="b")
        
        graph = Graph(nodes=[n1, n2])
        graph.add_edge("a", "b")
        
        assert ("a", "b") in graph.edges

    def test_compile_twice_is_idempotent(self):
        """Test compiling graph twice doesn't error"""
        n1 = Node(lambda req, ctx: None, name="a")
        graph = Graph(nodes=[n1])
        graph.compile()
        graph.compile()  # Should not raise
        assert graph._compiled

    def test_modify_compiled_graph_raises(self):
        """Test modifying compiled graph raises"""
        n1 = Node(lambda req, ctx: None, name="a")
        graph = Graph(nodes=[n1])
        graph.compile()
        
        with pytest.raises(RuntimeError):
            graph.add_node(Node(lambda req, ctx: None, name="b"))
        
        with pytest.raises(RuntimeError):
            graph.add_edge("a", "b")

    def test_cycle_detection(self):
        """Test cycle detection in graph"""
        n1 = Node(lambda req, ctx: None, name="a")
        n2 = Node(lambda req, ctx: None, name="b")
        n3 = Node(lambda req, ctx: None, name="c")
        
        graph = Graph(nodes=[n1, n2, n3], edges=[("a", "b"), ("b", "c"), ("c", "a")])
        
        with pytest.raises(ValueError, match="contains cycles"):
            graph.compile()


class TestGraphOperatorOverloads:
    """Test >> operator overloads"""

    @pytest.mark.asyncio
    async def test_node_to_node_chain(self):
        """Test chaining two nodes with >> operator"""
        execution_order = []
        
        async def first(req, ctx):
            execution_order.append('first')
            return 1
        
        async def second(req, ctx):
            execution_order.append('second')
            return 2
        
        n1 = Node(first)
        n2 = Node(second)
        
        graph = n1 >> n2
        assert isinstance(graph, Graph)
        assert len(graph.nodes) == 2
        assert len(graph.edges) == 1
        assert graph.edges[0] == (n1.name, n2.name)

    @pytest.mark.asyncio
    async def test_graph_to_node_chain(self):
        """Test chaining graph with node"""
        async def a(req, ctx):
            return "a"
        
        async def b(req, ctx):
            return "b"
        
        async def c(req, ctx):
            return "c"
        
        g = Node(a) >> Node(b)
        g2 = g >> Node(c)
        
        assert len(g2.nodes) == 3
        
        result = await g2.execute(None, {})
        assert result == "c"

    @pytest.mark.asyncio
    async def test_three_node_chain(self):
        """Test chaining three nodes"""
        async def a(req, ctx):
            return 1
        
        async def b(req, ctx):
            return 2
        
        async def c(req, ctx):
            return 3
        
        graph = Node(a) >> Node(b) >> Node(c)
        assert len(graph.nodes) == 3
        assert len(graph.edges) == 2

    def test_graph_to_graph_chain(self):
        """Test chaining two graphs"""
        g1 = Node(lambda req, ctx: None, name="a") >> Node(lambda req, ctx: None, name="b")
        g2 = Node(lambda req, ctx: None, name="c") >> Node(lambda req, ctx: None, name="d")
        
        combined = g1 >> g2
        assert len(combined.nodes) == 4
        # Should have edges connecting last nodes of g1 to first nodes of g2


class TestGraphParallelExecution:
    """Test parallel execution of independent nodes"""

    @pytest.mark.asyncio
    async def test_parallel_execution(self):
        """Test nodes at same level execute in parallel"""
        import asyncio
        events = []
        
        async def slow_a(req, ctx):
            await asyncio.sleep(0.05)
            events.append('a')
            return 'a'
        
        async def slow_b(req, ctx):
            await asyncio.sleep(0.05)
            events.append('b')
            return 'b'
        
        async def collector(req, ctx, a, b):
            events.append('collect')
            return f"{a}{b}"
        
        n_a = Node(slow_a, name="a")
        n_b = Node(slow_b, name="b")
        n_c = Node(collector, name="collect", inputs=["a", "b"])
        
        graph = Graph(
            nodes=[n_a, n_b, n_c],
            edges=[("a", "collect"), ("b", "collect")]
        )
        
        import time
        start = time.time()
        result = await graph.execute(None, {})
        elapsed = time.time() - start
        
        # Should take ~0.05s not ~0.1s due to parallel execution
        assert elapsed < 0.09  # Less than sum of both sleeps
        assert result == "ab"

    @pytest.mark.asyncio
    async def test_multiple_parallel_levels(self):
        """Test multiple levels of parallel execution"""
        import asyncio
        events = []
        
        async def level1_a(req, ctx):
            await asyncio.sleep(0.02)
            events.append('1a')
            return '1a'
        
        async def level1_b(req, ctx):
            await asyncio.sleep(0.02)
            events.append('1b')
            return '1b'
        
        # Node names must be valid Python identifiers for kwargs binding
        async def level2(req, ctx, node_a, node_b):
            await asyncio.sleep(0.02)
            events.append('2')
            return f"{node_a}{node_b}"
        
        n1a = Node(level1_a, name="node_a")
        n1b = Node(level1_b, name="node_b")
        n2 = Node(level2, name="collector", inputs=["node_a", "node_b"])
        
        graph = Graph(
            nodes=[n1a, n1b, n2],
            edges=[("node_a", "collector"), ("node_b", "collector")]
        )
        
        import time
        start = time.time()
        result = await graph.execute(None, {})
        elapsed = time.time() - start
        
        # Verify parallel execution completed successfully
        assert result == "1a1b"
        # Both level 1 nodes should complete before level 2
        assert set(events[:2]) == {'1a', '1b'}
        assert events[2] == '2'

    @pytest.mark.asyncio
    async def test_early_exit_with_response(self):
        """Test that returning a Response early exits the graph"""
        from quasar import Response
        
        async def auth(req, ctx):
            return Response(b"Unauthorized", status=401)
        
        async def handler(req, ctx):
            pytest.fail("Should not be executed")
        
        n_auth = Node(auth, name="auth")
        n_handler = Node(handler, name="handler")
        
        graph = n_auth >> n_handler
        result = await graph.execute(None, {})
        
        assert result.status == 401
        assert result.body == b"Unauthorized"


class TestGraphBuilder:
    """Test GraphBuilder helper"""

    def test_graph_builder_basic(self):
        """Test basic graph builder usage"""
        builder = GraphBuilder()
        builder.add(lambda req, ctx: 1, name="a")
        builder.add(lambda req, ctx: 2, name="b")
        builder.connect("a", "b")
        
        graph = builder.build()
        assert len(graph.nodes) == 2
        assert ("a", "b") in graph.edges

    def test_graph_builder_with_inputs(self):
        """Test graph builder with inputs"""
        builder = GraphBuilder()
        builder.add(lambda req, ctx: "data", name="source")
        builder.add(lambda req, ctx, source: source, name="sink", inputs=["source"])
        
        graph = builder.build()
        assert len(graph.nodes) == 2

    def test_graph_builder_chaining(self):
        """Test graph builder method chaining"""
        builder = GraphBuilder()
        builder.add(lambda req, ctx: None, name="a") \
                .add(lambda req, ctx: None, name="b", inputs=["a"]) \
                .connect("a", "b")
        
        graph = builder.build()
        assert len(graph.nodes) == 2
        assert len(graph.edges) == 1

    def test_graph_builder_empty(self):
        """Test empty graph builder"""
        graph = GraphBuilder().build()
        assert len(graph.nodes) == 0


class TestGraphVisualization:
    """Test graph visualization (DOT output)"""

    def test_visualize_empty_graph(self):
        """Test visualizing empty graph"""
        graph = Graph()
        dot = graph.visualize()
        assert "digraph G" in dot

    def test_visualize_with_nodes(self):
        """Test visualizing graph with nodes"""
        n1 = Node(lambda req, ctx: None, name="a")
        n2 = Node(lambda req, ctx: None, name="b")
        graph = n1 >> n2
        dot = graph.visualize()
        
        assert '"a"' in dot
        assert '"b"' in dot
        assert '"a" -> "b"' in dot