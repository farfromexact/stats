"""Company-wide equity and property review, separate from listed stock mandates."""
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

import equity_property as ep
import portfolio_theme as theme
from portfolio_data import SNAPSHOT_STATUS_INTERIM, snapshot_display_label
from portfolio_ui import render_detail, review_fragment


STYLES = Path(__file__).with_name("equity_property.css")
VIEWS = ("品种", "账户", "余额前五", "收益前五", "历史趋势")
COLORS = {
    "股权基金": theme.BLUE, "未上市企业股权": "#809fbe", "股权计划": "#b4833d",
    "不动产基金": theme.SERIES[1], "不动产直投": "#9b90bc", "公募REITS": "#bf7e42",
    "传统": theme.NAVY, "分红一": "#6799c0", "自有": "#b4833d", "新分红三": theme.SERIES[1],
}


def _amount(value, signed=False):
    if pd.isna(value):
        return "—"
    if 0 < abs(value) < .005:
        return f"{value:+.1g}" if signed else f"{value:.1g}"
    return f"{value:+,.2f}" if signed and value else f"{value:,.2f}"


def _income(value):
    return f'<b class="ep-{theme.return_tone(value)}">{_amount(value, True)}</b>'


def _rate(value):
    text = "—" if pd.isna(value) else f"{value:.2%}"
    return f'<b class="ep-{theme.return_tone(value)}">{text}</b>'


def _breakdown(rows, group, view, period):
    by_product = view == "品种"
    field = "asset_class" if by_product else "account_bucket"
    parts = rows.groupby(field)[["full_market_value", "income"]].sum()
    if by_product:
        parts = parts.reindex([name for name in ep.PRODUCTS[group] if name in parts.index])
    else:
        parts = parts.sort_values("full_market_value", ascending=False)
    total = parts.full_market_value.sum()
    show_bar = total > 0 and parts.full_market_value.ge(0).all()
    bars, lines = [], []
    for i, (item, value, income) in enumerate(parts.itertuples()):
        label = escape(ep.LABELS.get(item, item))
        color = COLORS.get(item, theme.SERIES[i % len(theme.SERIES)])
        share = f"{value / total:.1%}" if total > 0 else "—"
        if show_bar:
            bars.append(f'<i style="width:{value / total:.6%};background:{color}" title="{label} {share}"></i>')
        lines.append(
            f'<div class="ep-row"><span><i style="background:{color}"></i>{label}</span>'
            f'<b>{_amount(value)}</b><span>{share}</span>{_income(income)}</div>'
        )
    bar = '<div class="ep-bar">' + "".join(bars) + '</div>' if bars else ""
    return (
        bar + f'<div class="ep-row ep-key"><span>{"投资品种" if by_product else "账户"}</span>'
        f'<span>余额</span><span>占比</span><span>{period}综合收益</span></div>' + "".join(lines)
    )


def _leaders(assets, view, period):
    earnings = view == "收益前五"
    top = ep.ranking(assets, earnings)
    if top.empty:
        return '<div class="ep-note">本期没有非零综合收益。</div>' if earnings else (
            '<div class="ep-note">当前没有正余额资产。</div>'
        )
    lines = [
        f'<div class="ep-row ep-rank ep-key"><span>资产名称</span>'
        f'<span>余额</span><span>{period}综合收益</span></div>'
    ]
    for row in top.itertuples():
        lines.append(
            f'<div class="ep-row ep-rank"><span>{escape(row.asset_name)}</span>'
            f'<b>{_amount(row.full_market_value)}</b>{_income(row.income)}</div>'
        )
    if not earnings:
        total = assets.full_market_value.sum()
        if total > 0:
            lines.append(f'<div class="ep-note">以上资产占本类余额 {top.full_market_value.sum()/total:.1%}</div>')
    return "".join(lines)


def _equity_focus(assets, period):
    total = assets.income.sum()
    if assets.income.abs().sum() == 0:
        return '<div class="ep-focus">本期股权项目均无综合收益。</div>'
    loss = total < 0
    item = assets.loc[assets.income.idxmin() if loss else assets.income.idxmax()]
    name = item.asset_name.partition("（即")[0]
    share = f'<span>占股权净{"亏损" if loss else "收益"} <b>{item.income/total:.1%}</b></span>' if total else ""
    return (
        f'<div class="ep-focus"><div><strong title="{escape(item.asset_name)}">'
        f'{"亏损最大" if loss else "收益最高"} · {escape(name)}</strong>'
        f'<span>余额 {_amount(item.full_market_value)}</span></div>'
        f'<div><span>{period}综合收益 {_income(item.income)}</span>{share}</div></div>'
    )


def _property_focus(rows):
    direct = ep.direct_property(rows)
    if direct.empty:
        return '<div class="ep-focus">当前时点未提供不动产直投记录。</div>'
    parts = "".join(
        f'<span>{name} <b>{_amount(direct[name])}</b></span>'
        for name in ("物权", "其他应收款", "贷款", "其他直投") if name in direct
    )
    return (
        f'<div class="ep-focus"><div><strong>不动产直投</strong><span>余额 {_amount(direct.sum())}</span></div>'
        f'<div>{parts}</div></div>'
    )


