"""Compact portfolio and contribution comparisons for the review landing page."""
from __future__ import annotations

from html import escape

import numpy as np
import pandas as pd

from review_navigation import YEAR_TO_DATE_MODE


RANK_MODES = ("综合收益", "财务收益", "市值变化", "时点市值")
PERIODS = {"ytd": "年初以来", "mtd": "本月累计"}
INCOME_FAMILIES = {"综合收益": "comprehensive", "财务收益": "finance"}
LIMIT = 10


def _num(value, *, signed=False, rate=False) -> str:
    if pd.isna(value) or not np.isfinite(value):
        return "—"
    if abs(value) < 1e-9:
        value = 0
    sign = "+" if signed and value > 0 else ""
    if rate:
        if 0 < abs(value) < .00005:
            if abs(value) < .0000005:
                return f"{value * 10000:.2g}bp"
            return f"{value * 10000:.2f}bp"
        return f"{value:.2%}"
    if 0 < abs(value) < .005:
        if abs(value) < .0000005:
            return f"{sign}{value * 100000000:.2f}元"
        return f"{sign}{value * 10000:.2f}万"
    return f"{sign}{value:,.2f}"


def _tone(value) -> str:
    return "loss" if pd.notna(value) and value < -1e-9 else ""


def _rate(income, capital, threshold):
    return income / capital if pd.notna(capital) and capital > threshold else np.nan


def portfolio_periods(rows: pd.DataFrame, threshold: float) -> dict[str, dict]:
    # The normal comparison view repurposes the MTD columns in YTD mode.
    # Both periods must come directly from the same current snapshot.
    periods = {}
    for period in PERIODS:
        capital = rows[f"avg_capital_{period}"].sum(min_count=1)
        comp = rows[f"comprehensive_income_{period}"].sum(min_count=1)
        fin = rows[f"finance_income_{period}"].sum(min_count=1)
        periods[period] = dict(
            capital=capital, comprehensive=comp, finance=fin, spread=comp - fin,
            comprehensive_rate=_rate(comp, capital, threshold), finance_rate=_rate(fin, capital, threshold),
        )
    return periods


def portfolio_html(rows, mode, baseline, delta, threshold, indicators):
    active = "ytd" if mode == YEAR_TO_DATE_MODE else "mtd"
    cells = []
    for period, row in portfolio_periods(rows, threshold).items():
        values = []
        for key in ("capital", "comprehensive", "comprehensive_rate", "finance", "finance_rate", "spread"):
            value = row[key]
            text = _num(value, rate=key.endswith("_rate"), signed=key == "spread")
            values.append(f'<td class="{_tone(value)}">{text}</td>')
        selected = "active" if period == active else ""
        cells.append(f'<tr class="{selected}"><th scope="row">{PERIODS[period]}</th>{"".join(values)}</tr>')
    mv = rows["full_market_value"].sum(min_count=1)
    strip = "".join(f'<span>{escape(label)}<b>{escape(text)}</b></span>' for label, text in indicators)
    return (
        '<div class="desk"><div class="desk-summary"><div class="desk-value">'
        f'<span>全组合市值 · 亿元</span><b>{_num(mv)}</b>'
        f'<span>较{escape(baseline)} <strong>{_num(delta, signed=True)}</strong></span></div>'
        '<div class="desk-scroll"><table aria-label="全组合收益"><thead><tr>'
        '<th>收益期间</th><th>平均占用</th><th>综合收益</th><th>综合收益率</th>'
        '<th>财务收益</th><th>财务收益率</th><th>综合−财务</th></tr></thead>'
        f'<tbody>{"".join(cells)}</tbody></table></div></div><div class="desk-strip">{strip}</div></div>'
    )


