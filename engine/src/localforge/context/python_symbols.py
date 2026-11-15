"""Deterministic Python AST indexing without importing project code."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True, slots=True, order=True)
class SymbolDefinition:
    path: str
    qualified_name: str
    name: str
    kind: str
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class PythonModule:
    path: str
    module_name: str
    imports: tuple[str, ...]
    definitions: tuple[SymbolDefinition, ...]


def _module_name(path: str) -> str:
    source = PurePosixPath(path)
    parts = list(source.parts)
    if parts and parts[0] in {"src", "lib"}:
        parts.pop(0)
    if not parts or not parts[-1].endswith(".py"):
        return ""
    final = parts.pop()
    stem = final[:-3]
    if stem != "__init__":
        parts.append(stem)
    return ".".join(parts)


def _package_name(path: str, module_name: str) -> str:
    if path.endswith("/__init__.py") or path == "__init__.py":
        return module_name
    return module_name.rpartition(".")[0]


class _DefinitionVisitor(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.parents: list[str] = []
        self.definitions: list[SymbolDefinition] = []

    def _visit_definition(self, node: ast.AST, name: str, kind: str) -> None:
        qualified = ".".join((*self.parents, name))
        self.definitions.append(
            SymbolDefinition(
                path=self.path,
                qualified_name=qualified,
                name=name,
                kind=kind,
                start_line=int(getattr(node, "lineno", 1)),
                end_line=int(getattr(node, "end_lineno", getattr(node, "lineno", 1))),
            )
        )
        self.parents.append(name)
        self.generic_visit(node)
        self.parents.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        self._visit_definition(node, node.name, "function")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        self._visit_definition(node, node.name, "async_function")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
        self._visit_definition(node, node.name, "class")


class PythonSymbolIndex:
    """Immutable AST-derived module, import, and definition index."""

    def __init__(self, modules: Mapping[str, PythonModule]) -> None:
        ordered = dict(sorted(modules.items(), key=lambda item: item[0].encode("utf-8")))
        self._modules = MappingProxyType(ordered)
        aliases: dict[str, str] = {}
        symbols: dict[str, list[SymbolDefinition]] = {}
        for path, module in ordered.items():
            if module.module_name:
                aliases[module.module_name] = path
                if path.startswith("src/"):
                    aliases[f"src.{module.module_name}"] = path
            for definition in module.definitions:
                symbols.setdefault(definition.name, []).append(definition)
                symbols.setdefault(definition.qualified_name, []).append(definition)
        self._module_paths = MappingProxyType(aliases)
        self._symbols = MappingProxyType(
            {
                name: tuple(sorted(values))
                for name, values in sorted(symbols.items(), key=lambda item: item[0])
            }
        )

    @classmethod
    def build(cls, files: Mapping[str, str]) -> "PythonSymbolIndex":
        modules: dict[str, PythonModule] = {}
        for path in sorted(files, key=lambda value: value.encode("utf-8")):
            if not path.endswith(".py"):
                continue
            content = files[path]
            try:
                tree = ast.parse(content, filename=path, type_comments=True)
            except (SyntaxError, ValueError):
                continue
            module_name = _module_name(path)
            visitor = _DefinitionVisitor(path)
            visitor.visit(tree)
            raw_imports: set[str] = set()
            package = _package_name(path, module_name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    raw_imports.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    prefix_parts = package.split(".") if package else []
                    if node.level:
                        remove = max(0, node.level - 1)
                        if remove:
                            prefix_parts = prefix_parts[:-remove]
                    else:
                        prefix_parts = []
                    if node.module:
                        prefix_parts.extend(node.module.split("."))
                    base = ".".join(part for part in prefix_parts if part)
                    if base:
                        raw_imports.add(base)
                    for alias in node.names:
                        if alias.name != "*":
                            candidate = ".".join(part for part in (base, alias.name) if part)
                            if candidate:
                                raw_imports.add(candidate)
            modules[path] = PythonModule(
                path=path,
                module_name=module_name,
                imports=tuple(sorted(raw_imports)),
                definitions=tuple(sorted(visitor.definitions)),
            )
        return cls(modules)

    @property
    def modules(self) -> Mapping[str, PythonModule]:
        return self._modules

    def definitions_for(self, symbols: tuple[str, ...]) -> tuple[SymbolDefinition, ...]:
        found: set[SymbolDefinition] = set()
        for symbol in symbols:
            found.update(self._symbols.get(symbol, ()))
        return tuple(sorted(found))

    def paths_for_symbols(self, symbols: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(
            sorted(
                {definition.path for definition in self.definitions_for(symbols)},
                key=lambda value: value.encode("utf-8"),
            )
        )

    def definition_ranges(self, path: str, symbols: tuple[str, ...]) -> tuple[tuple[int, int], ...]:
        ranges = {
            (definition.start_line, definition.end_line)
            for definition in self.definitions_for(symbols)
            if definition.path == path
        }
        return tuple(sorted(ranges))

    def imported_paths(self, path: str) -> tuple[str, ...]:
        module = self._modules.get(path)
        if module is None:
            return ()
        resolved: set[str] = set()
        for imported in module.imports:
            candidate = imported
            while candidate:
                target = self._module_paths.get(candidate)
                if target is not None:
                    resolved.add(target)
                    break
                candidate = candidate.rpartition(".")[0]
        return tuple(sorted(resolved, key=lambda value: value.encode("utf-8")))

    def import_closure(self, seed_paths: tuple[str, ...]) -> tuple[str, ...]:
        seen = set(seed_paths)
        pending = list(sorted(seed_paths, key=lambda value: value.encode("utf-8")))
        imported: set[str] = set()
        while pending:
            current = pending.pop(0)
            for path in self.imported_paths(current):
                if path in seen:
                    continue
                seen.add(path)
                imported.add(path)
                pending.append(path)
            pending.sort(key=lambda value: value.encode("utf-8"))
        return tuple(sorted(imported, key=lambda value: value.encode("utf-8")))
