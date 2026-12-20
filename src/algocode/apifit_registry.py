"""Typed read-only ApiFit registry, validation, preview, and MCP schema builder for algocode."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
import shlex
from typing import Any, Callable, Dict, Optional, Tuple
import unicodedata

from algocode.models import DSLCommand

FORBIDDEN_PROMPT_CHARS = ';&|$`<>\\"'
_SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/~-]{0,127}$", re.ASCII)
_DSL_HEAD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*\.[A-Za-z][A-Za-z0-9_-]*$", re.ASCII)
_DSL_KEY_RE = re.compile(r"^(?:filter:)?[A-Za-z][A-Za-z0-9_-]*$", re.ASCII)

_NEGATIVE_OR_MUTATING_RE = re.compile(
    r"(?<![/\\._-])\b(?:"
    r"nie|bez|anuluj|zatrzymaj|pomin|wylacz|usun|skasuj|zmien|nadpisz|zapisz|edytuj|napraw|"
    r"don't|dont|do\s+not|not|never|without|skip|cancel|stop|disable|delete|remove|drop|rm|"
    r"write|modify|mutate|fix|patch|edit|apply|commit|push|merge"
    r")\b(?![/\\._-])",
    re.IGNORECASE,
)

_COMPOUND_CONNECTOR_RE = re.compile(
    r"(?<![/\\._-])\b(?:and|or|then|also|plus|i|oraz|albo|lub|potem|nastepnie)\b(?![/\\._-])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParamSpec:
    """Typed parameter metadata mapped to CLI flags, ApiFit context, and MCP JSON Schema."""

    name: str
    flag: str
    param_type: str
    description: str
    required: bool = False
    default: Any = None
    kind: str = "string"
    minimum: Optional[int] = None
    maximum: Optional[int] = None

    def to_apifit_context(self) -> Dict[str, Any]:
        """Serialize parameter into an `x-apifit-context` entry."""
        return {
            "name": self.name,
            "flag": self.flag,
            "type": self.param_type,
            "required": self.required,
        }

    def to_json_schema(self) -> Dict[str, Any]:
        """Serialize parameter into an MCP JSON Schema property definition."""
        schema: Dict[str, Any] = {
            "type": self.param_type,
            "description": self.description,
        }
        if self.default is not None:
            schema["default"] = self.default
        if self.minimum is not None:
            schema["minimum"] = self.minimum
        if self.maximum is not None:
            schema["maximum"] = self.maximum
        return schema


@dataclass(frozen=True)
class OperationSpec:
    """Single source of truth for an algocode read-only domain operation."""

    operation_id: str
    entity: str
    operation: str
    mcp_name: str
    title: str
    description: str
    cli_argv: Tuple[str, ...]
    pl_phrases: Tuple[str, ...]
    en_phrases: Tuple[str, ...]
    params: Tuple[ParamSpec, ...]

    @property
    def dsl_key(self) -> str:
        return f"{self.entity}.{self.operation}"


_OPERATIONS: Tuple[OperationSpec, ...] = (
    OperationSpec(
        operation_id="algocode.code.dedup",
        entity="code",
        operation="dedup",
        mcp_name="code_dedup",
        title="code dedup",
        description="Algorithmic exact and structural AST code duplication detection.",
        cli_argv=("algocode", "dedup"),
        pl_phrases=(
            "znajdź duplikaty",
            "wykryj duplikaty",
            "szukaj duplikatów",
            "sprawdź duplikaty",
            "znajdź klony",
            "wykryj klony",
        ),
        en_phrases=(
            "find duplicates",
            "find code duplicates",
            "detect duplicates",
            "detect code duplicates",
            "scan duplicates",
            "scan code duplicates",
            "check duplicates",
        ),
        params=(
            ParamSpec(
                name="path",
                flag="--path",
                param_type="string",
                description="Target path to scan",
                required=False,
                default=".",
                kind="path",
            ),
            ParamSpec(
                name="min_lines",
                flag="--min-lines",
                param_type="integer",
                description="Minimum duplicate block lines",
                required=False,
                default=5,
                kind="min_lines",
                minimum=1,
                maximum=10000,
            ),
        ),
    ),
    OperationSpec(
        operation_id="algocode.code.inspect",
        entity="code",
        operation="inspect",
        mcp_name="code_inspect",
        title="code inspect",
        description="Extract AST classes, functions, imports, and metrics from a source file.",
        cli_argv=("algocode", "inspect"),
        pl_phrases=(
            "zbadaj plik",
            "przeanalizuj plik",
            "inspekcja pliku",
        ),
        en_phrases=(
            "inspect file",
            "analyze file",
        ),
        params=(
            ParamSpec(
                name="file",
                flag="--file",
                param_type="string",
                description="Source file to inspect",
                required=True,
                default=None,
                kind="file",
            ),
        ),
    ),
    OperationSpec(
        operation_id="algocode.conflict.check",
        entity="conflict",
        operation="check",
        mcp_name="conflict_check",
        title="conflict check",
        description="Algorithmic conflict detection across active tickets, workstreams, and paths.",
        cli_argv=("algocode", "conflicts"),
        pl_phrases=(
            "sprawdź konflikty",
            "wykryj konflikty",
            "znajdź konflikty",
        ),
        en_phrases=(
            "check conflicts",
            "find conflicts",
            "detect conflicts",
        ),
        params=(
            ParamSpec(
                name="path",
                flag="--path",
                param_type="string",
                description="Repository path",
                required=False,
                default=".",
                kind="path",
            ),
            ParamSpec(
                name="head",
                flag="--head",
                param_type="string",
                description="Head git ref",
                required=False,
                default="HEAD",
                kind="git_ref",
            ),
            ParamSpec(
                name="base",
                flag="--base",
                param_type="string",
                description="Base git ref",
                required=False,
                default="main",
                kind="git_ref",
            ),
        ),
    ),
    OperationSpec(
        operation_id="algocode.issue.triage",
        entity="issue",
        operation="triage",
        mcp_name="issue_triage",
        title="issue triage",
        description="Algorithmic triage of backlog issues against git commit history and duplicate clusters.",
        cli_argv=("algocode", "triage"),
        pl_phrases=(
            "triage zgłoszeń",
            "uporządkuj zgłoszenia",
            "przeanalizuj zgłoszenia",
            "triage zadań",
            "triage biletów",
        ),
        en_phrases=(
            "triage issues",
            "analyze issues",
            "prioritize issues",
        ),
        params=(
            ParamSpec(
                name="path",
                flag="--path",
                param_type="string",
                description="Repository path",
                required=False,
                default=".",
                kind="path",
            ),
        ),
    ),
    OperationSpec(
        operation_id="algocode.repo.status",
        entity="repo",
        operation="status",
        mcp_name="repo_status",
        title="repo status",
        description="Read-only repository conflict and backlog triage summary.",
        cli_argv=("algocode", "status"),
        pl_phrases=(
            "status repozytorium",
            "status repo",
            "stan repozytorium",
            "stan repo",
        ),
        en_phrases=(
            "repo status",
            "repository status",
        ),
        params=(
            ParamSpec(
                name="path",
                flag="--path",
                param_type="string",
                description="Repository path",
                required=False,
                default=".",
                kind="path",
            ),
        ),
    ),
)

_OPERATIONS_BY_ID: Dict[str, OperationSpec] = {spec.operation_id: spec for spec in _OPERATIONS}
_OPERATIONS_BY_DSL: Dict[str, OperationSpec] = {spec.dsl_key: spec for spec in _OPERATIONS}
_OPERATIONS_BY_MCP: Dict[str, OperationSpec] = {spec.mcp_name: spec for spec in _OPERATIONS}


def fold(text: str) -> str:
    """Fold Polish and Unicode text consistently with ApiFit phrase matching."""
    plain = unicodedata.normalize("NFD", text.casefold().replace("ł", "l"))
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def get_operations() -> Tuple[OperationSpec, ...]:
    """Return all typed read-only algocode operation specs."""
    return _OPERATIONS


def get_operation_by_id(operation_id: str) -> Optional[OperationSpec]:
    """Lookup an operation spec by canonical ApiFit operation id."""
    return _OPERATIONS_BY_ID.get(operation_id)


def get_operation_by_dsl(entity: str, operation: str) -> Optional[OperationSpec]:
    """Lookup an operation spec by DSL `<entity>.<operation>` pair."""
    return _OPERATIONS_BY_DSL.get(f"{entity.lower()}.{operation.lower()}")


def get_operation_by_mcp_name(mcp_name: str) -> Optional[OperationSpec]:
    """Lookup an operation spec by MCP tool name."""
    return _OPERATIONS_BY_MCP.get(mcp_name)


def registry() -> Dict[str, Any]:
    """Return the typed read-only `wellmanifest.api-registry/v1` document for algocode."""
    endpoints = []
    for spec in _OPERATIONS:
        endpoints.append(
            {
                "id": spec.operation_id,
                "service": "algocode",
                "title": spec.title,
                "protocol": "cli",
                "readOnly": True,
                "effects": ["read"],
                "requiresConfirmation": False,
                "parameters": [],
                "cli": {
                    "binary": "algocode",
                    "commandTemplate": " ".join(spec.cli_argv),
                },
                "nlIntents": [
                    {"lang": "pl", "phrases": list(spec.pl_phrases)},
                    {"lang": "en", "phrases": list(spec.en_phrases)},
                ],
                "x-apifit-context": [param.to_apifit_context() for param in spec.params],
            }
        )
    return {
        "schema": "wellmanifest.api-registry/v1",
        "version": "1.0.0",
        "services": [{"id": "algocode", "name": "Algocode", "protocol": "cli"}],
        "endpoints": endpoints,
    }


def validate_prompt_safety(prompt: str) -> str:
    """Validate that a natural-language prompt is one safe, bounded, non-compound read request."""
    if (
        not isinstance(prompt, str)
        or not 0 < len(prompt) <= 512
        or not prompt.isprintable()
        or any(ch in prompt for ch in FORBIDDEN_PROMPT_CHARS)
    ):
        raise ValueError("expected one bounded natural-language command")

    stripped = prompt.strip()
    if not stripped:
        raise ValueError("empty natural-language command")

    if "," in stripped:
        raise ValueError("compound requests are not supported")

    folded = fold(stripped.removesuffix("?"))
    if _NEGATIVE_OR_MUTATING_RE.search(folded):
        raise ValueError("negative or mutating requests are not supported")
    if _COMPOUND_CONNECTOR_RE.search(folded):
        raise ValueError("compound requests are not supported")

    return stripped


def _strip_polite_prefix(prompt: str) -> Tuple[str, ...]:
    words = prompt.strip().removesuffix("?").strip().split()
    if words and fold(words[0]) in ("prosze", "please"):
        words = words[1:]
    return tuple(words)


def match_exact_intent(prompt: str) -> OperationSpec:
    """Match an exact whole PL/EN utterance against registered read-only operations."""
    validate_prompt_safety(prompt)
    words = _strip_polite_prefix(prompt)
    if not words:
        raise ValueError("unknown Algocode intent")

    phrase = fold(" ".join(words))
    matches = [
        spec
        for spec in _OPERATIONS
        if any(phrase == fold(alias) for alias in (*spec.pl_phrases, *spec.en_phrases))
    ]
    if not matches:
        raise ValueError("unknown Algocode intent")
    if len(matches) != 1:
        raise ValueError("ambiguous Algocode intent")
    return matches[0]


def _validate_path_scope(raw_text: str, scope_root: str | Path) -> None:
    root = Path(scope_root).resolve()
    raw_path = Path(raw_text)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)

    if not raw_path.is_absolute():
        current = root
        for part in raw_path.parts:
            if part in ("", "."):
                continue
            current = current / part
            if current.is_symlink():
                raise ValueError("target path must not traverse or point to a symlink")
    else:
        if candidate.is_symlink():
            raise ValueError("target path must not be a symlink")
        if raw_path.parent != raw_path and raw_path.parent.is_symlink():
            raise ValueError("target path parent must not be a symlink")

    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"path '{raw_text}' escapes scope root")


def validate_param_value(
    param: ParamSpec,
    raw_value: Any,
    *,
    scope_root: str | Path | None = None,
    allow_path_obj: bool = True,
) -> Any:
    """Validate one typed argument according to its ParamSpec."""
    if param.kind == "min_lines":
        if type(raw_value) is not int:
            raise ValueError(f"invalid {param.name}: expected integer")
        low = param.minimum if param.minimum is not None else 1
        high = param.maximum if param.maximum is not None else 10000
        if raw_value < low or raw_value > high:
            raise ValueError(f"invalid {param.name}: must be between {low} and {high}")
        return raw_value

    if isinstance(raw_value, Path):
        if not allow_path_obj:
            raise ValueError(f"invalid {param.name}: expected string")
        text = str(raw_value)
    elif isinstance(raw_value, str):
        text = raw_value
    else:
        raise ValueError(f"invalid {param.name}: expected string")

    if (
        not text
        or len(text) > 256
        or "\x00" in text
        or not text.isprintable()
        or text.startswith(("-", "@"))
        or any(ch in text for ch in FORBIDDEN_PROMPT_CHARS)
    ):
        raise ValueError(f"invalid {param.name} parameter")

    if param.kind in ("path", "file"):
        posix_parts = PurePosixPath(text.replace("\\", "/")).parts
        if ".." in Path(text).parts or ".." in posix_parts:
            raise ValueError(f"invalid {param.name}: parent traversal '..' is not allowed")
        if scope_root is not None:
            _validate_path_scope(text, scope_root)
        return text

    if param.kind == "git_ref":
        if ".." in text or not _SAFE_GIT_REF_RE.fullmatch(text):
            raise ValueError(f"invalid {param.name}: unsafe git reference")
        return text

    return text


def validate_arguments(
    spec: OperationSpec,
    raw_args: Dict[str, Any],
    *,
    scope_root: str | Path | None = None,
    allow_path_obj: bool = True,
) -> Dict[str, Any]:
    """Validate an argument dict against a typed OperationSpec."""
    if not isinstance(raw_args, dict):
        raise ValueError("arguments must be a dictionary")

    by_name = {p.name: p for p in spec.params}
    provided = {k: v for k, v in raw_args.items() if v is not None}
    extra = sorted(set(provided) - set(by_name))
    if extra:
        raise ValueError(f"unsupported parameter(s) for {spec.dsl_key}: {', '.join(extra)}")

    validated: Dict[str, Any] = {}
    for param in spec.params:
        if param.name not in provided:
            if param.required:
                raise ValueError(f"missing required parameter '{param.name}' for {spec.dsl_key}")
            continue
        validated[param.name] = validate_param_value(
            param,
            provided[param.name],
            scope_root=scope_root,
            allow_path_obj=allow_path_obj,
        )
    return validated


def validate_dsl_command(
    command: DSLCommand,
    *,
    scope_root: str | Path | None = None,
) -> Tuple[OperationSpec, DSLCommand]:
    """Validate an existing DSLCommand against the typed read-only registry."""
    if not isinstance(command, DSLCommand):
        raise ValueError("expected DSLCommand")

    spec = get_operation_by_dsl(command.entity, command.operation)
    if spec is None:
        raise ValueError(
            f"Unknown or disallowed DSL command: '{command.entity}.{command.operation}'. "
            f"Available: {list(_OPERATIONS_BY_DSL.keys())}"
        )

    merged: Dict[str, Any] = {}
    merged.update(command.arguments)
    merged.update(command.filters)
    validated = validate_arguments(
        spec,
        merged,
        scope_root=scope_root,
        allow_path_obj=False,
    )
    sanitized = DSLCommand(
        entity=spec.entity,
        operation=spec.operation,
        arguments=validated,
        filters={},
        idempotency_key=command.idempotency_key,
        raw_dsl=command.raw_dsl,
    )
    return spec, sanitized


def parse_dsl_strict(
    text: str,
    *,
    scope_root: str | Path | None = None,
) -> Tuple[OperationSpec, DSLCommand]:
    """Strictly parse and validate one canonical DSL command string."""
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 512
        or not text.isprintable()
        or any(ch in text for ch in FORBIDDEN_PROMPT_CHARS)
    ):
        raise ValueError("invalid DSL command")

    try:
        tokens = shlex.split(text.strip())
    except ValueError as err:
        raise ValueError(f"invalid DSL syntax: {err}") from err

    if not tokens or not _DSL_HEAD_RE.fullmatch(tokens[0]):
        raise ValueError("DSL command must start with '<entity>.<operation>'")

    seen_keys = set()
    for token in tokens[1:]:
        if "=" not in token:
            raise ValueError(f"unexpected positional DSL token: '{token}'")
        key = token.split("=", 1)[0]
        if not _DSL_KEY_RE.fullmatch(key):
            raise ValueError(f"invalid DSL parameter key: '{key}'")
        norm_key = key[7:] if key.startswith("filter:") else key
        if norm_key in seen_keys:
            raise ValueError(f"duplicate DSL parameter: '{norm_key}'")
        seen_keys.add(norm_key)

    cmd = DSLCommand.from_text(text.strip())
    return validate_dsl_command(cmd, scope_root=scope_root)


def build_cli_argv(spec: OperationSpec, validated_args: Dict[str, Any]) -> list[str]:
    """Build deterministic CLI argv matching `apifit.context.ask_context` ordering."""
    argv = list(spec.cli_argv)
    for param in spec.params:
        if param.name in validated_args:
            argv.extend([param.flag, str(validated_args[param.name])])
    return argv


def _apifit() -> Tuple[Optional[Callable[..., Dict[str, Any]]], Optional[Callable[..., Dict[str, Any]]]]:
    try:
        from apifit.ask import ask
    except ModuleNotFoundError as exc:
        if exc.name not in ("apifit", "apifit.ask"):
            raise
        return None, None
    try:
        from apifit.context import ask_context
    except ModuleNotFoundError as exc:
        if exc.name != "apifit.context":
            raise
        ask_context = None
    return ask, ask_context


def preview(
    prompt: str,
    *,
    path: str | Path | None = None,
    file: str | Path | None = None,
    min_lines: int | None = None,
    head: str | None = None,
    base: str | None = None,
    scope_root: str | Path | None = None,
) -> Dict[str, Any]:
    """Match a bounded PL/EN prompt and return an inert preview (no effect executed)."""
    spec = match_exact_intent(prompt)
    raw_kwargs: Dict[str, Any] = {
        "path": path,
        "file": file,
        "min_lines": min_lines,
        "head": head,
        "base": base,
    }
    context = validate_arguments(spec, raw_kwargs, scope_root=scope_root, allow_path_obj=True)
    argv = build_cli_argv(spec, context)
    cmd = DSLCommand(entity=spec.entity, operation=spec.operation, arguments=dict(context))

    ask, ask_context = _apifit()
    source = "native"
    if ask is not None:
        reg = registry()
        result = ask_context(prompt, reg, context) if ask_context is not None else ask(prompt, reg)
        expected = argv if ask_context is not None else list(spec.cli_argv)
        if (
            not isinstance(result, dict)
            or result.get("schema") != "apifit/ask/v1"
            or result.get("executed") is not False
            or result.get("operation") != spec.operation_id
            or result.get("argv") != expected
        ):
            raise ValueError("conflicting ApiFit command")
        source = "apifit-context" if ask_context is not None else "apifit"

    return {
        "schema": "algocode.nl/v1",
        "source": source,
        "operation": spec.operation_id,
        "dsl": cmd.to_canonical_string(),
        "argv": argv,
        "shell": shlex.join(argv),
        "readOnly": True,
        "executed": False,
    }


def preview_dsl(
    dsl_text: str,
    *,
    scope_root: str | Path | None = None,
) -> Dict[str, Any]:
    """Validate one canonical DSL command and return an inert preview without executing it."""
    spec, cmd = parse_dsl_strict(dsl_text, scope_root=scope_root)
    argv = build_cli_argv(spec, cmd.arguments)
    return {
        "schema": "algocode.nl/v1",
        "source": "direct_dsl",
        "operation": spec.operation_id,
        "dsl": cmd.to_canonical_string(),
        "argv": argv,
        "shell": shlex.join(argv),
        "readOnly": True,
        "executed": False,
    }


def build_mcp_tools_manifest() -> list[Dict[str, Any]]:
    """Build MCP tools manifest directly from the typed read-only registry."""
    read_annotations = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
    }
    tools: list[Dict[str, Any]] = [
        {
            "name": "nl_ask",
            "description": (
                "Natural language algorithmic analysis (Polish/English), e.g. "
                "'znajdź duplikaty', 'sprawdź konflikty', 'triage issues'."
            ),
            "annotations": dict(read_annotations),
            "inputSchema": {
                "type": "object",
                "required": ["query"],
                "additionalProperties": False,
                "properties": {
                    "query": {"type": "string", "description": "Natural language or direct DSL query"},
                    "allow_llm_fallback": {
                        "type": "boolean",
                        "default": True,
                        "description": "Allow validated Layer 3 fallback when exact pattern misses",
                    },
                },
            },
        },
        {
            "name": "nl_preview",
            "description": "Return an inert NL-to-CLI/DSL preview using the typed ApiFit registry without executing.",
            "annotations": dict(read_annotations),
            "inputSchema": {
                "type": "object",
                "required": ["prompt"],
                "additionalProperties": False,
                "properties": {
                    "prompt": {"type": "string", "description": "Exact PL/EN natural language utterance"},
                    "path": {"type": "string", "description": "Optional repository or target path"},
                    "file": {"type": "string", "description": "Source file path for code.inspect"},
                    "min_lines": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10000,
                        "description": "Minimum duplicate lines for code.dedup",
                    },
                    "head": {"type": "string", "description": "Head git ref for conflict.check"},
                    "base": {"type": "string", "description": "Base git ref for conflict.check"},
                },
            },
        },
        {
            "name": "api_registry",
            "description": "Return the typed wellmanifest.api-registry/v1 contract for algocode.",
            "annotations": dict(read_annotations),
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {},
            },
        },
        {
            "name": "execute_dsl",
            "description": "Execute a validated read-only algocode DSL command (e.g. 'code.dedup path=src min_lines=6').",
            "annotations": dict(read_annotations),
            "inputSchema": {
                "type": "object",
                "required": ["dsl_command"],
                "additionalProperties": False,
                "properties": {
                    "dsl_command": {"type": "string", "description": "Canonical DSL string"},
                },
            },
        },
    ]

    for spec in _OPERATIONS:
        properties = {param.name: param.to_json_schema() for param in spec.params}
        required = [param.name for param in spec.params if param.required]
        schema: Dict[str, Any] = {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
        }
        if required:
            schema["required"] = required
        tools.append(
            {
                "name": spec.mcp_name,
                "description": spec.description,
                "annotations": dict(read_annotations),
                "inputSchema": schema,
            }
        )

    return tools