def group_rows(rows, comparison, key, family, threshold):
    """Current holdings and both periods, with exits retained only for the scale comparison."""
    columns = [f"{family}_income_{p}" for p in PERIODS] + [f"avg_capital_{p}" for p in PERIODS]
    amounts = rows.groupby(key, dropna=False)[columns].sum(min_count=1)
    result = comparison[[key, "full_market_value_current", "full_market_value_delta", "record_count_current"]].join(
        amounts, on=key, validate="one_to_one"
    ).rename(columns={key: "label", "full_market_value_current": "full_market_value"})
    for p in PERIODS:
        capital = result[f"avg_capital_{p}"]
        result[f"{family}_return_{p}"] = result[f"{family}_income_{p}"] / capital.where(capital > threshold)
    return result


def ranked_rows(frame, metric, show_all):
    if "record_count_current" in frame and metric != "full_market_value_delta":
        frame = frame.loc[frame["record_count_current"] > 0]
    ordered = frame.sort_values(metric, ascending=False, kind="stable")
    if show_all:
        return ordered
    if metric == "full_market_value":
        return ordered.head(LIMIT)
    gains = ordered[ordered[metric] > 1e-9]
    losses = ordered[ordered[metric] < -1e-9]
    # Show the largest gains and largest losses, without filling either side with zero rows.
    n = max(6, LIMIT - len(losses))
    top = gains.head(n)
    return pd.concat([top, losses.tail(LIMIT - len(top))])


def ranking_html(summary, title, active, rank_mode, show_all, *, managers=False):
    """Render a compact table with data bars proportional to the selected metric."""
    family = INCOME_FAMILIES.get(rank_mode, "comprehensive")
    kind = "财务" if family == "finance" else "综合"
    metric = {"市值变化": "full_market_value_delta", "时点市值": "full_market_value"}.get(
        rank_mode, f"{family}_income_{active}"
    )
    columns = [("full_market_value", "市值")]
    if not managers:
        columns.append(("full_market_value_delta", "市值变化"))
    columns.extend([(f"{family}_income_ytd", f"YTD{kind}"), (f"{family}_income_mtd", f"MTD{kind}")])
    columns.append((f"{family}_return_{active}", f"{active.upper()}收益率"))
    if summary.empty:
        return f'<div class="desk-empty">{escape(title)} · 暂无数据</div>'
    ranked = ranked_rows(summary, metric, show_all)
    if ranked.empty:
        return f'<div class="desk-empty">{escape(title)} · 暂无非零{escape(rank_mode)}</div>'
    headers = "".join(
        f'<th class="{"sorted" if key == metric else ""}">{label}{" ↓" if key == metric else ""}</th>'
        for key, label in columns
    )
    peak = ranked[metric].abs().max()
    trs = []
    last_positive = False
    for record in ranked.to_dict("records"):
        if managers:
            scope = escape(str(record["attribution_scope"]))
            name = escape(str(record["attribution_entity_name"]))
            label = f'<span class="desk-scope">{scope}</span>{name}'
        else:
            name = escape(str(record["label"]))
            label = name if record["record_count_current"] else f'{name} · 仅基准日'
        split = last_positive and record[metric] < -1e-9
        last_positive = record[metric] > 1e-9
        cells = []
        for key, _ in columns:
            value = record[key]
            style = ""
            if key == metric and peak > 0 and pd.notna(value):
                pct = 100 * abs(value) / peak
                style = f' style="background-size:{pct:.2f}% 100%"'
            text = _num(value, signed=key == "full_market_value_delta", rate="_return_" in key)
            cells.append(f'<td class="{_tone(value)}"{style}>{text}</td>')
        trs.append(
            f'<tr class="{"split" if split else ""}"><th scope="row" title="{name}">{label}</th>'
            f'{"".join(cells)}</tr>'
        )
    return (
        '<div class="desk-scroll"><table class="desk-rank">'
        f'<thead><tr><th>{escape(title)}</th>{headers}</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody></table></div>'
    )


def pair_html(left, right):
    return f'<div class="desk"><div class="desk-pair">{left}{right}</div></div>'
