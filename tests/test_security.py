"""AST-based static security checks for src/ (quote-only OpenD usage, no trade APIs)."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

ALLOWED_FUTU_MODULE = "src/gex_heatmap/fetch/opend.py"

FORBIDDEN_TRADE_IDENTIFIERS = frozenset(
    {
        # Unlock / order execution
        "unlock_trade",
        "place_order",
        "place_combo_order",
        "modify_order",
        "change_order",
        "cancel_order",
        "cancel_all_order",
        # Account & cash flow
        "get_acc_list",
        "accinfo_query",
        "acctradinginfo_query",
        "comboorder_tradinginfo_query",
        "get_margin_ratio",
        "get_acc_cash_flow",
        "get_acc_card_info",
        "on_async_sub_acc_push",
        # Positions
        "position_list_query",
        # Orders & deals
        "order_list_query",
        "history_order_list_query",
        "deal_list_query",
        "history_deal_list_query",
        "order_fee_query",
        # Trade constants / handlers
        "TrdEnv",
        "TrdSide",
        "TrdMarket",
        "ModifyOrderOp",
        "TradeOrderHandlerBase",
        "TradeDealHandlerBase",
    }
)

_TYPE_PARAM_NODES = tuple(
    getattr(ast, name)
    for name in ("TypeVar", "ParamSpec", "TypeVarTuple")
    if hasattr(ast, name)
)


def _is_forbidden_identifier(name: str) -> bool:
    return name in FORBIDDEN_TRADE_IDENTIFIERS or name.endswith("TradeContext")


def _iter_code_identifiers(node: ast.AST):
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.alias):
        yield node.name
        if node.asname:
            yield node.asname
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, ast.keyword) and node.arg is not None:
        yield node.arg
    elif isinstance(node, ast.ExceptHandler) and node.name is not None:
        yield node.name
    elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name is not None:
        yield node.name
    elif isinstance(node, ast.MatchMapping) and node.rest is not None:
        yield node.rest
    elif isinstance(node, ast.MatchClass):
        yield from node.kwd_attrs
    elif isinstance(node, (ast.Global, ast.Nonlocal)):
        yield from node.names
    elif _TYPE_PARAM_NODES and isinstance(node, _TYPE_PARAM_NODES):
        yield node.name


def find_security_violations(source: str, rel_path: str) -> list[str]:
    """Return AST-level security violations for a Python source string."""
    tree = ast.parse(source, filename=rel_path)
    violations: list[str] = []
    norm_path = rel_path.replace("\\", "/")

    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", 0)

        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "futu" or alias.name.startswith("futu."):
                    violations.append(
                        f"{norm_path}:{lineno}: disallowed import {alias.name!r}; "
                        f"only 'from futu import OpenQuoteContext' in {ALLOWED_FUTU_MODULE} is allowed"
                    )

        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level == 0 and (mod == "futu" or mod.startswith("futu.")):
                if mod == "futu.trade" or mod.startswith("futu.trade."):
                    violations.append(
                        f"{norm_path}:{lineno}: disallowed import from {mod!r}"
                    )
                elif norm_path != ALLOWED_FUTU_MODULE:
                    violations.append(
                        f"{norm_path}:{lineno}: futu import is only allowed in {ALLOWED_FUTU_MODULE}"
                    )
                elif mod != "futu" or any(a.name != "OpenQuoteContext" for a in node.names):
                    imported = ", ".join(a.name for a in node.names)
                    violations.append(
                        f"{norm_path}:{lineno}: only 'from futu import OpenQuoteContext' is allowed "
                        f"(got from {mod} import {imported})"
                    )

        for ident in _iter_code_identifiers(node):
            if _is_forbidden_identifier(ident):
                violations.append(
                    f"{norm_path}:{lineno}: forbidden trade identifier {ident!r}"
                )

    return violations


def test_src_has_no_forbidden_trade_apis_or_futu_imports():
    repo_root = Path(__file__).resolve().parents[1]
    src_dir = repo_root / "src"
    py_files = sorted(src_dir.rglob("*.py"))
    assert py_files, "Expected Python files in src/"

    all_violations: list[str] = []
    for py_file in py_files:
        rel_path = py_file.relative_to(repo_root).as_posix()
        source = py_file.read_text(encoding="utf-8")
        all_violations.extend(find_security_violations(source, rel_path))

    assert not all_violations, "Security violations found:\n" + "\n".join(all_violations)


def test_comments_and_docstrings_do_not_trigger_false_positives():
    source = (
        '"""Never call unlock_trade or place_order."""\n'
        "# Never call unlock_trade, OpenHKCCTradeContext, or accinfo_query\n"
        "def safe_helper():\n"
        '    msg = "unlock_trade is forbidden"\n'
        "    return msg\n"
    )
    assert find_security_violations(source, "src/gex_heatmap/example.py") == []


@pytest.mark.parametrize(
    ("source", "rel_path"),
    [
        ("client.unlock_trade('123456')\n", "src/gex_heatmap/fetch/opend.py"),
        ("place_order(price=100)\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.modify_order()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.cancel_order()\n", "src/gex_heatmap/fetch/opend.py"),
        ("from futu import OpenHKCCTradeContext\n", "src/gex_heatmap/fetch/opend.py"),
        ("from futu import OpenSGTradeContext\n", "src/gex_heatmap/fetch/opend.py"),
        ("import futu.trade\n", "src/gex_heatmap/fetch/opend.py"),
        ("from futu.trade.open_trade_context import OpenSecTradeContext\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.accinfo_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.position_list_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.get_acc_list()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.get_acc_cash_flow()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.place_combo_order()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.comboorder_tradinginfo_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.change_order()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.order_list_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.history_order_list_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.deal_list_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("client.history_deal_list_query()\n", "src/gex_heatmap/fetch/opend.py"),
        ("import futu\n", "src/gex_heatmap/fetch/opend.py"),
        ("from futu import OpenQuoteContext\n", "src/gex_heatmap/core/gex.py"),
        ("try:\n    pass\nexcept Exception as unlock_trade:\n    pass\n", "src/gex_heatmap/core/gex.py"),
        ("match obj:\n    case get_acc_cash_flow:\n        pass\n", "src/gex_heatmap/core/gex.py"),
        ("match obj:\n    case [*place_order]:\n        pass\n", "src/gex_heatmap/core/gex.py"),
        ("match obj:\n    case {'a': 1, **position_list_query}:\n        pass\n", "src/gex_heatmap/core/gex.py"),
        ("match obj:\n    case Foo(accinfo_query=1):\n        pass\n", "src/gex_heatmap/core/gex.py"),
        ("def f():\n    global unlock_trade\n", "src/gex_heatmap/core/gex.py"),
    ],
)
def test_ast_catches_forbidden_trade_apis_and_imports(source: str, rel_path: str):
    violations = find_security_violations(source, rel_path)
    assert violations, f"Expected violation for {source!r} in {rel_path}"


def test_ast_allows_open_quote_context_in_opend_module():
    source = "from futu import OpenQuoteContext\n"
    assert find_security_violations(source, ALLOWED_FUTU_MODULE) == []


def test_ast_allows_relative_futu_import():
    source = "from .futu import local_helper\n"
    assert find_security_violations(source, "src/gex_heatmap/core/gex.py") == []
