"""Deterministic AST def-use and recursion execution graph for live REPL metacognition."""

import ast
import threading
from dataclasses import dataclass

from pydantic import JsonValue


@dataclass(frozen=True, slots=True, kw_only=True)
class TurnNode:
    """One executed REPL stage projected from its Python AST and outcome."""

    turn: int
    step: int
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    calls: tuple[str, ...]
    ok: bool
    disconnected: bool


@dataclass(frozen=True, slots=True)
class ChildEdge:
    """One recursive invoke, delegate, or swarm child call emitted from a parent turn."""

    turn: int
    kind: str
    model: str
    effort: str
    ok: bool


class ExecutionGraph:
    """Builds a live, non-parametric dataflow and recursion DAG from executed REPL turns."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._nodes: list[TurnNode] = []
        self._edges: list[tuple[int, int, int, int, str]] = []
        self._children: list[ChildEdge] = []
        self._defined_by: dict[str, tuple[int, int]] = {}
        self._consumed: set[str] = set()
        self._stop_reason: str = ""

    @staticmethod
    def _bound_names(node: ast.AST) -> list[str]:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            return [node.id]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return [node.name]
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return [alias.asname or alias.name.split(".")[0] for alias in node.names]
        return []

    @staticmethod
    def _local_params(tree: ast.AST) -> set[str]:
        return {node.arg for node in ast.walk(tree) if isinstance(node, ast.arg)}

    @staticmethod
    def _call_name(node: ast.Call) -> str:
        if isinstance(node.func, ast.Name):
            return node.func.id
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
        return ""

    @classmethod
    def _extract_symbols(cls, code: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return (), (), ()
        params = cls._local_params(tree)
        aug_reads = {
            node.target.id
            for node in ast.walk(tree)
            if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name)
        }
        loads = {
            node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        }
        reads = (loads - params) | aug_reads
        writes = {sym for node in ast.walk(tree) for sym in cls._bound_names(node)}
        calls = {
            name
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and (name := cls._call_name(node))
        }
        return tuple(sorted(reads)), tuple(sorted(writes)), tuple(sorted(calls))

    def reset_namespace(self) -> None:
        """Invalidate live variable definitions after a REPL worker restart clears namespace."""
        with self._lock:
            self._defined_by.clear()
            self._consumed.clear()

    def _update_defs(
        self,
        turn: int,
        step: int,
        writes: tuple[str, ...],
        *,
        ok: bool,
        live_vars: frozenset[str] | None,
    ) -> None:
        if live_vars is not None:
            for dead in [sym for sym in self._defined_by if sym not in live_vars]:
                self._defined_by.pop(dead, None)
                self._consumed.discard(dead)
        for sym in writes:
            if not ok and (live_vars is None or sym not in live_vars):
                continue
            self._defined_by[sym] = (turn, step)
            self._consumed.discard(sym)

    def record_turn(
        self,
        turn: int,
        code: str,
        *,
        ok: bool,
        live_vars: frozenset[str] | None = None,
    ) -> TurnNode:
        """Analyze code via stdlib AST, append def-use edges, and record the stage node."""
        reads, writes, calls = self._extract_symbols(code)
        with self._lock:
            step = len(self._nodes) + 1
            incoming = [
                (self._defined_by[sym][0], self._defined_by[sym][1], turn, step, sym)
                for sym in reads
                if sym in self._defined_by and self._defined_by[sym][1] < step
            ]
            self._edges.extend(incoming)
            self._consumed.update(sym for *_, sym in incoming)
            self._update_defs(turn, step, writes, ok=ok, live_vars=live_vars)
            node = TurnNode(
                turn=turn,
                step=step,
                reads=reads,
                writes=writes,
                calls=calls,
                ok=ok,
                disconnected=bool(self._nodes) and ok and not incoming,
            )
            self._nodes.append(node)
            return node

    def record_child(self, edge: ChildEdge) -> None:
        """Record a typed parent-to-child recursion edge (thread-safe across parallel swarm)."""
        with self._lock:
            self._children.append(edge)

    def record_stop(self, reason: str, *, if_unset: bool = False) -> None:
        """Record the deterministic terminal stop mode for this run."""
        with self._lock:
            if not if_unset or not self._stop_reason:
                self._stop_reason = reason

    def snapshot(self) -> dict[str, JsonValue]:
        """Return a deterministic JSON-serializable view of the live execution DAG."""
        with self._lock:
            edges: list[JsonValue] = [
                [st, ss, dt, ds, sym] for st, ss, dt, ds, sym in self._edges
            ]
            disconnected: list[JsonValue] = [
                turn for turn in sorted({n.turn for n in self._nodes if n.disconnected})
            ]
            unconsumed: list[JsonValue] = [
                sym for sym in sorted(self._defined_by) if sym not in self._consumed
            ]
            errors: list[JsonValue] = [
                turn for turn in sorted({n.turn for n in self._nodes if not n.ok})
            ]
            ordered_children = sorted(
                self._children,
                key=lambda c: (c.turn, c.kind, c.model, c.effort, c.ok),
            )
            children: list[JsonValue] = [
                {
                    "turn": c.turn,
                    "kind": c.kind,
                    "model": c.model,
                    "effort": c.effort,
                    "ok": c.ok,
                }
                for c in ordered_children
            ]
            return {
                "turns": len({n.turn for n in self._nodes}),
                "steps": len(self._nodes),
                "edges": edges,
                "disconnected_turns": disconnected,
                "unconsumed_writes": unconsumed,
                "error_turns": errors,
                "children": children,
                "stop_reason": self._stop_reason,
            }
