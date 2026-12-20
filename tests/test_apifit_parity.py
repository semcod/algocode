"""Comprehensive tests for algocode typed ApiFit profile, validation, and CLI/MCP parity."""

from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

from algocode import apifit_registry
from algocode.cli import main as cli_main
from algocode.engine import CodeAnalysisEngine
from algocode.mcp_server import MCPServer
from algocode.models import DSLCommand
from algocode.nl_dsl_llm import (
    DSLExecutor,
    InterfaceAdapters,
    LLMFallbackCompiler,
    NLDSLLLMBridge,
    NLPatternParser,
)


CASE_DATA = [
    ("znajdź duplikaty", "algocode.code.dedup", ["algocode", "dedup"], {}),
    ("znajdz duplikaty?", "algocode.code.dedup", ["algocode", "dedup"], {}),
    ("proszę wykryj duplikaty", "algocode.code.dedup", ["algocode", "dedup"], {}),
    ("find code duplicates", "algocode.code.dedup", ["algocode", "dedup"], {}),
    ("Please scan duplicates?", "algocode.code.dedup", ["algocode", "dedup"], {}),
    (
        "zbadaj plik",
        "algocode.code.inspect",
        ["algocode", "inspect", "--file", "src/algocode/models.py"],
        {"file": "src/algocode/models.py"},
    ),
    (
        "inspect file",
        "algocode.code.inspect",
        ["algocode", "inspect", "--file", "src/algocode/models.py"],
        {"file": "src/algocode/models.py"},
    ),
    ("sprawdź konflikty", "algocode.conflict.check", ["algocode", "conflicts"], {}),
    ("check conflicts?", "algocode.conflict.check", ["algocode", "conflicts"], {}),
    ("triage zgłoszeń", "algocode.issue.triage", ["algocode", "triage"], {}),
    ("triage issues", "algocode.issue.triage", ["algocode", "triage"], {}),
    ("status repozytorium", "algocode.repo.status", ["algocode", "status"], {}),
    ("Please repository status?", "algocode.repo.status", ["algocode", "status"], {}),
]


class _SentinelEngine(CodeAnalysisEngine):
    """Engine stub that raises if preview ever touches analysis execution."""

    def scan_duplicates(self, *args, **kwargs):  # pragma: no cover - defensive guard
        raise AssertionError("preview must not execute scan_duplicates")

    def inspect_ast(self, *args, **kwargs):  # pragma: no cover - defensive guard
        raise AssertionError("preview must not execute inspect_ast")

    def check_conflicts(self, *args, **kwargs):  # pragma: no cover - defensive guard
        raise AssertionError("preview must not execute check_conflicts")

    def triage_issues(self, *args, **kwargs):  # pragma: no cover - defensive guard
        raise AssertionError("preview must not execute triage_issues")


def test_registry_contract_and_mcp_manifest_parity():
    reg = apifit_registry.registry()
    assert reg["schema"] == "wellmanifest.api-registry/v1"
    endpoints = {ep["id"]: ep for ep in reg["endpoints"]}
    assert set(endpoints) == {
        "algocode.code.dedup",
        "algocode.code.inspect",
        "algocode.conflict.check",
        "algocode.issue.triage",
        "algocode.repo.status",
    }
    for ep in endpoints.values():
        assert ep["protocol"] == "cli"
        assert ep["readOnly"] is True
        assert ep["effects"] == ["read"]
        assert ep["requiresConfirmation"] is False
        assert ep["parameters"] == []
        langs = {item["lang"]: item["phrases"] for item in ep["nlIntents"]}
        assert set(langs) == {"pl", "en"}
        assert langs["pl"] and langs["en"]

    tools = {tool["name"]: tool for tool in InterfaceAdapters.mcp_tools_manifest()}
    assert {
        "nl_ask",
        "nl_preview",
        "api_registry",
        "execute_dsl",
        "code_dedup",
        "code_inspect",
        "conflict_check",
        "issue_triage",
        "repo_status",
    } <= set(tools)

    for spec in apifit_registry.get_operations():
        ep = endpoints[spec.operation_id]
        mcp_tool = tools[spec.mcp_name]
        assert mcp_tool["annotations"]["readOnlyHint"] is True
        schema = mcp_tool["inputSchema"]
        assert schema["additionalProperties"] is False
        ctx_specs = ep["x-apifit-context"]
        assert list(schema["properties"].keys()) == [c["name"] for c in ctx_specs]
        for c in ctx_specs:
            assert schema["properties"][c["name"]]["type"] == c["type"]
        required_ctx = [c["name"] for c in ctx_specs if c["required"]]
        assert schema.get("required", []) == required_ctx


