"""Compact QDII comparison and security drill-down for the portfolio review."""
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import portfolio_theme as theme
from portfolio_ui import render_detail, review_fragment
import qdii


STYLES = Path(__file__).with_name("qdii.css")
ASSET_STYLES = {"债券": "q-bonds", "股票": "q-stocks", "基金": "q-funds", "现金及货基": "q-cash"}
TRUSTEE_COLORS = {"国寿富兰克林": "#2463b3", "太保投资香港": "#138452", "太平资产香港": "#e16b16"}


def _pct(value):
    return f"{value:.2%}" if pd.notna(value) else "—"


def _income(value, *, rate=False):
    if pd.isna(value):
        return '<span class="pf-missing">—</span>'
    tone = "loss" if value < 0 else "gain" if value > 0 else ""
    text = f"{value:+.2%}" if rate else f"{value * 10000:+,.1f}"
    return f'<span class="{tone}">{text}</span>'


def _trustee_label(name):
    if name not in TRUSTEE_COLORS:
        return name
    return f'<i class="q-dot" style="background:{TRUSTEE_COLORS[name]}"></i>{name}'


def _summary(name, rows):
    info = qdii.overview(rows)
    allocation = info["allocation"]
    gross = sum(max(allocation.get(group, 0), 0) for group in ASSET_STYLES)
    bars, legend = [], []
    for group, style in ASSET_STYLES.items():
        value = allocation.get(group, 0)
        width = max(value, 0) / gross if gross else 0
        bars.append(f'<i class="{style}" style="width:{width:.5%}" title="{group} {value:.3f} 亿"></i>')
        legend.append(f'<div><i class="{style}"></i>{group}<b>{value:.2f}</b></div>')
    color = TRUSTEE_COLORS.get(name, theme.NAVY)
    return f"""
    <div class="q-card q-summary" style="border-top-color:{color}">
      <div class="q-head"><strong>{_trustee_label(name)}</strong><span>股票仓位 {_pct(info['weight'])}</span></div>
      <div class="q-value">{info['value']:,.2f} <small>亿</small></div>
      <div class="q-pair"><span>综合收益（万）<b>{_income(info['income'])}</b></span>
        <span>综合收益率<b>{_income(info['rate'], rate=True)}</b></span></div>
      <div class="q-bar">{''.join(bars)}</div><div class="q-legend">{''.join(legend)}</div>
      <div class="q-foot">其他及调节 {allocation.get('其他及调节', 0) * 10000:+,.1f} 万</div>
    </div>"""


def _special_strip(rows, exclude):
    stocks = rows.loc[rows.bucket.eq("股票")]
    pair = stocks.loc[stocks.special]
    if pair.empty:
        return ""
    stock_total = stocks.full_market_value.sum()
    weight = pair.full_market_value.sum() / stock_total if stock_total > 0 else None
    parts = [f'<strong>单列持仓 · {"已剔除" if exclude else "已计入"}</strong>']
    for code, name in qdii.SPECIAL.items():
        position = pair.loc[pair.security.eq(code)]
        if not position.empty:
            holders = "、".join(position.trustee.unique())
            parts.append(f'<span><b>{name}</b> · {holders}　{position.full_market_value.sum():.2f} 亿'
                         f'　收益 {_income(position.income.sum())} 万</span>')
    parts.append(f'<span>占剔除前股票市值 <b>{_pct(weight)}</b></span>')
    return '<div class="q-strip">' + "".join(parts) + "</div>"


def _ranking(positions, segment):
    part = positions.loc[positions.segment.eq(segment)]
    total = part.value.sum()
    title = f"{segment} · {len(part)} 只" if len(part) else segment
    body = [f'<div class="q-head"><strong>{title}</strong><b>{total*10000:,.1f} 万</b></div>']
    if part.empty:
        return '<div class="q-card">' + body[0] + '<div class="q-foot">无当前持仓</div></div>'
    bond = segment == "债券"
    has_duration = bond and part.covered.sum() > 0
    if bond:
        coverage = part.covered.sum() / part.positive.sum()
        duration = f"{part.weighted.sum()/part.covered.sum():.2f} 年" if coverage else "未提供"
        body.append(f'<div class="q-foot">加权久期 {duration} · 市值覆盖率 {_pct(coverage)}</div>')
    else:
        body.append(f'<div class="q-foot">前五大占本市场 {_pct(part.head(5).value.sum()/total)}</div>')
    body.append('<div class="q-row q-key"><span>市值前十 · 万元</span><span>市值</span><span>综合收益</span></div>')
    largest = part.value.max()
    for _, row in part.head(10).iterrows():
        pieces, holders = [], []
        for trustee, color in TRUSTEE_COLORS.items():
            amount = row[trustee]
            if pd.notna(amount) and amount > 0:
                pieces.append(f'<i title="{trustee} {amount*10000:,.2f} 万" style="width:{amount / largest:.5%};background:{color}"></i>')
                holders.append(f"{trustee} {amount*10000:,.2f} 万")
        name = escape(str(row["name"]))
        code = escape(str(row.security))
        term = ""
        if has_duration:
            years = f"{row.duration:.2f} 年" if pd.notna(row.duration) else "—"
            term = f" · 久期 {years}"
        detail = f"{name} · {code}{term} · 占本组 {row.value / total:.2%} · " + " / ".join(holders)
        body.append(f"""
            <details title="{detail}"><summary class="q-row">
              <span>{name}{term}</span><b>{row.value*10000:,.1f}</b>{_income(row.income)}
              <span class="q-bar">{''.join(pieces)}</span>
            </summary><div class="q-foot">{detail}</div></details>""")
    return '<div class="q-card">' + "".join(body) + "</div>"


