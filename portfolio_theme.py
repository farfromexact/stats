"""Visual roles shared by the portfolio dashboard, its charts and detail tables."""
from pathlib import Path

import pandas as pd

NAVY = "#1B3657"
INK = "#03090F"  # Small labels on mid-tone heatmap tiles
GAIN = "#2E7D72"
LOSS = "#A04442"
MISSING = "#B7C2C9"
MUTED = "#465D72"
BORDER = "#D5E0E9"
GRID = "#E4EBF1"
PAPER = "#FFFFFF"
BLUE = "#38648D"
BLUE_LIGHT = "#C5D9EB"
BLUE_MID = "#557FA2"
BLUES = ["#F0F5FA", "#BCD4E8", "#799FBF", BLUE, NAVY]
# Rates and earnings diverge at zero. Funding positions are not in the heatmap ranks.
FUNDING = "#597184"
HEAT = [LOSS, "#F1CFCA", "#F6F8FA", "#BBDDD6", GAIN]
# Series identity, never a profit or a loss. Line styles also distinguish overlapping series.
SERIES = [NAVY, "#755792", "#397797", "#8A6739", "#58618D", "#456775"]
DASHES = [[1, 0], [7, 3], [2, 2], [9, 3, 2, 3], [4, 2], [10, 4]]
FONT = '"PingFang SC", "Microsoft YaHei", "Segoe UI", Arial, sans-serif'
# Streamlit's grid uses its own placeholder, even for a Styler with na_rep.
TABLE_OPTIONS = {"width": "stretch", "hide_index": True, "placeholder": "—"}
RETURN_FIELDS = {
    "finance_income_mtd", "finance_income_ytd", "comprehensive_income_mtd", "comprehensive_income_ytd",
    "finance_income_mtd_current", "comprehensive_income_mtd_current", "finance_income_period",
    "comprehensive_income_period", "finance_return_mtd", "comprehensive_return_mtd",
    "finance_return_ytd", "comprehensive_return_ytd", "actual_ytd_income", "actual_annualized_income",
    "actual_ytd_comprehensive_return", "actual_annualized_comprehensive_return", "profit_amount_period",
    "loss_amount_period",
}


def stylesheet():
    colors = dict(navy=NAVY, gain=GAIN, loss=LOSS, missing=MISSING, muted=MUTED,
                  blue=BLUE, line=BORDER, paper=PAPER)
    variables = "".join(f"--pf-{name}:{color};" for name, color in colors.items())
    return ":root{" + variables + "}" + Path(__file__).with_name("portfolio.css").read_text(encoding="utf-8")


def return_tone(value):
    if pd.isna(value):
        return "missing"
    return "positive" if value > 0 else "negative" if value < 0 else ""


def return_cell(value, loss=False):
    if pd.isna(value) or value == 0:
        return ""
    return f"color: {LOSS if loss or value < 0 else GAIN}"


def style_table(styler, returns=(), losses=()):
    """Apply colors to display cells only. Loss magnitudes are reported as positive amounts."""
    data = styler.data
    missing = f"background-color: {MISSING}; color: {NAVY}"
    if not data.index.is_unique or not data.columns.is_unique:
        return styler
    styler.highlight_null(props=missing)
    for column in returns:
        if column not in data:
            continue
        styler.map(return_cell, subset=[column], loss=column in losses)
    return styler


def chart(view):
    """Use a white plot surface, consistent axes and high-contrast legends in every Vega view."""
    return (
        view.properties(padding={"left": 14, "right": 14, "top": 6, "bottom": 5})
        .configure(background=PAPER, font=FONT)
        .configure_title(anchor="start", color=NAVY, fontSize=15, offset=14)
        .configure_view(strokeWidth=0)
        .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor=GRID, domainColor=BORDER,
                        tickColor=BORDER, labelFontSize=12, titleFontSize=12, labelPadding=6,
                        titlePadding=10, labelOverlap=True)
        .configure_legend(labelColor=NAVY, titleColor=MUTED, labelFontSize=12, titleFontSize=12)
        .configure_text(color=NAVY)
    )


def plotly(figure):
    figure.update_layout(
        paper_bgcolor=PAPER, plot_bgcolor=PAPER,
        font=dict(color=NAVY, family=FONT, size=12),
        hoverlabel=dict(bgcolor=PAPER, font_color=NAVY, bordercolor=BORDER, align="left"),
        legend_font_color=NAVY,
    )
    figure.update_xaxes(color=MUTED, gridcolor=GRID, zerolinecolor=BORDER)
    figure.update_yaxes(color=MUTED, gridcolor=GRID, zerolinecolor=BORDER)
    return figure


def signed_color(field, *, changes=False, funding=False):
    """Colors encode sign only for realized results, never target attainment."""
    import altair as alt

    value = f"datum.{field}"
    plus, minus = (NAVY, BLUE_MID) if changes else (GAIN, LOSS)
    rule = alt.when(f"!isValid({value})").then(alt.value(MISSING))
    if funding:
        rule = rule.when("datum._is_funding_asset_class").then(alt.value(FUNDING))
    return (rule.when(f"{value} > 0").then(alt.value(plus))
                .when(f"{value} < 0").then(alt.value(minus))
                .otherwise(alt.value(NAVY)))
