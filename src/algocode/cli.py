"""
Command-line interface for algocode.
Exposes CLI commands, typed ApiFit registry/preview, interactive NL queries,
direct DSL execution, and the MCP server.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List, Optional

from algocode.apifit_registry import (
    get_operation_by_dsl,
    preview as apifit_preview,
    preview_dsl as apifit_preview_dsl,
    registry as apifit_registry,
    validate_arguments,
)
from algocode.mcp_server import MCPServer
from algocode.models import DSLCommand
from algocode.nl_dsl_llm import InterfaceAdapters, NLDSLLLMBridge


def _resolve_target(positional: Optional[str], flag_val: Optional[str], *, flag_name: str) -> Optional[str]:
    if positional is not None and flag_val is not None:
        raise ValueError(f"specify either positional argument or {flag_name}, not both")
    return flag_val if flag_val is not None else positional


def _run_domain_subcommand(
    bridge: NLDSLLLMBridge,
    *,
    entity: str,
    operation: str,
    raw_args: Dict[str, Any],
    output_format: str,
) -> int:
    spec = get_operation_by_dsl(entity, operation)
    if spec is None:
        print(f"Error: unknown operation {entity}.{operation}", file=sys.stderr)
        return 1
    try:
        validated = validate_arguments(
            spec,
            raw_args,
            scope_root=bridge._effective_scope_root(),
            allow_path_obj=False,
        )
    except ValueError as err:
        print(f"Error (validation): {err}", file=sys.stderr)
        return 1
    cmd = DSLCommand(entity=spec.entity, operation=spec.operation, arguments=validated)
    res = bridge.executor.execute(cmd, source_layer="direct_dsl")
    print(InterfaceAdapters.cli_format(res, output_format=output_format))
    return 0 if res.success else 1


def main(argv: Optional[List[str]] = None) -> int:
    try:
        from .autoupdate import check_for_updates
        check_for_updates("algocode")
    except Exception:
        try:
            from algocode.autoupdate import check_for_updates
            check_for_updates("algocode")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="algocode: Algorithmic Code & Backlog Analysis Engine with NL-DSL-LLM & MCP"
    )
    parser.add_argument(
        "--nl",
        help="Execute natural language query (Polish or English), e.g. 'znajdź duplikaty w src/'",
    )
    parser.add_argument(
        "--dsl",
        help="Execute canonical DSL command directly, e.g. 'code.dedup path=src min_lines=5'",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--no-llm-fallback",
        action="store_true",
        help="Disable Layer 3 LLM fallback compiler and require exact DSL or Layer 1 NL match",
    )
    parser.add_argument(
        "--scope-root",
        default=None,
        help="Optional root directory boundary for path/file validation",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Execute conformance self-test suite",
    )

    format_parent = argparse.ArgumentParser(add_help=False)
    format_parent.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default=argparse.SUPPRESS,
        help="Output format (default: text)",
    )

    subparsers = parser.add_subparsers(dest="subcommand", help="Subcommands")

    # mcp subcommand
    subparsers.add_parser("mcp", help="Run Model Context Protocol (MCP) server over stdio")

    # api-registry subcommand
    subparsers.add_parser("api-registry", help="Print typed wellmanifest.api-registry/v1 JSON")

    # preview subcommand (always inert, never executes effects)
    p_prev = subparsers.add_parser("preview", parents=[format_parent], help="Preview NL/DSL operation and CLI argv without executing")
    p_prev.add_argument("prompt", nargs="?", default=None, help="Bounded PL/EN natural language utterance")
    p_prev.add_argument("--dsl", dest="preview_dsl", default=None, help="Canonical DSL command to preview")
    p_prev.add_argument("--path", default=None, help="Target path context")
    p_prev.add_argument("--file", default=None, help="Target file context for code.inspect")
    p_prev.add_argument("--min-lines", type=int, default=None, help="Minimum duplicate block lines")
    p_prev.add_argument("--head", default=None, help="Head git ref for conflict.check")
    p_prev.add_argument("--base", default=None, help="Base git ref for conflict.check")
    p_prev.add_argument("--json", action="store_true", dest="preview_json", help="Emit JSON preview")

    # dedup subcommand
    p_dedup = subparsers.add_parser("dedup", parents=[format_parent], help="Scan for code duplicates and structural clones")
    p_dedup.add_argument("positional_path", nargs="?", default=None, help="Target path to scan")
    p_dedup.add_argument("--path", dest="flag_path", default=None, help="Target path to scan")
    p_dedup.add_argument("--min-lines", type=int, default=5, help="Minimum duplicate lines")

    # conflicts subcommand
    p_conf = subparsers.add_parser("conflicts", parents=[format_parent], help="Detect workstream and path conflicts")
    p_conf.add_argument("positional_path", nargs="?", default=None, help="Repository root")
    p_conf.add_argument("--path", dest="flag_path", default=None, help="Repository root")
    p_conf.add_argument("--head", default=None, help="Head git ref (default: HEAD)")
    p_conf.add_argument("--base", default=None, help="Base git ref (default: main)")

    # triage subcommand
    p_triage = subparsers.add_parser("triage", parents=[format_parent], help="Algorithmic backlog and issue triage")
    p_triage.add_argument("positional_path", nargs="?", default=None, help="Repository root")
    p_triage.add_argument("--path", dest="flag_path", default=None, help="Repository root")

    # inspect subcommand
    p_insp = subparsers.add_parser("inspect", parents=[format_parent], help="Inspect AST classes and functions")
    p_insp.add_argument("positional_file", nargs="?", default=None, help="Python source file to inspect")
    p_insp.add_argument("--file", dest="flag_file", default=None, help="Python source file to inspect")

    # status subcommand
    p_status = subparsers.add_parser("status", parents=[format_parent], help="Read-only repository conflict and backlog summary")
    p_status.add_argument("positional_path", nargs="?", default=None, help="Repository root")
    p_status.add_argument("--path", dest="flag_path", default=None, help="Repository root")

    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    bridge = NLDSLLLMBridge(scope_root=args.scope_root)

    if args.subcommand == "mcp":
        server = MCPServer(bridge)
        server.run_stdio()
        return 0

    if args.subcommand == "api-registry":
        print(json.dumps(apifit_registry(), indent=2, ensure_ascii=False))
        return 0

    if args.subcommand == "preview":
        try:
            if args.preview_dsl is not None and args.prompt is not None:
                raise ValueError("specify either positional prompt or --dsl, not both")
            if args.preview_dsl is not None:
                doc = apifit_preview_dsl(args.preview_dsl, scope_root=bridge._effective_scope_root())
            elif args.prompt is not None:
                doc = apifit_preview(
                    args.prompt,
                    path=args.path,
                    file=args.file,
                    min_lines=args.min_lines,
                    head=args.head,
                    base=args.base,
                    scope_root=bridge._effective_scope_root(),
                )
            else:
                raise ValueError("preview requires a natural language prompt or --dsl")
        except ValueError as err:
            print(f"Error (preview): {err}", file=sys.stderr)
            return 1

        if args.preview_json or args.format == "json":
            print(json.dumps(doc, indent=2, ensure_ascii=False))
        else:
            print(
                f"Operation: {doc['operation']}\n"
                f"DSL: {doc['dsl']}\n"
                f"Command: {doc['shell']}\n"
                f"Executed: {doc['executed']}"
            )
        return 0

    if args.self_test:
        from algocode.nl_dsl_llm import NLPatternParser

        print("Running algocode self-test...")
        cmd = NLPatternParser.parse("znajdź duplikaty w .")
        assert cmd is not None and cmd.entity == "code" and cmd.operation == "dedup"
        res = bridge.handle_request("znajdź duplikaty w .")
        assert res.success is True
        print("✓ Layer 1 NL Pattern Parser (Polish) verified")

        cmd_en = NLPatternParser.parse("check conflicts")
        assert cmd_en is not None and cmd_en.entity == "conflict" and cmd_en.operation == "check"
        res_en = bridge.handle_request("check conflicts")
        assert res_en.success is True
        print("✓ Layer 1 NL Pattern Parser (English) verified")

        res_dsl = bridge.handle_request("code.inspect file=src/algocode/models.py")
        assert res_dsl.success is True
        print("✓ Layer 2 Direct DSL execution verified")

        reg = apifit_registry()
        assert reg["schema"] == "wellmanifest.api-registry/v1"
        assert len(reg["endpoints"]) == 5
        assert all(ep["readOnly"] is True for ep in reg["endpoints"])
        prev = apifit_preview("znajdź duplikaty", path=".")
        assert prev["operation"] == "algocode.code.dedup" and prev["executed"] is False
        print("✓ Typed ApiFit registry & inert preview verified")

        manifest = InterfaceAdapters.mcp_tools_manifest()
        tool_names = {t["name"] for t in manifest}
        assert {"nl_ask", "nl_preview", "api_registry", "execute_dsl", "repo_status"} <= tool_names
        assert len(manifest) >= 9
        print(f"✓ Layer 4 MCP parity verified ({len(manifest)} tools exposed)")

        print("\nALL ALGOCODE SELF-TESTS PASSED.")
        return 0

    # Handle --nl
    if args.nl is not None:
        res = bridge.handle_request(args.nl, allow_llm_fallback=not args.no_llm_fallback)
        print(InterfaceAdapters.cli_format(res, output_format=args.format))
        return 0 if res.success else 1

    # Handle --dsl
    if args.dsl is not None:
        res = bridge.execute_dsl(args.dsl)
        print(InterfaceAdapters.cli_format(res, output_format=args.format))
        return 0 if res.success else 1

    # Handle subcommands
    if args.subcommand == "dedup":
        try:
            target = _resolve_target(args.positional_path, args.flag_path, flag_name="--path") or "."
        except ValueError as err:
            print(f"Error (validation): {err}", file=sys.stderr)
            return 1
        return _run_domain_subcommand(
            bridge,
            entity="code",
            operation="dedup",
            raw_args={"path": target, "min_lines": args.min_lines},
            output_format=args.format,
        )

    if args.subcommand == "conflicts":
        try:
            target = _resolve_target(args.positional_path, args.flag_path, flag_name="--path") or "."
        except ValueError as err:
            print(f"Error (validation): {err}", file=sys.stderr)
            return 1
        raw_args: Dict[str, Any] = {"path": target}
        if args.head is not None:
            raw_args["head"] = args.head
        if args.base is not None:
            raw_args["base"] = args.base
        return _run_domain_subcommand(
            bridge,
            entity="conflict",
            operation="check",
            raw_args=raw_args,
            output_format=args.format,
        )

    if args.subcommand == "triage":
        try:
            target = _resolve_target(args.positional_path, args.flag_path, flag_name="--path") or "."
        except ValueError as err:
            print(f"Error (validation): {err}", file=sys.stderr)
            return 1
        return _run_domain_subcommand(
            bridge,
            entity="issue",
            operation="triage",
            raw_args={"path": target},
            output_format=args.format,
        )

    if args.subcommand == "inspect":
        try:
            target = _resolve_target(args.positional_file, args.flag_file, flag_name="--file")
        except ValueError as err:
            print(f"Error (validation): {err}", file=sys.stderr)
            return 1
        return _run_domain_subcommand(
            bridge,
            entity="code",
            operation="inspect",
            raw_args={"file": target} if target is not None else {},
            output_format=args.format,
        )

    if args.subcommand == "status":
        try:
            target = _resolve_target(args.positional_path, args.flag_path, flag_name="--path") or "."
        except ValueError as err:
            print(f"Error (validation): {err}", file=sys.stderr)
            return 1
        return _run_domain_subcommand(
            bridge,
            entity="repo",
            operation="status",
            raw_args={"path": target},
            output_format=args.format,
        )

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