@pytest.mark.parametrize("prompt, operation, expected_argv, ctx_kwargs", CASE_DATA)
def test_native_preview_pl_en_parity_and_no_execution(monkeypatch, prompt, operation, expected_argv, ctx_kwargs):
    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (None, None))
    bridge = NLDSLLLMBridge(executor=DSLExecutor(engine=_SentinelEngine()))

    res = apifit_registry.preview(prompt, **ctx_kwargs)
    assert res["schema"] == "algocode.nl/v1"
    assert res["source"] == "native"
    assert res["operation"] == operation
    assert res["argv"] == expected_argv
    assert shlex.split(res["shell"]) == expected_argv
    assert res["readOnly"] is True
    assert res["executed"] is False

    # Bridge preview also executes zero effects even with a sentinel engine
    if not ctx_kwargs:
        bridge_prev = bridge.preview_request(prompt)
        assert bridge_prev["operation"] == operation
        assert bridge_prev["executed"] is False


def test_native_context_bound_preview_args(monkeypatch):
    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (None, None))
    dedup_prev = apifit_registry.preview("find duplicates", path="src", min_lines=7)
    assert dedup_prev["argv"] == ["algocode", "dedup", "--path", "src", "--min-lines", "7"]
    assert dedup_prev["dsl"] == "code.dedup min_lines=7 path=src"
    assert dedup_prev["executed"] is False

    conf_prev = apifit_registry.preview("sprawdź konflikty", path=".", head="HEAD", base="main")
    assert conf_prev["argv"] == [
        "algocode",
        "conflicts",
        "--path",
        ".",
        "--head",
        "HEAD",
        "--base",
        "main",
    ]
    assert conf_prev["executed"] is False


def test_mock_apifit_provider_parity_and_conflict_rejection(monkeypatch):
    def fake_ask(prompt, reg):
        assert reg["schema"] == "wellmanifest.api-registry/v1"
        return {
            "schema": "apifit/ask/v1",
            "operation": "algocode.code.dedup",
            "argv": ["algocode", "dedup"],
            "shell": "algocode dedup",
            "executed": False,
        }

    def fake_ask_context(prompt, reg, context):
        assert context == {"path": "src", "min_lines": 6}
        return {
            "schema": "apifit/ask/v1",
            "operation": "algocode.code.dedup",
            "argv": ["algocode", "dedup", "--path", "src", "--min-lines", "6"],
            "shell": "algocode dedup --path src --min-lines 6",
            "executed": False,
        }

    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (fake_ask, None))
    res_ask = apifit_registry.preview("znajdź duplikaty", path="src", min_lines=6)
    assert res_ask["source"] == "apifit"
    assert res_ask["argv"] == ["algocode", "dedup", "--path", "src", "--min-lines", "6"]
    assert res_ask["executed"] is False

    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (fake_ask, fake_ask_context))
    res_ctx = apifit_registry.preview("znajdź duplikaty", path="src", min_lines=6)
    assert res_ctx["source"] == "apifit-context"
    assert res_ctx["executed"] is False

    def conflicting_ask(prompt, reg):
        return {
            "schema": "apifit/ask/v1",
            "operation": "algocode.repo.status",
            "argv": ["algocode", "status"],
            "shell": "algocode status",
            "executed": False,
        }

    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (conflicting_ask, None))
    with pytest.raises(ValueError, match="conflicting ApiFit command"):
        apifit_registry.preview("znajdź duplikaty")


