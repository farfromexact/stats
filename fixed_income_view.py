"""Company-wide fixed-income review for the main portfolio page."""
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import fixed_income as fi
import portfolio_theme as theme
from portfolio_data import SNAPSHOT_STATUS_INTERIM, snapshot_display_label
from portfolio_ui import render_detail, review_fragment


STYLES = Path(__file__).with_name("fixed_income.css")
COLORS = dict(zip(fi.GROUPS, (theme.BLUE, "#22877D", "#D49844", theme.SERIES[1])))
VIEWS = {
    "品种结构": ("product", "detail", fi.PRODUCT_GROUP),
    "管理策略": ("strategy", "strategy_detail", fi.STRATEGIES),
    "资金账户": ("account", "account_detail", fi.ACCOUNTS),
    "直债久期": ("band", "product", fi.BANDS),
}
REPORT_LABELS = {
    "balance": "余额", "average": "平均余额", "finance_ytd": "年内财务收益",
    "income_ytd": "年内综合收益", "finance_rate": "年化财务收益率", "income_rate": "年化综合收益率",
}


def _amount(value, signed=False):
    if pd.isna(value):
        return "—"
    if abs(value) < 1e-7:
        return "0.00"
    if abs(value) < .005:
        return f"{value:+.2g}" if signed else f"{value:.2g}"
    return f"{value:+,.2f}" if signed else f"{value:,.2f}"


def _rate(value):
    return "—" if pd.isna(value) else f"{value:.2%}"


def _return(value, formatter=_amount):
    tone = theme.return_tone(value) if pd.notna(value) and abs(value) >= 1e-7 else ""
    return f'<span class="fi-{tone}">{formatter(value)}</span>'


def _weight(value, total, color=theme.BLUE):
    if not total > 0 or pd.isna(value):
        return "<span>—</span>"
    share = value / total
    return (f'<span class="fi-share"><i><i style="width:{min(1, max(0, share)):.5%};'
            f'background:{color}"></i></i>{share:.1%}</span>')


def _overview(rows, date, period, change, interim):
    total = fi.summary(rows, date).loc["合计"]
    bonds = fi.duration_summary(rows, "total")
    duration = coverage = "—"
    if not bonds.empty:
        duration = _amount(bonds.loc["合计", "duration"])
        coverage = _rate(bonds.loc["合计", "coverage"])
    rate = "年化暂估" if interim else "年化收益率"
    suffix = "ytd" if period == "年内" else "mtd"
    metrics = [
        ("固收余额", _amount(total.balance), change, _amount(total.delta, True)),
        (period + "财务收益", _return(total["finance_" + suffix]), rate, _return(total.finance_rate, _rate)),
        (period + "综合收益", _return(total["income_" + suffix]), rate, _return(total.income_rate, _rate)),
        ("直接持债加权久期（年）", duration, "市值覆盖", coverage),
    ]
    stats = "".join(
        f'<div>{name}<strong>{value}</strong>{label} <b>{note}</b></div>'
        for name, value, label, note in metrics
    )
    balances = fi.summary(rows, date, "group").balance.reindex(fi.GROUPS, fill_value=0)
    bars, labels = [], []
    for group, value in balances.items():
        color = COLORS[group]
        share = f"{value/total.balance:.1%}" if total.balance > 0 else "—"
        if value > 0 and balances.ge(0).all():
            bars.append(f'<i style="flex:{value};background:{color}"></i>')
        labels.append(
            f'<div><i class="fi-dot" style="background:{color}"></i>{group}'
            f'<div><b>{_amount(value)}</b> {share}</div></div>'
        )
    return (f'<section class="fi-overview"><div class="fi-kpis">{stats}</div>'
            f'<div class="fi-stack">{"".join(bars)}</div><div class="fi-legend">{"".join(labels)}</div></section>')


def _row(label, cells, *, kind="", color="", children=""):
    dot = f'<i class="fi-dot" style="background:{color}"></i>' if color else ""
    text = f'<span class="fi-name">{dot}{escape(str(label))}</span>{cells}'
    if not children:
        return f'<div class="fi-line {kind}">{text}</div>'
    opened = " open" if label == "政府债" else ""
    return f'<details{opened}><summary class="fi-line">{text}</summary>{children}</details>'


def _table(headers, lines):
    heading = _row(headers[0], "".join(f"<span>{h}</span>" for h in headers[1:]), kind="fi-head")
    return f'<section class="fi-scroll"><div class="fi-table">{heading}{"".join(lines)}</div></section>'


