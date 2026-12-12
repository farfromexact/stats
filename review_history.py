"""All-snapshot portfolio history. Only date-level aggregates reach the chart."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st


_ASSET = Path(__file__)
_HTML = """
    <section class="history" aria-label="组合规模和收益联动趋势">
      <div class="bar">
        <div class="group dates">
          <button id="prev" aria-label="上一时点">‹</button>
          <b id="date"></b><span id="status"></span>
          <button id="next" aria-label="下一时点">›</button>
          <button id="locate">定位所选日</button>
          <button id="pin" aria-pressed="false">锁定</button>
        </div>
        <div class="group">
          <label><input type="checkbox" id="official"> 仅月末</label>
          <div class="choices" id="window" role="group" aria-label="展示区间">
            <button value="6">近 6 期</button><button value="12">近 12 期</button><button value="0">全部</button>
          </div>
        </div>
      </div>
      <div class="bar">
        <div class="group numbers">
          <h4>规模与融资</h4>
          <span class="market">全价市值 · 左 <b id="mv"></b></span>
          <span class="funding"><span id="fundName"></span> · 右 <b id="fundValue"></b></span>
          <span>正回购占比 <b id="ratio"></b></span>
        </div>
        <div class="choices" id="financing" role="group" aria-label="选择融资指标">
          <button value="repo_financing">正回购</button><button value="reverse_repo">逆回购</button>
          <button value="net_repo_financing">净融资</button>
        </div>
      </div>
      <div class="plot" id="scale" aria-label="全价市值和融资余额趋势"></div>
      <div class="bar">
        <div class="group numbers">
          <h4>收益</h4>
          <span>柱 · 本月累计 <b id="mtd"></b></span>
          <span class="market">线 · 年初以来 <b id="ytd"></b></span>
        </div>
        <div class="choices" id="income" role="group" aria-label="选择收益指标">
          <button value="comprehensive">综合收益</button><button value="finance">财务收益</button>
          <button value="spread">综合减财务</button>
        </div>
      </div>
      <div class="plot" id="returns" aria-label="本月和年初累计收益趋势"></div>
      <footer>
        <span id="range"></span><span>单位为亿元 · 时点等距 · 浅金色列为临时版</span>
        <span>点击锁定，拖选放大，按 Esc 复原</span>
      </footer>
    </section>
    """
_CSS = _ASSET.with_suffix(".css").read_text(encoding="utf-8")
_JS = _ASSET.with_suffix(".js").read_text(encoding="utf-8")


_COLUMNS = {
    "snapshot_date": "数据时点",
    "snapshot_status": "版本",
    "full_market_value": "全价市值",
    "repo_financing": "正回购融资余额",
    "repo_financing_ratio": "正回购 / 全价市值",
    "reverse_repo": "买入返售及逆回购",
    "net_repo_financing": "净回购融资余额",
    "comprehensive_income_mtd": "本月综合收益",
    "finance_income_mtd": "本月财务收益",
    "comprehensive_income_ytd": "年内综合收益",
    "finance_income_ytd": "年内财务收益",
}


def snapshot_history(data, financing_classes, reverse_classes):
    """Sum each date once, keeping source MTD/YTD values independent."""
    if data.empty:
        return pd.DataFrame(columns=_COLUMNS)
    fields = [
        "full_market_value", "finance_income_mtd", "comprehensive_income_mtd",
        "finance_income_ytd", "comprehensive_income_ytd",
    ]
    values = data[fields].apply(pd.to_numeric, errors="coerce")
    absolute = values["full_market_value"].abs()
    values["repo_financing"] = absolute.where(data["asset_class"].isin(financing_classes), 0)
    values["reverse_repo"] = absolute.where(data["asset_class"].isin(reverse_classes), 0)
    dates = data["snapshot_date"]
    totals = values.groupby(dates).sum(min_count=1)
    if "snapshot_status" in data:
        totals["snapshot_status"] = data["snapshot_status"].groupby(dates).first()
    else:
        totals["snapshot_status"] = "interim"
        totals.loc[pd.to_datetime(totals.index).is_month_end, "snapshot_status"] = "official"
    totals["net_repo_financing"] = totals["repo_financing"] - totals["reverse_repo"]
    totals["repo_financing_ratio"] = totals["repo_financing"].div(
        totals["full_market_value"].where(totals["full_market_value"].ne(0))
    )
    return totals.reset_index()[list(_COLUMNS)]


def render_history(data, current, financing_classes, reverse_classes):
    totals = snapshot_history(data, financing_classes, reverse_classes)
    if totals.empty:
        st.info("暂无可展示的数据时点趋势。")
        return
    # Use JSON null for undefined ratios, with no implicit zero substitution.
    rows = json.loads(totals.to_json(orient="records", double_precision=14))
    history = st.components.v2.component("portfolio_history", html=_HTML, css=_CSS, js=_JS)
    history(key="review-history", data={"rows": rows, "selected": current})
    with st.expander("核对各时点明细与口径"):
        st.caption(
            "每个时点单独汇总全组合。收益柱读左轴，折线读右轴，跨年重新累计。"
            "同月较早的累计值已包含在当月后续时点的统计期间内，请勿相加。"
        )
        st.caption(
            "正回购与买入返售、逆回购均按市值绝对值汇总。净回购融资为前者减后者。"
            "图中区间只影响展示，明细保留所有时点，金额单位为亿元。"
        )
        display = totals.copy()
        display["snapshot_status"] = display["snapshot_status"].map({"official": "月末正式版", "interim": "临时版"})
        st.dataframe(
            display.rename(columns=_COLUMNS), hide_index=True, width="stretch",
            column_config={
                label: st.column_config.NumberColumn(format="percent" if key == "repo_financing_ratio" else "%.4f")
                for key, label in _COLUMNS.items() if not key.startswith("snapshot_")
            },
        )
