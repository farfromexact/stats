"""Streamlit view for company stock industry concentration."""
from html import escape

import plotly.graph_objects as go
import streamlit as st

import portfolio_theme as theme
from portfolio_ui import render_detail, review_fragment
from company_stock_holdings import UNMAPPED_INDUSTRY
from stock_industry_concentration import (
    BOOKS, SCOPES, concentration_rows, concentration_distribution, industry_stock_details, industry_top_holdings,
)

# Keep the same trace and legend color even when a filter leaves only one book.
COLORS = {
    "委内交易盘": theme.NAVY,
    "委内 OCI": "#159BB5",
    "委外股票": "#DE9712",
    "委内其他/未识别策略": "#BB356D",
}


def _heatmap_holdings(rows, scope, pivot):
    top = industry_top_holdings(rows, scope).rename(columns={"_industry_code": "code"})
    labels = {}
    for cell, group in top.groupby(["industry", "portfolio"]):
        lines = ["<b>主要持仓</b>　市值（万元）· 占组合股票市值"]
        for rank, stock in enumerate(group.itertuples(index=False), 1):
            security = escape(stock.asset_name)
            if not stock.code.startswith("name::"):
                security += f"（{escape(stock.code)}）"
            share = stock.portfolio_share
            weight = f"{share:.2%}" if share >= 0.00005 else "不足0.01%"
            lines.append(f"{rank}. {security}　{stock.market_value * 10000:,.0f} · {weight}")
        labels[cell] = "<br>".join(lines)
    return [[labels.get((industry, book), "暂无持仓") for book in pivot.columns] for industry in pivot.index]


