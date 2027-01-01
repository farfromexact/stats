"""Interaction boundaries for the portfolio dashboard."""
from collections.abc import Callable
from functools import wraps

import streamlit as st

from config import DATA_DIR
from portfolio_data import data_source_signature


def review_fragment(view):
    """Rerun only this view unless the snapshots have changed since page load."""
    @wraps(view)
    def render(*args, **kwargs):
        # The parent already checked the files. Only a subsequent interaction
        # re-enters this closure, so the full page checks the directory just once.
        initial = True

        @st.fragment
        @wraps(view)
        def section():
            nonlocal initial
            if not initial:
                signature = st.session_state.get("review_source_signature")
                if signature is not None and signature != data_source_signature(DATA_DIR):
                    st.rerun()
            initial = False
            view(*args, **kwargs)

        section()

    return render


@review_fragment
def render_detail(label: str, draw: Callable[[], None], *, key: str) -> None:
    """Keep the title/count visible and run the detail renderer only while open."""
    # Streamlit includes the label in the widget ID. Preserve the user's choice
    # when filtering changes the count in that label.
    expanded = st.session_state.get(key, False)
    with st.expander(label, expanded=expanded, key=key, on_change="rerun") as panel:
        if panel.open:
            draw()
