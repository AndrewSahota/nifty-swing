"""AST-enforced architectural guardrails from ARCHITECTURE.md Section 2."""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "nse_trader"

ALLOWED_INTERNAL_LAYERS: dict[str, set[str]] = {
    "core": {"core"},
    "storage": {"core", "storage"},
    "data": {"core", "storage", "data"},
    "strategies": {"core", "strategies"},
    "engine": {"core", "storage", "data", "strategies", "engine"},
    "brokers": {"core", "storage", "engine", "brokers"},
    "notifications": {"core", "notifications"},
    "cli": {"core", "storage", "data", "strategies", "engine", "brokers", "notifications", "cli"},
}

STRATEGY_FORBIDDEN_STDLIB_OR_IO: set[str] = {
    "sqlite3",
    "yfinance",
    "requests",
    "urllib",
    "http",
    "socket",
    "subprocess",
    "shutil",
    "os",
    "pathlib",
}


def _iter_source_files() -> list[Path]:
    return sorted(SRC_ROOT.rglob("*.py"))


def _layer_for_file(path: Path) -> str | None:
    rel = path.relative_to(SRC_ROOT)
    if len(rel.parts) == 1:
        if rel.name == "__init__.py":
            return None
        return rel.stem  # e.g., "cli"
    return rel.parts[0]


def _resolve_import_targets(path: Path, tree: ast.AST) -> list[tuple[int, str]]:
    """Return list of (lineno, top_or_qualified_module_name) imported in `tree`."""
    rel = path.relative_to(SRC_ROOT)
    pkg_parts = ["nse_trader", *rel.parts[:-1]]

    targets: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_parts = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                if node.module:
                    qualified = ".".join([*base_parts, node.module])
                    targets.append((node.lineno, qualified))
                else:
                    for alias in node.names:
                        qualified = ".".join([*base_parts, alias.name])
                        targets.append((node.lineno, qualified))
            elif node.module:
                targets.append((node.lineno, node.module))
    return targets


def test_one_way_layer_dependencies() -> None:
    violations: list[str] = []

    for py_file in _iter_source_files():
        layer = _layer_for_file(py_file)
        if layer is None:
            continue
        assert layer in ALLOWED_INTERNAL_LAYERS, f"Unexpected top-level package/module: {layer}"
        allowed = ALLOWED_INTERNAL_LAYERS[layer]

        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for lineno, target in _resolve_import_targets(py_file, tree):
            parts = target.split(".")
            if parts[0] == "nse_trader" and len(parts) >= 2:
                imported_layer = parts[1]
                if imported_layer not in allowed:
                    violations.append(
                        f"{py_file.relative_to(SRC_ROOT)}:{lineno} "
                        f"(layer={layer!r}) illegally imports {target!r}"
                    )
            if layer == "strategies" and parts[0] in STRATEGY_FORBIDDEN_STDLIB_OR_IO:
                violations.append(
                    f"{py_file.relative_to(SRC_ROOT)}:{lineno} "
                    f"(layer='strategies') illegally imports I/O/network module {target!r}"
                )

    assert not violations, "Layer dependency violations:\n" + "\n".join(violations)


def test_single_sqlite_boundary() -> None:
    allowed_file = SRC_ROOT / "storage" / "db.py"
    violations: list[str] = []

    for py_file in _iter_source_files():
        if py_file == allowed_file:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for lineno, target in _resolve_import_targets(py_file, tree):
            if target == "sqlite3" or target.startswith("sqlite3."):
                rel = py_file.relative_to(SRC_ROOT)
                violations.append(f"{rel}:{lineno} imports sqlite3 outside storage/db.py")
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "connect"
                and isinstance(node.value, ast.Name)
                and node.value.id == "sqlite3"
            ):
                rel = py_file.relative_to(SRC_ROOT)
                violations.append(
                    f"{rel}:{node.lineno} calls sqlite3.connect outside storage/db.py"
                )

    assert not violations, "SQLite boundary violations:\n" + "\n".join(violations)


def test_single_cost_math_kernel() -> None:
    allowed_file = SRC_ROOT / "core" / "costs.py"
    cost_fn_names = {"apply_slippage", "calculate_charges"}
    violations: list[str] = []

    for py_file in _iter_source_files():
        if py_file == allowed_file:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in cost_fn_names:
                rel = py_file.relative_to(SRC_ROOT)
                violations.append(
                    f"{rel}:{node.lineno} redefines cost kernel function {node.name!r}"
                )

    assert not violations, "Cost kernel duplication violations:\n" + "\n".join(violations)


def test_no_silent_exception_swallowing() -> None:
    violations: list[str] = []

    for py_file in _iter_source_files():
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            rel = py_file.relative_to(SRC_ROOT)
            if node.type is None:
                violations.append(f"{rel}:{node.lineno} uses bare 'except:'")
                continue

            is_broad = isinstance(node.type, ast.Name) and node.type.id in {
                "Exception",
                "BaseException",
            }
            if is_broad and len(node.body) == 1:
                stmt = node.body[0]
                if isinstance(stmt, (ast.Pass, ast.Continue, ast.Return)):
                    stmt_name = type(stmt).__name__
                    violations.append(
                        f"{rel}:{node.lineno} silently swallows {node.type.id} with {stmt_name}"
                    )

    assert not violations, "Silent exception swallowing violations:\n" + "\n".join(violations)


def test_core_dataclasses_are_frozen_and_slotted() -> None:
    core_dir = SRC_ROOT / "core"
    violations: list[str] = []

    for py_file in sorted(core_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for dec in node.decorator_list:
                is_dc = (
                    isinstance(dec, ast.Name) and dec.id == "dataclass"
                ) or (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Name)
                    and dec.func.id == "dataclass"
                )
                if not is_dc:
                    continue
                if not isinstance(dec, ast.Call):
                    violations.append(
                        f"{py_file.name}:{node.lineno} {node.name} missing frozen=True, slots=True"
                    )
                    continue
                kw = {k.arg: k.value for k in dec.keywords if k.arg is not None}
                frozen_node = kw.get("frozen")
                slots_node = kw.get("slots")
                frozen_ok = isinstance(frozen_node, ast.Constant) and frozen_node.value is True
                slots_ok = isinstance(slots_node, ast.Constant) and slots_node.value is True
                if not (frozen_ok and slots_ok):
                    violations.append(
                        f"{py_file.name}:{node.lineno} {node.name} "
                        "must use @dataclass(frozen=True, slots=True)"
                    )

    assert not violations, "Core dataclass immutability violations:\n" + "\n".join(violations)