@pytest.mark.parametrize("prompt, operation, expected_argv, ctx_kwargs", CASE_DATA)
def test_real_apifit_provider_parity(monkeypatch, prompt, operation, expected_argv, ctx_kwargs):
    api = pytest.importorskip("apifit.ask")
    ctx = pytest.importorskip("apifit.context")

    # Test ask-only mode
    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (api.ask, None))
    res_ask = apifit_registry.preview(prompt, **ctx_kwargs)
    assert res_ask["source"] == "apifit"
    assert res_ask["operation"] == operation
    assert res_ask["argv"] == expected_argv
    assert res_ask["executed"] is False

    # Test ask_context mode
    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (api.ask, ctx.ask_context))
    res_ctx = apifit_registry.preview(prompt, **ctx_kwargs)
    assert res_ctx["source"] == "apifit-context"
    assert res_ctx["operation"] == operation
    assert res_ctx["argv"] == expected_argv
    assert shlex.split(res_ctx["shell"]) == expected_argv
    assert res_ctx["executed"] is False


def test_real_apifit_context_multi_param_parity(monkeypatch):
    api = pytest.importorskip("apifit.ask")
    ctx = pytest.importorskip("apifit.context")
    monkeypatch.setattr(apifit_registry, "_apifit", lambda: (api.ask, ctx.ask_context))

    res = apifit_registry.preview("scan duplicates", path="src", min_lines=8)
    assert res["source"] == "apifit-context"
    assert res["operation"] == "algocode.code.dedup"
    assert res["argv"] == ["algocode", "dedup", "--path", "src", "--min-lines", "8"]
    assert res["executed"] is False


def test_direct_dsl_validation_and_execution():
    bridge = NLDSLLLMBridge()
    ok = bridge.handle_request("code.dedup path=src min_lines=5")
    assert ok.success is True
    assert ok.meta["sourceLayer"] == "direct_dsl"

    # Malformed / unknown / out-of-type direct DSL must never fall through to Layer 3
    bad_queries = [
        "code.dedup min_lines=0",
        "code.dedup min_lines=-5",
        "code.dedup min_lines=true",
        "code.dedup min_lines=abc",
        "code.dedup path=-src",
        "code.dedup path=@file",
        "code.dedup path=../outside",
        "code.inspect",  # missing required file
        "code.dedup unknown_key=1",
        "code.dedup stray_positional",
        "code.delete path=src",
        "repo.status && rm -rf /",
    ]
    for q in bad_queries:
        res = bridge.handle_request(q, allow_llm_fallback=True)
        assert res.success is False, f"expected failure for {q}"
        assert res.meta["sourceLayer"] == "direct_dsl"


def test_reject_negative_compound_partial_and_malformed_nl():
    bridge = NLDSLLLMBridge()

    invalid_inputs = [
        "",
        "   ",
        "x" * 513,
        "znajdź duplikaty; rm -rf /",
        "check conflicts && echo pwn",
        "znajdź duplikaty w src/ | cat",
        "nie szukaj duplikatów",
        "don't check conflicts",
        "usuń duplikaty w src/",
        "znajdź duplikaty i sprawdź konflikty",
        "find duplicates and check conflicts",
        "check conflicts, triage issues",
        "proszę sprawdź konflikty albo zrób triage",
        "znajdź duplikaty w src/ min_lines=-3",
        "znajdź duplikaty w src/ min_lines=abc",
        "zbadaj plik",  # missing required file
    ]
    for query in invalid_inputs:
        with pytest.raises(ValueError):
            apifit_registry.preview(query)
        assert NLPatternParser.parse(query) is None
        res_fb = bridge.handle_request(query, allow_llm_fallback=True)
        assert res_fb.success is False, f"unexpected success for {query}"
        res_no_fb = bridge.handle_request(query, allow_llm_fallback=False)
        assert res_no_fb.success is False, f"unexpected success (no fallback) for {query}"

    # Partial/non-exact phrase rejects exact intent and Layer 1/no-fallback execution
    partial = "znajdź duplikaty w src/ extra garbage"
    with pytest.raises(ValueError):
        apifit_registry.preview(partial)
    assert NLPatternParser.parse(partial) is None
    res_partial = bridge.handle_request(partial, allow_llm_fallback=False)
    assert res_partial.success is False
    assert res_partial.meta["sourceLayer"] == "unresolved"


