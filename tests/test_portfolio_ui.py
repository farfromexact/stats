import unittest
from unittest.mock import Mock, patch

import portfolio_ui


class PortfolioInteractionTest(unittest.TestCase):
    def test_local_interaction_checks_for_new_snapshots_before_using_old_rows(self):
        fragments = []
        draw = Mock()
        with (
            patch.object(portfolio_ui, "st") as ui,
            patch.object(portfolio_ui, "data_source_signature", return_value=("old",)) as signature,
        ):
            ui.session_state = {"review_source_signature": ("old",)}
            ui.fragment.side_effect = lambda callback: fragments.append(callback) or callback
            ui.rerun.side_effect = StopIteration

            @portfolio_ui.review_fragment
            def section(snapshot):
                draw(snapshot)

            section("original")
            signature.assert_not_called()
            fragments[0]()
            ui.rerun.assert_not_called()
            self.assertEqual(draw.call_count, 2)

            signature.return_value = ("new",)
            with self.assertRaises(StopIteration):
                fragments[0]()
            ui.rerun.assert_called_once_with()
            self.assertEqual(draw.call_count, 2)
