# Ticket 001: Adopt wellmanifest/new-project v0.20.180 native governance

- **ID**: ticket-001
- **Owner**: agent:antigravity / algocode-adopt-v020180-20261220
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Reconciles local native prerequisite `STARTER-010` for `semcod/algocode` (programme `PLF-012` / `PLF-016` / `semcod/algocode#3`).

Adopt the published immutable `wellmanifest/new-project` `v0.20.180` native
governance baseline (`efcef82f2e32d8347ab738f8706d1364265af3c1`) over the
committed legacy scaffold (`0d643acf0146ffd35c0b6235356165e200dbdbbe`) using
reviewed ignore/prerequisite plans, and bind `pyproject.toml`
(`[tool.wellmanifest]` and `[tool.pytest.ini_options] addopts`).

## Acceptance criteria

- [x] AC-01: Install published `wellmanifest/new-project` `0.20.180` baseline
  without mutating unrelated product source or tests.
- [ ] AC-02: Pass `./project/governance-check.sh`, worktree overlap guard,
  agent-host/required-checks gates, and existing 17 baseline `pytest` tests,
  then open PR against `main`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
