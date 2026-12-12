"""Local, linked matrices for account allocations and stock industries."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from stock_industry_concentration import BOOKS


_JS = Path(__file__).with_suffix(".js").read_text(encoding="utf-8")
_CSS = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")

_METRICS = {
    "comprehensive_income_mtd_current": "综合收益额",
    "comprehensive_return_mtd": "综合收益率",
    "full_market_value_current": "时点市值",
    "full_market_value_delta": "市值变化",
    "finance_income_mtd_current": "财务收益额",
    "avg_capital_mtd_current": "资金占用",
}
_INCOME = "comprehensive_income_mtd_current"
_RETURN = "comprehensive_return_mtd"
_DELTA = "full_market_value_delta"


def _mount(**kwargs):
    # Streamlit's component registry belongs to the active runtime.
    matrix = st.components.v2.component(
        "portfolio_review_matrix", html='<div class="matrix"></div>', js=_JS, css=_CSS,
    )
    return matrix(**kwargs)


def _numbers(row) -> list[float | None]:
    return [float(x) if pd.notna(x) and np.isfinite(x) else None for x in row]


def account_matrix_data(
    summary: pd.DataFrame, account: str | None, period: str, funding_classes: set[str],
) -> dict:
    """Preserve real zeroes, missing intersections and baseline-only positions."""
    if account is not None:
        summary = summary.loc[summary["account_bucket"].eq(account)]
    fields = ["asset_class", "account_bucket"]
    positions = summary.set_index(fields)
    values = positions.reindex(columns=list(_METRICS)).apply(pd.to_numeric, errors="coerce")
    values = values.where(np.isfinite(values))
    prior_only = positions.get("record_count_current", pd.Series(1, index=values.index)).eq(0)
    values.loc[prior_only, values.columns != _DELTA] = np.nan

    def order(dimension):
        totals = values[_INCOME].groupby(level=dimension).sum(min_count=1)
        return totals.abs().sort_values(ascending=False, kind="stable").index.tolist()

    classes, accounts = map(order, fields)
    # Rate intensity is downweighted for small amounts just as in the original
    # two heatmaps. The same scale on the full universe keeps colours stable
    # when the user expands beyond the first 12 rows / 10 accounts.
    ranked = values.mask(values.eq(0))
    ranked.loc[ranked.index.get_level_values("asset_class").isin(funding_classes)] = np.nan
    scores = ranked.abs().rank(pct=True) * np.sign(ranked)
    scores[_RETURN] *= np.sqrt(scores[_INCOME].abs())
    cells = {
        key: {"v": _numbers(row), "score": _numbers(score), "prior": bool(prior)}
        for key, row, score, prior in zip(values.index, values.to_numpy(), scores.to_numpy(), prior_only)
    }
    return {
        "kind": "single" if account is not None else "accounts",
        "period": period,
        "columns": accounts,
        "metrics": list(_METRICS.values()),
        "rows": [
            {
                "name": item, "funding": item in funding_classes,
                "cells": [cells.get((item, name)) for name in accounts],
            }
            for item in classes
        ],
    }


def industry_matrix_data(dist: pd.DataFrame, selected: str, ratio: bool) -> dict:
    """Stacked segments use the selected universe. Each heat column uses its own book."""
    present = set(dist["portfolio"])
    books = [book for book in BOOKS if book in present]
    totals = dist.groupby("industry")["market_value"].sum().sort_values(ascending=False)
    columns = ["market_value", "selected_share", "company_share", "portfolio_share"]
    cells = {
        (industry, book): _numbers(values)
        for industry, book, *values in dist[["industry", "portfolio", *columns]].itertuples(index=False, name=None)
    }
    colors = dict(zip(BOOKS, ["#3869CF", "#BF8429", "#008D85", "#657B98"]))
    return {
        "kind": "industry",
        "columns": books,
        "colors": [colors[name] for name in books],
        "ratio": ratio,
        "selected": selected,
        "rows": [
            {"name": name, "total": float(value), "cells": [cells.get((name, book)) for book in books]}
            for name, value in totals.items()
        ],
    }


def render_account_matrix(summary, account, period, funding_classes):
    payload = account_matrix_data(summary, account, period, funding_classes)
    if not payload["rows"]:
        st.info("当前范围没有可展示的投资品种。")
        return
    _mount(data=payload, key="account-class-matrix")


def render_industry_matrix(dist, selected, ratio, detail_key):
    key = "industry-concentration-matrix"
    payload = industry_matrix_data(dist, selected, ratio)

    def select_industry():
        selection = st.session_state.get(key, {}).get("industry")
        clicked = selection.get("name") if isinstance(selection, dict) else None
        if isinstance(clicked, str) and clicked in dist["industry"].values:
            st.session_state[detail_key] = clicked

    _mount(data=payload, key=key, on_industry_change=select_industry)
