"""Fixed income in the scope of the November 2026 investment income report."""
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio_data import SNAPSHOT_STATUS_OFFICIAL


DIRECT = "直接持债"
FUNDS = "债券类基金及产品"
DEPOSITS = "存款及存单"
NONSTANDARD = "非标"
ALL = "全部固收"
GROUPS = {
    DIRECT: ("政府债", "金融债", "企业债", "资产支持证券"),
    FUNDS: (FUNDS,),
    DEPOSITS: ("银行存款", "同业存单"),
    NONSTANDARD: ("信托计划", "债权计划", "资产支持计划", "持有型不动产ABS"),
}
PRODUCT_GROUP = {p: group for group, products in GROUPS.items() for p in products}
REPORT_CLASS = {DIRECT: "债券类", FUNDS: "债券类", DEPOSITS: "存款类", NONSTANDARD: "非标类"}
# Classify the top-level investment only. Single mandate plans are reported
# separately, as are cash, money market funds and repo financing.
PRODUCTS = {
    **{p: p for p in PRODUCT_GROUP if p not in (FUNDS, "银行存款")},
    "存款": "银行存款", "资产支持证券（债券）": "资产支持证券",
    "债券型基金": FUNDS, "固收类保险资管产品": FUNDS, "货币类产品": FUNDS,
}
EXCLUDED_MANDATES = {"资管公司产品", "单一委外", "资管自营", "华泰财险委托"}
STRATEGIES = ("委内 · 配置", "委内 · 交易", "委内 · 流动性", "委外", "直投", "委内 · 未标记")
ACCOUNTS = ("传统", "分红", "自有", "万能", "永续债", "资本补充债")
BANDS = ("3 年及以下", "3 至 5 年", "5 至 10 年", "10 至 15 年", "15 至 20 年", "20 年以上", "无有效久期")
INCOME = {
    "finance_income_ytd": "finance_ytd", "comprehensive_income_ytd": "income_ytd",
    "finance_income_mtd": "finance_mtd", "comprehensive_income_mtd": "income_mtd",
}
CONTROL_DATE = "2026-11-30"
CONTROLS = Path(__file__).parent / "data" / f"fixed_income_report_{CONTROL_DATE}.csv"
MIN_AVERAGE = .005  # Below the displayed balance precision, residuals distort the rates.


def report_rows(data: pd.DataFrame) -> pd.DataFrame:
    """One partition of the same portfolio for all views, including realised P&L."""
    asset = data.asset_class.str.strip()
    mask = asset.isin(PRODUCTS) & ~data.mandate_type.str.strip().isin(EXCLUDED_MANDATES)
    fields = ["snapshot_date", "snapshot_status", "account_bucket", "mandate_type",
              "asset_class_level_3", "trade_strategy", "full_market_value", "duration", *INCOME]
    rows = data.loc[mask, fields].rename(columns=INCOME).copy()
    rows["product"] = asset[mask].map(PRODUCTS)
    rows["group"] = rows["product"].map(PRODUCT_GROUP)
    rows["report_class"] = rows["group"].map(REPORT_CLASS)
    detail = rows.asset_class_level_3.fillna("").str.strip().replace(
        {"一般地方政府债": "地方政府债", "": "未填报"}
    )
    rows["detail"] = rows["product"].where(~rows["product"].isin(("政府债", "金融债", "企业债")), detail)
    rows["detail"] = rows.detail.where(rows["group"].ne(FUNDS), asset[mask])

    mandate = rows.mandate_type.fillna("").str.strip()
    strategy = rows.trade_strategy.fillna("").str.strip()
    # Composite liquidity flags are secondary to the investment strategy.
    rows["strategy"] = np.select(
        [mandate.eq("直投"), mandate.ne("委托资管"), strategy.str.contains("配置"),
         strategy.str.contains("交易"), strategy.eq("流动性")],
        ["直投", "委外", "委内 · 配置", "委内 · 交易", "委内 · 流动性"], "委内 · 未标记",
    )
    rows["strategy_detail"] = rows["group"].where(
        rows.strategy.ne("委外"), mandate.str.removeprefix("委托").replace("", "未标记")
    )
    account = rows.account_bucket.fillna("未分账户").str.strip()
    rows["account"] = np.select(
        [account.str.contains("分红"), account.str.startswith("万能"),
         account.str.contains("永续债"), account.str.startswith("资本补充债")],
        ["分红", "万能", "永续债", "资本补充债"], account,
    )
    rows["account_detail"] = account.where(rows.account.ne(account), rows["group"])
    return rows


