"""Source-row checks for the selected portfolio snapshot."""

import pandas as pd
import streamlit as st


_PAGE_SIZE = 100
_LABELS = {
    "未分配经理": "未分配经理",
    "缺省分类": "缺省分类",
    "异常收益率": "收益率分母需核对",
    "负收益资产": "综合收益为负",
}


def _period_columns(comparison_mode: str) -> tuple[str, str, str]:
    # Custom comparisons change the market value baseline, not the income period.
    period = "ytd" if comparison_mode == "年初以来" else "mtd"
    return f"avg_capital_{period}", f"finance_income_{period}", f"comprehensive_income_{period}"


def quality_flags(current_slice: pd.DataFrame, comparison_mode: str, threshold: float) -> pd.DataFrame:
    """Keep the original four checks separate and aligned to the source index."""
    capital, finance, comprehensive = _period_columns(comparison_mode)
    has_income = current_slice[finance].ne(0) | current_slice[comprehensive].ne(0)
    return pd.DataFrame(
        {
            "未分配经理": current_slice["manager"].eq("未分配/待确认"),
            "缺省分类": current_slice["asset_class"].eq("未分类/待确认"),
            "异常收益率": current_slice[capital].le(threshold) & has_income,
            "负收益资产": current_slice[comprehensive].lt(0),
        }
    ).fillna(False).astype(bool)


@st.fragment
def render_quality_review(current_slice: pd.DataFrame, comparison_mode: str, threshold: float) -> None:
    flags = quality_flags(current_slice, comparison_mode, threshold)
    counts = flags.sum()
    period = "年初以来" if comparison_mode == "年初以来" else "本月以来"
    st.caption(
        f"全组合共 {len(current_slice):,} 条源表记录，收益按{period}统计。"
        "同一行可能出现在多类明细中，各项数量不能直接相加。"
    )
    integrity, ratios, performance = st.columns(3, border=True)
    with integrity:
        st.markdown("#### 数据完整性")
        st.write(f"未分配经理 **{counts['未分配经理']:,}** 条 · 缺省分类 **{counts['缺省分类']:,}** 条")
        st.caption("核对源表的投资经理和品种。委外记录还可结合受托机构判断归属。")
    with ratios:
        st.markdown("#### 指标解读提醒")
        st.write(f"收益率分母需核对 **{counts['异常收益率']:,}** 条")
        st.caption(f"财务或综合收益非零，平均资金占用不超过 {threshold:g} 亿元。优先看收益额。")
    with performance:
        st.markdown("#### 投资表现观察")
        st.write(f"综合收益为负 **{counts['负收益资产']:,}** 条")
        st.caption("用于追踪收益拖累。负收益本身不代表数据有误。")

    if not counts.any():
        return
    snapshot = str(current_slice["snapshot_date"].iloc[0])
    context = f"quality-{snapshot}-{comparison_mode}"
    group = st.selectbox(
        "查看源表明细",
        [name for name in flags if counts[name]],
        index=None,
        placeholder="选择要查看的记录类型",
        format_func=_LABELS.__getitem__,
        key=f"{context}-group",
    )
    if group is None:
        return

    mask = flags[group]
    accounts = sorted(current_slice.loc[mask, "account_bucket"].unique())
    account = st.selectbox(
        "账户（仅筛选下方明细）",
        accounts,
        index=None,
        placeholder="全部账户",
        key=f"{context}-{group}-account",
    )
    if account is not None:
        mask = mask & current_slice["account_bucket"].eq(account)

    capital, finance, comprehensive = _period_columns(comparison_mode)
    columns = {
        "source_row_no": "源表行号",
        "account_bucket": "账户",
        "asset_name": "资产名称",
        "asset_class": "投资品种",
        "manager": "源表投资经理",
        comprehensive: f"{period}综合收益（亿）",
        finance: f"{period}财务收益（亿）",
        capital: f"{period}平均资金占用（亿）",
        "asset_code": "资产代码",
        "source_file_name": "源文件",
    }
    order = comprehensive if group == "负收益资产" else "source_row_no"
    rows = current_slice.loc[mask, list(columns)].sort_values(order, kind="stable")
    pages = (len(rows) + _PAGE_SIZE - 1) // _PAGE_SIZE
    page = 1
    if pages > 1:
        page = st.number_input(
            f"页码（共 {pages} 页）", min_value=1, max_value=pages,
            key=f"{context}-{group}-{account}-page",
        )
    start = (page - 1) * _PAGE_SIZE
    stop = min(start + _PAGE_SIZE, len(rows))
    st.caption(f"{_LABELS[group]}共 {len(rows):,} 条，显示第 {start + 1:,} 至 {stop:,} 条。")
    st.dataframe(rows.iloc[start:stop].rename(columns=columns), hide_index=True, width="stretch")
