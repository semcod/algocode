# Ticket 002: Align AlgoCode NL-DSL-MCP bridge with typed ApiFit profile

- **ID**: ticket-002
- **Owner**: tom-sapletta-com
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20
- **References**: Refs #3 (`STARTER-011`, `PLF-016`, parent `PLF-012`)

## Goal and scope

Align the AlgoCode NL-DSL-MCP bridge (`src/algocode/apifit_registry.py`, `src/algocode/nl_dsl_llm.py`, `src/algocode/cli.py`) with the typed `wellmanifest.api-registry/v1` ApiFit profile while preserving existing `DSLCommand`, `DSLExecutor`, `CodeAnalysisEngine`, direct DSL input, explicit legacy fallback behavior, and all 17 baseline tests.

## Acceptance criteria

- [ ] AC-01: Reuse existing `DSLCommand` and `DSLExecutor` for `code.dedup`, `code.inspect`, `conflict.check`, `issue.triage`, and `repo.status` where read-only, and expose a single typed registry through CLI/MCP and optional ApiFit.
- [ ] AC-02: Validate exact whole intent, typed `path`/`file`/`min_lines`, scope, and negative/compound requests; preserve direct DSL input and explicit legacy fallback behavior with validation of generated commands; ensure previews disclose the operation and execute no effect (`executed: false`).
- [ ] AC-03: Test direct DSL and PL/EN, native/ApiFit provider parity, MCP schema/argument parity, malformed/unknown inputs, and existing 17-test baseline; deliver through protected publication.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
