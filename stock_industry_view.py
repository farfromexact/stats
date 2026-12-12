"""Streamlit view for company stock industry concentration."""
import streamlit as st

from company_stock_holdings import UNMAPPED_INDUSTRY
from review_matrix import render_industry_matrix
from stock_industry_concentration import (
    SCOPES, concentration_rows, concentration_distribution, industry_stock_details,
)


@st.fragment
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
    detail_key = "industry-concentration-detail"
    if st.session_state.get(detail_key) not in order:
        st.session_state[detail_key] = order[0]
    render_industry_matrix(dist, st.session_state[detail_key], ratio, detail_key)

    industry = st.selectbox("选择行业查看股票（也可点击上方条形或色块）", order, key=detail_key)
    st.caption(
        f"{industry} · {scope} · 市值 {totals[industry]:,.2f} 亿元 · 占所选范围 {totals[industry] / total:.2%}"
    )
    detail = industry_stock_details(rows, industry, scope).rename(columns={
        "_industry_code": "股票代码", "portfolio": "组合", "asset_name": "股票名称",
        "market_value": "市值（亿）", "industry_share": "占所选行业", "selected_share": "占所选股票范围",
    })
    st.dataframe(detail, hide_index=True, width="stretch", column_config={
        "市值（亿）": st.column_config.NumberColumn(format="%.3f"),
        "占所选行业": st.column_config.NumberColumn(format="percent"),
        "占所选股票范围": st.column_config.NumberColumn(format="percent"),
    })
    st.download_button("下载行业集中度明细 CSV", dist.to_csv(index=False).encode("utf-8-sig"), file_name=f"股票行业集中度-{snapshot_date}-{scope}.csv", key="industry-concentration-download")
