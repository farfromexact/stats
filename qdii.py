"""Overseas entrusted books, kept separate from domestic Stock Connect and ODI."""
import numpy as np
import pandas as pd


TRUSTEES = ("国寿富兰克林", "太保投资香港", "太平资产香港")
MANDATES = {"委托" + name: name for name in TRUSTEES}
# Earlier snapshots used short mandate labels also seen on domestic books.
LEGACY = {"委托国寿": TRUSTEES[0], "委托太保": TRUSTEES[1], "委托太平": TRUSTEES[2]}
SPECIAL = {"02460.STK.HK": "华润饮料", "02580.STK.HK": "奥克斯电气"}
GROUPS = {
    "股票": "股票", "企业债": "债券", "金融债": "债券", "政府债": "债券",
    "同业存单": "债券", "资产支持证券": "债券", "股票型基金": "基金",
    "债券型基金": "基金", "股权基金": "基金", "混合型基金": "基金",
    "货币类基金": "现金及货基", "货币类产品": "现金及货基", "活期存款": "现金及货基",
    "存款": "现金及货基",
}
MARKETS = {"HK": "港股", "NASDAQ": "美股", "XNYS": "美股", "NYSE": "美股", "US": "美股"}


def split_books(snapshot, ytd):
    """Only use explicitly designated books; retain non-QDII rows for reconciliation."""
    mandate = snapshot["mandate_type"].fillna("").str.strip()
    book = snapshot["fund_book_name"].fillna("").str.upper()
    eligible = book.str.contains("QDII") & ~book.str.contains("ODI|港股通")
    eligible &= ~snapshot.asset_code.fillna("").str.upper().str.endswith((".SHSC", ".SZSC"))
    manager = mandate.map(MANDATES).fillna(mandate.map(LEGACY).where(eligible))
    selected = manager.notna()
    rows = snapshot.loc[selected].copy()
    rows["trustee"] = manager.loc[selected]
    excluded = rows.loc[~eligible.loc[selected]].copy()
    rows = rows.loc[eligible.loc[selected]].copy()
    period = "ytd" if ytd else "mtd"
    rows["income"] = rows[f"comprehensive_income_{period}"]
    rows["capital"] = rows[f"avg_capital_{period}"]
    rows["bucket"] = rows.asset_class.map(GROUPS).fillna("其他及调节")
    code = rows.asset_code.fillna("").str.strip().str.upper()
    rows["special"] = rows.bucket.eq("股票") & code.isin(SPECIAL)
    market = code.str.rsplit(".", n=1).str[-1].map(MARKETS).fillna("其他股票")
    rows["segment"] = rows.bucket.where(rows.bucket.ne("股票"), market)
    rows["security"] = code.where(code.ne(""), rows.asset_name)
    return rows, excluded


def overview(rows):
    """Income includes closed positions. Allocation weights use signed account value."""
    value = rows.full_market_value.sum()
    capital = rows.capital.sum()
    income = rows.income.sum()
    allocation = rows.groupby("bucket").full_market_value.sum().to_dict()
    return dict(value=value, capital=capital, income=income, allocation=allocation,
                rate=income / capital if capital > 0.0001 else np.nan,
                weight=allocation.get("股票", 0) / value if value > 0 else np.nan)


def holdings(rows):
    """Group across accounts before selecting current positions, including all related P&L."""
    work = rows.loc[rows.bucket.isin(["股票", "债券", "基金", "现金及货基"])].copy()
    duration = pd.to_numeric(work.get("duration", pd.Series(index=work.index, dtype=float)), errors="coerce")
    positive = work.full_market_value.clip(lower=0)
    valid = work.bucket.eq("债券") & duration.gt(0) & np.isfinite(duration)
    work["positive"] = positive
    work["covered"] = positive.where(valid, 0)
    work["weighted"] = work.covered * duration.where(valid, 0)
    by_security = work.groupby(["segment", "security"], as_index=False).agg(
        name=("asset_name", "first"), value=("full_market_value", "sum"),
        income=("income", "sum"), special=("special", "any"),
        positive=("positive", "sum"), covered=("covered", "sum"), weighted=("weighted", "sum"),
    )
    result = by_security.loc[by_security.value.gt(0)].copy()
    result["duration"] = result.weighted / result.covered.where(result.covered.gt(0))
    result["coverage"] = result.covered / result.positive
    amounts = work.groupby(["segment", "security", "trustee"]).full_market_value.sum().unstack("trustee")
    return (result.join(amounts.reindex(columns=TRUSTEES), on=["segment", "security"])
            .sort_values(["value", "security"], ascending=[False, True]).reset_index(drop=True))
