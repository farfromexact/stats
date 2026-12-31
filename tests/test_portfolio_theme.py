import unittest
from unittest.mock import patch

import pandas as pd

import app
import portfolio_theme as theme
import qdii_view


class PortfolioThemeTest(unittest.TestCase):
    def test_returns_and_loss_magnitudes_in_detail_tables(self):
        frame = pd.DataFrame({
            "comprehensive_income_period": [1., -1., 0., None],
            "loss_amount_period": [0., 1., 0., 0.],
            "full_market_value_delta": [-4., 3., 0., 1.],
        })
        styled = app.format_table(frame)
        colors = styled._compute().ctx
        self.assertEqual(dict(colors[0, 0])["color"], theme.GAIN)
        self.assertEqual(dict(colors[1, 0])["color"], theme.LOSS)
        self.assertEqual(dict(colors[1, 1])["color"], theme.LOSS)
        self.assertFalse(colors[2, 0])
        self.assertFalse(colors[0, 2])
        self.assertEqual(dict(colors[3, 0])["background-color"], theme.MISSING)
        pd.testing.assert_frame_equal(styled.data, app.clean_for_display(frame))

    def test_positive_below_cost_is_still_positive_and_missing_is_not_zero(self):
        frame = pd.DataFrame({"account_bucket": list("甲乙丙丁"),
                              "comprehensive_return_mtd": [.01, -.02, 0., None]})
        with patch.object(app.st, "altair_chart") as draw:
            app.render_bar_chart(frame, "comprehensive_return_mtd", "account_bucket", "收益", "收益率",
                                 threshold_color_value=.03, label_order=list("甲乙丙丁"), show_value_labels=True)
        spec = draw.call_args.args[0].to_dict()
        bars = spec["layer"][0]
        color = bars["encoding"]["color"]
        self.assertEqual(color["value"], theme.NAVY)
        conditions = {c["test"]: c["value"] for c in color["condition"]}
        self.assertEqual(conditions["datum._observed > 0"], theme.GAIN)
        self.assertEqual(conditions["datum._observed < 0"], theme.LOSS)
        rows = spec["datasets"][bars["data"]["name"]]
        self.assertEqual(rows[0]["_cost_rate_note"], "低于成本率")
        self.assertEqual(rows[0]["_value_label"], "+1.00%")
        self.assertNotEqual(rows[2]["_value_label"], rows[3]["_value_label"])
        self.assertEqual(rows[3]["_value_label"], "—")

    def test_market_value_changes_never_use_profit_or_loss_colors(self):
        frame = pd.DataFrame({"asset_class": ["股票", "基金"], "full_market_value_delta": [-1., 1.]})
        with patch.object(app.st, "altair_chart") as draw:
            app.render_bar_chart(frame, "full_market_value_delta", "asset_class", "变动", "市值变化")
        spec = draw.call_args.args[0].to_dict()
        rules = spec["layer"][0]["encoding"]["color"]["condition"]
        colors = {rule["value"] for rule in rules}
        self.assertTrue({theme.NAVY, theme.BLUE_MID} <= colors)
        self.assertTrue({theme.GAIN, theme.LOSS}.isdisjoint(colors))

    def test_return_heatmap_keeps_missing_zero_and_funding_distinct(self):
        frame = pd.DataFrame({
            "asset_class": ["股票", "存款", "正回购", "金融债"],
            "account_bucket": ["自有"] * 4,
            "full_market_value_current": [20., 10., -3., 40.],
            "comprehensive_income_mtd_current": [-1., 1., -2., 1.],
            "comprehensive_return_mtd": [None, 0., -.02, .01],
        })
        original = frame.copy()
        with patch.object(app.st, "altair_chart") as draw, patch.object(app.st, "caption"):
            app.render_heatmap(frame, app.ALL, app.MONTH_REVIEW_MODE)
        spec = draw.call_args_list[0].args[0].to_dict()
        cells = spec["datasets"][spec["data"]["name"]]
        self.assertEqual([r["_sign"] for r in cells], ["—", "0", "−", "+"])
        self.assertTrue(cells[2]["_is_funding_asset_class"])
        self.assertIsNone(cells[2]["_return_weighted_score"])
        pd.testing.assert_frame_equal(frame, original)

    def test_qdii_identity_is_separate_from_signed_returns(self):
        self.assertEqual(qdii_view.TRUSTEE_COLORS, {
            "国寿富兰克林": "#2463b3", "太保投资香港": "#138452", "太平资产香港": "#e16b16",
        })
        self.assertIn('class="gain">+1.00%', qdii_view._income(.01, rate=True))
        self.assertIn('class="loss">-1.00%', qdii_view._income(-.01, rate=True))
        self.assertIn('class="pf-missing">—', qdii_view._income(None))
        self.assertNotIn('class="gain"', qdii_view._income(0.))
