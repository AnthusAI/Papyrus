#!/usr/bin/env python3
"""The hash of exactly the Python code the post-deploy render can run (``render-code-hash.mjs`` runs this and reads its JSON).

A release that changes code the render never calls must not render the site again, so the unit here is the definition (a function, a class, a method, a
constant), not the file. What is hashed:

- the handler's entry functions (``run_deploy_render``, ``authoring_client``) and the render's entry modules (``deploy_render``, the standard projector);
- every definition any of that can name, found by reading the source: the identifiers (names, attributes, imported names, string constants that spell a
  name) of an included definition make the definitions of those names included, in every module reached, until nothing new is added;
- the statements that run when a module loads (calls, ``if``, ``try``, class bodies) of every module an included definition imports, and of its parent
  packages, because importing runs them;
- the data files a reached module reads next to itself (``__file__``);
- ``requirements.txt``.

A definition is hashed by its syntax tree without docstrings, so a comment, a docstring or a reformat leaves the hash as it was. Names are matched
without regard to the module they live in, so the choice errs toward including a definition, never toward missing one (``render_code_closure_test.py``
traces a real render of the fixture sites and fails if it runs a function this leaves out).

Standard library only. Usage: ``render_code_hash.py <root> <function dir> <package>... -- <entry module>...`` prints one JSON document.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

HANDLER_ENTRY_FUNCTIONS = ("run_deploy_render", "authoring_client")
#: Decorators that only describe a definition; any other decorator is a call that runs when the module loads and keeps the definition in.
PURE_DECORATORS = {"dataclass", "lru_cache", "cache", "cached_property", "property", "staticmethod", "classmethod", "contextmanager", "overload", "abstractmethod", "wraps", "total_ordering", "final", "setter", "getter", "deleter"}
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def is_bytecode(path: Path) -> bool:
    return "__pycache__" in path.parts or path.suffix == ".pyc"


class Unit:
    """One definition or load-time statement of a module."""

    def __init__(self, module: "Module", node: ast.AST, label: str, bound: set[str] | None, always: bool, methods: list["Unit"] | None = None) -> None:
        self.module = module
        self.node = node
        self.label = label
        self.bound = bound or set()
        self.always = always
        self.methods = methods or []
        self.included = False


def decorator_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def target_names(node: ast.AST) -> set[str] | None:
    """The names an assignment target binds, or None when it binds something else (an attribute, a subscript): that statement is a side effect."""
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, (ast.Tuple, ast.List)):
        found: set[str] = set()
        for element in node.elts:
            inner = target_names(element)
            if inner is None:
                return None
            found |= inner
        return found
    if isinstance(node, ast.Starred):
        return target_names(node.value)
    return None


class Module:
    def __init__(self, name: str, path: Path, is_package: bool) -> None:
        self.name = name
        self.path = path
        self.is_package = is_package
        self.source = path.read_text(encoding="utf-8")
        tree = ast.parse(self.source, filename=str(path))
        self.units = [unit for statement in tree.body for unit in self.units_of(statement)]
        self.by_name: dict[str, list[Unit]] = {}
        for unit in self.units:
            for bound_name in unit.bound:
                self.by_name.setdefault(bound_name, []).append(unit)
        #: name -> (module, attribute or None) for the module-level imports that are definitions of their own
        self.imports: dict[str, tuple[str, str | None]] = {}
        package = self.name if is_package else ".".join(self.name.split(".")[:-1])
        for unit in self.units:
            node = unit.node
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname:
                        self.imports[alias.asname] = (alias.name, None)
                    else:
                        self.imports[alias.name.split(".")[0]] = (alias.name.split(".")[0], None)
            elif isinstance(node, ast.ImportFrom) and not any(alias.name == "*" for alias in node.names):
                parts = package.split(".") if package else []
                base = ".".join(parts[: len(parts) - (node.level - 1)]) if node.level else ""
                target = ".".join(part for part in (base, node.module or "") if part)
                for alias in node.names:
                    self.imports[alias.asname or alias.name] = (target, alias.name)

    def units_of(self, node: ast.stmt) -> list[Unit]:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return []   # a docstring or a bare string
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return [Unit(self, node, node.name, {node.name}, self.always_decorated(node))]
        if isinstance(node, ast.ClassDef):
            methods = [Unit(self, child, f"{node.name}.{child.name}", {child.name}, False) for child in node.body if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))]
            return [Unit(self, node, node.name, {node.name}, self.always_decorated(node), methods)]
        if isinstance(node, ast.Assign):
            names = set()
            for target in node.targets:
                inner = target_names(target)
                if inner is None:
                    return [Unit(self, node, f"statement@{node.lineno}", None, True)]
                names |= inner
            return [Unit(self, node, "=".join(sorted(names)), names, any(name.startswith("__") for name in names))]
        if isinstance(node, ast.AnnAssign) and node.value is not None:
            names = target_names(node.target)
            if names is not None:
                return [Unit(self, node, "=".join(sorted(names)), names, any(name.startswith("__") for name in names))]
        if isinstance(node, ast.Import):
            return [Unit(self, node, f"import@{node.lineno}", {(alias.asname or alias.name.split(".")[0]) for alias in node.names}, False)]
        if isinstance(node, ast.ImportFrom):
            if any(alias.name == "*" for alias in node.names):
                return [Unit(self, node, f"import@{node.lineno}", None, True)]
            return [Unit(self, node, f"import@{node.lineno}", {(alias.asname or alias.name) for alias in node.names}, node.module == "__future__")]
        return [Unit(self, node, f"statement@{node.lineno}", None, True)]

    @staticmethod
    def always_decorated(node: ast.AST) -> bool:
        return any(decorator_name(decorator) not in PURE_DECORATORS for decorator in getattr(node, "decorator_list", []))


def strip_docstrings(node: ast.AST) -> ast.AST:
    for child in ast.walk(node):
        if isinstance(child, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.body:
            first = child.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                if len(child.body) == 1:
                    child.body[0] = ast.Pass()
                else:
                    del child.body[0]
    return node


def dump(node: ast.AST) -> str:
    return ast.dump(strip_docstrings(copy.deepcopy(node)), include_attributes=False)


class Closure:
    """What the render can run: definitions found by resolving the names included code uses, module by module, until nothing new is added.

    A name resolves the way Python does: through the module's own definitions and imports (``from x import f`` makes ``f`` the definition in ``x``; a
    module alias's attribute is a definition of that module). An attribute of anything else (``writer.put``) cannot be resolved without running the code,
    so it makes every method or class attribute of that name in the reached classes included, and never a module-level function."""

    def __init__(self, root: Path, packages: list[str]) -> None:
        self.root = root
        self.packages = packages
        self.modules: dict[str, Module] = {}
        self.full: set[str] = set()   # modules whose every definition is included (the render's entry modules)
        self.needed: set[tuple[str, str]] = set()
        self.needed_methods: set[str] = set()
        self.classes: list[Unit] = []   # included classes, whose methods are included as their names are needed
        self.pending: list[tuple[str, object]] = []

    # ---- modules

    def module_path(self, name: str) -> tuple[Path, bool] | None:
        if name.split(".")[0] not in self.packages:
            return None
        base = self.root / "src" / Path(*name.split("."))
        if (base / "__init__.py").is_file():
            return base / "__init__.py", True
        if base.with_suffix(".py").is_file():
            return base.with_suffix(".py"), False
        return None

    def exists(self, name: str) -> bool:
        return name in self.modules or self.module_path(name) is not None

    def reach(self, name: str) -> None:
        """Import a module: its parents first, then the statements that run when it loads."""
        parts = name.split(".")
        for length in range(1, len(parts) + 1):
            part = ".".join(parts[:length])
            if part in self.modules:
                continue
            found = self.module_path(part)
            if found is None:
                return
            module = Module(part, found[0], found[1])
            self.modules[part] = module
            self.start(module)

    def start(self, module: Module) -> None:
        for wanted_module, wanted in sorted(self.needed):   # names asked of this module before it was reached
            if wanted_module == module.name:
                for unit in module.by_name.get(wanted, []):
                    self.include(unit, wanted)
        whole = module.name in self.full
        for unit in module.units:
            if whole or unit.always:
                self.include(unit)
        if whole:
            for unit in module.units:
                for method in unit.methods:
                    self.include_method(method)

    # ---- names

    def need(self, module_name: str, name: str) -> None:
        key = (module_name, name)
        if key in self.needed:
            return
        self.needed.add(key)
        module = self.modules.get(module_name)
        if module is None:
            return
        for unit in module.by_name.get(name, []):
            self.include(unit, name)

    def need_method(self, name: str) -> None:
        if name in self.needed_methods:
            return
        self.needed_methods.add(name)
        for cls in self.classes:
            for method in cls.methods:
                if method.bound == {name}:
                    self.include_method(method)

    def process_import(self, module: Module, node: ast.AST, only: str | None = None) -> None:
        package = module.name if module.is_package else ".".join(module.name.split(".")[:-1])
        if isinstance(node, ast.Import):
            for alias in node.names:
                if only is None or (alias.asname or alias.name.split(".")[0]) == only:
                    self.reach(alias.name)
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".") if package else []
            base = ".".join(parts[: len(parts) - (node.level - 1)]) if node.level else ""
            target = ".".join(part for part in (base, node.module or "") if part)
            if target:
                self.reach(target)
            for alias in node.names:
                if alias.name == "*":
                    if target in self.modules:
                        self.full.add(target)
                        self.start(self.modules[target])
                    continue
                if only is not None and (alias.asname or alias.name) != only:
                    continue
                inner = f"{target}.{alias.name}" if target else alias.name
                if self.exists(inner):
                    self.reach(inner)
                if target:
                    self.need(target, alias.name)

    def binding(self, module: Module, name: str) -> tuple[str, str | None] | None:
        """What a module-level import binds ``name`` to: ``(module, None)`` for a module, ``(module, attribute)`` for a name in it."""
        found = module.imports.get(name)
        if found is None:
            return None
        target, attribute = found
        if attribute is not None and self.exists(f"{target}.{attribute}"):
            return f"{target}.{attribute}", None
        if attribute is None:
            return target, None
        return target, attribute

    def resolve_chain(self, module: Module, root: str, chain: list[str]) -> None:
        bound = self.binding(module, root)
        if bound is not None and bound[1] is None:   # a module: its attributes are its definitions
            current, index = bound[0], 0
            self.reach(current)
            while index < len(chain) and self.exists(f"{current}.{chain[index]}"):
                current = f"{current}.{chain[index]}"
                self.reach(current)
                index += 1
            if index < len(chain):
                self.need(current, chain[index])
                index += 1
            rest = chain[index:]
        else:
            self.need(module.name, root)
            rest = chain
        for name in rest:
            self.need_method(name)

    def visit(self, module: Module, node: ast.AST, skip: set[int] | None = None) -> None:
        stack = [node]
        while stack:
            current = stack.pop()
            if skip is not None and id(current) in skip:
                continue
            if isinstance(current, (ast.Import, ast.ImportFrom)):
                self.process_import(module, current)
                continue
            if isinstance(current, ast.Attribute):
                chain: list[str] = []
                inner: ast.AST = current
                while isinstance(inner, ast.Attribute):
                    chain.append(inner.attr)
                    inner = inner.value
                chain.reverse()
                if isinstance(inner, ast.Name):
                    self.resolve_chain(module, inner.id, chain)
                else:
                    for name in chain:
                        self.need_method(name)
                    stack.append(inner)
                continue
            if isinstance(current, ast.Name):
                self.resolve_chain(module, current.id, [])
                continue
            if isinstance(current, ast.Constant) and isinstance(current.value, str) and IDENTIFIER.match(current.value):
                self.need_method(current.value)   # getattr(obj, "name"), a dispatch table keyed by a method name
                continue
            stack.extend(ast.iter_child_nodes(current))

    # ---- inclusion

    def include(self, unit: Unit, name: str | None = None) -> None:
        module = unit.module
        if isinstance(unit.node, (ast.Import, ast.ImportFrom)) and name is not None:
            unit.included = True
            self.process_import(module, unit.node, name)
            return
        if unit.included:
            return
        unit.included = True
        self.visit(module, unit.node, {id(method.node) for method in unit.methods})
        if unit.methods:
            self.classes.append(unit)
            for method in unit.methods:
                if method.label.split(".")[1].startswith("__") or method.bound & self.needed_methods:
                    self.include_method(method)

    def include_method(self, unit: Unit) -> None:
        if unit.included:
            return
        unit.included = True
        self.visit(unit.module, unit.node)

    def run(self, entry_modules: list[str], handler: Module | None) -> None:
        if handler is not None:
            self.modules["handler"] = handler
            self.start(handler)
            for name in HANDLER_ENTRY_FUNCTIONS:
                self.need("handler", name)
        for name in entry_modules:
            self.full.add(name)
            self.reach(name)


def data_files_of(root: Path, module: Module) -> list[Path]:
    """The files a module reads next to itself: a module that uses ``__file__`` names a sibling file somewhere in its source and a data directory on the
    line that uses ``__file__``. A directory counts only when it holds no Python."""
    if "__file__" not in module.source:
        return []
    file_lines = "\n".join(line for line in module.source.splitlines() if "__file__" in line)
    directory = module.path.parent
    found: list[Path] = []

    def quoted(text: str, name: str) -> bool:
        return re.search(r"[\"'/]" + re.escape(name) + r"[\"']", text) is not None

    def has_python(path: Path) -> bool:
        return any(child.suffix == ".py" for child in path.rglob("*") if child.is_file())

    def collect(path: Path) -> None:
        for child in sorted(path.iterdir()):
            if child.is_dir():
                collect(child)
            elif child.suffix != ".py" and not is_bytecode(child):
                found.append(child)

    for child in sorted(directory.iterdir()):
        if child.is_file() and child.suffix != ".py" and not is_bytecode(child) and quoted(module.source, child.name):
            found.append(child)
        elif child.is_dir() and child.name != "__pycache__" and quoted(file_lines, child.name) and not has_python(child):
            collect(child)
    return found


def compute(root: Path, function_dir: str, packages: list[str], entry_modules: list[str]) -> dict:
    handler_path = root / "amplify" / "functions" / function_dir / "handler.py"
    closure = Closure(root, packages)
    handler = Module("handler", handler_path, False) if handler_path.is_file() else None
    closure.run(entry_modules, handler)
    requirements = root / "amplify" / "functions" / function_dir / "requirements.txt"
    digest = hashlib.sha256()
    digest.update(b"requirements.txt\0")
    if requirements.is_file():
        digest.update(requirements.read_bytes())
    units: list[str] = []
    for name in sorted(closure.modules):
        module = closure.modules[name]
        digest.update(f"module {name}\0".encode())
        for unit in module.units:
            if not unit.included:
                continue
            digest.update(dump(unit.node).encode() if not unit.methods else dump_with_methods(unit).encode())
            digest.update(b"\0")
            units.append(f"{name}:{unit.label}")
            for method in unit.methods:
                if method.included:
                    digest.update(dump(method.node).encode() + b"\0")
                    units.append(f"{name}:{method.label}")
    data: dict[str, Path] = {}
    for module in closure.modules.values():
        if module.name == "handler":
            continue
        for path in data_files_of(root, module):
            data[str(path.relative_to(root))] = path
    for relative in sorted(data):
        digest.update(f"{relative}\0".encode())
        digest.update(data[relative].read_bytes())
    return {
        "hash": digest.hexdigest(),
        "requirementsFile": str(requirements.relative_to(root)),
        "modules": sorted(name for name in closure.modules if name != "handler"),
        "units": units,
        "files": sorted(data),
    }


def dump_with_methods(unit: Unit) -> str:
    """A class's own text without its methods (each method is hashed on its own, only if included)."""
    shell = copy.deepcopy(unit.node)
    shell.body = [child for child in shell.body if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return ast.dump(strip_docstrings(shell), include_attributes=False)


def main(argv: list[str]) -> int:
    separator = argv.index("--")
    root, function_dir, packages = Path(argv[1]), argv[2], argv[3:separator]
    print(json.dumps(compute(root, function_dir, packages, argv[separator + 1 :])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