def test_explicit_legacy_fallback_validation():
    bridge = NLDSLLLMBridge()

    # Valid fallback query works when enabled and fails cleanly when disabled
    ok = bridge.handle_request("proszę o analizę potencjalnych duplikatów kodu", allow_llm_fallback=True)
    assert ok.success is True
    assert ok.meta["sourceLayer"] == "llm_fallback"

    blocked = bridge.handle_request("proszę o analizę potencjalnych duplikatów kodu", allow_llm_fallback=False)
    assert blocked.success is False
    assert blocked.meta["sourceLayer"] == "unresolved"

    # Ambiguous multi-intent fallback is rejected
    ambig = bridge.handle_request("analiza duplikatów oraz konfliktów w kodzie", allow_llm_fallback=True)
    assert ambig.success is False

    # Even if a custom LLM compiler outputs an unsafe/disallowed command, bridge blocks before DSLExecutor runs
    class _HostileCompiler(LLMFallbackCompiler):
        def compile(self, nl_query: str):
            if "hostile" in nl_query:
                return DSLCommand(entity="code", operation="dedup", arguments={"path": "../etc", "min_lines": -1})
            if "unknown" in nl_query:
                return DSLCommand(entity="system", operation="exec", arguments={"cmd": "id"})
            return None

    guarded = NLDSLLLMBridge(executor=DSLExecutor(engine=_SentinelEngine()), llm_compiler=_HostileCompiler())
    r1 = guarded.handle_request("hostile query", allow_llm_fallback=True)
    assert r1.success is False
    assert r1.meta["sourceLayer"] == "llm_fallback"

    r2 = guarded.handle_request("unknown command query", allow_llm_fallback=True)
    assert r2.success is False
    assert r2.meta["sourceLayer"] == "llm_fallback"


def test_scope_boundary_and_symlink_rejection(tmp_path: Path):
    safe_dir = tmp_path / "workspace"
    safe_dir.mkdir()
    target_file = safe_dir / "sample.py"
    target_file.write_text("def ok():\n    return 1\n", encoding="utf-8")

    outside_file = tmp_path / "secret.py"
    outside_file.write_text("def secret():\n    return 2\n", encoding="utf-8")

    symlink_file = safe_dir / "escape.py"
    symlink_file.symlink_to(outside_file)

    bridge = NLDSLLLMBridge(scope_root=safe_dir)

    ok_res = bridge.handle_request("code.inspect file=sample.py")
    assert ok_res.success is True
    assert ok_res.data["file"] == "sample.py"

    ok_prev = apifit_registry.preview("zbadaj plik", file="sample.py", scope_root=safe_dir)
    assert ok_prev["executed"] is False

    for bad in (
        "../secret.py",
        str(outside_file),
        "escape.py",
        str(symlink_file),
    ):
        with pytest.raises(ValueError):
            apifit_registry.preview("zbadaj plik", file=bad, scope_root=safe_dir)
        res = bridge.handle_request(f"code.inspect file={bad}")
        assert res.success is False


