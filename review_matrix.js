// Rendering and account inspection stay local. Only an industry drill-down
// changes the Streamlit stock detail table.
export default function ({ parentElement, data, setStateValue }) {
  const root = parentElement.querySelector(".matrix");
  const industry = data.kind === "industry", single = data.kind === "single";
  const previous = root.querySelector(".scroll");
  const offset = previous?.scrollTop || 0;
  root.replaceChildren();

  function el(tag, parent, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    if (tag === "button") node.type = "button";
    parent.appendChild(node);
    return node;
  }

  // Keep small values visibly different from zero, even in compact cells.
  function fmt(value, rate = false, precise = false) {
    if (value == null) return "—";
    if (value === 0) return rate ? "0%" : "0";
    const magnitude = Math.abs(value) * (rate ? 100 : 1);
    let text;
    if (precise) text = +magnitude.toPrecision(7);
    else if (magnitude < .01) text = magnitude < .0001 ? magnitude.toExponential(1) : +magnitude.toPrecision(2);
    else if (magnitude >= 10000) text = magnitude.toExponential(1);
    else text = magnitude.toFixed(rate && industry && magnitude >= .1 ? 1 : 2);
    return (value < 0 ? "−" : "") + text + (rate ? "%" : "");
  }
  const toolbar = el("div", root, "toolbar");
  el("strong", toolbar, "", industry ? "行业集中度来源" :
    (single ? data.columns[0] : "账户 × 投资品种") + " · " + data.period);
  let metric = 0, all = industry, pinned = null, active = null;
  let books = data.columns;
  const switches = industry ? [] : data.metrics.map((name, i) => {
    const button = el("button", toolbar, "switch", name);
    button.onclick = () => { metric = i; draw(); };
    return button;
  });
  if (!industry && (data.rows.length > 12 || data.columns.length > 10)) {
    const expand = el("button", toolbar, "expand", "显示全部");
    expand.onclick = () => {
      all = !all;
      expand.textContent = all ? "只看主要项" : "显示全部";
      draw();
    };
  }
  const legend = el("div", root, "legend");
  const details = el("div", root, "details");
  details.setAttribute("aria-live", "polite");
  const scroll = el("div", root, "scroll");
  const table = el("table", scroll);
  table.setAttribute("aria-label", industry ? "行业规模及各组合内部行业占比" : "投资品种指标矩阵");
  const footer = el("div", root, "note");
  const total = industry && data.rows.reduce((s, r) => s + r.total, 0);
  const peakShare = industry && Math.max(...data.rows.flatMap(r => r.cells.map(c => c?.[3] || 0)));

  function detail(label, value) {
    const d = el("span", details);
    el("small", d, "", label);
    el("b", d, "", value);
  }

  function focus(cell) {
    if (!cell) return;
    if (active) {
      active.tr.classList.remove("focused");
      active.th.classList.remove("focused");
      active.button.classList.remove("active", "pinned");
    }
    active = cell;
    const {button, row, tr, th, col} = cell;
    tr.classList.add("focused");
    th.classList.add("focused");
    button.classList.add("active");
    if (pinned === cell) button.classList.add("pinned");
    details.replaceChildren();
    const item = row.cells[single ? 0 : col];
    const book = books[single ? 0 : col];
    const title = (pinned ? "已锁定 · " : "") + row.name + (book ? " / " + book : "");
    el("strong", details, "", title);
    if (industry && col < 0) {
      detail("行业市值", fmt(row.total, false, true) + " 亿");
      detail("占所选范围", fmt(row.total / total, true, true));
    } else if (!item) {
      el("small", details, "", industry ? "该组合无对应持仓" : "无对应记录");
    } else if (industry) {
      ["市值（亿）", "占所选范围", "占公司股票", "占本组合"].forEach((name, i) =>
        detail(name, fmt(item[i], i !== 0, true)));
    } else {
      if (item.prior) el("small", details, "", "仅基准日有记录");
      data.metrics.forEach((name, i) => detail(name, fmt(item.v[i], i === 1, true)));
    }
  }

  function bind(button, row, tr, th, col) {
    const target = {button, row, tr, th, col};
    button.onpointerenter = button.onfocus = () => { if (!pinned) focus(target); };
    button.onclick = () => {
      if (industry) {
        table.querySelector(".chosen")?.classList.remove("chosen");
        tr.classList.add("chosen");
        // Re-selecting the same row after using the external picker is a new action.
        setStateValue("industry", {name: row.name, time: Date.now()});
      } else {
        pinned = pinned === target ? null : target;
      }
      focus(target);
    };
    return target;
  }

  root.onkeydown = event => {
    if (event.key === "Escape" && pinned) { pinned = null; focus(active); }
  };
  function heat(button, color, intensity) {
    if (!intensity) return;
    button.style.backgroundColor = "color-mix(in srgb, " + color + " " + (8 + 92 * intensity) + "%, white)";
    if (intensity > .67) {
      button.style.backgroundColor = "color-mix(in srgb, " + color + " " + (65 + 28 * intensity) + "%, #152F50)";
      button.style.color = "#fff";
    }
  }

  function bar(cell, row, peak) {
    const box = el("button", cell, "bars");
    const track = el("span", box, industry ? "track" : "track split");
    if (industry) {
      row.cells.forEach((v, j) => {
        if (!v) return;
        const segment = el("span", track, "segment");
        segment.style.width = v[0] / peak * 100 + "%";
        segment.style.background = data.colors[j];
        segment.title = data.columns[j] + " · " + fmt(v[0], false, true) + " 亿";
        segment.onpointerenter = () => {
          const linked = cell.parentElement.querySelectorAll(".tile")[j];
          linked?.onpointerenter();
        };
      });
      el("b", box, "", fmt(data.ratio ? row.total / total : row.total, data.ratio));
    } else {
      const v = row.cells[0].v[metric];
      const segment = el("span", track, "segment");
      const size = peak && v ? Math.abs(v) / peak * 50 : 0;
      segment.style.width = size + "%";
      segment.style.left = (v < 0 ? 50 - size : 50) + "%";
      segment.style.background = row.funding ? "#7C93AE" : v < 0 ? "#D6554B" : "#008D85";
    }
    box.setAttribute("aria-label", row.name + " " + (industry ? box.textContent : fmt(row.cells[0].v[metric], metric === 1)));
    return box;
  }

  function layout() {
    const rows = data.rows.slice();
    if (industry) return rows;
    if (single) {
      const magnitude = r => r.cells[0].v[metric] == null ? -1 : Math.abs(r.cells[0].v[metric]);
      return rows.sort((a, b) => magnitude(b) - magnitude(a));
    }
    // Amount and rate share one ordering. For additive measures rank the
    // complete universe before slicing, not the totals of the visible cells.
    const totalMagnitude = cells => {
      const values = cells.map(c => c?.v[metric]).filter(v => v != null);
      return values.length ? Math.abs(values.reduce((s, v) => s + v, 0)) : -1;
    };
    books = data.columns;
    if (metric <= 1) return rows;
    const weights = books.map((_, j) => totalMagnitude(rows.map(r => r.cells[j])));
    const indices = books.map((_, j) => j).sort((a,b) => weights[b] - weights[a]);
    books = indices.map(j => data.columns[j]);
    return rows.map(row => ({...row, cells:indices.map(j => row.cells[j]), weight:totalMagnitude(row.cells)}))
      .sort((a,b) => b.weight - a.weight);
  }

  function draw() {
    pinned = active = null;
    switches.forEach((b, i) => b.setAttribute("aria-pressed", String(i === metric)));
    const sorted = layout();
    const rows = all ? sorted : sorted.slice(0, 12);
    const columns = single ? data.metrics : all ? books : books.slice(0, 10);
    const peak = industry ? rows[0].total : single ? Math.abs(rows[0].cells[0].v[metric] || 0) : 0;
    legend.replaceChildren();
    table.replaceChildren();
    const head = el("tr", el("thead", table));
    el("th", head, "name", industry ? "行业" : "投资品种");
    if (industry) {
      el("span", legend, "", "堆叠条 · 所选范围");
      el("span", legend, "", "热力格 · 各组合内部行业占比");
      el("span", legend, "guide", "点条形或色块查持股");
      footer.textContent = "每列按该组合股票市值计算，合计 100%。横线表示该组合没有该行业持仓。";
    } else {
      const order = !single && metric <= 1 ? "综合收益总额" : data.metrics[metric];
      el("span", legend, "", rows.length + "/" + sorted.length + " 个品种" +
        (single ? "" : " × " + columns.length + "/" + books.length + " 个账户") +
        " · 按" + order + "绝对值排序 · 金额单位为亿元");
      for (const [label, color] of [["正", "#008D85"], ["负", "#D6554B"], ["回购", "#9BAFC6"]]) {
        const tag = el("span", legend);
        el("i", tag, "dot").style.background = color;
        el("span", tag, "", label);
      }
      el("span", legend, "guide", "悬停联查 · 点按锁定或解锁");
      footer.textContent = "颜色按绝对值排名，收益率强度按综合收益额排名加权。回购用灰蓝色，横线表示缺少记录或指标不可用。";
    }
    const barHead = (industry || single) && el("th", head, "bar-head",
      industry ? (data.ratio ? "占所选范围" : "行业市值（亿）") : data.metrics[metric] + " · 正负分布");
    const headers = columns.map((name, i) => {
      const th = el("th", head, single && i === metric ? "sorted" : "");
      if (industry) el("i", th, "dot").style.background = data.colors[i];
      el("span", th, "", name);
      return th;
    });
    const body = el("tbody", table);
    let initial = null, high = -1;
    rows.forEach(row => {
      const tr = el("tr", body, row.name === data.selected ? "chosen" : "");
      const name = el("th", tr, "name", row.name);
      name.scope = "row";
      if (barHead) {
        const btn = bar(el("td", tr), row, peak);
        const target = bind(btn, row, tr, barHead, industry ? -1 : metric);
        if (industry && (!initial || row.name === data.selected)) initial = target;
      }
      columns.forEach((col, j) => {
        const td = el("td", tr);
        const item = row.cells[single ? 0 : j];
        const k = single ? j : metric;
        const value = industry ? item?.[3] : item?.v[k];
        const text = fmt(value, industry || k === 1);
        const btn = el("button", td, value == null ? "tile empty" : "tile", text);
        btn.setAttribute("aria-label", row.name + " · " + col + " " + text);
        if (industry) {
          if (value != null && peakShare) heat(btn, "#3869CF", Math.sqrt(value / peakShare));
        } else if (value != null) {
          if (row.funding) btn.style.background = "#DCE6F1";
          else heat(btn, value < 0 ? "#D6554B" : "#008D85", Math.abs(item.score[k]));
          const score = item.score[k];
          const rank = score == null ? "" : " · " + (k === 1 ? "加权排名" : "排名强度") + " " + score.toFixed(3);
          btn.title = row.name + " · " + col + " " + fmt(value, k === 1, true) + rank;
        }
        const target = bind(btn, row, tr, headers[j], j);
        if (!industry && (!single || j === metric) && (!initial || (value != null && Math.abs(value) > high))) {
          initial = target;
          high = value == null ? -1 : Math.abs(value);
        }
      });
    });
    focus(initial);
  }
  draw();
  if (industry) {
    scroll.scrollTop = offset;
    const selected = table.querySelector(".chosen");
    if (selected && (selected.offsetTop < offset || selected.offsetTop > offset + scroll.clientHeight - 30)) {
      scroll.scrollTop = selected.offsetTop - scroll.clientHeight / 2;
    }
  }
}
