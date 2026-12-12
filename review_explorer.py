"""Prepare small, exact chart snapshots. Interaction stays local to the browser."""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import streamlit as st


def _source(extension: str) -> str:
    return Path(__file__).with_suffix(extension).read_text(encoding="utf-8")


_CSS = _source(".css")
_JS = _source(".js")


# Only send the aggregated metrics which are shown by this chart.
MV = "full_market_value_current"
INC = "comprehensive_income_mtd_current"
RET = "comprehensive_return_mtd"
FIN = "finance_return_mtd"
CAP = "avg_capital_mtd_current"
CHANGE = "full_market_value_delta"
NET = "net_full_market_value_delta"
PNL = "comprehensive_income_period"
DUR = "weighted_duration"
COVER = "duration_coverage_ratio"
COST = "cost_basis_period"
ACTUAL = "actual_ytd_income"
ANNUAL = "actual_annualized_comprehensive_return"
METRICS = {
    MV: ("时点市值", "亿"), INC: ("综合收益", "亿"), RET: ("综合收益率", "%"),
    FIN: ("财务收益率", "%"), CAP: ("平均占用", "亿"),
    "finance_income_mtd_current": ("财务收益", "亿"), CHANGE: ("市值变化", "亿"),
    NET: ("净规模变化", "亿"), PNL: ("期间盈亏", "亿"), COST: ("估算成本", "亿"),
    "market_value_share": ("持仓占比", "%"), "profit_amount_period": ("盈利额", "亿"),
    "loss_amount_period": ("亏损额", "亿"), "stock_count": ("股票数", "只"),
    DUR: ("加权久期", "年"), COVER: ("市值覆盖率", "%"),
    "duration_market_value": ("有效市值", "亿"), "duration_asset_count": ("有效资产", "项"),
    "planned_income": ("年度计划", "亿"), ACTUAL: ("实际收益", "亿"),
    "income_gap": ("超额 / 缺口", "亿"), "income_completion_rate": ("收益完成率", "%"),
    ANNUAL: ("年化收益率", "%"), "target_return_low": ("目标下限", "%"),
    "target_return_high": ("目标上限", "%"), "target_return_mid": ("目标中枢", "%"),
    "actual_ytd_comprehensive_return": ("年内收益率", "%"),
    "plan_balance": ("计划余额", "亿"), "allocation_gap": ("配置差额", "亿"),
}


def _numeric(value):
    if pd.isna(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def build_chart_data(
    frame, *, title, label, x, y, size=MV, color=INC, extras=(), group=None,
    mode="scatter", refs=None, markers=None, ranges=None, neutral=(), labels=None,
    order=None, note=None,
):
    """Keep missing observations separate from zero, including labels with no valid ratio."""
    refs, markers, ranges = refs or {}, markers or {}, ranges or {}
    keys = list(dict.fromkeys([
        x, y, size, color, *extras, *markers.values(), *(k for pair in ranges.values() for k in pair),
    ]))
    metrics = {
        key: {"label": (labels or {}).get(key, METRICS[key][0]), "unit": METRICS[key][1]}
        for key in keys if key in frame
    }
    ordered = frame
    if order:
        positions = {entry: i for i, entry in enumerate(order)}
        ordered = frame.sort_values(label, key=lambda s: s.map(positions), kind="stable")
    rows = []
    for row in ordered.to_dict("records"):
        rows.append({
            "name": str(row[label]),
            "group": str(row[group]) if group and pd.notna(row.get(group)) else "",
            "neutral": row.get("asset_class") in neutral,
            "note": str(row[note]) if note and pd.notna(row.get(note)) else "",
            "v": {key: _numeric(row[key]) for key in metrics},
        })
    return dict(title=title, rows=rows, x=x, y=y, size=size, color=color, metrics=metrics, mode=mode,
                refs=refs, markers=markers, ranges=ranges)


def show_chart(frame, key, **kwargs):
    if frame.empty:
        st.info("当前范围暂无可展示的记录。")
        return
    chart = st.components.v2.component(
        "portfolio_explorer",
        html='<section class="explorer" aria-label="组合交互分析"></section>',
        css=_CSS, js=_JS,
    )
    chart(data=build_chart_data(frame, **kwargs), key=f"portfolio-view-{key}", width="stretch")


def asset_chart(frame, *, comparison, funding):
    net = "市值变化扣本月收益" if comparison else "净规模变化"
    show_chart(
        frame, "classes", title=f"收益与{net}", label="asset_class_display", x=NET, y=INC,
        extras=(RET, CHANGE, CAP, "finance_income_mtd_current", FIN), group="asset_theme",
        neutral=funding, labels={NET: net},
    )


def performance_chart(frame, kind):
    group, label, title, x = {
        "equity": ("equity_scope", "equity_group_display_label", "股票收益与效率", RET),
        "books": ("strategy_book_scope", "strategy_book_display_label", "策略规模与收益率", MV),
        "mandate": (None, "mandate_type", "委受托收益与效率", RET),
    }[kind]
    show_chart(
        frame, kind, title=title, label=label, group=group, x=x, y=RET if kind == "books" else INC,
        extras=(INC, CAP, "finance_income_mtd_current", FIN),
    )


def account_chart(frame, order, refs):
    show_chart(
        frame, "accounts", title="账户双收益率", label="account_bucket", x=RET, y=FIN, color=RET,
        extras=(INC, "finance_income_mtd_current", CAP, CHANGE), refs=refs, order=order,
    )


def duration_chart(frame, order):
    valid = frame.dropna(subset=[DUR])
    if valid.empty:
        st.info("当前账户暂无可展示的有效久期。")
        return
    capital = valid["duration_market_value"]
    refs = {}
    if capital.sum() > 0:
        refs[DUR] = dict(label="组合久期", value=float((valid[DUR] * capital).sum() / capital.sum()))
    show_chart(
        valid, "duration", title="久期与覆盖率", label="account_bucket", x=DUR, y=COVER, color=DUR,
        size="duration_market_value", extras=(MV, "duration_asset_count"), refs=refs, order=order,
    )


def stock_chart(frame, industry=False):
    show_chart(
        frame, "industries" if industry else "stocks",
        title="行业市值与盈亏" if industry else "持仓成本与盈亏",
        label="industry" if industry else "stock_label", x=MV, y=PNL, color=PNL,
        mode="lanes", markers={MV: COST}, extras=("market_value_share", COST, "profit_amount_period",
                                                   "loss_amount_period", "stock_count"),
    )


def plan_chart(frame):
    show_chart(
        frame, "plan", title="计划与实绩", label="plan_asset", x=ACTUAL, y=ANNUAL, color="income_gap",
        mode="lanes", markers={ACTUAL: "planned_income", ANNUAL: "target_return_mid"},
        ranges={ANNUAL: ("target_return_low", "target_return_high")},
        extras=("planned_income", "income_completion_rate", "actual_ytd_comprehensive_return",
                "plan_balance", "allocation_gap", CAP), note="mapped_asset_classes",
    )
