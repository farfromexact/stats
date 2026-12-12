import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

from review_quality import quality_flags


class QualityFlagsTest(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame(
            {
                "manager": ["未分配/待确认", "甲", "乙", "丙"],
                "asset_class": ["未分类/待确认", "股票", "政府债", "存款"],
                "avg_capital_ytd": [0.0001, -1.0, 0.0, 0.000101],
                "finance_income_ytd": [0.0, 0.03, 0.0, 0.0],
                "comprehensive_income_ytd": [-0.1, 0.0, 0.0, -0.2],
                "avg_capital_mtd": [0.001, 0.001, 0.0, 0.0],
                "finance_income_mtd": [0.0, 0.0, 0.0, 0.0],
                "comprehensive_income_mtd": [0.01, -0.01, 0.03, 0.0],
            },
            index=[12, 27, 30, 82],
        )

    def test_overlapping_checks_keep_source_index_and_income_threshold(self):
        original = self.rows.copy()
        flags = quality_flags(self.rows, "年初以来", 0.0001)
        self.assertEqual(flags.columns.tolist(), ["未分配经理", "缺省分类", "异常收益率", "负收益资产"])
        self.assertTrue(flags.dtypes.eq(bool).all())
        self.assertTrue(flags.loc[12].all())
        self.assertEqual(flags["异常收益率"].tolist(), [True, True, False, False])
        self.assertEqual(flags["负收益资产"].tolist(), [True, False, False, True])
        self.assertEqual(flags.any(axis=1).sum(), 3)
        self.assertFalse(quality_flags(self.rows, "年初以来", 0).loc[12, "异常收益率"])
        pd.testing.assert_frame_equal(original, self.rows)

    def test_snapshot_comparison_uses_current_month_income(self):
        flags = quality_flags(self.rows, "时点对比", 0.0001)
        pd.testing.assert_frame_equal(flags, quality_flags(self.rows, "单月复盘", 0.0001))
        self.assertEqual(flags["异常收益率"].tolist(), [False, False, True, False])
        self.assertEqual(flags["负收益资产"].tolist(), [False, True, False, False])

    def test_details_are_opt_in_paginated_and_scoped_to_local_account(self):
        at = AppTest.from_string(
            """
import pandas as pd
from review_quality import render_quality_review

rows = pd.DataFrame({
    "snapshot_date": "2026-12-10",
    "source_row_no": range(2, 103),
    "source_file_name": "测试.xlsx",
    "manager": "甲",
    "account_bucket": ["传统"] * 100 + ["自有"],
    "asset_name": "甲债",
    "asset_code": "X",
    "asset_class": "政府债",
    "avg_capital_mtd": 1.0,
    "finance_income_mtd": 0.0,
    "comprehensive_income_mtd": range(-1, -102, -1),
})
render_quality_review(rows, "时点对比", 0.0001)
""",
            default_timeout=20,
        ).run()
        self.assertFalse(at.exception)
        self.assertFalse(at.dataframe)
        self.assertEqual(at.selectbox[0].options, ["综合收益为负"])
        at.selectbox[0].select("负收益资产").run()
        self.assertEqual(len(at.dataframe[0].value), 100)
        self.assertEqual(at.dataframe[0].value["源表行号"].iloc[0], 102)
        at.number_input[0].set_value(2).run()
        self.assertEqual(at.dataframe[0].value["源表行号"].tolist(), [2])
        at.selectbox[1].select("自有").run()
        self.assertFalse(at.exception)
        self.assertFalse(at.number_input)
        self.assertEqual(at.dataframe[0].value["源表行号"].tolist(), [102])
        self.assertIn("本月以来综合收益（亿）", at.dataframe[0].value)


if __name__ == "__main__":
    unittest.main()
