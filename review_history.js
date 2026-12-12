// Both plots share a discrete snapshot axis. All interaction stays in the browser.
export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".history");
  const el = id => root.querySelector("#" + id);
  const plots = [el("scale"), el("returns")];
  const rows = data.rows;
  const focus = rows.find(r => r.snapshot_date === data.selected) || rows.at(-1);
  const finite = Number.isFinite;
  const fmt = (v, digits = 2) => finite(v) ? v.toLocaleString("en-US", {
    minimumFractionDigits: digits, maximumFractionDigits: digits
  }) : "—";
  const blue = "var(--blue)", amber = "var(--amber)", grid = "var(--grid)";
  const clean = r => r.snapshot_date.replace(/[^0-9-]/g, "");
  const text = (x, y, str, anchor = "middle", cls = "") =>
    `<text x="${x}" y="${y}" text-anchor="${anchor}" class="${cls}">${str}</text>`;
  const line = (x1, y1, x2, y2, c = grid, cls = "") =>
    `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" class="${cls}"/>`;
  let view = rows, selected = focus, pinned = false, drag = null;
  let financing = "repo_financing", income = "comprehensive", windowSize = 0;
  let left, step, width;
  const x = i => left + (i + 0.5) * step;
  const value = (r, p) => {
    if (income !== "spread") return r[income + "_income_" + p];
    const a = r["comprehensive_income_" + p], b = r["finance_income_" + p];
    return finite(a) && finite(b) ? a - b : null;
  };

  // For signed amounts, align both zero lines even when scales differ greatly.
  function axes(a, b, isIncome) {
    const bounds = arr => [Math.min(0, ...arr.filter(finite)), Math.max(0, ...arr.filter(finite))];
    const limits = [bounds(a), bounds(b)];
    const neg = limits.some(([low]) => low < 0), pos = limits.some(([,high]) => high > 0);
    const shares = limits.filter(([low,high]) => high>low).map(([low,high]) => -low/(high-low));
    const avg = shares.reduce((sum,s) => sum+s, 0) / (shares.length || 1);
    const below = neg ? (pos ? Math.max(1, Math.min(3, Math.round(4*avg))) : 4) : 0;
    return [a,b].map((arr,j) => {
      const vals = arr.filter(finite);
      if (!vals.length) return [];
      if (isIncome) {
        const [low, high] = limits[j];
        const d = Math.max(-low / (below || 1), high / (4 - below || 1)) || 1;
        const m = 10 ** (Math.floor(Math.log10(d)) - 1);
        const inc = Math.ceil(d / m) * m;
        return Array.from({length:5}, (_,i) => (i - below) * inc);
      }
      let low = Math.min(...vals), high = Math.max(...vals);
      const pad = Math.max((high - low) * .08, Math.abs(high) * .003, .01);
      low = low >= 0 ? Math.max(0, low - pad) : low - pad;
      high += pad;
      return Array.from({length:5}, (_,i) => low + (high - low) * i / 4);
    });
  }

  function plot(node, isIncome) {
    const top = 13, bottom = isIncome ? 171 : 143, right = width - left;
    const a = view.map(r => isIncome ? value(r,"mtd") : r.full_market_value);
    const b = view.map(r => isIncome ? value(r,"ytd") : r[financing]);
    const [ticksA, ticksB] = axes(a, b, isIncome);
    const y = ticks => v => bottom - (bottom - top) * (v - ticks[0]) / (ticks[4] - ticks[0]);
    const ya = y(ticksA), yb = y(ticksB);
    const axisLabel = (t, ticks) => fmt(t, ticks[4] - ticks[0] < 1 ? 2 : ticks[4] - ticks[0] < 10 ? 1 : 0);
    let svg = "";
    for (let i = 0; i <= 4; i++) {
      const py = bottom - (bottom - top) * i / 4;
      svg += line(left, py, right, py, grid, isIncome && ticksA[i] === 0 ? "baseline" : "");
      if (ticksA.length) svg += text(left-7, py+4, axisLabel(ticksA[i], ticksA), "end", isIncome ? "" : "axis-blue");
      if (ticksB.length) svg += text(right+7, py+4, axisLabel(ticksB[i], ticksB), "start", isIncome ? "axis-blue" : "axis-gold");
    }
    const stride = Math.max(1, Math.ceil(69 / step));
    view.forEach((r,i) => {
      if (r.snapshot_status !== "official") {
        svg += `<rect x="${x(i)-step/2}" y="${top}" width="${step}" height="${bottom-top}" fill="#f2c976" opacity=".19"/>`;
      }
      if (i && r.snapshot_date.slice(0,4) !== view[i-1].snapshot_date.slice(0,4)) {
        svg += line(x(i)-step/2, top, x(i)-step/2, bottom, "#a5b7d0");
      }
      if (i % stride === 0) svg += text(x(i), bottom+19, clean(r).slice(2).replaceAll("-", "."), "middle", "date-tick");
    });
    // Split the path on missing values and restart every year's YTD line.
    function series(vals, scale, color, annual = false, shade = false) {
      let path = "", start = 0;
      function finish(end) {
        if (!path) return;
        if (shade) {
          svg += `<path d="${path}L${x(end)},${bottom}L${x(start)},${bottom}Z" fill="url(#mv-fill)"/>`;
        }
        svg += `<path d="${path}" stroke="${color}" stroke-width="2.2" fill="none" stroke-linejoin="round"/>`;
        path = "";
      }
      vals.forEach((v,i) => {
        if (!finite(v) || (annual && i && view[i].snapshot_date.slice(0,4) !== view[i-1].snapshot_date.slice(0,4))) finish(i-1);
        if (finite(v)) {
          if (!path) start = i;
          path += (path ? "L" : "M") + x(i) + "," + scale(v);
        }
      });
      finish(vals.length-1);
      vals.forEach((v,i) => {
        if (!finite(v)) return;
        const temp = view[i].snapshot_status !== "official";
        svg += `<circle class="point-${i}" cx="${x(i)}" cy="${scale(v)}" r="${temp ? 3.5 : 2.4}" fill="${temp ? "#fafcff" : color}" stroke="${color}" stroke-width="1.5"/>`;
      });
    }
    if (isIncome) {
      const bar = Math.min(32, step * .57);
      a.forEach((v,i) => {
        if (!finite(v) || !v) return;
        const height = Math.max(1, Math.abs(ya(0)-ya(v)));
        svg += `<rect x="${x(i)-bar/2}" y="${ya(0)-(v>0 ? height : 0)}" width="${bar}" height="${height}" rx="2" fill="${v>0 ? "var(--gain)" : "var(--loss)"}" opacity=".82"/>`;
      });
      series(b, yb, blue, true);
    } else {
      svg += '<defs><linearGradient id="mv-fill" x2="0" y2="1"><stop stop-color="#3869cf" stop-opacity=".16"/><stop offset="1" stop-color="#3869cf" stop-opacity=".01"/></linearGradient></defs>';
      series(a, ya, blue, false, true);
      series(b, yb, amber);
    }
    const bandWidth = Math.min(48, step);
    svg += `<rect class="band" width="0" y="${top}" height="${bottom-top}"/><g class="marker">
      <rect class="guide" x="${-bandWidth/2}" y="${top}" width="${bandWidth}" height="${bottom-top}"/>
      ${line(0,top,0,bottom,"","hair")}
      <rect x="-32" y="${bottom+4}" width="64" height="21" rx="5" fill="#152f50"/>
      ${text(0,bottom+19,"","middle","selected-date")}</g>`;
    node.innerHTML = `<svg height="${bottom+30}" aria-hidden="true">${svg}</svg>`;
  }

  function highlight() {
    const index = view.indexOf(selected);
    const r = selected;
    el("date").textContent = r.snapshot_date;
    const temp = r.snapshot_status !== "official";
    el("status").textContent = temp ? "临时版" : "月末正式";
    el("status").classList.toggle("temp", temp);
    el("mv").textContent = fmt(r.full_market_value);
    el("fundValue").textContent = fmt(r[financing]);
    el("ratio").textContent = finite(r.repo_financing_ratio) ? fmt(r.repo_financing_ratio*100)+"%" : "—";
    for (const period of ["mtd","ytd"]) {
      const n = value(r,period);
      el(period).textContent = finite(n) && n>0 ? "+"+fmt(n) : fmt(n);
      el(period).className = n>0 ? "up" : n<0 ? "down" : "";
    }
    el("prev").disabled = index === 0;
    el("next").disabled = index === view.length-1;
    el("pin").setAttribute("aria-pressed", String(pinned));
    el("pin").textContent = pinned ? "解锁" : "锁定";
    for (const node of plots) {
      node.querySelector(".marker").setAttribute("transform","translate("+x(index)+",0)");
      node.querySelector(".selected-date").textContent = clean(r).slice(2).replaceAll("-", ".");
      for (const tick of node.querySelectorAll(".date-tick")) {
        tick.style.visibility = Math.abs(Number(tick.getAttribute("x"))-x(index)) < 61 ? "hidden" : "";
      }
      for (const dot of node.querySelectorAll(".focus")) dot.classList.remove("focus");
      for (const dot of node.querySelectorAll(".point-"+index)) dot.classList.add("focus");
      node.setAttribute("aria-valuemax", String(view.length));
      node.setAttribute("aria-valuenow", String(index+1));
      node.setAttribute("aria-valuetext", r.snapshot_date + (node === plots[0]
        ? " 市值 " + el("mv").textContent + " " + el("fundName").textContent + " " + el("fundValue").textContent
        : " 本月 " + el("mtd").textContent + " 年内 " + el("ytd").textContent));
    }
  }

  function draw() {
    width = plots[0].getBoundingClientRect().width;
    if (width < 120) return;
    left = width < 450 ? 46 : 58;
    step = (width - 2*left) / view.length;
    if (!view.includes(selected)) selected = view.at(-1);
    for (const [id, v] of [["window",windowSize], ["financing",financing], ["income",income]]) {
      for (const button of el(id).children) button.setAttribute("aria-pressed", String(button.value === String(v)));
    }
    el("range").textContent = view[0].snapshot_date + " 至 " + view.at(-1).snapshot_date + " · " + view.length + " 期";
    el("fundName").textContent = el("financing").querySelector('[aria-pressed="true"]').textContent;
    plot(plots[0],false);
    plot(plots[1],true);
    highlight();
  }
  function setWindow(n) {
    windowSize = n;
    const filtered = el("official").checked ? rows.filter(r => r.snapshot_status === "official") : rows;
    view = n ? filtered.slice(-n) : filtered;
    pinned = false;
    draw();
  }
  function locate() {
    selected = focus;
    el("official").checked = false;
    setWindow(0);
  }
  function advance(by) {
    selected = view[Math.max(0,Math.min(view.length-1,view.indexOf(selected)+by))];
    pinned = true;
    highlight();
  }

  for (const button of el("window").children) button.onclick = () => setWindow(Number(button.value));
  for (const button of el("financing").children) button.onclick = () => { financing = button.value; draw(); };
  for (const button of el("income").children) button.onclick = () => { income = button.value; draw(); };
  el("official").disabled = !rows.some(r => r.snapshot_status === "official");
  el("official").checked = false;
  el("official").onchange = () => setWindow(0);
  el("prev").onclick = () => advance(-1);
  el("next").onclick = () => advance(1);
  el("pin").onclick = () => { pinned = !pinned; highlight(); };
  el("locate").onclick = locate;
  el("locate").title = focus.snapshot_date;
  root.onkeydown = e => { if (e.key === "Escape") locate(); };
  for (const node of plots) {
    node.tabIndex = 0;
    node.setAttribute("role","slider");
    node.setAttribute("aria-valuemin","1");
    node.onkeydown = e => {
      const by = {ArrowLeft:-1, ArrowRight:1, ArrowUp:1, ArrowDown:-1, Home:-view.length, End:view.length}[e.key];
      if (by) { e.preventDefault(); advance(by); }
    };
    const index = e => Math.max(0, Math.min(view.length-1,
      Math.floor((e.clientX-node.getBoundingClientRect().left-left)/step)));
    node.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      drag = index(e);
      node.setPointerCapture(e.pointerId);
    };
    node.onpointermove = e => {
      if (!e.isPrimary) return;
      const i = index(e);
      if (drag !== null) {
        for (const p of plots) {
          const band = p.querySelector(".band");
          band.setAttribute("x", String(x(Math.min(i,drag))-step/2));
          band.setAttribute("width", String((Math.abs(i-drag)+1)*step));
        }
      } else if (!pinned && view[i] !== selected && e.pointerType !== "touch") {
        selected = view[i];
        highlight();
      }
    };
    node.onpointercancel = () => { drag = null; draw(); };
    node.onpointerup = e => {
      if (drag === null || !e.isPrimary) return;
      const i = index(e);
      pinned = !(pinned && selected === view[i] && drag === i);
      selected = view[i];
      if (drag !== i) {
        view = view.slice(Math.min(drag,i),Math.max(drag,i)+1);
        windowSize = null;
      }
      drag = null;
      draw();
    };
  }
  const observer = new ResizeObserver(draw);
  observer.observe(plots[0]);
  draw();
  return () => observer.disconnect();
}