@review_fragment
def render_stock_industry_concentration(data, snapshot_date):
    st.caption(
        "仅纳入已识别委内/委外的正市值直接股票，沿用持仓排名的去重与 OCI 规则；不含基金穿透及长股投股票。"
        "委外策略未填报，不推定为交易盘。行业为当前观察映射，非历史时点行业分类。"
    )
    rows = concentration_rows(data, snapshot_date)
    scope = st.radio("行业集中度范围", list(SCOPES), horizontal=True, key="industry-concentration-scope")
    dist = concentration_distribution(rows, scope)
    if dist.empty:
        st.info("当前时点和范围没有可展示的股票持仓。")
        return
    totals = dist.groupby("industry").market_value.sum().sort_values(ascending=False)
    total = totals.sum()
    known = totals.drop(UNMAPPED_INDUSTRY, errors="ignore")
    cols = st.columns(4)
    cols[0].metric("所选股票市值", f"{total:,.2f} 亿")
    for col, count in zip(cols[1:], [1, 3, 5]):
        col.metric(f"前 {count} 大行业集中度", f"{known.head(count).sum() / total:.1%}")
    unmapped = float(totals.get(UNMAPPED_INDUSTRY, 0))
    st.caption(f"行业映射覆盖率：{1 - unmapped / total:.1%}。未分类市值保留在分母和图表中，不计入前 N 大已识别行业。")
    unit = st.radio("主图显示", ["行业占所选股票市值比例", "行业市值（亿）"], horizontal=True, key="industry-concentration-unit")
    ratio = unit.startswith("行业占")
    order = totals.index.tolist()
    fig = go.Figure()
    present_books = [book for book in BOOKS if book in dist.portfolio.unique()]
    for book in present_books:
        part = dist.loc[dist.portfolio.eq(book)].set_index("industry").reindex(order).fillna(0)
        fig.add_trace(go.Bar(
            name=book, y=order, x=part.selected_share if ratio else part.market_value,
            orientation="h", marker_color=COLORS[book], showlegend=True,
            customdata=part[["market_value", "selected_share", "company_share", "portfolio_share"]].to_numpy(),
            hovertemplate="%{y}<br>市值 %{customdata[0]:.2f} 亿<br>占所选范围 %{customdata[1]:.2%}<br>占公司股票 %{customdata[2]:.2%}<br>占本组合 %{customdata[3]:.2%}<extra>%{fullData.name}</extra>",
        ))
    chart_layout = dict(height=max(430, 25 * len(order)), margin=dict(l=94, r=18, t=62, b=58))
    fig.update_layout(**chart_layout, barmode="stack", clickmode="event+select",
                      legend=dict(orientation="h", traceorder="normal", y=1.02, yanchor="bottom"))
    fig.update_yaxes(autorange="reversed", automargin=True, categoryorder="array", categoryarray=order)
    fig.update_xaxes(tickformat=".0%" if ratio else ".1f", title=unit, automargin=True)
    chart_cols = st.columns([1.3, 1])
    chart_cols[0].markdown("#### 行业集中度来源")
    event = chart_cols[0].plotly_chart(theme.plotly(fig), width="stretch", theme=None, key="industry-concentration-bar", on_select="rerun", selection_mode="points")

    chart_cols[1].markdown("#### 各组合内部行业占比")
    pivot = dist.pivot(index="industry", columns="portfolio", values="portfolio_share").reindex(index=order, columns=present_books).fillna(0)
    heat = go.Figure(go.Heatmap(
        z=pivot.to_numpy(), x=present_books, y=order, colorscale=theme.BLUES, zmin=0, xgap=1, ygap=1,
        text=pivot.map(lambda value: f"{value:.1%}").to_numpy(), texttemplate="%{text}",
        customdata=_heatmap_holdings(rows, scope, pivot),
        hovertemplate="<b>%{y} · %{x}</b><br>占该组合股票市值 %{z:.2%}<br><br>%{customdata}<extra></extra>",
        colorbar=dict(tickformat=".0%", thickness=14, outlinewidth=0),
    ))
    heat.update_layout(**chart_layout)
    heat.update_yaxes(autorange="reversed", automargin=True)
    heat.update_xaxes(automargin=True, side="top")
    chart_cols[1].plotly_chart(theme.plotly(heat), width="stretch", theme=None, key="industry-concentration-heatmap")
    st.caption("左图用颜色区分组合，色段从左到右与图例顺序一致。右图蓝色越深，占比越高，每列按该组合股票市值计算，合计 100%。悬停查看该组合在该行业的前 5 大持仓、市值及占组合股票市值的比例。")

    points = event.selection.points if event else []
    clicked = points[-1].get("y") if points else None
    selection_token = (snapshot_date, scope, clicked)
    if clicked in order and st.session_state.get("industry-concentration-last-click") != selection_token:
        st.session_state["industry-concentration-detail"] = clicked
    st.session_state["industry-concentration-last-click"] = selection_token
    if st.session_state.get("industry-concentration-detail") not in order:
        st.session_state["industry-concentration-detail"] = order[0]
    industry = st.selectbox("选择行业查看股票（也可点击上方柱图）", order, key="industry-concentration-detail")
    holdings = industry_stock_details(rows, industry, scope)

    def draw_industry_stocks():
        detail = holdings.rename(columns={
            "_industry_code": "股票代码", "portfolio": "组合", "asset_name": "股票名称",
            "market_value": "市值（亿）", "industry_share": "占所选行业", "selected_share": "占所选股票范围",
        })
        st.dataframe(detail, **theme.TABLE_OPTIONS, column_config={
            "市值（亿）": st.column_config.NumberColumn(format="%.3f"),
            "占所选行业": st.column_config.NumberColumn(format="percent"),
            "占所选股票范围": st.column_config.NumberColumn(format="percent"),
        })
        st.download_button(
            "下载行业集中度明细 CSV", dist.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"股票行业集中度-{snapshot_date}-{scope}.csv",
            key="industry-concentration-download", on_click="ignore",
        )

    render_detail(f"{industry}持仓明细（{len(holdings):,} 条）", draw_industry_stocks, key="detail-industry-stocks")
