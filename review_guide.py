"""Short, task-oriented help for the portfolio review screens."""

from collections.abc import Callable, Sequence

import streamlit as st


READING_TIPS: dict[str, str] = {
    "overview": "先确认截止日和收益期间，再看全组合赚了多少、哪些品种影响最大。",
    "charts-overview": "收益图的柱子看当月累计，折线看年初以来累计。同一月的多个时点不能相加。",
    "return-plan": "先看纳入计划的品种今年已完成多少收益，再看各项离全年目标还差多少。",
    "asset-class-overview": "按综合收益额找出贡献和拖累最大的品种，再对照规模变化。",
    "equity-dashboard": "看收益额判断贡献大小，看收益率比较资金使用效率，留意两组资产的覆盖范围。",
    "company-stock-holdings": "先选委内或委外，按持仓市值找重仓股，按亏损金额找拖累。",
    "stock-industry-concentration": "看前几大行业占比，再点选行业柱，查哪些股票的持仓市值最高。",
    "strategy-book-overview": "先比较同类策略的规模与收益，再用未纳入明细核对覆盖范围。",
    "manager-attribution": "全景用于比较各位经理，单一主体观察可查哪些资产带来了收益或拖累。",
    "account-overview": "用收益率比较各账户的资金使用效率，再到表中核对收益额和资金占用。",
    "duration-overview": "比较账户久期时一起看覆盖率。覆盖率越低，参与计算的市值占比越小。",
    "mandate-overview": "按委受托关系查看资金分布，比较各类规模和收益贡献。",
    "account-class-breakdown": "选一个账户，按市值看钱投在哪里，按综合收益额找主要贡献和拖累。",
    "quality-checks": "先看缺少哪些信息，再检查收益率的分母。负收益本身不说明数据有误。",
    "income-difference": "在同一期间对照两种收益，差额只能说明金额相差多少，具体原因需查明细。",
}


def render_guide(on_go: Callable[[str, str | None], None], modes: Sequence[str]) -> None:
    """Navigate via the app's normal callbacks, respecting the selected snapshot."""
    task = st.radio(
        "想先完成哪一件事？",
        ("月度组合复盘", "查经理贡献和拖累", "查账户配置和收益"),
        horizontal=True,
        key="review-guide-task",
    )
    if task == "月度组合复盘":
        st.markdown(
            "1. 在侧栏选要复盘的月份。看完整月份选**月末正式版**，临时版只到所选日。\n"
            "2. 在**复盘首页**看本月综合收益和财务收益，核对市值较上月末的变化。\n"
            "3. 到**投资品种**，按综合收益额找出主要贡献和拖累。"
        )
        if "单月复盘" not in modes:
            st.info("当前时点缺少上一个自然月的月末正式版。请先换到有上月末数据的时点。")
            return
        left, right = st.columns(2)
        left.button("单月复盘 · 看总体表现", on_click=on_go, args=("overview", "单月复盘"))
        right.button("单月复盘 · 查收益来源", on_click=on_go, args=("asset-class-overview", "单月复盘"))
    elif task == "查经理贡献和拖累":
        st.markdown(
            "1. 选**固收归因**或**权益归因**，进入**单一主体观察**。\n"
            "2. 在**选择观察主体**中输入姓名或受托方名称，核对完整署名和委内、委外标识。\n"
            "3. 在**资产收益贡献 / 拖累**中找出贡献和拖累最大的资产，再到资产明细核对金额。"
        )
        if "年初以来" in modes:
            st.button("查看年初以来的经理归因", on_click=on_go, args=("manager-attribution", "年初以来"))
        else:
            st.caption("当前时点缺少年初基准，沿用已选视角查看本月累计收益。")
            st.button("查看经理归因", on_click=on_go, args=("manager-attribution", None))
    else:
        st.markdown(
            "1. 在侧栏选好日期和分析视角，确认要看年初以来还是本月累计收益。\n"
            "2. 在**账户内品种拆解**选择账户，按时点市值找出主要持仓品种。\n"
            "3. 对照各品种的综合收益额，再到**账户表现**比较各账户的收益率。"
        )
        left, right = st.columns(2)
        left.button("选账户看品种", on_click=on_go, args=("account-class-breakdown", None))
        right.button("比较各账户表现", on_click=on_go, args=("account-overview", None))