def _card(rows, group, view, period, changes, rates):
    if rows.empty:
        return f'<article><strong>{group}</strong><div class="ep-note">当前时点未提供该类记录。</div></article>'
    assets = ep.positions(rows)
    change_text = "".join(f'<span>{label} {_amount(delta, True)}</span>' for label, delta in changes)
    body = ""
    if view in ("品种", "账户"):
        body = _breakdown(rows, group, view, period)
    elif view in ("余额前五", "收益前五"):
        body = _leaders(assets, view, period)
    focus = _equity_focus(assets, period) if group == "股权" else _property_focus(rows)
    return f"""
    <article>
        <div class="ep-head"><strong>{group}</strong><div>{change_text}</div></div>
        <div class="ep-values">
            <div>时点余额<b>{_amount(rows.full_market_value.sum())}</b></div>
            <div>{period}财务收益{_income(rows.finance.sum())}</div>
            <div>{period}综合收益{_income(rows.income.sum())}</div>
        </div>
        <div class="ep-rates">
            <div>平均余额<b>{_amount(rates.average_balance)}</b></div>
            <div>年化财务收益率{_rate(rates.finance_rate)}</div>
            <div>年化综合收益率{_rate(rates.income_rate)}</div>
        </div>
        {body}
        <div class="ep-bottom">{focus}</div>
    </article>"""


def _trend(series, group):
    # The bars are single-month results, never differences between successive YTDs.
    interim = series.snapshot_status.eq(SNAPSHOT_STATUS_INTERIM)
    dates = series.snapshot_date
    labels = [d[:7] if not temp else d + " 临时" for d, temp in zip(dates, interim)]
    color = theme.BLUE if group == "股权" else theme.SERIES[1]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.11)
    fig.add_trace(go.Scatter(
        x=dates, y=series.full_market_value, mode="lines+markers", line=dict(color=color, width=2.2),
        marker=dict(size=7, symbol=["diamond-open" if temp else "circle" for temp in interim]),
        hovertemplate="余额 %{y:,.2f} 亿元<extra></extra>",
    ), row=1, col=1)
    fig.add_trace(go.Bar(
        x=dates, y=series.comprehensive_income_mtd, customdata=series.finance_income_mtd,
        marker_color=[theme.GAIN if value >= 0 else theme.LOSS for value in series.comprehensive_income_mtd],
        hovertemplate="当月综合收益 %{y:+,.4f} 亿元<br>当月财务收益 %{customdata:+,.4f} 亿元<extra></extra>",
    ), row=2, col=1)
    fig.update_layout(height=355, margin=dict(l=56, r=14, b=10, t=12), showlegend=False,
                      hovermode="x unified", hoversubplots="axis")
    last = len(dates) - 1
    ticks = sorted({round(last * i / 5) for i in range(6)})
    fig.update_xaxes(type="category", tickmode="array", tickvals=[dates.iloc[i] for i in ticks],
                     ticktext=[labels[i] for i in ticks], tickangle=-35, automargin=True)
    fig.update_yaxes(automargin=True, title_standoff=7, title_font_size=12, nticks=4)
    fig.update_yaxes(title_text="余额", row=1, col=1)
    fig.update_yaxes(title_text="当月综合收益", zeroline=True, zerolinecolor=theme.MUTED, row=2, col=1)
    return theme.plotly(fig)


def _balance_detail(basis):
    different = basis.difference.abs().gt(0)
    if basis.report_balance.notna().any():
        st.caption(f"分母优先采用报表中「平均余额」工作表的余额，未覆盖的时点取原始快照。"
                   f"与快照不同的 {different.sum()} 项排在下表最前面，原持仓金额不变。")
    else:
        st.caption("该年度的平均余额按原始快照计算。")
    if st.toggle("查看各时点余额及差异", key="ep-balance-check"):
        comparison = pd.concat([basis.loc[different], basis.loc[~different]]).reset_index()
        comparison["asset_class"] = comparison.asset_class.replace(ep.LABELS)
        comparison = comparison.rename(columns={
            "snapshot_date": "时点", "asset_class": "投资品种", "snapshot_balance": "快照余额",
            "report_balance": "总表余额", "balance": "计算用余额", "difference": "总表减快照",
        })
        styled = comparison.style.format({"总表减快照": "{:+.6f}"}, precision=6, na_rep="—")
        st.dataframe(styled, **theme.TABLE_OPTIONS)