def _breakdown(rows, date, view, scope, period, change, rates):
    field, detail, order = VIEWS[view]
    main = fi.summary(rows, date, field)
    sub = fi.summary(rows, date, [field, detail])
    total = fi.summary(rows, date).loc["合计"]
    suffix = "ytd" if period == "年内" else "mtd"
    cols = ("年化财务", "年化综合", "差额 (bp)") if rates else (
        period + "财务", period + "综合", "综合−财务")
    headers = ({"product": "品种", "strategy": "策略 / 机构", "account": "资金账户"}[field],
               "余额", "范围内占比", change, *cols)

    def cells(row, color=""):
        values = (f'<b>{_amount(row.balance)}</b>{_weight(row.balance, total.balance, color or theme.BLUE)}'
                  f'<span>{_amount(row.delta, True)}</span>')
        if rates:
            return (values + _return(row.finance_rate, _rate) + _return(row.income_rate, _rate)
                    + _return((row.income_rate - row.finance_rate) * 10000))
        fin, inc = row["finance_" + suffix], row["income_" + suffix]
        return values + _return(fin) + _return(inc) + _return(inc - fin)

    lines = []
    for name in dict.fromkeys([*order, *main.index]):
        if name not in main.index:
            continue
        color = COLORS[fi.PRODUCT_GROUP[name]] if field == "product" else ""
        parts = sub.loc[name].sort_values("balance", ascending=False)
        label = scope if field == "product" and scope in ("国债", "地方政府债") else name
        children = ""
        if len(parts) > 1 or (parts.index[0] != label and parts.index[0] not in fi.GROUPS):
            children = "".join(
                _row(child, cells(row, COLORS.get(child, color)), kind="fi-child")
                for child, row in parts.iterrows()
            )
        lines.append(_row(label, cells(main.loc[name], color), color=color, children=children))
    if len(main) > 1:
        lines.append(_row("合计", cells(total), kind="fi-total"))
    return _table(headers, lines)


def _duration(rows, change):
    main = fi.duration_summary(rows)
    if main.empty:
        return ""
    sub = fi.duration_summary(rows, ["band", "product"])
    total = fi.duration_summary(rows, "total").loc["合计"]
    long = main.loc[main.index.isin(fi.BANDS[4:6])]
    share = _rate(long.positive.sum() / total.positive) if total.positive > 0 else "—"
    contribution = _rate(long.weighted.sum() / total.weighted) if total.weighted > 0 else "—"
    stats = (f'<div class="fi-risk"><span>加权久期 <b>{_amount(total.duration)} 年</b></span>'
             f'<span>覆盖率 <b>{_rate(total.coverage)}</b></span>'
             f'<span>久期超过 15 年的市值占比 <b>{share}</b></span>'
             f'<span>对久期的贡献占比 <b>{contribution}</b></span></div>')

    def cells(row):
        first = (f'<b>{_amount(row.positive)}</b>{_weight(row.positive, total.positive)}'
                 f'<span>{_amount(row.delta, True)}</span>')
        if not row.eligible > 0:
            return first + "<span>—</span>" * 3
        return (first + f'<span>{_amount(row.duration)}</span><span>{_amount(row.contribution)}</span>'
                + _weight(row.weighted, total.weighted, COLORS[fi.FUNDS]))

    lines = []
    for band in fi.BANDS:
        if band not in main.index:
            continue
        parts = sub.loc[band].sort_values("positive", ascending=False)
        children = "".join(_row(p, cells(row), kind="fi-child") for p, row in parts.iterrows())
        lines.append(_row(band, cells(main.loc[band]), children=children if len(parts) > 1 else ""))
    lines.append(_row("合计", cells(total), kind="fi-total"))
    return stats + _table(("久期区间", "正市值", "市值占比", change, "加权久期 (年)", "久期贡献 (年)", "贡献占比"), lines)


