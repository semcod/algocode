# Algocode Error Catalog

Consumer-facing index of validation errors and exceptions raised by `semcod/algocode` under `src/algocode/`.

`algocode` does not currently emit custom string error codes; all boundary validation and CLI/MCP/ApiFit failures raise Python `ValueError` with explicit diagnostic messages.

## Validation Errors by Module

| Module | Source | Condition |
|---|---|---|
| `apifit_registry` | [`src/algocode/apifit_registry.py:354-395`](../src/algocode/apifit_registry.py#L354) | Empty, compound, negative/mutating, unknown, or ambiguous natural-language command |
| `apifit_registry` | [`src/algocode/apifit_registry.py:411-420`](../src/algocode/apifit_registry.py#L411) | Symlink traversal/target or path escaping the configured scope root |
| `apifit_registry` | [`src/algocode/apifit_registry.py:433-469`](../src/algocode/apifit_registry.py#L433) | Invalid integer/range, non-string argument, `..` traversal, or unsafe Git reference |
| `apifit_registry` | [`src/algocode/apifit_registry.py:484-496`](../src/algocode/apifit_registry.py#L484) | Non-dict arguments, unsupported parameter, or missing required parameter |
| `apifit_registry` | [`src/algocode/apifit_registry.py:514-575`](../src/algocode/apifit_registry.py#L514) | Invalid `DSLCommand`, syntax error, missing `entity.operation`, positional token, bad key, or duplicate parameter |
| `apifit_registry` | [`src/algocode/apifit_registry.py:643`](../src/algocode/apifit_registry.py#L643) | Conflicting ApiFit command |
| `cli` | [`src/algocode/cli.py:28`](../src/algocode/cli.py#L28) | Both positional argument and explicit flag supplied |
| `cli` | [`src/algocode/cli.py:175-189`](../src/algocode/cli.py#L175) | Missing prompt/`--dsl` for `preview`, or both positional prompt and `--dsl` supplied |
| `models` | [`src/algocode/models.py:42`](../src/algocode/models.py#L42) | Empty DSL string |
| `nl_dsl_llm` | [`src/algocode/nl_dsl_llm.py:271`](../src/algocode/nl_dsl_llm.py#L271) | Invalid `min_lines` (expected integer) |
| `nl_dsl_llm` | [`src/algocode/nl_dsl_llm.py:382-432`](../src/algocode/nl_dsl_llm.py#L382) | Empty request or untranslatable query for known DSL commands |
| `nl_dsl_llm` | [`src/algocode/nl_dsl_llm.py:521-588`](../src/algocode/nl_dsl_llm.py#L521) | Non-object MCP arguments, unsupported/missing tool args, wrong type, or unknown MCP tool |

## See Also

- Documentation index: [`docs/README.md`](../docs/README.md)
- Release configuration: [`goal.yaml`](../goal.yaml)
