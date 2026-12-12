import unittest

from streamlit.testing.v1 import AppTest

from review_guide import READING_TIPS


def _demo_guide():
    import streamlit as st

    from review_guide import render_guide

    def go(section, mode):
        st.session_state["destination"] = section, mode

    render_guide(go, st.session_state["modes"])


class ReviewGuideTest(unittest.TestCase):
    def setUp(self):
        self.page = AppTest.from_function(_demo_guide, default_timeout=15)
        self.page.session_state["modes"] = ["年初以来", "单月复盘", "时点对比"]

    def test_guide_buttons_route_to_review_sections_and_set_supported_modes(self):
        cases = [
            ("月度组合复盘", [("overview", "单月复盘"), ("asset-class-overview", "单月复盘")]),
            ("查经理贡献和拖累", [("manager-attribution", "年初以来")]),
            ("查账户配置和收益", [("account-class-breakdown", None), ("account-overview", None)]),
        ]
        page = self.page.run()
        for task, destinations in cases:
            with self.subTest(task=task):
                page.radio[0].set_value(task).run()
                self.assertEqual(len(page.button), len(destinations))
                for index, destination in enumerate(destinations):
                    page.button[index].click().run()
                    self.assertFalse(page.exception)
                    self.assertEqual(page.session_state["destination"], destination)
                    self.assertIn(destination[0], READING_TIPS)

    def test_guide_does_not_request_unavailable_modes(self):
        self.page.session_state["modes"] = ["时点对比"]
        page = self.page.run()
        self.assertIn("上一个自然月", page.info[0].value)
        self.assertFalse(page.button)
        page.radio[0].set_value("查经理贡献和拖累").run()
        page.button[0].click().run()
        self.assertFalse(page.exception)
        self.assertEqual(page.session_state["destination"], ("manager-attribution", None))

    def test_glossary_filters_titles_and_definitions_and_resets(self):
        page = AppTest.from_string(
            "from review_guide import render_glossary\nrender_glossary()", default_timeout=15
        ).run()
        groups = [item.label for item in page.expander]
        page.text_input[0].input(" oci ").run()
        self.assertEqual([item.label for item in page.expander], ["股票与行业"])
        self.assertIn("其他综合收益", page.markdown[0].value)
        page.text_input[0].input("12 月 3 日").run()
        self.assertIn("时点对比", page.markdown[0].value)
        self.assertIn("12 月 1 日至 10 日", page.markdown[0].value)
        page.text_input[0].input("无匹配项").run()
        self.assertTrue(page.info)
        page.text_input[0].input("").run()
        self.assertFalse(page.exception)
        self.assertEqual([item.label for item in page.expander], groups)
