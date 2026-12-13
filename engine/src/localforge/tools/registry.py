"""Deterministic registry for the seven approved worker tools."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import dataclass

from pydantic import JsonValue

from localforge.domain._base import SchemaModel, ShortText
from localforge.security.paths import path_is_within_scope
from localforge.tools.contracts import (
    ApplyPatchArguments,
    GitDiffArguments,
    GitStatusArguments,
    ListDirectoryArguments,
    ReadFileArguments,
    RunCheckArguments,
    SearchCodeArguments,
    ToolArguments,
    ToolName,
    ToolRequest,
)


class ToolSchema(SchemaModel):
    """Provider-neutral function name, description, and JSON input schema."""

    name: ToolName
    description: ShortText
    arguments_schema: dict[str, JsonValue]


@dataclass(frozen=True, slots=True)
class _ToolSpec:
    name: ToolName
    description: str
    arguments_type: type[SchemaModel]


_TOOL_SPECS: tuple[_ToolSpec, ...] = (
    _ToolSpec(
        "read_file",
        "Read one bounded text file and return its current content hash.",
        ReadFileArguments,
    ),
    _ToolSpec(
        "search_code",
        "Search repository text literally within one bounded relative path.",
        SearchCodeArguments,
    ),
    _ToolSpec(
        "list_directory",
        "List a bounded directory under the attempt workspace.",
        ListDirectoryArguments,
    ),
    _ToolSpec(
        "apply_patch",
        "Atomically create, update, or delete whole files within task write scope.",
        ApplyPatchArguments,
    ),
    _ToolSpec(
        "git_diff",
        "Render a bounded deterministic diff without accepting Git arguments.",
        GitDiffArguments,
    ),
    _ToolSpec(
        "git_status",
        "Return structured workspace status without accepting Git arguments.",
        GitStatusArguments,
    ),
    _ToolSpec(
        "run_check",
        "Request one task-approved trusted check by command ID.",
        RunCheckArguments,
    ),
)


class ToolRegistry:
    """Parse typed arguments and publish stable JSON schemas.

    The registry contains no handlers and executes nothing.  ToolExecutor owns
    policy enforcement and dispatch in a separate M4 component.
    """

    def __init__(self) -> None:
        self._specs = {spec.name: spec for spec in _TOOL_SPECS}
        self._schemas = tuple(
            ToolSchema(
                name=spec.name,
                description=spec.description,
                arguments_schema=spec.arguments_type.model_json_schema(
                    mode="validation"
                ),
            )
            for spec in _TOOL_SPECS
        )
        self._schema_bytes = json.dumps(
            [schema.model_dump(mode="json") for schema in self._schemas],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        self._schema_hash = hashlib.sha256(self._schema_bytes).hexdigest()

    @property
    def names(self) -> tuple[ToolName, ...]:
        return tuple(spec.name for spec in _TOOL_SPECS)

    def argument_type(self, name: ToolName) -> type[SchemaModel]:
        return self._specs[name].arguments_type

    def parse(self, request: ToolRequest) -> ToolArguments:
        return self.parse_arguments(request.name, request.arguments)

    def parse_arguments(
        self, name: ToolName, arguments: dict[str, JsonValue]
    ) -> ToolArguments:
        # Tool arguments arrive as JSON values.  Re-encoding here preserves
        # strict models while allowing JSON arrays to populate tuple fields.
        encoded = json.dumps(
            arguments,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        parsed = self._specs[name].arguments_type.model_validate_json(encoded)
        return parsed  # type: ignore[return-value]

    def schemas(self) -> tuple[ToolSchema, ...]:
        # SchemaModel is frozen, but its JSON-schema dictionary is mutable.
        # Deep copies prevent a caller from altering the registry's contract.
        return tuple(schema.model_copy(deep=True) for schema in self._schemas)

    def schema_bytes(self) -> bytes:
        return self._schema_bytes

    def schema_hash(self) -> str:
        return self._schema_hash

    def worker_response_schema(self, *, allow_completion: bool, source_hash: str,
                               existing_paths: tuple[str, ...] | None = None,
                               existing_directories: tuple[str, ...] | None = None,
                               allowed_check_ids: tuple[str, ...] | None = None,
                               write_scope: tuple[str, ...] | None = None,
                               existing_file_hashes: dict[str, str] | None = None,
                               changed_paths: tuple[str, ...] | None = None) -> dict[str, JsonValue]:
        """Bind provider grammar to the same typed arguments the broker accepts.

        These constraints help generation; the broker still validates every
        request, source binding, path, preimage and permission independently.
        """
        from localforge.models.protocol import CompletionAction, ToolAction

        definitions, branches = {}, []
        for tool in self.schemas():
            if (tool.name == 'read_file' and existing_paths == ()) or (tool.name == 'run_check' and allowed_check_ids == ()):
                continue
            arguments = deepcopy(tool.arguments_schema)
            if tool.name == 'read_file' and existing_paths is not None:
                arguments['properties']['path']['enum'] = list(existing_paths)
                # The request source and broker manifest already pin the full
                # file before every read. Do not ask the model to copy an
                # optional stale hash; direct callers retain that extra guard.
                if existing_file_hashes is not None:
                    arguments['properties']['expected_sha256'] = {'type': 'null', 'const': None}
            if tool.name == 'list_directory' and existing_directories is not None:
                arguments['properties']['path']['enum'] = list(existing_directories)
            if tool.name == 'search_code' and existing_paths is not None and existing_directories is not None:
                arguments['properties']['path']['enum'] = sorted(set(existing_paths + existing_directories))
            if tool.name == 'run_check' and allowed_check_ids is not None:
                arguments['properties']['command_id']['enum'] = list(allowed_check_ids)
            for name, definition in arguments.pop('$defs', {}).items():
                if name in definitions and definitions[name] != definition:
                    raise ValueError('conflicting_tool_schema_definition')
                definitions[name] = definition
            if tool.name == 'apply_patch':
                arguments['properties']['expected_source_hash']['const'] = source_hash
                # PatchEdit's operation-dependent model validator also needs to
                # constrain generation. Retain its original field constraints.
                edit = definitions['PatchEdit']
                variants = []
                for operation in ('create', 'update', 'delete'):
                    variant = deepcopy(edit)
                    fields = variant['properties']
                    fields['operation']['const'] = operation
                    if write_scope is not None:
                        fields['path']['pattern'] = '^(?:' + '|'.join(
                            re.escape(scope) + '(?:/.*)?' for scope in write_scope) + ')$'
                    fields['preimage_sha256'] = ({'type': 'null', 'const': None} if operation == 'create'
                        else next(item for item in fields['preimage_sha256']['anyOf'] if item.get('type') == 'string'))
                    fields['content'] = ({'type': 'null', 'const': None} if operation == 'delete'
                        else next(item for item in fields['content']['anyOf'] if item.get('type') == 'string'))
                    variant['required'] = ['operation', 'path'] + (
                        ['content'] if operation == 'create' else ['preimage_sha256'] if operation == 'delete'
                        else ['preimage_sha256', 'content'])
                    if operation != 'create' and existing_file_hashes is not None:
                        for path, preimage in sorted(existing_file_hashes.items()):
                            if write_scope is None or path_is_within_scope(path, write_scope):
                                bound = deepcopy(variant)
                                bound['properties']['path']['const'] = path
                                bound['properties']['preimage_sha256']['const'] = preimage
                                variants.append(bound)
                    else:
                        variants.append(variant)
                definitions['PatchEdit'] = {'anyOf': variants}
            branch = ToolAction.model_json_schema(mode='validation')
            branch['properties']['name'] = {'type': 'string', 'const': tool.name}
            branch['properties']['arguments'] = arguments
            branches.append(branch)
        if allow_completion:
            completion = CompletionAction.model_json_schema(mode='validation')
            completion['required'] = ['action', 'summary', 'changed_paths', 'requested_check_ids', 'risks']
            if changed_paths is not None:
                # The broker derives this from a verified source tree, not a
                # model-supplied diff or a cumulative list of patch requests.
                completion['properties']['changed_paths']['const'] = list(changed_paths)
            if allowed_check_ids is not None:
                requested = completion['properties']['requested_check_ids']
                requested['maxItems'] = min(requested['maxItems'], len(allowed_check_ids))
                if allowed_check_ids:
                    requested['items']['enum'] = list(allowed_check_ids)
                else:
                    requested['const'] = []
            branches.append(completion)
        return {'anyOf': branches, '$defs': definitions}
