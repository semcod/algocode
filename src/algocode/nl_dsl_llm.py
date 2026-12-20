"""
NL-DSL-LLM Bridge implementing wellmanifest/nl-dsl-llm standard and typed ApiFit profile.
Provides:
  Layer 1: Deterministic Multi-lingual Natural Language Pattern Parser (PL & EN)
  Layer 2: Canonical DSL Engine (Single Execution Boundary)
  Layer 3: Validated LLM Translation Fallback
  Parity Adapters: CLI formatting, typed ApiFit previews, and Model Context Protocol (MCP).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Optional

from algocode.apifit_registry import (
    build_cli_argv,
    build_mcp_tools_manifest,
    fold,
    get_operation_by_dsl,
    get_operation_by_mcp_name,
    get_operations,
    parse_dsl_strict,
    preview as apifit_preview,
    preview_dsl as apifit_preview_dsl,
    registry as apifit_registry_doc,
    validate_arguments,
    validate_dsl_command,
    validate_prompt_safety,
)
from algocode.engine import CodeAnalysisEngine
from algocode.models import DSLCommand, DSLResult

_DSL_PREFIX_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*\.[A-Za-z][A-Za-z0-9_-]*$", re.ASCII)


class DSLExecutor:
    """Layer 2: Canonical domain DSL executor."""

    def __init__(
        self,
        engine: Optional[CodeAnalysisEngine] = None,
        scope_root: Optional[str | Path] = None,
    ):
        self.engine = engine or CodeAnalysisEngine()
        self.scope_root = scope_root
        self._handlers: Dict[str, Callable[[DSLCommand], Any]] = {}
        self._custom_keys: set[str] = set()
        self._register_default_handlers()

    def register(self, entity: str, operation: str, handler: Callable[[DSLCommand], Any]) -> None:
        key = f"{entity.lower()}.{operation.lower()}"
        self._handlers[key] = handler
        self._custom_keys.add(key)

    def _resolve_scoped(self, raw_path: str) -> str:
        if self.scope_root is None:
            return raw_path
        root = Path(self.scope_root).resolve()
        candidate = Path(raw_path)
        return str(candidate if candidate.is_absolute() else (root / candidate))

    def _register_default_handlers(self) -> None:
        # code.dedup
        def handle_code_dedup(cmd: DSLCommand) -> Any:
            path = self._resolve_scoped(cmd.get_param("path", "."))
            min_lines = int(cmd.get_param("min_lines", 5))
            return self.engine.scan_duplicates(target_path=path, min_lines=min_lines)

        # code.inspect
        def handle_code_inspect(cmd: DSLCommand) -> Any:
            file_path = self._resolve_scoped(cmd.get_param("file", cmd.get_param("path", "")))
            return self.engine.inspect_ast(file_path=file_path)

        # conflict.check
        def handle_conflict_check(cmd: DSLCommand) -> Any:
            path = self._resolve_scoped(cmd.get_param("path", "."))
            head = cmd.get_param("head", "HEAD")
            base = cmd.get_param("base", "main")
            return self.engine.check_conflicts(repo_path=path, head_ref=head, base_ref=base)

        # issue.triage
        def handle_issue_triage(cmd: DSLCommand) -> Any:
            path = self._resolve_scoped(cmd.get_param("path", "."))
            return self.engine.triage_issues(repo_path=path)

        # repo.status
        def handle_repo_status(cmd: DSLCommand) -> Any:
            path = self._resolve_scoped(cmd.get_param("path", "."))
            conflicts = self.engine.check_conflicts(repo_path=path)
            triage = self.engine.triage_issues(repo_path=path)
            return {
                "repository": cmd.get_param("path", "."),
                "conflict_count": len(conflicts),
                "open_issues_triaged": len(triage),
                "has_blocking_conflicts": any(c.get("severity") == "BLOCKING" for c in conflicts),
            }

        self.register("code", "dedup", handle_code_dedup)
        self.register("code", "inspect", handle_code_inspect)
        self.register("conflict", "check", handle_conflict_check)
        self.register("issue", "triage", handle_issue_triage)
        self.register("repo", "status", handle_repo_status)
        self._custom_keys.clear()

    def execute(self, command: DSLCommand, source_layer: str = "direct_dsl") -> DSLResult:
        key = f"{command.entity.lower()}.{command.operation.lower()}"
        if key not in self._handlers:
            return DSLResult(
                success=False,
                data=None,
                error=f"Unknown DSL command: '{key}'. Available: {list(self._handlers.keys())}",
                meta={"sourceLayer": source_layer, "command": command.to_canonical_string()},
            )

        exec_command = command
        if key not in self._custom_keys and get_operation_by_dsl(command.entity, command.operation) is not None:
            try:
                _, exec_command = validate_dsl_command(command, scope_root=self.scope_root)
            except ValueError as err:
                return DSLResult(
                    success=False,
                    data=None,
                    error=str(err),
                    meta={"sourceLayer": source_layer, "command": command.to_canonical_string()},
                )

        try:
            start_t = time.perf_counter()
            result_data = self._handlers[key](exec_command)
            elapsed = time.perf_counter() - start_t
            return DSLResult(
                success=True,
                data=result_data,
                meta={
                    "sourceLayer": source_layer,
                    "command": exec_command.to_canonical_string(),
                    "elapsedSeconds": round(elapsed, 4),
                },
            )
        except Exception as err:
            return DSLResult(
                success=False,
                data=None,
                error=str(err),
                meta={"sourceLayer": source_layer, "command": exec_command.to_canonical_string()},
            )


class NLPatternParser:
    """Layer 1: Deterministic anchored natural language parser supporting Polish & English."""

    PATTERNS = [
        # Polish: Duplikaty kodu
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:znajd[zź]|wykryj|szukaj|sprawd[zź])\s+"
            r"(?:duplikat(?:y|ow|ów)?|klon(?:y|ow|ów)?)"
            r"(?:\s+w\s+(?!min[_-]?lines=)(?P<path>\S+))?"
            r"(?:\s+min[_-]?lines=(?P<min_lines>\S+))?(?:\s*\?)?$",
            "code",
            "dedup",
        ),
        # English: Code duplicates
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:find|detect|scan|check)\s+(?:code\s+)?duplicates?"
            r"(?:\s+(?:in|at)\s+(?!min[_-]?lines=)(?P<path>\S+))?"
            r"(?:\s+min[_-]?lines=(?P<min_lines>\S+))?(?:\s*\?)?$",
            "code",
            "dedup",
        ),
        # Polish: Konflikty gałęzi / ścieżek
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:sprawd[zź]|wykryj|znajd[zź])\s+konflikt(?:y|ow|ów)?"
            r"(?:\s+w\s+(?P<path>\S+))?(?:\s*\?)?$",
            "conflict",
            "check",
        ),
        # English: Conflicts
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:check|find|detect)\s+conflicts?"
            r"(?:\s+(?:in|at)\s+(?P<path>\S+))?(?:\s*\?)?$",
            "conflict",
            "check",
        ),
        # Polish: Triage zgłoszeń / issues
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:triage|uporz[aą]dkuj|przeanalizuj)\s+"
            r"(?:zg[lł]osz(?:enia|enie|eń|eni[ae])?|issues|zada[nń]|zadania|bilet(?:y|ow|ów)?)"
            r"(?:\s+w\s+(?P<path>\S+))?(?:\s*\?)?$",
            "issue",
            "triage",
        ),
        # English: Issue triage
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:triage|analyze|prioritize)\s+issues?"
            r"(?:\s+(?:in|at)\s+(?P<path>\S+))?(?:\s*\?)?$",
            "issue",
            "triage",
        ),
        # Polish: Zbadaj plik AST
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:zbadaj|przeanalizuj|inspekcja)\s+plik(?:u)?\s+(?P<file>\S+)(?:\s*\?)?$",
            "code",
            "inspect",
        ),
        # English: Inspect file AST
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:inspect|analyze)\s+file\s+(?P<file>\S+)(?:\s*\?)?$",
            "code",
            "inspect",
        ),
        # Polish: Status repozytorium
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:status|stan)\s+repo(?:zytorium)?(?:\s+(?P<path>\S+))?(?:\s*\?)?$",
            "repo",
            "status",
        ),
        # English: Repo status
        (
            r"^(?:prosz[eę]\s+|please\s+)?(?:repo|repository)\s+status(?:\s+(?P<path>\S+))?(?:\s*\?)?$",
            "repo",
            "status",
        ),
    ]

    @classmethod
    def parse_strict(
        cls,
        text: str,
        *,
        scope_root: Optional[str | Path] = None,
    ) -> Optional[DSLCommand]:
        """Parse one bounded PL/EN utterance strictly; raise ValueError on unsafe or invalid arguments."""
        clean_text = validate_prompt_safety(text)

        # 1. Exact whole-phrase match from the single typed ApiFit registry (including diacritic-folded forms)
        words = clean_text.removesuffix("?").strip().split()
        if words and fold(words[0]) in ("prosze", "please"):
            words = words[1:]
        if words:
            folded_phrase = fold(" ".join(words))
            exact_matches = [
                spec
                for spec in get_operations()
                if any(folded_phrase == fold(alias) for alias in (*spec.pl_phrases, *spec.en_phrases))
            ]
            if len(exact_matches) == 1:
                spec = exact_matches[0]
                cmd = DSLCommand(
                    entity=spec.entity,
                    operation=spec.operation,
                    arguments={},
                    raw_dsl=clean_text,
                )
                _, validated = validate_dsl_command(cmd, scope_root=scope_root)
                return validated

        # 2. Anchored parameterized Layer 1 patterns
        for pattern_str, entity, op in cls.PATTERNS:
            match = re.fullmatch(pattern_str, clean_text, re.IGNORECASE)
            if match is None:
                continue
            args: Dict[str, Any] = {}
            for k, v in match.groupdict().items():
                if v is None:
                    continue
                if k == "min_lines":
                    if not re.fullmatch(r"-?\d+", v):
                        raise ValueError("invalid min_lines: expected integer")
                    args[k] = int(v)
                else:
                    args[k] = v
            cmd = DSLCommand(entity=entity, operation=op, arguments=args, raw_dsl=clean_text)
            _, validated = validate_dsl_command(cmd, scope_root=scope_root)
            return validated

        return None

    @classmethod
    def parse(cls, text: str) -> Optional[DSLCommand]:
        """Deterministic fast-path parser returning None on unrecognized or invalid queries."""
        try:
            return cls.parse_strict(text)
        except ValueError:
            return None


class LLMFallbackCompiler:
    """Layer 3: Validated fallback translation when deterministic pattern parser fails."""

    def __init__(self, mock_mode: bool = True):
        self.mock_mode = mock_mode

    def compile(self, nl_query: str) -> Optional[DSLCommand]:
        try:
            validate_prompt_safety(nl_query)
        except ValueError:
            return None

        q = fold(nl_query)
        matched: List[DSLCommand] = []
        if "duplikat" in q or "duplicate" in q or "clone" in q or "klon" in q:
            matched.append(DSLCommand(entity="code", operation="dedup", arguments={"path": "."}))
        if "konflikt" in q or "conflict" in q or "overlap" in q:
            matched.append(DSLCommand(entity="conflict", operation="check", arguments={"path": "."}))
        if "issue" in q or "zgloszen" in q or "triage" in q or "bilet" in q:
            matched.append(DSLCommand(entity="issue", operation="triage", arguments={"path": "."}))
        if "status" in q or "stan" in q or "health" in q:
            matched.append(DSLCommand(entity="repo", operation="status", arguments={"path": "."}))

        if len(matched) != 1:
            return None
        return matched[0]


class NLDSLLLMBridge:
    """Coordinates the 3 layers conforming to wellmanifest/nl-dsl-llm and typed ApiFit profile."""

    def __init__(
        self,
        executor: Optional[DSLExecutor] = None,
        llm_compiler: Optional[LLMFallbackCompiler] = None,
        scope_root: Optional[str | Path] = None,
    ):
        self.scope_root = scope_root
        self.executor = executor or DSLExecutor(scope_root=scope_root)
        if scope_root is not None and self.executor.scope_root is None:
            self.executor.scope_root = scope_root
        self.llm_compiler = llm_compiler or LLMFallbackCompiler()

    def _effective_scope_root(self) -> Optional[str | Path]:
        return self.scope_root if self.scope_root is not None else self.executor.scope_root

    def execute_dsl(self, dsl_text: str) -> DSLResult:
        """Strictly validate and execute a direct canonical DSL command without falling back."""
        if not isinstance(dsl_text, str) or not dsl_text.strip():
            return DSLResult(
                success=False,
                data=None,
                error="Empty DSL command",
                meta={"sourceLayer": "direct_dsl"},
            )

        clean = dsl_text.strip()
        first = clean.split()[0]
        if _DSL_PREFIX_RE.fullmatch(first):
            entity, op = first.split(".", 1)
            key = f"{entity.lower()}.{op.lower()}"
            if key in self.executor._custom_keys and get_operation_by_dsl(entity, op) is None:
                try:
                    cmd = DSLCommand.from_text(clean)
                except ValueError as err:
                    return DSLResult(
                        success=False,
                        data=None,
                        error=str(err),
                        meta={"sourceLayer": "direct_dsl", "command": clean},
                    )
                return self.executor.execute(cmd, source_layer="direct_dsl")

        try:
            _, validated = parse_dsl_strict(clean, scope_root=self._effective_scope_root())
        except ValueError as err:
            return DSLResult(
                success=False,
                data=None,
                error=str(err),
                meta={"sourceLayer": "direct_dsl", "command": clean},
            )
        return self.executor.execute(validated, source_layer="direct_dsl")

    def preview_request(
        self,
        request_text: str,
        *,
        allow_llm_fallback: bool = False,
    ) -> Dict[str, Any]:
        """Resolve one DSL or NL query into an inert preview without invoking DSLExecutor."""
        if not isinstance(request_text, str) or not request_text.strip():
            raise ValueError("Empty request")

        clean = request_text.strip()
        first = clean.split()[0]
        scope_root = self._effective_scope_root()

        if _DSL_PREFIX_RE.fullmatch(first):
            preview_doc = apifit_preview_dsl(clean, scope_root=scope_root)
            preview_doc["sourceLayer"] = "direct_dsl"
            return preview_doc

        cmd1 = NLPatternParser.parse_strict(clean, scope_root=scope_root)
        if cmd1 is not None:
            spec, validated = validate_dsl_command(cmd1, scope_root=scope_root)
            # Reuse ApiFit provider parity when query matches an exact registry phrase and no inline overrides
            try:
                exact_doc = apifit_preview(clean, **validated.arguments, scope_root=scope_root)
                exact_doc["sourceLayer"] = "nl_fast_path"
                return exact_doc
            except ValueError:
                argv = build_cli_argv(spec, validated.arguments)
                return {
                    "schema": "algocode.nl/v1",
                    "source": "native",
                    "sourceLayer": "nl_fast_path",
                    "operation": spec.operation_id,
                    "dsl": validated.to_canonical_string(),
                    "argv": argv,
                    "shell": " ".join(argv),
                    "readOnly": True,
                    "executed": False,
                }

        if allow_llm_fallback:
            cmd3 = self.llm_compiler.compile(clean)
            if cmd3 is not None:
                spec, validated = validate_dsl_command(cmd3, scope_root=scope_root)
                argv = build_cli_argv(spec, validated.arguments)
                return {
                    "schema": "algocode.nl/v1",
                    "source": "native",
                    "sourceLayer": "llm_fallback",
                    "operation": spec.operation_id,
                    "dsl": validated.to_canonical_string(),
                    "argv": argv,
                    "shell": " ".join(argv),
                    "readOnly": True,
                    "executed": False,
                }

        raise ValueError(f"Could not translate query '{clean}' to a known DSL command.")

    def handle_request(self, request_text: str, allow_llm_fallback: bool = True) -> DSLResult:
        if not isinstance(request_text, str) or not request_text.strip():
            return DSLResult(success=False, data=None, error="Empty request")

        clean = request_text.strip()
        first = clean.split()[0]
        scope_root = self._effective_scope_root()

        # 1. Direct DSL Check (never silently fall back to Layer 3 on malformed DSL)
        if _DSL_PREFIX_RE.fullmatch(first):
            return self.execute_dsl(clean)

        # 2. Layer 1: Deterministic Fast Path (PL & EN)
        try:
            cmd1 = NLPatternParser.parse_strict(clean, scope_root=scope_root)
        except ValueError as err:
            return DSLResult(
                success=False,
                data=None,
                error=str(err),
                meta={"sourceLayer": "validation_error"},
            )

        if cmd1 is not None:
            return self.executor.execute(cmd1, source_layer="nl_fast_path")

        # 3. Layer 3: Explicit Validated LLM Fallback
        if allow_llm_fallback:
            cmd3 = self.llm_compiler.compile(clean)
            if cmd3 is not None:
                try:
                    _, validated_cmd3 = validate_dsl_command(cmd3, scope_root=scope_root)
                except ValueError as err:
                    return DSLResult(
                        success=False,
                        data=None,
                        error=f"Invalid generated command: {err}",
                        meta={"sourceLayer": "llm_fallback"},
                    )
                return self.executor.execute(validated_cmd3, source_layer="llm_fallback")

        return DSLResult(
            success=False,
            data=None,
            error=f"Could not translate query '{clean}' to a known DSL command.",
            meta={"sourceLayer": "unresolved"},
        )


class InterfaceAdapters:
    """Universal Interface Parity: CLI, REST formatting and Model Context Protocol (MCP)."""

    @staticmethod
    def cli_format(result: DSLResult, output_format: str = "text") -> str:
        if output_format == "json":
            return json.dumps(result.to_dict(), indent=2, ensure_ascii=False)

        if not result.success:
            return f"Error ({result.meta.get('sourceLayer', 'unknown')}): {result.error}"

        if output_format == "markdown":
            lines = [f"### Algocode Result ({result.meta.get('sourceLayer', 'direct')})"]
            if isinstance(result.data, list):
                if not result.data:
                    lines.append("*(No findings)*")
                else:
                    lines.append(f"```json\n{json.dumps(result.data, indent=2, ensure_ascii=False)}\n```")
            elif isinstance(result.data, dict):
                lines.append(f"```json\n{json.dumps(result.data, indent=2, ensure_ascii=False)}\n```")
            else:
                lines.append(str(result.data))
            return "\n".join(lines)

        # Default text
        if isinstance(result.data, (list, dict)):
            return json.dumps(result.data, indent=2, ensure_ascii=False)
        return str(result.data)

    @staticmethod
    def mcp_tools_manifest() -> List[Dict[str, Any]]:
        """Declare standard MCP tools generated from the single typed ApiFit registry."""
        return build_mcp_tools_manifest()

    @staticmethod
    def handle_mcp_tool_call(bridge: NLDSLLLMBridge, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch MCP tool execution with strict typed schema and scope validation."""
        if not isinstance(arguments, dict):
            raise ValueError("MCP tool arguments must be an object")

        scope_root = bridge._effective_scope_root()

        if tool_name == "nl_ask":
            extra = sorted(set(arguments) - {"query", "allow_llm_fallback"})
            if extra:
                raise ValueError(f"Unsupported argument(s) for nl_ask: {', '.join(extra)}")
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip():
                raise ValueError("nl_ask requires non-empty string 'query'")
            allow_llm_fallback = arguments.get("allow_llm_fallback", True)
            if type(allow_llm_fallback) is not bool:
                raise ValueError("allow_llm_fallback must be a boolean")
            res = bridge.handle_request(query, allow_llm_fallback=allow_llm_fallback)
            return {"content": [{"type": "text", "text": json.dumps(res.to_dict(), indent=2, ensure_ascii=False)}]}

        if tool_name == "nl_preview":
            allowed_preview_keys = {"prompt", "path", "file", "min_lines", "head", "base"}
            extra = sorted(set(arguments) - allowed_preview_keys)
            if extra:
                raise ValueError(f"Unsupported argument(s) for nl_preview: {', '.join(extra)}")
            prompt = arguments.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError("nl_preview requires non-empty string 'prompt'")
            # Reject non-string path/file/head/base strictly in MCP JSON arguments
            for str_key in ("path", "file", "head", "base"):
                if str_key in arguments and arguments[str_key] is not None and not isinstance(arguments[str_key], str):
                    raise ValueError(f"invalid {str_key}: expected string")
            preview_doc = apifit_preview(
                prompt,
                path=arguments.get("path"),
                file=arguments.get("file"),
                min_lines=arguments.get("min_lines"),
                head=arguments.get("head"),
                base=arguments.get("base"),
                scope_root=scope_root,
            )
            return {"content": [{"type": "text", "text": json.dumps(preview_doc, indent=2, ensure_ascii=False)}]}

        if tool_name == "api_registry":
            if arguments:
                raise ValueError(f"api_registry accepts no arguments, got: {', '.join(sorted(arguments))}")
            return {"content": [{"type": "text", "text": json.dumps(apifit_registry_doc(), indent=2, ensure_ascii=False)}]}

        if tool_name == "execute_dsl":
            extra = sorted(set(arguments) - {"dsl_command"})
            if extra:
                raise ValueError(f"Unsupported argument(s) for execute_dsl: {', '.join(extra)}")
            dsl_text = arguments.get("dsl_command")
            if not isinstance(dsl_text, str) or not dsl_text.strip():
                raise ValueError("execute_dsl requires non-empty string 'dsl_command'")
            res = bridge.execute_dsl(dsl_text)
            return {"content": [{"type": "text", "text": json.dumps(res.to_dict(), indent=2, ensure_ascii=False)}]}

        spec = get_operation_by_mcp_name(tool_name)
        if spec is not None:
            validated = validate_arguments(
                spec,
                arguments,
                scope_root=scope_root,
                allow_path_obj=False,
            )
            cmd = DSLCommand(entity=spec.entity, operation=spec.operation, arguments=validated)
            res = bridge.executor.execute(cmd, source_layer="direct_dsl")
            return {"content": [{"type": "text", "text": json.dumps(res.to_dict(), indent=2, ensure_ascii=False)}]}

        raise ValueError(f"Unknown MCP tool: {tool_name}")
