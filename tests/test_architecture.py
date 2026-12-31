"""Kiểm tra import tĩnh trong app/*.py mà không chạy mã ứng dụng."""
import ast
import graphlib
import unittest
from pathlib import Path


def dependencies(sources):
    eager = {name: set() for name in sources}
    all_edges = {name: set() for name in sources}

    def visit(node, owner, local=False):
        if isinstance(node, ast.Import):
            targets = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module is None:
                targets = [item.name for item in node.names]
            else:
                targets = [node.module]
        else:
            local = local or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            for child in ast.iter_child_nodes(node):
                visit(child, owner, local)
            return
        for target in targets:
            name = target.removeprefix("app.").split(".")[0]
            if name in sources:
                all_edges[owner].add(name)
                if not local:
                    eager[owner].add(name)

    for name, text in sources.items():
        visit(ast.parse(text, filename=name + ".py"), name)
    return eager, all_edges


def cyclic_edges(graph):
    """Cạnh A → B thuộc vòng nếu từ B có đường trở về A."""
    result = set()
    for start in graph:
        seen = set()
        todo = [start]
        while todo:
            current = todo.pop()
            if current not in seen:
                seen.add(current)
                todo.extend(graph[current] - seen)
        result.update((node, start) for node in seen if start in graph[node])
    return result


# Các cạnh cũ nằm trong vòng khi tính cả import trong hàm. Xóa khi tách được.
KNOWN = {
    "ablation": {"eval"},
    "eval": {"ablation"},
    "integrity": {"lecture_tool", "rag", "transcript"},
    "lecture_tool": {"integrity", "review", "terms"},
    "rag": {"lecture_tool", "review"},
    "review": {"integrity", "lecture_tool"},
    "terms": {"lecture_tool", "rag"},
    "transcript": {"integrity", "lecture_tool", "rag", "review"},
}


class Architecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1] / "app"
        cls.eager, cls.graph = dependencies({p.stem: p.read_bytes() for p in root.glob("*.py")})
        if not {"app", "watch", "lecture_jobs"} <= cls.graph.keys():
            raise AssertionError("Kiểm tra lại thư mục app và các điểm vào")

    def test_no_module_cycle(self):
        try:
            graphlib.TopologicalSorter(self.eager).prepare()
        except graphlib.CycleError as error:
            self.fail("Vòng import cấp module: " + " -> ".join(error.args[1]))

    def test_web_is_an_entry_point(self):
        users = sorted(a for a, targets in self.graph.items() if "app" in targets)
        self.assertEqual(users, [], "Các module này nạp web app.py, kể cả trong hàm")

    def test_cycle_inventory(self):
        known = {(a, b) for a, targets in KNOWN.items() for b in targets}
        current = cyclic_edges(self.graph)
        self.assertFalse(current - known, f"Cạnh mới trong vòng import: {sorted(current - known)}")
        self.assertFalse(known - current, f"Đã gỡ vòng, xóa khỏi KNOWN: {sorted(known - current)}")

    def test_import_forms(self):
        eager, graph = dependencies({
            "x": "try:\n import a as alias, os\nexcept ImportError:\n from b import c\n"
                 "class C:\n import d\nasync def f():\n from . import e\n import app as ui",
            "a": "", "b": "", "d": "", "e": "", "app": "",
        })
        self.assertEqual(eager["x"], {"a", "b", "d"})
        self.assertEqual(graph["x"], {"a", "b", "d", "e", "app"})

    def test_indirect_cycle_and_self_import(self):
        graph = {"a": {"b"}, "b": {"c"}, "c": {"a", "d"}, "d": {"d"}}
        self.assertEqual(cyclic_edges(graph), {("a", "b"), ("b", "c"), ("c", "a"), ("d", "d")})
