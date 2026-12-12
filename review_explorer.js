// All exploration happens inside this component, using only the current aggregate.
const teal = "#008D85", red = "#D6554B", blue = "#3869CF", grey = "#74889E";
const MV = "full_market_value_current";
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const num = n => Number.isFinite(n);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fraction = (v, digits) => v.toLocaleString("en-US", {minimumFractionDigits:digits, maximumFractionDigits:digits});
const measure = (v, unit, suffix = true) => {
  if (!num(v)) return "—";
  if (Math.abs(v) < 1e-10) v = 0;
  if (unit === "%") return v && Math.abs(v) < 0.00005 ? +(v * 10000).toPrecision(3) + "bp" : fraction(v * 100, 2) + "%";
  if (unit === "亿" && v && Math.abs(v) < 0.005)
    return Math.abs(v) < 0.0000005 ? fraction(v * 1e8, 2) + "元" : fraction(v * 1e4, 2) + "万";
  return fraction(v, unit === "项" || unit === "只" ? 0 : 2) + (suffix ? unit : "");
};
function niceStep(span) {
  const step = Math.max(span, 1e-12), power = 10 ** Math.floor(Math.log10(step));
  return ([1, 2, 2.5, 5, 10].find(n => n >= step / power) || 10) * power;
}
// A continuous signed asinh scale preserves zero, sign and rank. Tick text always
// refers to untransformed values. Include targets in the domain before fitting.
function axis(values, low, high, compress, coverage, fit = null) {
  const nums = values.filter(num);
  const magnitudes = nums.map(Math.abs).filter(n => n > 1e-9).sort((a,b) => a-b);
  const peak = magnitudes.at(-1) || 1;
  const k = Math.max(magnitudes[Math.floor((magnitudes.length - 1) / 2)] || 1, peak / 10000);
  const curved = !fit && !coverage && compress && peak > k * 2;
  const forward = v => curved ? Math.asinh(v / k) : v;
  const inverse = v => curved ? Math.sinh(v) * k : v;
  let a = forward(Math.min(0, ...nums)), b = forward(Math.max(0, ...nums));
  if (coverage) { a = 0; b = 1; }
  if (a === b) b = 1;
  const pad = (b-a) * 0.065;
  if (fit) [a, b] = fit;
  else { a -= pad; b += pad; }
  const pos = v => low + (forward(v)-a) / (b-a) * (high-low);
  const value = px => inverse(a+(px-low)/(high-low)*(b-a));
  const count = clamp(Math.floor(Math.abs(high-low)/74), 3, 8);
  let ticks = [];
  if (curved) {
    // Natural ticks, thinned in screen space for the compressed tails.
    ticks = [0];
    for (const sign of [-1,1]) {
      let last = pos(0);
      for (let p = Math.floor(Math.log10(k))-1; p <= Math.ceil(Math.log10(peak)); ++p) {
        for (const n of [1,2,5]) {
          const v = sign*n*10**p;
          if (forward(v) < a || forward(v) > b || Math.abs(pos(v)-last) < 50) continue;
          ticks.push(v); last = pos(v);
        }
      }
    }
  } else {
    const step = niceStep((b-a)/count);
    const first = Math.ceil(a/step), last = Math.floor(b/step);
    for (let i = 0; i < 32 && first+i <= last; ++i) ticks.push((first+i) * step);
  }
  return {pos, value, ticks, curved};
}
function tickText(v, unit) {
  const raw = unit === "%" ? v*100 : v;
  return Number(raw.toPrecision(5)).toLocaleString("en-US", {maximumSignificantDigits: 5}) + (unit === "%" ? "%" : "");
}
function labelSlots(points, bounds) {
  const {l,r,t,b} = bounds, used = [], labels = [];
  for (const p of [...points].sort((p,q)=>q.priority-p.priority)) {
    if (labels.length >= 8) break;
    const name = p.row.name;
    const w = Math.ceil([...name].reduce((s,c) => s + (c.charCodeAt(0) > 255 ? 12 : 7), 0)) + 10;
    for (let [dx,dy] of [[1,0],[-1,0],[0,-1],[0,1],[1,-1],[-1,-1],[1,1],[-1,1]]) {
      const x = p.cx + dx*(p.r+5+w/2)-w/2, y = p.cy+dy*(p.r+13)-10;
      if (x < l-3 || x+w > r+3 || y < t || y+20 > b) continue;
      if (used.some(q=>x < q.x+q.w+4 && x+w+4 > q.x && y < q.y+22 && y+22 > q.y)) continue;
      if (points.some(q=>Math.hypot(clamp(q.cx,x,x+w)-q.cx,clamp(q.cy,y,y+20)-q.cy)<q.r+1)) continue;
      used.push({x,y,w});
      labels.push(`<g class="tag" data-i="${p.row.id}"><rect x="${x}" y="${y}" width="${w}" height="20" rx="4"/><text x="${x+w/2}" y="${y+14}" text-anchor="middle">${esc(name)}</text></g>`);
      break;
    }
  }
  return labels.join("");
}
const paths = {
  scatter:'<circle cx="6" cy="15" r="2"/><circle cx="11" cy="7" r="3"/><circle cx="18" cy="12" r="3.5"/><path d="M2 2v19h20"/>',
  lanes:'<path d="M3 6h8m4 0h6M3 12h3m4 0h11M3 18h12m4 0h2"/><circle cx="13" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>'
};
function icon(kind) {
  return `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true">${paths[kind]}</svg>`;
}
export default function render({parentElement, data}) {
  const host = parentElement.querySelector(".explorer");
  const {title, x, y, size, color, metrics, refs, markers, ranges} = data;
  const rows = data.rows.map((r,id) => ({...r,id}));
  const keys = Object.keys(metrics);
  const duration = x === "weighted_duration", coverage = y === "duration_coverage_ratio";
  const groups = [...new Set(rows.map(row => row.group).filter(Boolean))];
  const fmt = (row,key,unit=true) => measure(row.v[key],metrics[key].unit,unit);
  const label = key => metrics[key].label;
  const caption = key => label(key)+(metrics[key].unit === "%" ? "" : " · "+metrics[key].unit);
  const shade = row => {
    if (row.neutral || !num(row.v[color])) return grey;
    if (duration) return row.v[x] >= refs[x]?.value ? blue : teal;
    if (row.v[color] < -1e-9) return red;
    return row.v[color] > 1e-9 ? teal : grey;
  };
  const fieldColor = (row,k) => row.neutral ? grey : row.v[k]<-1e-9 ? red : k === color ? shade(row) : "#193553";
  const btn = (cmd,text,active=false,tip="") => `<button type="button" data-act="${cmd}" aria-pressed="${active}" title="${esc(tip)}">${text}</button>`;
  const allValues = (list,key) => list.flatMap(r => [r.v[key],r.v[markers[key]],...(ranges[key]||[]).map(k=>r.v[k])]).concat(refs[key]?.value);
  const initialSort = data.mode === "lanes" ? "" : duration || size === x ? x : y;
  let view = data.mode, group = -1, focused = null, pinned = null, sort = initialSort, direction = -1, zoom = null;
  let compress = !duration && [x,y].some(key => {
    const vs = allValues(rows,key).filter(num).map(Math.abs).filter(v=>v>1e-9).sort((a,b)=>a-b);
    return vs.length && vs.at(-1) > 5*vs[Math.floor((vs.length-1)/2)];
  });
  let list, points=[], geometry, drag, observer, previousWidth;
  const $ = selector => host.querySelector(selector);
  const sorted = () => {
    const filtered = rows.filter(row => {
      if (group !== -1 && row.group !== groups[group]) return false;
      if (!zoom) return true;
      const a = row.v[x], b = row.v[y];
      return num(a) && num(b) && a>=zoom.x[0] && a<=zoom.x[1] && b>=zoom.y[0] && b<=zoom.y[1];
    });
    if (!sort) return filtered;
    return filtered.sort((a,b) => {
      const av = a.v[sort], bv = b.v[sort];
      return !num(av) ? Number(num(bv)) : !num(bv) ? -1 : direction*(av-bv);
    });
  };
  function header() {
    const buttons = groups.length>1 ? `<div class="tabs">${btn("g-1","全部",group===-1)}${groups.map((g,i)=>btn("g"+i,esc(g),group===i)).join("")}</div>` : "";
    return `<div class="control"><div class="title"><span class="glyph">${icon(view)}</span>${esc(title)}<small>${list.length} 项</small></div>${buttons}<div class="tabs">${btn("scatter",icon("scatter")+"关系图",view==="scatter")}${btn("lanes",icon("lanes")+"逐项对照",view==="lanes")}</div></div>`;
  }
  function legend() {
    let text = [];
    if (view === "scatter" && metrics[size]) text.push(`<span class="size-key">◌</span> 气泡大小 · ${label(size)}${rows.some(r=>r.v[size]<0)?"绝对值":""}`);
    if (view === "lanes" && compress && [x,y].some(k=>axis(allValues(list,k),3,97,true,k===y&&coverage).curved)) text.push("非线性刻度");
    if (duration) text.push(`<i style="--c:${blue}"></i>长于或等于组合 <i style="--c:${teal}"></i>短于组合`);
    else if (color === "income_gap") {
      text.push(`实际收益 <i style="--c:${teal}"></i>超额 <i style="--c:${red}"></i>缺口`);
      if (view==="lanes") text.push(`年化收益率 <i style="--c:${blue}"></i>高于目标 <i style="--c:${teal}"></i>区间内 <i style="--c:${red}"></i>低于目标`);
    } else {
      const key = view==="lanes" && x===MV && !markers[x] ? y : color;
      const prefix = view==="lanes" && x!==MV ? "" : label(key)+" ";
      text.push(`${prefix}<i style="--c:${teal}"></i>正 <i style="--c:${red}"></i>负`);
    }
    if (list.some(r=>r.neutral)) text.push("<i></i>融资科目");
    for (const [key,ref] of Object.entries(refs)) text.push(`<em></em>${esc(ref.label)} ${measure(ref.value,metrics[key].unit)}`);
    if (view === "lanes" && markers[x]) text.push(`<b class="diamond">◇</b> ${label(markers[x])}${ranges[y]?" / 目标中枢 · 色带为目标区间":""}`);
    return text.map(t=>`<span>${t}</span>`).join("");
  }
  function detail(row) {
    const expanded = pinned === row.id;
    return `<div class="readout" style="--c:${shade(row)}"><div class="identity"><small>${expanded?"已锁定 · 再点解锁":"当前焦点"}</small><strong>${esc(row.name)}</strong></div>${keys.map(k=>`<div class="stat"><small>${label(k)}</small><b style="color:${fieldColor(row,k)}">${fmt(row,k)}</b></div>`).join("")}${row.note ? `<div class="note">${esc(row.note)}</div>` : ""}</div>`;
  }
  function focus(id) {
    focused = id;
    const activeId = id ?? pinned ?? list.find(r=>num(r.v[x])&&num(r.v[y]))?.id ?? list[0]?.id;
    if (activeId === undefined) return;
    const active = rows[activeId];
    host.querySelectorAll("[data-i]").forEach(el=>{
      const n = Number(el.dataset.i);
      el.classList.toggle("selected",n===activeId);
      el.classList.toggle("locked",n===pinned);
      if (el.tagName === "BUTTON") el.setAttribute("aria-pressed",String(n===pinned));
    });
    const d = $(".details");
    d.innerHTML = (pinned!=null && pinned!==activeId ? detail(rows[pinned]) : "") + detail(active);
    const overlay = $(".cursor");
    if (!overlay) return;
    const pt = points.find(p=>p.row.id===activeId);
    if (!pt) { overlay.innerHTML=""; return; }
    const {cx,cy,r}=pt, {l,b} = geometry;
    const fixed = points.find(p=>p.row.id===pinned && p.row.id!==activeId);
    overlay.innerHTML = `<path d="M${l} ${cy}H${cx}V${b}" stroke="${shade(active)}" stroke-dasharray="3 3" fill="none" opacity=".7"/>${fixed ? `<line x1="${cx}" y1="${cy}" x2="${fixed.cx}" y2="${fixed.cy}" stroke="#3869cf" stroke-dasharray="4 3"/>` : ""}<circle cx="${cx}" cy="${cy}" r="${r+4}" fill="none" stroke="${shade(active)}" stroke-width="1.5"/><circle cx="${cx}" cy="${cy}" r="2" fill="#fff"/>`;
    if (id!=null && geometry.r-l >= 158) {
      const w = Math.min(204, geometry.r-l);
      const left = cx+w+14 < geometry.r ? cx+14 : Math.max(l,cx-w-14);
      const top = clamp(cy-39,geometry.t,b-78);
      const name = [...active.name];
      const max = Math.floor((w-22)/13);
      const title = esc(name.length>max ? name.slice(0,max-1).join("")+"…" : active.name);
      overlay.insertAdjacentHTML("beforeend", `<g class="tip" transform="translate(${left} ${top})">
        <rect width="${w}" height="78" rx="7" fill="#102e4e" opacity=".96"/>
        <text x="11" y="20" font-weight="700">${title}</text>
        ${[x,y].map((k,i)=>`<text x="11" y="${43+i*22}" class="key">${label(k)}</text>
          <text x="${w-11}" y="${43+i*22}" text-anchor="end" font-weight="600">${fmt(active,k)}</text>`).join("")}
      </g>`);
    }
    if (id!=null && !$(".ledger")?.matches(":hover, :focus-within")) {
      const target = $(`.ledger [data-i="${id}"]`), scroller = $(".ledger .scroll");
      if (target && scroller && (target.offsetTop<scroller.scrollTop || target.offsetTop+target.offsetHeight>scroller.scrollTop+scroller.clientHeight))
        scroller.scrollTop = target.offsetTop-scroller.clientHeight/2;
    }
  }
  function drawPlot() {
    const area = $(".plot");
    if (!area) return;
    const width = area.clientWidth;
    if (width<100) return;
    const height = area.clientHeight, l = 59, r = width-23, t=33, b=height-47;
    const ax = axis(allValues(list,x),l,r,compress,false,zoom?.x);
    const ay = axis(allValues(list,y),b,t,compress,coverage,zoom?.y);
    geometry = {ax,ay,l,r,t,b};
    const sizeMax = Math.max(1e-10,...list.map(row=>Math.abs(row.v[size]||0)));
    const plottable = list.filter(row=>num(row.v[x])&&num(row.v[y]));
    points = plottable.map(row=>{
      const cx=ax.pos(row.v[x]), cy=ay.pos(row.v[y]);
      const radius=4+Math.sqrt(Math.abs(row.v[size]||0)/sizeMax)*(width<430?12:17);
      const priority=radius+Math.hypot((cx-ax.pos(0))/(r-l),(cy-ay.pos(0))/(b-t))*16;
      return {row,cx,cy,r:radius,priority};
    }).filter(p=>p.cx>=l&&p.cx<=r&&p.cy>=t&&p.cy<=b).sort((a,b)=>b.r-a.r);
    const horizontal = (v,ref=false) => {
      const py=ay.pos(v);
      if(py<t || py>b) return "";
      return `<path d="M${l} ${py}H${r}" class="${ref?"ref":v===0?"zero":"grid"}"/>${ref?"":`<text x="${l-8}" y="${py+3.5}" text-anchor="end">${tickText(v,metrics[y].unit)}</text>`}`;
    };
    const vertical = (v,ref=false) => {
      const px=ax.pos(v);
      if(px<l || px>r) return "";
      return `<path d="M${px} ${t}V${b}" class="${ref?"ref":v===0?"zero":"grid"}"/>${ref?"":`<text x="${px}" y="${b+17}" text-anchor="${px>r-24?"end":px<l+12?"start":"middle"}">${tickText(v,metrics[x].unit)}</text>`}`;
    };
    let wash="";
    if (color === y || (color===x && !duration)) {
      const horizontalColor = color === y;
      const zero = horizontalColor ? clamp(ay.pos(0),t,b) : clamp(ax.pos(0),l,r);
      wash = horizontalColor
        ? `<rect x="${l}" y="${t}" width="${r-l}" height="${zero-t}" fill="#ecf8f6"/><rect x="${l}" y="${zero}" width="${r-l}" height="${b-zero}" fill="#fff1ee"/>`
        : `<rect x="${l}" y="${t}" width="${zero-l}" height="${b-t}" fill="#fff1ee"/><rect x="${zero}" y="${t}" width="${r-zero}" height="${b-t}" fill="#ecf8f6"/>`;
    }
    const bubbles = points.map(p=>{
      const {row,cx,cy,r:radius}=p;
      return `<g class="bubble" data-i="${row.id}" transform="translate(${cx} ${cy})" style="--c:${shade(row)}"><circle r="${radius+3}" class="halo"/><circle r="${radius}" class="orb"/><circle class="catch" r="${Math.max(8,radius)}"/></g>`;
    }).join("");
    const count = plottable.length<list.length ? ` · ${list.length-plottable.length} 项缺值` : "";
    const meta = [zoom?"局部放大":ax.curved||ay.curved?"非线性刻度":"线性刻度",`${points.length} 项${count}`].join("  ·  ");
    area.innerHTML = `<svg class="chart" width="${width}" height="${height}" aria-label="${caption(y)}与${caption(x)}，右侧列表可操作" role="img">
      <rect x="${l}" y="${t}" width="${r-l}" height="${b-t}" fill="#f4f8fc" rx="4"/>
      <g opacity=".85">${wash}</g>${ax.ticks.map(v=>vertical(v)).join("")}${ay.ticks.map(v=>horizontal(v)).join("")}
      ${refs[x]?vertical(refs[x].value,true):""}${refs[y]?horizontal(refs[y].value,true):""}
      <text class="axis-title" x="12" y="18">↑ ${caption(y)}</text>
      <text class="axis-meta" x="${width-12}" y="18" text-anchor="end">${esc(meta)}</text>
      <text class="axis-title" x="${r}" y="${height-8}" text-anchor="end">${caption(x)} →</text>
      ${bubbles}${labelSlots(points,geometry)}<g class="cursor"></g><rect class="brush" visibility="hidden"/>
      ${points.length?"":`<text x="${(l+r)/2}" y="${(t+b)/2}" text-anchor="middle">${zoom?"选区内无点，双击还原":"暂无成对数据，可切换逐项对照"}</text>`}
      </svg>`;
    focus(focused);
  }
  function sortButton(key) {
    const arrow = sort===key ? (direction<0?"↓":"↑") : "↕";
    const heading = view==="scatter" && metrics[key].unit!=="%" ? label(key)+"("+metrics[key].unit+")" : caption(key);
    return btn("sort:"+key,`${heading}<span>${arrow}</span>`,sort===key,"点击切换升序 / 降序");
  }
  function rowLabel(row,i) {
    return `<span class="row-name"><small>${String(i+1).padStart(2,"0")}</small><span>${esc(row.name)}</span></span>`;
  }
  function ledger() {
    const rowHtml = list.map((row,i)=>
      `<button type="button" data-i="${row.id}" class="tr" style="--c:${shade(row)}">
      ${rowLabel(row,i)}${[x,y].map(k=>`<strong style="color:${fieldColor(row,k)}">${fmt(row,k,false)}</strong>`).join("")}</button>`
    ).join("");
    return `<div class="ledger"><div class="tr th">${btn("original","项目 ↺",!sort,"恢复原始顺序")}${sortButton(x)}${sortButton(y)}</div><div class="scroll">${rowHtml}</div></div>`;
  }
  function lanes() {
    const tracks=[x,y].map(key=>{
      const a=axis(allValues(list,key),3,97,compress,key===y&&coverage);
      const val=v=>a.pos(v).toFixed(3)+"%";
      const ref=refs[key]?.value;
      return row=>{
        const actual=row.v[key], goal=row.v[markers[key]];
        const range=ranges[key]?.map(k=>row.v[k]);
        const base=num(goal)?goal: num(ref)?ref:0;
        let tint=key===MV?blue:shade(row);
        if(key===x && markers[key]) tint=shade(row);
        else if(range?.every(num) && num(actual)) tint=actual<range[0]?red:actual>range[1]?blue:teal;
        else if (!duration && key!==MV && !row.neutral) tint=actual<0?red:teal;
        if (row.neutral) tint=grey;
        let marks = `<span class="origin" style="left:${val(0)}"></span>`;
        if(num(ref)) marks+=`<span class="baseline" style="left:${val(ref)}"></span>`;
        if(range?.every(num)) marks+=`<span class="band" style="left:${val(range[0])};width:${Math.max(.55,a.pos(range[1])-a.pos(range[0]))}%"></span>`;
        if(num(actual)) marks+=`<span class="stem" style="left:${val(Math.min(base,actual))};width:${Math.abs(a.pos(actual)-a.pos(base))}%"></span><span class="bead" style="left:${val(actual)}"></span>`;
        if(num(goal)) marks+=`<span class="target" style="left:${val(goal)}"></span>`;
        const extra = num(goal) ? `<small>${measure(goal,metrics[key].unit,false)}</small>` : "";
        return `<span class="lane" style="--ink:${tint}"><span class="rail">${marks}</span><span class="read"><strong>${fmt(row,key,false)}</strong>${extra}</span></span>`;
      };
    });
    const rowHtml = list.map((row,i)=>
      `<button type="button" data-i="${row.id}" class="tr" style="--c:${shade(row)}">${rowLabel(row,i)}${tracks.map(fn=>fn(row)).join("")}</button>`
    ).join("");
    return `<div class="lanes"><div class="tr th">${btn("original","项目 ↺",!sort,"恢复原始顺序")}${sortButton(x)}${sortButton(y)}</div><div class="scroll">${rowHtml}</div></div>`;
  }
  function renderView() {
    drag=null;
    list=sorted();
    if (pinned!=null && !list.some(r=>r.id===pinned)) pinned=null;
    const modeHint = view==="scatter" ? "拖框放大 · 双击还原" : "圆点为实际值 · 点击列名排序";
    const lockHint = pinned!=null ? "已锁定，移到其他项比较" : "悬停联动 · 点击锁定";
    const graphic = view==="scatter" ? `<div class="split"><div class="plot"></div>${ledger()}</div>` : lanes();
    host.innerHTML=`${header()}<div class="legend">${legend()}</div>${graphic}
      <div class="toolbar"><span>${lockHint}　${modeHint}</span><div class="actions">
        ${zoom ? btn("reset","还原视野") : ""}
        ${!duration && !zoom ? btn("scale",compress?"小额放大 ✓":"小额放大",compress,"对极差较大的轴应用反双曲正弦变换，保留原始数值与正负号") : ""}
        ${pinned!=null?btn("unlock","取消锁定"):""}</div></div><div class="details" aria-label="焦点详情"></div>`;
    if(view==="scatter") drawPlot();
    else focus(focused);
  }
  const events=new AbortController();
  const on = (type,fn) => host.addEventListener(type,fn,{signal:events.signal});
  const target = event => event.target.closest("[data-i]");
  function pin(id) {
    pinned = pinned===id ? null : id;
    const hint = $(".toolbar > span"), actions = $(".actions");
    hint.textContent = (pinned==null?"悬停联动 · 点击锁定":"已锁定，移到其他项比较")+"　"+(view==="scatter"?"拖框放大 · 双击还原":"圆点为实际值 · 点击列名排序");
    actions.querySelector('[data-act="unlock"]')?.remove();
    if (pinned!=null) actions.insertAdjacentHTML("beforeend",btn("unlock","取消锁定"));
    focus(id);
  }
  on("click",event=>{
    const el=target(event);
    if(el) { pin(+el.dataset.i); return; }
    const cmd=event.target.closest("[data-act]")?.dataset.act;
    if(!cmd) return;
    focused=null;
    if(cmd==="unlock") { pinned=null; }
    if(cmd==="scale") compress=!compress;
    if(cmd==="scatter" || cmd==="lanes") {view=cmd; zoom=null;}
    if(cmd==="reset") zoom=null;
    if(cmd==="original") sort="";
    if(cmd.startsWith("g")) {group=Number(cmd.slice(1)); pinned=null; zoom=null;}
    if(cmd.startsWith("sort:")) {const next=cmd.slice(5); direction=sort===next?-direction:-1;sort=next;}
    renderView();
  });
  on("focusin",e=>{const el=target(e); if(el) focus(+el.dataset.i);});
  on("keydown",e=>{if (e.key==="Escape"){pinned=null; focused=null; zoom=null; renderView();}});
  on("pointerleave",()=>{if (!drag) focus(null);});
  on("dblclick",e=>{if(e.target.closest(".plot") && zoom) {zoom=null; focused=null; renderView();}});
  function pointer(event){
    const box=$(".plot").getBoundingClientRect();
    return [clamp(event.clientX-box.left,geometry.l,geometry.r),clamp(event.clientY-box.top,geometry.t,geometry.b)];
  }
  on("pointerdown",e=>{
    if (target(e) || !e.target.closest(".plot") || e.button!==0 || e.pointerType==="touch") return;
    drag=pointer(e); host.setPointerCapture(e.pointerId);
  });
  on("pointermove",e=>{
    if(drag) {
      const [u,v]=pointer(e), rect=$(".brush");
      for(const [attr,val] of Object.entries({x:Math.min(u,drag[0]),y:Math.min(v,drag[1]),width:Math.abs(u-drag[0]),height:Math.abs(v-drag[1]),visibility:"visible"})) rect.setAttribute(attr,val);
      return;
    }
    const el=target(e);
    const id=el ? +el.dataset.i : null;
    if(focused!==id) focus(id);
  });
  on("pointercancel",()=>{drag=null;$(".brush")?.setAttribute("visibility","hidden");});
  on("pointerup",e=>{
    if(!drag) return;
    const [u,v]=pointer(e), [a,b]=drag;
    drag=null;
    $(".brush").setAttribute("visibility","hidden");
    if (Math.abs(u-a)<12 || Math.abs(v-b)<12) return;
    const {ax,ay}=geometry;
    const bounds={x:[ax.value(Math.min(u,a)),ax.value(Math.max(u,a))],y:[ay.value(Math.max(v,b)),ay.value(Math.min(v,b))]};
    if (Object.values(bounds).some(([lo,hi])=>hi-lo < 1e-10 * Math.max(1,Math.abs(lo)))) return;
    zoom=bounds;
    focused=null;
    renderView();
  });
  renderView();
  observer=new ResizeObserver(()=>{
    const w=host.clientWidth;
    if(w!==previousWidth && view==="scatter") drawPlot();
    previousWidth=w;
  });
  observer.observe(host);
  return ()=>{observer.disconnect();events.abort();};
}