def _details(current, date, period, summary, basis):
    labels = {
        "theme": "类别", "asset_class": "投资品种", "account_bucket": "账户",
        "asset_name": "资产名称", "asset_code": "资产代码", "full_market_value": "时点余额",
        "finance": f"{period}财务收益", "income": f"{period}综合收益", "capital": "源表平均资金占用",
        "finance_income_ytd": "年内财务收益", "comprehensive_income_ytd": "年内综合收益",
        "average_balance": "平均余额", "finance_rate": "年化财务收益率", "income_rate": "年化综合收益率",
    }
    month = pd.Timestamp(date).month
    st.caption(f"年化收益率 = 年内累计收益 ÷ 平均余额 × 12/{month}。"
               f"平均余额取上年末及本年各月末共 {month + 1} 个时点的算术平均。"
               "合计按汇总后的收益和平均余额重算。缺少时点或平均余额非正时显示 —。")
    summary = summary.replace({"asset_class": ep.LABELS}).rename(columns=labels)
    fmt = {labels[key]: "{:.2%}" for key in ("finance_rate", "income_rate")}
    styled = summary.style.format(fmt, precision=4, thousands=",", na_rep="—")
    st.dataframe(theme.style_table(styled, [labels[col] for col in ep.YTD_INCOME] + list(fmt)), **theme.TABLE_OPTIONS)
    _balance_detail(basis)

    st.caption("分账户明细保留零余额项目。源表平均资金占用仅供核对，收益率使用上表的平均余额。")
    detail = current[["theme", "asset_class", "asset_name", "asset_code", "account_bucket", *ep.AMOUNTS]]
    detail = detail.sort_values(["theme", "asset_class", "full_market_value"], ascending=[False, True, False])
    detail = detail.rename(columns=labels)
    styled = detail.style.format(precision=6, thousands=",", na_rep="—")
    st.dataframe(theme.style_table(styled, [labels["finance"], labels["income"]]), **theme.TABLE_OPTIONS)
    st.download_button("下载股权与不动产明细 CSV", detail.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"股权与不动产-{date}-{period}.csv", on_click="ignore")


@review_fragment
def render_equity_property(rows, date, mode, prior_date, balance_changes):
    current = rows.loc[rows.snapshot_date.eq(date)]
    if current.empty:
        st.info("当前时点未提供股权和不动产记录。")
        return
    ytd = mode == "年初以来"
    period = "年内" if ytd else "本月"
    status = current.snapshot_status.iloc[0]
    basis = ep.rate_balances(rows, date)
    summary = ep.product_summary(current, basis)
    totals = summary.loc[summary.asset_class.eq("合计")].set_index("theme")
    st.caption(f"{snapshot_display_label(date, status)}　·　全账户　·　金额单位为亿元　·　"
               "按 2026 年 11 月总表分类，含公募 REITs，不含长股投股票、已上市股票及持有型不动产 ABS。")
    note = "收益率按年内累计收益和月末平均余额计算，按月数年化。"
    if not basis.report_balance.notna().any():
        note += "该年度按原始快照计算平均余额。"
    if status == SNAPSHOT_STATUS_INTERIM:
        note += "本月暂用所选时点代替月末，收益率为暂估值。"
    if summary.average_balance.isna().any():
        note += "部分品种缺少历史余额，相关收益率暂不展示。"
    st.caption(note)
    view = st.radio("股权与不动产明细维度", VIEWS, horizontal=True, label_visibility="collapsed",
                    key="equity-property-view")
    cards = []
    for group in ep.PRODUCTS:
        part = current.loc[current.theme.eq(group)]
        baseline = "年初" if ytd else ("上月末" if mode == "单月复盘" else prior_date)
        changes = [(f"较{baseline}", balance_changes.get(group))]
        if ytd and prior_date:
            previous = rows.loc[rows.snapshot_date.eq(prior_date) & rows.theme.eq(group)]
            if not previous.empty:
                changes.append(("较上月末", part.full_market_value.sum() - previous.full_market_value.sum()))
        cards.append(_card(part, group, view, period, changes, totals.loc[group] if not part.empty else None))
    st.html(f'<style>{STYLES.read_text(encoding="utf-8")}</style><section class="ep-grid">{"".join(cards)}</section>')

    if view in ("余额前五", "收益前五"):
        note = "余额榜仅列正余额资产。" if view == "余额前五" else (
            "收益榜按非零综合收益从高到低排列，保留期末余额为零的项目。"
        )
        st.caption("各类资产按代码跨账户汇总，缺少代码时按名称合并。" + note)
    if view == "历史趋势":
        history = ep.history(rows, date)
        st.caption("折线为时点余额，柱为各月综合收益。仅取截至所选日期的正式月末及所选临时时点，临时数据只计当月截至当日。")
        for col, group in zip(st.columns(2), ep.PRODUCTS):
            series = history.loc[history.theme.eq(group)]
            if not series.empty:
                col.markdown(f"#### {group}余额与单月收益（亿元）")
                col.plotly_chart(_trend(series, group), theme=None, width="stretch", key=f"ep-history-{group}")

    render_detail(f"品种收益率与分账户资产明细（{len(current)} 条）",
                  lambda: _details(current, date, period, summary, basis), key="detail-equity-property")