def period_rows(rows: pd.DataFrame, date: str, prior: str) -> pd.DataFrame:
    """Build additive components once, before changing scope or drill-down.

    A missing holding in a complete monthly portfolio has zero balance. A missing
    monthly portfolio makes all annualized returns unavailable. Comparison dates
    outside the year (or other interim dates) never enter the average.
    """
    month = pd.Timestamp(date).month
    dates = pd.period_range(end=date, periods=month + 1, freq="M").to_timestamp(how="end")
    observations = dates.strftime("%Y-%m-%d").tolist()
    observations[-1] = date
    official = rows.snapshot_status.eq(SNAPSHOT_STATUS_OFFICIAL)
    basis = rows.snapshot_date.eq(date) | (official & rows.snapshot_date.isin(observations[:-1]))
    part = rows.loc[basis | rows.snapshot_date.eq(prior)].copy()
    now, previous = part.snapshot_date.eq(date), part.snapshot_date.eq(prior)
    value = part.full_market_value
    part["visible"] = now | previous
    part["balance"] = value.where(now, 0.)
    part["prior"] = value.where(previous, 0.) if previous.any() else np.nan
    part["average"] = np.nan
    if rows.loc[basis, "snapshot_date"].nunique() == len(observations):
        part["average"] = value.where(part.snapshot_date.isin(observations), 0.) / len(observations)
    part.loc[~now, list(INCOME.values())] = 0.

    # Duration is a market-value weighted statistic on positive direct bond
    # positions. Preserve the missing-duration bucket for coverage and deltas.
    positive = value.clip(lower=0).where(part["group"].eq(DIRECT), 0.)
    duration = part.duration.where(part.duration.gt(0) & np.isfinite(part.duration))
    part["positive"] = positive.where(now, 0.)
    part["prior_positive"] = positive.where(previous, 0.) if previous.any() else np.nan
    part["eligible"] = part.positive.where(duration.notna(), 0.)
    part["weighted"] = part.eligible * duration.fillna(0.)
    part["band"] = pd.cut(duration, [0, 3, 5, 10, 15, 20, np.inf], labels=BANDS[:-1])
    part["band"] = part.band.astype("string").fillna(BANDS[-1]).where(part["group"].eq(DIRECT), "")
    keys = ["group", "report_class", "product", "detail", "strategy", "strategy_detail",
            "account", "account_detail", "band"]
    fields = ["visible", "balance", "prior", "average", *INCOME.values(),
              "positive", "prior_positive", "eligible", "weighted"]
    return part.groupby(keys, sort=False, as_index=False, dropna=False)[fields].sum(min_count=1)


def scoped(rows: pd.DataFrame, scope: str) -> pd.DataFrame:
    if scope == ALL:
        return rows
    if scope in GROUPS:
        return rows.loc[rows["group"].eq(scope)]
    if scope in PRODUCT_GROUP:
        return rows.loc[rows["product"].eq(scope)]
    return rows.loc[rows["product"].eq("政府债") & rows.detail.eq(scope)]


def scopes(rows: pd.DataFrame, direct_only: bool) -> list[str]:
    visible = rows.loc[rows.visible.gt(0)]
    result = [] if direct_only else [ALL]
    for group, products in GROUPS.items():
        if direct_only and group != DIRECT:
            continue
        names = set(visible.loc[visible["group"].eq(group), "product"])
        if not names:
            continue
        result.append(group)
        for name in products:
            if name in names and name != group:
                result.append(name)
                if name == "政府债":
                    for label in ("地方政府债", "国债"):
                        if visible.detail.eq(label).any():
                            result.append(label)
    return result


def summary(rows: pd.DataFrame, date: str, by: str | list[str] = "total") -> pd.DataFrame:
    """Recompute rates from aggregated year-to-date P&L and average balances."""
    if by == "total":
        rows = rows.assign(total="合计")
    fields = ["visible", "balance", "prior", "average", *INCOME.values()]
    result = rows.groupby(by, sort=False)[fields].sum(min_count=1)
    result = result.loc[result.visible.gt(0)].copy()
    result["delta"] = result.balance - result.prior
    factor = 12 / pd.Timestamp(date).month / result.average.where(result.average.ge(MIN_AVERAGE))
    result["finance_rate"] = result.finance_ytd * factor
    result["income_rate"] = result.income_ytd * factor
    return result


def duration_summary(rows: pd.DataFrame, by: str | list[str] = "band") -> pd.DataFrame:
    rows = rows.loc[rows["group"].eq(DIRECT)]
    if by == "total":
        rows = rows.assign(total="合计")
    fields = ["positive", "prior_positive", "eligible", "weighted"]
    result = rows.groupby(by, sort=False)[fields].sum(min_count=1)
    result = result.loc[result.positive.gt(0) | result.prior_positive.gt(0)].copy()
    result["delta"] = result.positive - result.prior_positive
    result["duration"] = result.weighted / result.eligible.where(result.eligible.gt(0))
    result["coverage"] = result.eligible / result.positive.where(result.positive.gt(0))
    base = rows.eligible.sum()
    result["contribution"] = result.weighted / base if base > 0 else np.nan
    return result


def report_check(rows: pd.DataFrame) -> pd.DataFrame:
    """Compare live snapshots with 总表 rows 2–10 and 18–22, columns C, G, I, E, F."""
    control = pd.read_csv(CONTROLS, index_col="name")
    period = period_rows(rows, CONTROL_DATE, "")
    computed = pd.concat([summary(period, CONTROL_DATE, key) for key in ("report_class", "product")])
    return computed.reindex_like(control) - control