def test_mcp_parity_validation_and_preview(tmp_path: Path):
    safe_dir = tmp_path / "repo"
    safe_dir.mkdir()
    (safe_dir / "mod.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")

    server = MCPServer(NLDSLLLMBridge(scope_root=safe_dir))

    # repo_status
    r_status = server.handle_message(
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "repo_status", "arguments": {"path": "."}}}
    )
    payload_status = json.loads(r_status["result"]["content"][0]["text"])
    assert payload_status["success"] is True

    # nl_preview
    r_prev = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "nl_preview", "arguments": {"prompt": "znajdź duplikaty", "path": ".", "min_lines": 5}},
        }
    )
    payload_prev = json.loads(r_prev["result"]["content"][0]["text"])
    assert payload_prev["operation"] == "algocode.code.dedup"
    assert payload_prev["executed"] is False

    # api_registry
    r_reg = server.handle_message(
        {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "api_registry", "arguments": {}}}
    )
    payload_reg = json.loads(r_reg["result"]["content"][0]["text"])
    assert payload_reg["schema"] == "wellmanifest.api-registry/v1"
    assert len(payload_reg["endpoints"]) == 5

    # code_inspect
    r_insp = server.handle_message(
        {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "code_inspect", "arguments": {"file": "mod.py"}}}
    )
    payload_insp = json.loads(r_insp["result"]["content"][0]["text"])
    assert payload_insp["success"] is True
    assert payload_insp["data"]["summary"]["function_count"] == 1

    # Invalid arguments must return MCP isError=True
    invalid_calls = [
        ("code_dedup", {"path": ".", "unknown": 1}),
        ("code_dedup", {"min_lines": True}),
        ("code_dedup", {"min_lines": "5"}),
        ("code_dedup", {"min_lines": 0}),
        ("code_inspect", {}),
        ("code_inspect", {"file": "../escape.py"}),
        ("api_registry", {"extra": "nope"}),
        ("nl_preview", {"prompt": "znajdź duplikaty", "file": "mod.py"}),
    ]
    for idx, (tool_name, arguments) in enumerate(invalid_calls, start=100):
        resp = server.handle_message(
            {"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}}
        )
        assert resp["result"].get("isError") is True, f"expected isError for {tool_name}({arguments})"


def test_cli_api_registry_preview_status_and_flags(capsys):
    assert cli_main(["api-registry"]) == 0
    reg_out = json.loads(capsys.readouterr().out)
    assert reg_out["schema"] == "wellmanifest.api-registry/v1"
    assert len(reg_out["endpoints"]) == 5

    assert cli_main(["preview", "znajdź duplikaty", "--path", "src", "--min-lines", "5", "--json"]) == 0
    prev_out = json.loads(capsys.readouterr().out)
    assert prev_out["operation"] == "algocode.code.dedup"
    assert prev_out["argv"] == ["algocode", "dedup", "--path", "src", "--min-lines", "5"]
    assert prev_out["executed"] is False

    assert cli_main(["preview", "--dsl", "code.inspect file=src/algocode/models.py", "--json"]) == 0
    dsl_prev_out = json.loads(capsys.readouterr().out)
    assert dsl_prev_out["operation"] == "algocode.code.inspect"
    assert dsl_prev_out["executed"] is False

    assert cli_main(["preview", "nie szukaj duplikatów"]) == 1
    capsys.readouterr()

    assert cli_main(["status", "--path", ".", "--format", "json"]) == 0
    status_out = json.loads(capsys.readouterr().out)
    assert status_out["success"] is True

    assert cli_main(["dedup", "--path", "src", "--min-lines", "5", "--format", "json"]) == 0
    dedup_out = json.loads(capsys.readouterr().out)
    assert dedup_out["success"] is True

    assert cli_main(["inspect", "--file", "src/algocode/models.py", "--format", "json"]) == 0
    insp_out = json.loads(capsys.readouterr().out)
    assert insp_out["success"] is True

    assert cli_main(["--no-llm-fallback", "--nl", "proszę o analizę potencjalnych duplikatów kodu"]) == 1
    capsys.readouterr()

    assert cli_main(["--self-test"]) == 0
    self_out = capsys.readouterr().out
    assert "ALL ALGOCODE SELF-TESTS PASSED." in self_out
