"""Repo Scanner: find call sites that match the rules, using ast only.

Limits: there is no type inference. Method and property rules are matched by
name in files that import the library, skipping receivers that are clearly
something else (built-in containers, strings, imported modules).
"""

import ast
import json
from pathlib import Path

from core.state import CallSite, Rule

SKIP_DIRS = {"__pycache__", "venv", "env", "outputs", "site-packages", "node_modules"}
BUILTIN_NODES = (
    ast.List, ast.Dict, ast.Set, ast.Tuple, ast.ListComp, ast.DictComp,
    ast.SetComp, ast.JoinedStr, ast.Constant,
)
BUILTIN_CALLS = {"list", "dict", "set", "tuple", "str"}
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def python_files(repo: Path) -> list[Path]:
    return sorted(
        path
        for path in repo.rglob("*.py")
        if not any(
            part in SKIP_DIRS or part.startswith(".")
            for part in path.relative_to(repo).parts[:-1]
        )
    )


def classify(old_api: str, library: str) -> tuple[str, str]:
    """Return ("module", full dotted name) or ("member", attribute name)."""
    parts = old_api.split("(")[0].strip().split(".")
    qualified = len(parts) > 1 and parts[0] in (library, "pd" if library == "pandas" else library)
    if qualified:
        parts = parts[1:]
    class_member = len(parts) > 1 and parts[-2][:1].isupper()
    if class_member or (not qualified and len(parts) == 1 and not parts[0][:1].isupper()):
        return "member", parts[-1]
    return "module", ".".join([library, *parts])


def _is_builtin_value(node: ast.expr | None) -> bool:
    if isinstance(node, BUILTIN_NODES):
        return not (isinstance(node, ast.Constant) and node.value is None)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in BUILTIN_CALLS
    )


def _dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _scope_nodes(scope: ast.AST):
    """Nodes belonging to this scope, not descending into nested scopes."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, SCOPES):
            stack.extend(ast.iter_child_nodes(node))


def _builtin_names(scope: ast.AST, inherited: set[str]) -> set[str]:
    """Names that only ever hold built-in containers or strings in this scope."""
    builtin, other = set(), set()
    nodes = list(_scope_nodes(scope))
    explained = set()
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                name = _dotted(target)
                if name:
                    explained.add(id(target))
                    (builtin if _is_builtin_value(node.value) else other).add(name)
    for node in nodes:
        if isinstance(node, ast.arg):
            other.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and id(node) not in explained:
            other.add(node.id)
    arguments = getattr(scope, "args", None)
    if isinstance(arguments, ast.arguments):
        other.update(a.arg for a in ast.walk(arguments) if isinstance(a, ast.arg))
    return (inherited - other - builtin) | (builtin - other)


def scan_source(source: str, filename: str, rules: list[Rule], library: str) -> list[CallSite]:
    tree = ast.parse(source, filename=filename)
    lines = source.encode("utf-8").splitlines(keepends=True)

    module_rules: dict[str, Rule] = {}
    member_rules: dict[str, Rule] = {}
    for rule in rules:
        kind, name = classify(rule.old_api, library)
        (module_rules if kind == "module" else member_rules).setdefault(name, rule)

    def in_library(module: str) -> bool:
        return module == library or module.startswith(library + ".")

    modules: dict[str, str] = {}  # local alias -> imported module
    imported: dict[str, tuple[Rule, bool]] = {}  # local name -> (rule, has "as")
    uses_library = False
    found: dict[tuple[int, int, int, int], CallSite] = {}

    def add(node, rule: Rule) -> None:
        span = (node.lineno, node.col_offset, node.end_lineno, node.end_col_offset)
        chunk = lines[node.lineno - 1 : node.end_lineno]
        chunk[-1] = chunk[-1][: node.end_col_offset]
        chunk[0] = chunk[0][node.col_offset :]
        found.setdefault(span, CallSite(
            file=filename,
            lineno=node.lineno,
            end_lineno=node.end_lineno,
            col_offset=node.col_offset,
            end_col_offset=node.end_col_offset,
            snippet=b"".join(chunk).decode("utf-8"),
            rule_id=rule.id,
        ))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                modules[local] = alias.name if alias.asname else local
                uses_library |= in_library(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and in_library(node.module or ""):
            uses_library = True
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                rule = module_rules.get(full)
                if rule:
                    imported[alias.asname or alias.name] = (rule, alias.asname is not None)
                    add(alias, rule)
                else:
                    modules[alias.asname or alias.name] = full

    def visit(node: ast.AST, builtins: set[str], calls: dict[int, ast.Call]) -> None:
        if isinstance(node, SCOPES):
            builtins = _builtin_names(node, builtins)
        if isinstance(node, ast.Call):
            calls[id(node.func)] = node

        if isinstance(node, ast.Name) and node.id in imported:
            rule, aliased = imported[node.id]
            # An aliased rename is fixed entirely at the import line.
            if not (aliased and rule.change_type == "rename"):
                add(calls.get(id(node), node) if rule.change_type == "complex" else node, rule)
        elif isinstance(node, ast.Attribute):
            dotted = _dotted(node)
            root = dotted.split(".")[0] if dotted else None
            rule = None
            if root in modules:
                rule = module_rules.get(modules[root] + dotted[len(root):])
            elif uses_library and node.attr in member_rules:
                receiver = node.value
                if not (_is_builtin_value(receiver) or _dotted(receiver) in builtins):
                    rule = member_rules[node.attr]
            if rule:
                # Complex changes need the whole call; renames only the name.
                add(calls.get(id(node), node) if rule.change_type == "complex" else node, rule)

        for child in ast.iter_child_nodes(node):
            visit(child, builtins, calls)

    visit(tree, _builtin_names(tree, set()), {})
    return [found[span] for span in sorted(found)]


def scan_repo(repo: Path, rules: list[Rule], library: str) -> tuple[list[CallSite], list[str]]:
    """Return the call sites and a list of files that could not be scanned."""
    sites: list[CallSite] = []
    skipped: list[str] = []
    for path in python_files(repo):
        name = path.relative_to(repo).as_posix()
        try:
            source = path.read_bytes().decode("utf-8-sig")
            sites.extend(scan_source(source, name, rules, library))
        except SyntaxError as exc:
            skipped.append(f"{name}: syntax error at line {exc.lineno} ({exc.msg}), file not scanned")
        except (UnicodeDecodeError, ValueError) as exc:
            skipped.append(f"{name}: {type(exc).__name__}, file not scanned")
    return sites, skipped


def save_call_sites(sites: list[CallSite], path: Path) -> None:
    path.write_text(json.dumps([s.model_dump() for s in sites], indent=2), encoding="utf-8")