def dashboard_html(rows, exclude, positions):
    filtered = rows.loc[~rows.special] if exclude else rows
    cards = [_summary("所选合计", filtered)] if rows.trustee.nunique() > 1 else []
    for name in qdii.TRUSTEES:
        if name in rows.trustee.values:
            cards.append(_summary(name, filtered.loc[filtered.trustee.eq(name)]))
    segments = ["港股", "美股", "债券"]
    if positions.segment.eq("其他股票").any():
        segments.append("其他股票")
    charts = "".join(_ranking(positions, segment) for segment in segments)
    legend = "".join(f'<span>{_trustee_label(name)}</span>'
                     for name in TRUSTEE_COLORS if name in rows.trustee.values)
    return f"""
    <section class="qdii">
      <div class="q-grid">{''.join(cards)}</div>
      <div class="q-foot">配置条按四类资产正市值构成绘制，金额单位为亿元。股票仓位按直接股票市值占账户净额计算。</div>
      {_special_strip(rows, exclude)}
      <div class="q-head q-heading"><strong>直接持仓</strong><div><span class="q-note">色段表示受托机构，盈亏看综合收益列</span>{legend}</div></div>
      <div class="q-grid">{charts}</div>
      <div class="q-foot">各榜独立按市值排序，点击券名查看受托机构和持仓金额。收益包含同代码已退出账户的期间收益。久期仅采用源表有效正值。</div>
    </section>"""


@review_fragment
def render_qdii(snapshot, date_label, comparison_mode):
    ytd = comparison_mode == "年初以来"
    rows, excluded = qdii.split_books(snapshot, ytd)
    st.caption(f"{date_label}　·　{'年初以来' if ytd else '本月截至时点'}综合收益　·　仅统计三家境外受托机构的 QDII 账簿，排除境内港股通、直投和 ODI。")
    if rows.empty:
        st.info("当前时点未识别到三家机构的 QDII 委托账簿。")
        return
    left, right = st.columns([2, 1], vertical_alignment="bottom")
    options = ["全部"] + [name for name in qdii.TRUSTEES if name in rows.trustee.values]
    trustee = left.radio("境外受托机构", options, horizontal=True, key="qdii-trustee")
    if trustee != "全部":
        rows = rows.loc[rows.trustee.eq(trustee)]
        excluded = excluded.loc[excluded.trustee.eq(trustee)]
    exclude = right.toggle("剔除华润饮料和奥克斯电气", key="qdii-exclude",
                           help="同步扣除两只股票的市值、期间收益和平均资金占用。单列区保留剔除前金额。")
    filtered = rows.loc[~rows.special] if exclude else rows
    positions = qdii.holdings(filtered)
    st.html("<style>" + STYLES.read_text(encoding="utf-8") + "</style>" + dashboard_html(rows, exclude, positions))

    def draw_qdii_positions():
        detail = positions[["segment", "name", "security", "value", "income", "duration", *qdii.TRUSTEES]].copy()
        amounts = ["value", "income", *qdii.TRUSTEES]
        detail[amounts] *= 10000
        detail.columns = ["分组", "证券名称", "代码", "市值", "综合收益", "久期（年）", *qdii.TRUSTEES]
        st.caption("金额单位为万元。仅列当前正市值持仓，股票型基金、股权基金归入基金，不穿透至个股。")
        styled = detail.style.format({"综合收益": "{:+,.2f}"}, precision=2, thousands=",", na_rep="—")
        st.dataframe(theme.style_table(styled, ["综合收益"]), **theme.TABLE_OPTIONS)
        st.download_button("下载持仓明细（万元）", detail.to_csv(index=False).encode("utf-8-sig"),
                           on_click="ignore", file_name=f"QDII-{snapshot.snapshot_date.iloc[0]}-{trustee}-{'剔除两股' if exclude else '全部'}.csv")

    render_detail(f"全部持仓与机构分布（{len(positions)} 项）", draw_qdii_positions, key="detail-qdii-positions")

    def draw_qdii_audit():
        st.caption("综合收益率为期间综合收益除以源表同期平均资金占用，未年化。账户净额包含应收、费用等调整。剔除两股后为重算结果。")
        audit = filtered.groupby(["trustee", "fund_book_name"], as_index=False)[["full_market_value", "income", "capital"]].sum()
        audit.columns = ["受托机构", "QDII 账簿", "市值（亿）", "综合收益（亿）", "平均占用（亿）"]
        styled = audit.style.format({"综合收益（亿）": "{:+,.4f}"}, precision=4, thousands=",", na_rep="—")
        st.dataframe(theme.style_table(styled, ["综合收益（亿）"]), **theme.TABLE_OPTIONS)
        if not excluded.empty:
            st.caption("以下同机构记录未纳入 QDII。空账簿名按未归属记录保留。")
            excluded["fund_book_name"] = excluded.fund_book_name.fillna("").replace("", "未标注账簿")
            outside = excluded.groupby(["trustee", "fund_book_name"], as_index=False).full_market_value.sum()
            outside.columns = ["受托机构", "排除账簿", "市值（亿）"]
            st.dataframe(outside, **theme.TABLE_OPTIONS)

    render_detail("账户范围与收益核对", draw_qdii_audit, key="detail-qdii-audit")
