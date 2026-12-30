# Verification: ticket-007

- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -o addopts="" tests/test_dockuri_manifest.py`: `2 passed in 0.16s` (zero skips, recursive `_assert_closed_schema` over all 6 operations, exact-key/field assertions for `registry`, `OperationSpec`, `DSLCommand`, and MCP tools).
- CoTutorial `29eb3cb` `_classify_output_schema` over `src/dockuri.json`: `TOTAL: 6 NON_CLOSED: []`.
- `PYTHONDONTWRITEBYTECODE=1 ruff check tests/test_dockuri_manifest.py`: `All checks passed!`.
- `PYTHONDONTWRITEBYTECODE=1 ./project/governance-check.sh`: `GOV-PASS: passed (0 errors, 0 warnings)`.
- Secret/host-path leak scan: `LEAK_HITS: []`; zero edits to `src/algocode/**`; `grants_execution_authority: false`.
