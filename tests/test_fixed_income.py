import unittest
from pathlib import Path

import pandas as pd
from lxml import html
from streamlit.testing.v1 import AppTest

import fixed_income as fi
import fixed_income_view as view


SNAPSHOTS = Path(__file__).resolve().parents[1] / "data" / "snapshot_parquet"
NOV, DEC = "2026-11-30", "2026-12-24"


def snapshot(date):
    return pd.read_parquet(SNAPSHOTS / f"{date}.parquet")


class FixedIncomeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dates = pd.date_range("2025-12-31", NOV, freq="ME").strftime("%Y-%m-%d").tolist()
        data = pd.concat([snapshot(d) for d in dates + ["2026-12-17", DEC]], ignore_index=True)
        cls.rows = fi.report_rows(data)
        cls.dec = fi.period_rows(cls.rows, DEC, NOV)

    def test_november_report_all_amounts_and_rates(self):
        diff = fi.report_check(self.rows)
        self.assertEqual(diff.shape, (14, 5))
        self.assertTrue(diff.abs().lt(1e-8).all().all(), diff)
        nov = fi.period_rows(self.rows, NOV, "2026-10-31")
        total = fi.summary(nov, NOV).loc["合计"]
        self.assertAlmostEqual(total.balance, 6755.5564624453)
        self.assertAlmostEqual(total.average, 6365.580783782924)
        self.assertAlmostEqual(total.income_rate, total.income_ytd / total.average * 12 / 11)

    def test_same_scope_across_breakdowns_and_income_on_zero_balance(self):
        for by in ("product", "report_class", "group", "strategy", "account"):
            with self.subTest(by=by):
                summary = fi.summary(self.dec, DEC, by)
                self.assertAlmostEqual(summary.balance.sum(), 7143.660519, places=5)
                self.assertAlmostEqual(summary.finance_ytd.sum(), 224.825260, places=5)
                self.assertAlmostEqual(summary.income_ytd.sum(), 440.802478, places=5)
                self.assertAlmostEqual(summary.average.sum(), 6425.433071, places=5)
        marked = fi.summary(self.dec, DEC, "strategy").loc["委内 · 未标记"]
        self.assertAlmostEqual(marked.balance, 0., places=5)
        self.assertLess(marked.finance_ytd, -.9)
        self.assertTrue(pd.isna(marked.finance_rate))
        local = fi.scoped(self.dec, "地方政府债")
        self.assertAlmostEqual(fi.summary(local, DEC).loc["合计", "delta"], 279.591826, places=5)
        strategy = fi.summary(local, DEC, "strategy")
        self.assertAlmostEqual(strategy.loc["委内 · 配置", "delta"], 185.460965, places=5)
        self.assertAlmostEqual(fi.summary(local, DEC, "account").loc["传统", "balance"], 3327.61301, places=4)

    def test_classification_keeps_products_and_excludes_lookthrough(self):
        labels = ["政府债"] * 5 + ["存款", "同业存单", "持有型不动产ABS", "资产支持证券（债券）",
                                  "货币类产品", "货币类基金", "单一资产管理计划（固收类产品）", "活期存款", "正回购"]
        raw = snapshot(DEC).iloc[:len(labels)].copy()
        raw["asset_class"] = labels
        raw["mandate_type"] = [*fi.EXCLUDED_MANDATES, "委托人保"] + ["委托资管"] * (len(labels)-5)
        raw["trade_strategy"] = ["交易,流动性"] * 6 + ["配置,流动性"] * (len(labels)-6)
        rows = fi.report_rows(raw)
        self.assertEqual(rows["product"].tolist(), ["政府债", "银行存款", "同业存单", "持有型不动产ABS", "资产支持证券", fi.FUNDS])
        self.assertEqual(rows["group"].tolist(), [fi.DIRECT, fi.DEPOSITS, fi.DEPOSITS, fi.NONSTANDARD, fi.DIRECT, fi.FUNDS])
        self.assertEqual(rows.strategy.tolist()[:3], ["委外", "委内 · 交易", "委内 · 配置"])
        self.assertNotIn("group", raw.columns)

    def test_interim_and_comparison_dates_do_not_change_denominator(self):
        other = fi.period_rows(self.rows, DEC, "2026-12-17")
        dec = fi.summary(other, DEC).loc["合计"]
        self.assertAlmostEqual(dec.average, 6425.433071, places=5)
        self.assertAlmostEqual(dec.prior, 7096.886, places=3)
        self.assertAlmostEqual(dec.finance_mtd, 34.448347, places=5)
        missing = self.rows.loc[self.rows.snapshot_date.ne("2026-02-28")]
        result = fi.summary(fi.period_rows(missing, DEC, ""), DEC).loc["合计"]
        self.assertTrue(pd.isna(result.delta))
        self.assertTrue(pd.isna(result.finance_rate))
        self.assertTrue(pd.isna(result.income_rate))
        self.assertAlmostEqual(result.balance, dec.balance)

    def test_january_uses_previous_december_and_keeps_direct_mandates(self):
        jan = "2025-01-31"
        raw = pd.concat([snapshot("2024-12-31"), snapshot(jan), snapshot(DEC)], ignore_index=True)
        rows = fi.report_rows(raw)
        period = fi.period_rows(rows, jan, DEC)
        summary = fi.summary(period, jan)
        opening = rows.loc[rows.snapshot_date.eq("2024-12-31"), "full_market_value"].sum()
        self.assertAlmostEqual(summary.average.iloc[0], (opening + summary.balance.iloc[0]) / 2)
        self.assertAlmostEqual(summary.prior.iloc[0], 7143.660519, places=5)
        self.assertIn("直投", fi.summary(period, jan, "strategy").index)

    def test_duration_coverage_missing_and_contributions(self):
        bands = fi.duration_summary(self.dec)
        total = fi.duration_summary(self.dec, "total").loc["合计"]
        self.assertAlmostEqual(total.duration, 16.16546, places=4)
        self.assertAlmostEqual(total.coverage, .99784, places=5)
        self.assertAlmostEqual(bands.contribution.sum(), total.duration)
        self.assertTrue(pd.isna(bands.loc["无有效久期", "duration"]))
        self.assertTrue(fi.duration_summary(fi.scoped(self.dec, fi.FUNDS)).empty)
        self.assertAlmostEqual(bands.loc[list(fi.BANDS[4:6]), "weighted"].sum() / total.weighted, .843536778, places=6)
        self.assertIn("84.35%", view._duration(self.dec, "较上月末"))
        raw = snapshot(DEC).head(6).copy()
        raw["asset_class"], raw["mandate_type"] = "政府债", "委托资管"
        raw["duration"] = [0, 3, 5, 15, float("nan"), 21]
        raw["full_market_value"] = [2, 4, 0, 2, 1, -1]
        parts = fi.period_rows(fi.report_rows(raw), DEC, "")
        bands = fi.duration_summary(parts)
        self.assertEqual(set(bands.index), {"无有效久期", "3 年及以下", "10 至 15 年"})
        self.assertAlmostEqual(bands.contribution.sum(), 7.)
        self.assertTrue(bands.delta.isna().all())

    def test_html_escapes_subtypes_and_supports_all_filters(self):
        for name in fi.scopes(self.dec, False):
            rows = fi.scoped(self.dec, name)
            for dimension in list(view.VIEWS)[:3]:
                body = view._breakdown(rows, DEC, dimension, name, "本月", "较对比日", True)
                self.assertIn("年化综合", body)
                self.assertNotIn("nan%", body)
        rows = self.dec.copy()
        rows.loc[rows.detail.eq("国债"), "detail"] = "<i>国债</i>"
        body = html.fromstring(view._breakdown(rows, DEC, "品种结构", fi.ALL, "本月", "较上月末", False))
        self.assertIn("<i>国债</i>", body.text_content())
        self.assertIn("本月财务", body.text_content())
        self.assertIn("地方政府债", body.xpath(".//details[@open]")[0].text_content())

    def test_streamlit_filter_and_lazy_audit(self):
        at = AppTest.from_string(f"""
import pandas as pd
import fixed_income_view as view
data = pd.concat([pd.read_parquet({str(SNAPSHOTS)!r} + "/" + d + ".parquet") for d in ["{NOV}", "{DEC}"]], ignore_index=True)
view.render_fixed_income(data, "{DEC}", "年初以来", "{NOV}")
""", default_timeout=15).run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.dataframe), 0)
        at.selectbox(key="fi-scope").select("地方政府债").run()
        at.radio(key="fi-view").set_value("管理策略").run()
        self.assertIn("+185.46", at.get("html")[-1].proto.body)
        at.radio(key="fi-view").set_value("资金账户").run()
        self.assertIn("3,327.61", at.get("html")[-1].proto.body)
        at.radio(key="fi-metric").set_value("年化率").run()
        self.assertIn("差额 (bp)", at.get("html")[-1].proto.body)
        at.selectbox(key="fi-scope").select("非标").run()
        at.radio(key="fi-view").set_value("直债久期").run()
        self.assertEqual(at.selectbox(key="fi-scope").value, fi.DIRECT)
        self.assertIn("16.17", at.get("html")[-1].proto.body)
        at.radio(key="fi-view").set_value("品种结构").run()
        self.assertEqual(at.selectbox(key="fi-scope").value, "非标")
        self.assertEqual(at.radio(key="fi-metric").value, "年化率")
        at.session_state["detail-fixed-income"] = True
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.dataframe[0].value), 4)
        self.assertIn("42/70", at.warning[0].value)