def _audit(rows, date, differences):
    st.caption(f"{date} · 全部固收 · 直接持债和债券类基金及产品合并为总表的债券类。")
    blocks = fi.summary(rows, date, "report_class").reindex(["存款类", "债券类", "非标类"])
    table = pd.concat([blocks, fi.summary(rows, date)])[list(REPORT_LABELS)]
    table = table.rename(columns=REPORT_LABELS).rename_axis("总表分类").reset_index()
    fmt = {REPORT_LABELS[k]: "{:.2%}" for k in ("finance_rate", "income_rate")}
    st.dataframe(table.style.format(fmt, precision=4, thousands=",", na_rep="—"), **theme.TABLE_OPTIONS)
    st.caption("银行存款与同业存单归存款类。货币类产品归债券类，持有型不动产 ABS 归非标类。"
               "不含活期存款、货币类基金、回购、单一计划及其底层、资管公司产品底层、资管自营及华泰财险委托。")
    month = pd.Timestamp(date).month
    st.caption(f"年化收益率按年内累计收益除以平均余额，再乘以 12/{month}。"
               f"平均余额取上年末和本年各月末共 {month+1} 个时点的算术平均。临时快照只替代当月末。"
               "缺少历史时点或平均余额低于 0.005 亿元时显示 —。")
    if differences is not None:
        match = differences.abs().lt(1e-8)
        count = int(match.sum().sum())
        message = f"2026 年 11 月总表核对 · {count}/{match.size} 项一致"
        if count == match.size:
            st.success(message + "。已核对 11 个品种和 3 个小计的余额、两种年内收益额和年化收益率。")
        else:
            st.warning(message + "。以下为快照计算值减总表值，缺数显示 —。")
            delta = differences.loc[~match.all(axis=1)].rename(columns=REPORT_LABELS)
            st.dataframe(delta.rename_axis("分类 / 品种").reset_index().style.format(precision=8),
                         **theme.TABLE_OPTIONS)


def _remember_scope():
    # Overriding a non-bond scope for the duration view is not a user selection.
    st.session_state["fi-selected"] = st.session_state["fi-scope"]


@review_fragment
def _panel(rows, date, mode, prior, status, differences):
    interim = status == SNAPSHOT_STATUS_INTERIM
    period = "年内" if mode == "年初以来" else "本月"
    change = "较对比日" if mode == "时点对比" else "较上月末"
    caption = f"{snapshot_display_label(date, status)}　·　全账户　·　亿元　·　按 2026 年 11 月总表分类"
    if mode == "时点对比":
        caption += f"　·　对比日 {prior}"
    if interim:
        caption += "　·　当日余额暂代月末，年化收益率为暂估值"
    st.caption(caption)
    st.html(f'<style>{STYLES.read_text(encoding="utf-8")}</style>' + _overview(rows, date, period, change, interim))
    if rows.average.isna().all():
        st.caption("缺少上年末或本年正式月末快照，暂不展示年化收益率。")
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="fi-tools"):
        view = st.radio("固收拆分维度", list(VIEWS), horizontal=True, label_visibility="collapsed", key="fi-view")
        duration = view == "直债久期"
        options = fi.scopes(rows, duration)
        if options:
            selected = st.session_state.get("fi-selected", fi.ALL)
            target = selected if selected in options else options[0]
            if st.session_state.get("fi-scope") != target:
                st.session_state["fi-scope"] = target
            scope = st.selectbox("固收明细范围", options, key="fi-scope", width=176,
                                 label_visibility="collapsed", on_change=_remember_scope)
        rates = False
        if not duration:
            rates = st.radio("固收收益指标", ["收益额", "年化率"], horizontal=True,
                             key="fi-metric", label_visibility="collapsed",
                             index=st.session_state.get("fi-rate-index", 0)) == "年化率"
            st.session_state["fi-rate-index"] = int(rates)
    if not options:
        st.info("所选时点没有直接持债记录。")
    else:
        selection = fi.scoped(rows, scope)
        if duration:
            body = _duration(selection, change)
            if body:
                st.html(body)
                st.caption("仅统计直接持债的正全价市值。久期按有效久期对应的市值加权，缺失及非正久期单列。区间含上限。")
            else:
                st.info("所选范围内没有正市值债券。")
        else:
            st.html(_breakdown(selection, date, view, scope, period, change, rates))
            note = {
                "品种结构": "同业存单归存款类，持有型不动产 ABS 归非标类。",
                "管理策略": "委内含非标，复合策略优先归配置或交易。委外按受托机构拆分。",
                "资金账户": "分红、万能、永续债和资本补充债按账户组合并。",
            }[view]
            st.caption(note + ("年化率均按年内收益计算，差额为综合减财务，单位为基点。" if rates else
                               "余额变化含估值变动。零余额项目保留收益。"))
    render_detail("固收统计范围与总表核对", lambda: _audit(rows, date, differences), key="detail-fixed-income")


def render_fixed_income(data, date, mode, prior):
    opening = f"{int(date[:4]) - 1}-12-31"
    dates = data.snapshot_date
    rows = fi.report_rows(data.loc[dates.between(opening, date) | dates.eq(prior)])
    current = rows.loc[rows.snapshot_date.eq(date)]
    if current.empty:
        st.info("当前时点未提供固收记录。")
        return
    period = fi.period_rows(rows, date, prior)
    check = None
    if opening < fi.CONTROL_DATE <= date and fi.CONTROLS.is_file():
        check = fi.report_check(rows)
    _panel(period, date, mode, prior, current.snapshot_status.iloc[0], check)
