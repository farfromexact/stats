"""Equity and property assets using the November 2026 investment income report."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from portfolio_data import SNAPSHOT_STATUS_OFFICIAL


# Match the investment product, not the name, mandate or accounting classification.
# Long-term stock positions and holding-type property ABS are outside these subtotals.
PRODUCTS = {
    "股权": ("股权基金", "未上市企业股权", "股权计划"),
    "不动产": ("不动产基金", "不动产直投", "公募REITS"),
}
THEME_BY_CLASS = {product: theme for theme, products in PRODUCTS.items() for product in products}
LABELS = {"未上市企业股权": "未上市股权", "公募REITS": "公募 REITs"}
AMOUNTS = ["full_market_value", "finance", "income", "capital"]
YTD_INCOME = ["finance_income_ytd", "comprehensive_income_ytd"]
BALANCE_DIR = Path(__file__).resolve().parent / "data"


def asset_class_theme(value: object) -> str:
    return THEME_BY_CLASS.get(str(value).strip().upper(), "常规品种")


def report_rows(data: pd.DataFrame, ytd: bool) -> pd.DataFrame:
    """Keep all accounts, including zero-balance records with period income."""
    period = "ytd" if ytd else "mtd"
    metrics = {
        f"finance_income_{period}": "finance",
        f"comprehensive_income_{period}": "income",
        f"avg_capital_{period}": "capital",
    }
    columns = [
        "snapshot_date", "snapshot_status", "account_bucket", "asset_class",
        "asset_class_level_2", "asset_name", "asset_code", "full_market_value",
        "finance_income_mtd", "comprehensive_income_mtd", f"avg_capital_{period}", *YTD_INCOME,
    ]
    product = data["asset_class"].str.strip().str.upper()
    mask = product.isin(THEME_BY_CLASS)
    rows = data.loc[mask, columns].copy()
    rows["asset_class"] = product.loc[mask]
    rows["theme"] = rows["asset_class"].map(THEME_BY_CLASS)
    for source, target in metrics.items():
        rows[target] = rows[source]
    return rows


def positions(rows: pd.DataFrame) -> pd.DataFrame:
    """Aggregate one theme at one date by code before ranking across accounts."""
    code = rows["asset_code"].fillna("").str.strip().replace({"-": "", "缺省": ""})
    key = code.where(code.ne(""), "名称|" + rows["asset_name"])
    return (
        rows.assign(security=key)
        .groupby("security", as_index=False, sort=False)
        .agg(asset_name=("asset_name", "first"), full_market_value=("full_market_value", "sum"),
             income=("income", "sum"))
    )


def ranking(assets: pd.DataFrame, by_income: bool) -> pd.DataFrame:
    if by_income:
        active = assets.loc[assets.income.ne(0)]
        metric = "income"
    else:
        active = assets.loc[assets.full_market_value.gt(0)]
        metric = "full_market_value"
    return active.sort_values([metric, "security"], ascending=[False, True]).head(5)


def direct_property(rows: pd.DataFrame) -> pd.Series:
    direct = rows.loc[rows.asset_class.eq("不动产直投")]
    labels = {"物权直投": "物权", "其他应收款": "其他应收款", "贷款": "贷款"}
    kind = direct.asset_class_level_2.map(labels).fillna("其他直投")
    return direct.groupby(kind).full_market_value.sum()


def history(rows: pd.DataFrame, date: str) -> pd.DataFrame:
    """Use one observation per month. Only the selected date may be interim."""
    selected = rows.snapshot_date.eq(date)
    official = rows.snapshot_status.eq(SNAPSHOT_STATUS_OFFICIAL)
    earlier_month = rows.snapshot_date.str[:7].lt(date[:7])
    return (
        rows.loc[selected | (official & earlier_month)]
        .groupby(["theme", "snapshot_date", "snapshot_status"], as_index=False)[
            ["full_market_value", "finance_income_mtd", "comprehensive_income_mtd"]
        ].sum()
    )


def rate_balances(rows: pd.DataFrame, date: str) -> pd.DataFrame:
    """One opening balance plus one closing balance per month, in 亿元.

    The 2026 file contains only the balances from the November investment income
    workbook, 平均余额!C41:N43 and C48:N50. Some were restated since the original
    snapshots. They apply to that reporting year and only to rate denominators.
    """
    month = pd.Timestamp(date).month
    periods = pd.period_range(end=date, periods=month + 1, freq="M")
    dates = periods.to_timestamp(how="end").strftime("%Y-%m-%d").tolist()
    dates[-1] = date  # An interim replaces the current month-end, never an extra observation.
    keys = ["snapshot_date", "asset_class"]
    index = pd.MultiIndex.from_product([dates, THEME_BY_CLASS], names=keys)
    eligible = rows.snapshot_status.eq(SNAPSHOT_STATUS_OFFICIAL) | rows.snapshot_date.eq(date)
    raw = rows.loc[eligible].groupby(keys).full_market_value.sum(min_count=1)
    basis = raw.reindex(index).rename("snapshot_balance").to_frame()
    path = BALANCE_DIR / f"equity_property_balances_{date[:4]}.csv"
    basis["report_balance"] = float("nan")
    if path.is_file():
        report = pd.read_csv(path, index_col="snapshot_date")
        basis["report_balance"] = report.rename_axis(columns="asset_class").stack()
    basis["balance"] = basis.report_balance.fillna(basis.snapshot_balance)
    basis["difference"] = (basis.report_balance - basis.snapshot_balance).round(10)
    return basis


def product_summary(current: pd.DataFrame, basis: pd.DataFrame) -> pd.DataFrame:
    """总表 E/F: annualize cumulative income over the mean of month-end balances."""
    fields = ["full_market_value", *YTD_INCOME]
    products = current.groupby(["theme", "asset_class"], as_index=False)[fields].sum(min_count=1)
    totals = current.groupby("theme", as_index=False)[fields].sum(min_count=1)
    result = pd.concat([products, totals.assign(asset_class="合计")], ignore_index=True)
    order = [(theme, product) for theme, group in PRODUCTS.items() for product in (*group, "合计")]
    result = result.set_index(["theme", "asset_class"]).reindex(order).dropna(how="all").reset_index()

    # A missing month must not silently shorten the average. Calculate subtotals
    # from the summed balances and income, never by averaging the individual rates.
    balances = basis.balance.unstack("asset_class")
    for group, names in PRODUCTS.items():
        balances[group] = balances[list(names)].sum(axis=1, skipna=False)
    keys = result.asset_class.where(result.asset_class.ne("合计"), result.theme)
    result["average_balance"] = keys.map(balances.mean(skipna=False))
    base = result.average_balance.where(result.average_balance.gt(0))
    month = pd.Timestamp(current.snapshot_date.iloc[0]).month
    result["finance_rate"] = result.finance_income_ytd / base * 12 / month
    result["income_rate"] = result.comprehensive_income_ytd / base * 12 / month
    return result
