"""Review destinations and selection state. Widget keys are local to a page."""
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st


YEAR_TO_DATE_MODE = "年初以来"
MONTH_REVIEW_MODE = "单月复盘"
SNAPSHOT_COMPARISON_MODE = "时点对比"

GROUPS = {
    "组合总览": {
        "overview": "复盘首页",
        "charts-overview": "历史趋势",
        "return-plan": "收益计划完成情况",
    },
    "资产分析": {
        "asset-class-overview": "投资品种",
        "equity-dashboard": "股票专项看板",
        "company-stock-holdings": "公司股票持仓排名",
        "stock-industry-concentration": "股票行业集中度",
    },
    "管理人分析": {
        "strategy-book-overview": "委内 / 委外比较",
        "manager-attribution": "投资经理 / 受托方归因",
    },
    "账户分析": {
        "account-overview": "账户表现",
        "duration-overview": "账户久期",
        "mandate-overview": "委受托维度",
        "account-class-breakdown": "账户内品种拆解",
    },
    "数据与说明": {
        "quality-checks": "数据核对",
        "income-difference": "财务与综合收益差异",
        "glossary": "指标词典",
        "guide": "使用说明",
    },
}
PAGES = {page: name for group in GROUPS.values() for page, name in group.items()}
HELP_PAGES = {"guide", "glossary"}
RELATED = {
    "overview": ("charts-overview", "return-plan", "company-stock-holdings", "strategy-book-overview", "quality-checks"),
    "charts-overview": ("asset-class-overview", "return-plan"),
    "return-plan": ("asset-class-overview", "charts-overview"),
    "asset-class-overview": ("return-plan", "account-class-breakdown", "manager-attribution"),
    "manager-attribution": ("strategy-book-overview", "company-stock-holdings"),
    "strategy-book-overview": ("manager-attribution", "equity-dashboard"),
    "account-overview": ("account-class-breakdown", "duration-overview", "mandate-overview"),
    "duration-overview": ("account-class-breakdown", "account-overview"),
    "mandate-overview": ("account-overview", "strategy-book-overview"),
    "account-class-breakdown": ("account-overview", "duration-overview"),
    "equity-dashboard": ("company-stock-holdings", "stock-industry-concentration", "strategy-book-overview"),
    "company-stock-holdings": ("stock-industry-concentration", "equity-dashboard"),
    "stock-industry-concentration": ("company-stock-holdings", "equity-dashboard"),
    "quality-checks": ("income-difference", "glossary"),
    "income-difference": ("quality-checks", "account-overview"),
    "glossary": ("guide",),
}


def go_to(page: str, mode: str | None = None, *, focus: bool = False) -> None:
    """Run as a widget callback, before the next page instantiates its controls."""
    if page not in PAGES:
        raise ValueError(f"未知复盘页面 {page}")
    current = st.session_state.get("review_page", "overview")
    if page in HELP_PAGES and current not in HELP_PAGES:
        st.session_state["review_return_page"] = current
    st.session_state["review_page"] = page
    if mode is not None:
        st.session_state["分析视角"] = mode
    if page == "manager-attribution":
        st.session_state["review_focus"] = focus


def return_from_help() -> None:
    go_to(st.session_state.get("review_return_page", "overview"), focus=st.session_state.get("review_focus", False))


def start_case(page: str, mode: str | None = None) -> None:
    go_to(page, mode, focus=page == "manager-attribution")


def open_account(key: str) -> None:
    account = st.session_state.get(key)
    if account:
        st.session_state["review_account"] = account
        go_to("account-class-breakdown")


def open_manager(managers: dict[str, tuple[str, str]]) -> None:
    selection = managers.get(st.session_state.get("home_manager"))
    if selection:
        board, entity = selection
        st.session_state.update(review_board=board, review_entity=entity)
        go_to("manager-attribution", focus=True)


def sidebar_nav(page: str) -> None:
    with st.container(key="review-directory", gap="xxsmall"):
        for title, links in GROUPS.items():
            st.markdown(f'<div class="sidebar-nav-title">{title}</div>', unsafe_allow_html=True)
            for target, name in links.items():
                st.button(
                    name, key=f"nav-{target}", on_click=go_to, args=(target,),
                    type="primary" if target == page else "secondary", width="stretch",
                )


def render_related(page: str) -> None:
    destinations = RELATED.get(page, ())
    if not destinations:
        return
    with st.container(horizontal=True, horizontal_alignment="left", vertical_alignment="center"):
        st.caption("相关分析", width="content")
        for target in destinations:
            st.button(PAGES[target], key=f"next-{target}", on_click=go_to, args=(target,))


def period_label(current: str, mode: str) -> str:
    day = date.fromisoformat(current)
    start = day.replace(month=1, day=1) if mode == YEAR_TO_DATE_MODE else day.replace(day=1)
    return f"{start:%m.%d} 至 {day:%m.%d}"


def last_month_end(current: str) -> str:
    return (date.fromisoformat(current).replace(day=1) - timedelta(days=1)).isoformat()


def scope_labels(page: str, current: str, mode: str, prior: str, year_open: str = "") -> list[tuple[str, str]]:
    """State only the periods actually used by the active view."""
    scope = {
        "overview": "全组合",
        "asset-class-overview": "全组合 · 按品种",
        "manager-attribution": "当前归因板块",
        "strategy-book-overview": "纳入比较的策略账户",
        "equity-dashboard": "委内及委外权益",
        "company-stock-holdings": "下方所选股票范围",
        "stock-industry-concentration": "下方所选直接股票",
        "account-overview": "全部账户",
        "account-class-breakdown": "仅下方所选账户",
        "duration-overview": "全部账户 · 有效久期",
        "mandate-overview": "全部委受托关系",
        "return-plan": "计划覆盖的投资品种",
    }.get(page, "全组合")
    if page == "charts-overview":
        return [("范围", "全组合 · 全部可用时点"), ("收益", "各时点本月累计和年初累计")]
    if page in {"stock-industry-concentration", "duration-overview"}:
        return [("范围", scope), ("当前视角", "仅看时点持仓")]
    if page == "return-plan":
        mode = YEAR_TO_DATE_MODE
    items = [("范围", scope), ("当前视角", mode), ("收益期间", period_label(current, mode))]
    if page in {"overview", "asset-class-overview", "account-overview", "mandate-overview",
                "account-class-breakdown", "manager-attribution", "strategy-book-overview"}:
        baseline = prior
        if mode == YEAR_TO_DATE_MODE and page != "manager-attribution":
            baseline = year_open or "年初"
        items.append(("市值比较基准", baseline or "暂无上月末"))
    return items