_GLOSSARY = {
    "日期与比较": {
        "数据时点": "当前这份数据的截止日。临时版只反映截至当天的情况，完整月份请选月末正式版。",
        "年初以来（YTD）": "收益从 1 月 1 日累计到所选日。总览市值与年初市值比较，缺少完整年初值时使用上年末正式版。",
        "单月复盘（MTD）": "收益从当月 1 日累计到所选日。市值与上一个自然月的月末正式版比较。",
        "时点对比": "市值变化为当前时点减对比时点。用 12 月 10 日对比 12 月 3 日时，收益仍累计 12 月 1 日至 10 日。",
    },
    "收益与资金": {
        "财务收益与综合收益": "两项分别按源表对应期间的金额汇总。差异为综合收益减财务收益，仅凭差额无法确定具体来源。",
        "平均资金占用": "所选收益期间平均使用的资金。它是计算收益率的分母，与期末持仓市值可能不同。",
        "综合收益率与财务收益率": "相应的收益额 ÷ 同期平均资金占用。账户表中分母不超过 0.0001 亿元时不计算，空值不能当作零。",
        "收益金额完成率": "纳入计划的品种年初以来综合收益额 ÷ 全年计划收益额。计划收益额按计划余额乘目标收益率中枢计算。",
        "委外放款期": "六家境内权益委外的年初以来收益率按估算放款期间折算平均资金占用，源表收益额保持不变。",
    },
    "配置与归因": {
        "全价市值与市值变化": "全价市值取自源表，表示所选日的资产规模。市值变化还可能受估值、分类或数据覆盖变化影响。",
        "净规模变化": "投资品种的市值变化减综合收益额。只有两者期间一致时，才可用于估算资金进出。",
        "估算净配置变化": "经理归因用市值变化扣除本月累计综合收益。仅当基准为上月末时可据此估算加减仓，实际买卖需查交易流水。",
        "贡献与拖累": "按综合收益额衡量影响，正值增加组合收益，负值拉低组合收益。持仓面积图展示的是正市值占比。",
        "经理与受托方": "委内看投资经理，委外看受托方。按固收和权益分板块，同一人的不同署名可能分开列示。",
        "账户久期与覆盖率": "只取久期和市值均为正的资产，以全价市值加权。覆盖率为参与计算的市值 ÷ 账户全部正市值。",
    },
    "股票与行业": {
        "OCI（其他综合收益）": "委内股票排名默认排除系统识别的 OCI 配置盘股票。切换为含 OCI 后，排名和占比都会按新范围计算。",
        "股票成本基准": "持仓排名用当前市值减期间综合收益估算成本基准，历史买入成本需另查交易记录。",
        "行业集中度": "前几大已识别行业市值 ÷ 所选范围股票市值。未分类股票计入分母，热力图则按各组合分别计算占比。",
    },
}


def render_glossary() -> None:
    query = st.text_input(
        "搜索指标或说明",
        placeholder="输入关键词，如时点对比、资金占用、OCI 或久期",
        key="review-glossary-query",
    ).strip().casefold()
    found = False
    for group, terms in _GLOSSARY.items():
        matches = [
            (term, definition)
            for term, definition in terms.items()
            if query in f"{group} {term} {definition}".casefold()
        ]
        if matches:
            with st.expander(group, expanded=bool(query) or not found):
                for term, definition in matches:
                    st.markdown(f"**{term}**  \n{definition}")
            found = True
    if not found:
        st.info("没有匹配的指标。请换一个关键词，或清空搜索框查看全部。")
