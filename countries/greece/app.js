{
// ---------- helpers ----------
const COL = () => (Array.isArray(dash.colors) && dash.colors.length ? dash.colors : ['#2a6fa8', '#b5413a', '#4f7a3a', '#c08a1e', '#6b5ca5', '#3a8f8f']);
const N = (v) => (v === null || v === undefined || v === '' || Number.isNaN(+v) ? null : +v);
const pM = (s) => { const [y, m] = String(s).split('-').map(Number); return new Date(y, m - 1, 1); };
const pQ = (s) => { const t = String(s); return new Date(+t.slice(0, 4), (+t.slice(-1) - 1) * 3 + 1, 15); };
const pD = (s) => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d); };
const parseX = (s) => (/Q\d$/.test(String(s)) ? pQ(s) : String(s).length === 7 ? pM(s) : pD(s));
const fDay = d3.timeFormat('%-d %b %Y');
const fMon = d3.timeFormat('%b %Y');
const fQ = (d) => 'Q' + (Math.floor(d.getMonth() / 3) + 1) + ' ' + d.getFullYear();
const fPeriod = (s) => { s = String(s); if (/Q\d$/.test(s)) return 'Q' + s.slice(-1) + ' ' + s.slice(0, 4); if (s.length === 7) return fMon(pM(s)); return fDay(pD(s)); };
const safeUrl = (u) => (typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null);
const todayStr = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const INLINE = new Set(['P', 'SPAN', 'B', 'SMALL', 'TD']);

function status(ids) {
  let st = 'ok';
  for (const id of ids) {
    const s = dash.data(id).status;
    if (s === 'loading') { if (st === 'ok') st = 'loading'; } else if (s !== 'ok') st = s;
  }
  return st;
}
// returns true when the element should not be drawn yet
function hold(el, st, what) {
  if (st === 'ok') { el.classList.remove('dash-skeleton'); return false; }
  if (st === 'loading') { el.classList.add('dash-skeleton'); if (INLINE.has(el.tagName)) el.textContent = '—'; else el.replaceChildren(); return true; }
  el.classList.remove('dash-skeleton');
  const msg = st === 'error' && what ? what + ' did not load.' : '—';
  if (INLINE.has(el.tagName)) el.textContent = msg; else el.replaceChildren(mk(el.tagName === 'TBODY' ? 'tr' : 'p', 'it-fail', msg));
  return true;
}
function emptyNote(el, isEmpty) {
  const n = el.nextElementSibling;
  if (n && n.classList.contains('it-empty')) n.hidden = !isEmpty;
}
function measure(svg, texts) {
  const g = svg.append('g');
  let w = 0;
  for (const t of texts) { const n = g.append('text').attr('class', 'tick').text(t).node(); w = Math.max(w, n.getComputedTextLength ? n.getComputedTextLength() : t.length * 6); }
  g.remove();
  return w;
}

// ---------- generic charts ----------
const yearOrMonth = (d) => (d.getMonth() === 0 ? d3.timeFormat('%Y')(d) : d3.timeFormat('%b %y')(d));
// time axis: a baseline with tick marks, and the latest period in bold under the last data point
function timeAxis(svg, o) {
  const g = svg.append('g');
  g.append('line').attr('class', 'axis').attr('x1', o.left).attr('x2', o.right).attr('y1', o.y0).attr('y2', o.y0);
  const lw = measure(svg, [o.lastLabel]) * 1.1;
  const right = Math.min(o.W - 1, o.lastX + lw / 2), left = right - lw;
  const keep = o.ticks.filter((t) => { const w = measure(svg, [t.label]); return t.x - w / 2 >= 0 && t.x + w / 2 < left - 8; });
  g.selectAll('line.xt').data(keep).join('line').attr('class', 'axis xt').attr('x1', (t) => t.x).attr('x2', (t) => t.x).attr('y1', o.y0).attr('y2', o.y0 + 4);
  g.selectAll('text.xl').data(keep).join('text').attr('class', 'tick xl').attr('x', (t) => t.x).attr('y', o.H - 6).attr('text-anchor', 'middle').text((t) => t.label);
  g.append('line').attr('class', 'axis').attr('x1', o.lastX).attr('x2', o.lastX).attr('y1', o.y0).attr('y2', o.y0 + 6);
  g.append('text').attr('class', 'tick latest').attr('x', right).attr('y', o.H - 6).attr('text-anchor', 'end').text(o.lastLabel);
}
function lineChart(el, cfg) {
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth || 600);
  const H = cfg.h || 260;
  const narrow = W < 520;
  const series = cfg.series.map((s) => ({ ...s, pts: s.pts.filter((p) => p[0] instanceof Date && !isNaN(p[0])) }));
  const all = series.flatMap((s) => s.pts.filter((p) => p[1] != null));
  if (!all.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const xs = d3.extent(all, (p) => p[0]);
  const yv = all.map((p) => p[1]).concat((cfg.refs || []).map((r) => r.y)).concat(cfg.zero ? [0] : []);
  let [y0, y1] = d3.extent(yv);
  const pad = (y1 - y0) * 0.08 || Math.abs(y1) * 0.1 || 1;
  const y = d3.scaleLinear().domain([cfg.zero && y0 >= 0 ? 0 : y0 - pad, y1 + pad]).nice(narrow ? 4 : 6);
  const yt = y.ticks(narrow ? 4 : 6);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const fmtV = cfg.valFmt || cfg.yFmt;
  const endTexts = cfg.endLabels === false ? [] : series.map((s) => { const l = s.pts.filter((p) => p[1] != null).pop(); return l ? fmtV(l[1]) : ''; });
  const m = { t: 10, r: (cfg.endLabels === false ? 10 : measure(svg, endTexts) + 12), b: 24, l: Math.ceil(measure(svg, yt.map(cfg.yFmt))) + 10 };
  const x = d3.scaleTime().domain(xs).range([m.l, W - m.r]);
  y.range([H - m.b, m.t]);
  const g = svg.append('g');
  g.selectAll('line.gr').data(yt).join('line').attr('class', 'gr').attr('x1', m.l).attr('x2', W - m.r).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
  g.selectAll('text.yl').data(yt).join('text').attr('class', 'tick yl').attr('x', m.l - 6).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end').text(cfg.yFmt);
  if (y.domain()[0] < 0 && y.domain()[1] > 0) g.append('line').attr('class', 'zero').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0));
  const xt = (cfg.xTicks ? cfg.xTicks(x, narrow) : x.ticks(narrow ? 4 : 7)).filter((d) => x(d) >= m.l + 12 && x(d) <= W - m.r - 12);
  const xf = cfg.xFmt || yearOrMonth;
  timeAxis(svg, { ticks: xt.map((d) => ({ x: x(d), label: xf(d) })), lastX: x(xs[1]), lastLabel: (cfg.lastFmt || cfg.tipFmt || fMon)(xs[1]), y0: H - m.b, H, W, left: m.l, right: W - m.r });
  for (const r of cfg.refs || []) {
    g.append('line').attr('class', 'ref').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(r.y)).attr('y2', y(r.y));
    if (r.label) g.append('text').attr('class', 'tick').attr('x', W - m.r).attr('y', y(r.y) - 4).attr('text-anchor', 'end').text(r.label);
  }
  for (const v of cfg.vrefs || []) {
    if (!(v.x >= xs[0] && v.x <= xs[1])) continue;
    g.append('line').attr('class', 'ref').attr('x1', x(v.x)).attr('x2', x(v.x)).attr('y1', m.t).attr('y2', H - m.b);
    if (v.label) g.append('text').attr('class', 'tick').attr('x', x(v.x) - 4).attr('y', m.t + 8).attr('text-anchor', 'end').text(v.label);
  }
  const line = d3.line().defined((p) => p[1] != null).x((p) => x(p[0])).y((p) => y(p[1]));
  for (const s of series) {
    const pts = cfg.connectGaps || s.connect ? s.pts.filter((p) => p[1] != null) : s.pts;
    svg.append('path').attr('fill', 'none').attr('stroke-width', s.width || 2).attr('stroke-linejoin', 'round').style('stroke', s.color).attr('d', line(pts));
    if (cfg.dots || s.dots) svg.append('g').selectAll('circle').data(s.pts.filter((p) => p[1] != null)).join('circle').attr('r', 2.6).attr('cx', (p) => x(p[0])).attr('cy', (p) => y(p[1])).style('fill', s.color);
  }
  if (cfg.endLabels !== false) {
    const ends = series.map((s) => { const l = s.pts.filter((p) => p[1] != null).pop(); return l ? { s, l, yy: y(l[1]) } : null; }).filter(Boolean).sort((a, b) => a.yy - b.yy);
    for (let i = 1; i < ends.length; i++) if (ends[i].yy - ends[i - 1].yy < 12) ends[i].yy = ends[i - 1].yy + 12;
    for (const e of ends) svg.append('circle').attr('r', 3).attr('cx', x(e.l[0])).attr('cy', y(e.l[1])).style('fill', e.s.color);
    for (const e of ends) svg.append('text').attr('class', 'end').attr('x', x(e.l[0]) + 5).attr('y', e.yy).attr('dy', '0.32em').style('fill', e.s.color).text(fmtV(e.l[1]));
  }
  // tooltip
  const dates = Array.from(new Set(all.map((p) => +p[0]))).sort((a, b) => a - b).map((t) => new Date(t));
  const hair = svg.append('line').attr('class', 'hair').attr('y1', m.t).attr('y2', H - m.b).style('opacity', 0);
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  const tipFmt = cfg.tipFmt || fMon;
  svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', Math.max(0, W - m.l - m.r)).attr('height', Math.max(0, H - m.t - m.b)).attr('fill', 'transparent')
    .on('pointermove', (ev) => {
      const [px] = d3.pointer(ev);
      const t = x.invert(px);
      const i = d3.bisector((d) => d).center(dates, t);
      const d = dates[i]; if (!d) return;
      hair.attr('x1', x(d)).attr('x2', x(d)).style('opacity', 1);
      tip.replaceChildren(mk('b', null, tipFmt(d)));
      for (const s of series) { const p = s.pts.find((q) => +q[0] === +d); if (p && p[1] != null) { const row = mk('div'); const sw = mk('span'); sw.textContent = '■ '; sw.style.color = s.color; row.append(sw, document.createTextNode(s.name + ' ' + fmtV(p[1]) + (p[2] ? ' (' + p[2] + ')' : ''))); tip.append(row); } }
      tip.hidden = false;
      const tw = tip.offsetWidth, left = x(d) + 12 + tw > W ? x(d) - 12 - tw : x(d) + 12;
      tip.style.left = Math.max(0, left) + 'px'; tip.style.top = m.t + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; hair.style('opacity', 0); });
}

function groupedBars(el, cfg) {
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth || 600), H = cfg.h || 240, narrow = W < 520;
  const cats = cfg.cats;
  const vals = cfg.series.flatMap((s) => s.vals).filter((v) => v != null);
  if (!vals.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const y = d3.scaleLinear().domain([Math.min(0, d3.min(vals)), Math.max(0, d3.max(vals))]).nice(narrow ? 4 : 5);
  const yt = y.ticks(narrow ? 4 : 5);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const m = { t: 10, r: 8, b: 24, l: Math.ceil(measure(svg, yt.map(cfg.yFmt))) + 10 };
  const x0 = d3.scaleBand().domain(cats).range([m.l, W - m.r]).paddingInner(0.25);
  const x1 = d3.scaleBand().domain(cfg.series.map((s, i) => i)).range([0, x0.bandwidth()]).padding(0.08);
  y.range([H - m.b, m.t]);
  svg.selectAll('line.gr').data(yt).join('line').attr('class', 'gr').attr('x1', m.l).attr('x2', W - m.r).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
  svg.selectAll('text.yl').data(yt).join('text').attr('class', 'tick').attr('x', m.l - 6).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end').text(cfg.yFmt);
  svg.append('line').attr('class', 'zero').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0));
  const q1 = cats.filter((c) => /Q1$/.test(c)), k = Math.ceil(q1.length / (narrow ? 4 : 7)) || 1;
  const lastC = cats[cats.length - 1], mid = (c) => x0(c) + x0.bandwidth() / 2;
  timeAxis(svg, { ticks: q1.filter((c, i) => i % k === 0).map((c) => ({ x: mid(c), label: (cfg.catFmt || ((s) => s))(c) })), lastX: mid(lastC), lastLabel: (cfg.lastFmt || fPeriod)(lastC), y0: H - m.b, H, W, left: m.l, right: W - m.r });
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  cfg.series.forEach((s, i) => {
    svg.append('g').selectAll('rect').data(cats.map((c, j) => [c, s.vals[j]]).filter((d) => d[1] != null)).join('rect')
      .attr('x', (d) => x0(d[0]) + x1(i)).attr('width', x1.bandwidth()).attr('y', (d) => y(Math.max(0, d[1]))).attr('height', (d) => Math.abs(y(d[1]) - y(0))).style('fill', s.color)
      .on('pointerenter', (ev, d) => {
        const j = cats.indexOf(d[0]);
        tip.replaceChildren(mk('b', null, (cfg.catTip || ((c) => c))(d[0])));
        cfg.series.forEach((t) => { if (t.vals[j] != null) { const row = mk('div'); const sw = mk('span', null, '■ '); sw.style.color = t.color; row.append(sw, document.createTextNode(t.name + ' ' + cfg.yFmt(t.vals[j]))); tip.append(row); } });
        tip.hidden = false;
        const cx = x0(d[0]), tw = tip.offsetWidth;
        tip.style.left = Math.max(0, cx + tw + 20 > W ? cx - tw - 6 : cx + x0.bandwidth() + 6) + 'px'; tip.style.top = m.t + 'px';
      })
      .on('pointerleave', () => { tip.hidden = true; });
  });
  // print the latest values
  const last = cats.length - 1;
  cfg.series.forEach((s, i) => { const v = s.vals[last]; if (v != null) svg.append('text').attr('class', 'end').attr('x', x0(cats[last]) + x1(i) + x1.bandwidth() / 2).attr('y', y(Math.max(0, v)) - 4).attr('text-anchor', 'middle').style('fill', s.color).text(cfg.yFmt(v)); });
}

function stackChart(el, cfg) {
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth || 600), H = cfg.h || 300, narrow = W < 520;
  const rows = cfg.rows;
  if (!rows.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const stack = d3.stack().keys(cfg.keys)(rows);
  const y = d3.scaleLinear().domain([0, d3.max(stack[stack.length - 1], (d) => d[1])]).nice(narrow ? 4 : 5);
  const yt = y.ticks(narrow ? 4 : 5);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const lastRow = rows[rows.length - 1];
  const endT = cfg.keys.map((k) => cfg.valFmt(lastRow[k]));
  const m = { t: 10, r: measure(svg, endT) + 12, b: 24, l: Math.ceil(measure(svg, yt.map(cfg.yFmt))) + 10 };
  const x = d3.scaleTime().domain(d3.extent(rows, (r) => r.date)).range([m.l, W - m.r]);
  y.range([H - m.b, m.t]);
  svg.selectAll('line.gr').data(yt).join('line').attr('class', 'gr').attr('x1', m.l).attr('x2', W - m.r).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
  svg.selectAll('text.yl').data(yt).join('text').attr('class', 'tick').attr('x', m.l - 6).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end').text(cfg.yFmt);
  const xt = x.ticks(narrow ? 4 : 7).filter((d) => x(d) >= m.l + 12 && x(d) <= W - m.r - 12);
  timeAxis(svg, { ticks: xt.map((d) => ({ x: x(d), label: yearOrMonth(d) })), lastX: x(lastRow.date), lastLabel: fQ(lastRow.date), y0: H - m.b, H, W, left: m.l, right: W - m.r });
  const area = d3.area().x((d) => x(d.data.date)).y0((d) => y(d[0])).y1((d) => y(d[1]));
  stack.forEach((s, i) => { svg.append('path').attr('d', area(s)).style('fill', cfg.colors[i]).style('fill-opacity', 0.85); });
  // end labels at band middles
  const ends = stack.map((s, i) => { const d = s[s.length - 1]; return { i, yy: y((d[0] + d[1]) / 2), v: lastRow[cfg.keys[i]] }; }).sort((a, b) => a.yy - b.yy);
  for (let i = 1; i < ends.length; i++) if (ends[i].yy - ends[i - 1].yy < 12) ends[i].yy = ends[i - 1].yy + 12;
  for (const e of ends) svg.append('text').attr('class', 'end').attr('x', W - m.r + 5).attr('y', e.yy).attr('dy', '0.32em').style('fill', cfg.colors[e.i]).text(cfg.valFmt(e.v));
  const hair = svg.append('line').attr('class', 'hair').attr('y1', m.t).attr('y2', H - m.b).style('opacity', 0);
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', Math.max(0, W - m.l - m.r)).attr('height', Math.max(0, H - m.t - m.b)).attr('fill', 'transparent')
    .on('pointermove', (ev) => {
      const [px] = d3.pointer(ev);
      const i = d3.bisector((r) => r.date).center(rows, x.invert(px));
      const r = rows[i]; if (!r) return;
      hair.attr('x1', x(r.date)).attr('x2', x(r.date)).style('opacity', 1);
      tip.replaceChildren(mk('b', null, fQ(r.date)));
      cfg.keys.slice().reverse().forEach((k) => { const j = cfg.keys.indexOf(k); const row = mk('div'); const sw = mk('span', null, '■ '); sw.style.color = cfg.colors[j]; row.append(sw, document.createTextNode(cfg.names[j] + ' ' + cfg.valFmt(r[k]))); tip.append(row); });
      tip.hidden = false;
      const tw = tip.offsetWidth; tip.style.left = Math.max(0, x(r.date) + 12 + tw > W ? x(r.date) - 12 - tw : x(r.date) + 12) + 'px'; tip.style.top = m.t + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; hair.style('opacity', 0); });
}

// ---------- calculations ----------
dash.calc('spreads', {
  title: 'Spreads over the Bund',
  description: 'Monthly 10-year yield minus the German 10-year yield, in basis points, plus Greece minus Italy and Greece minus Spain.',
  inputs: ['yields_monthly'],
  fn: (yields) => yields.map((r) => {
    const v = (k) => (r[k] === '' || r[k] == null ? null : +r[k]);
    const bp = (a, b) => (a == null || b == null ? null : Math.round((a - b) * 1000) / 10);
    return { month: r.month, EL: bp(v('EL'), v('DE')), IT: bp(v('IT'), v('DE')), FR: bp(v('FR'), v('DE')), ES: bp(v('ES'), v('DE')), EL_IT: bp(v('EL'), v('IT')), EL_ES: bp(v('EL'), v('ES')), ggb: v('EL') };
  }),
});

dash.calc('kpi', {
  title: 'Headline readings',
  description: 'Latest value of each headline indicator and its change on the previous month or the same period a year earlier.',
  inputs: ['spreads', 'fiscal_quarterly', 'macro_monthly', 'gdp_quarterly', 'polls_monthly', 'holders_quarterly'],
  fn: (spreads, fiscal, macro, gdp, polls, holders) => {
    const n = (v) => (v === null || v === undefined || v === '' ? null : +v);
    const rd = (v, dp) => (v == null || Number.isNaN(v) ? null : Math.round(v * 10 ** dp) / 10 ** dp);
    const out = [];
    const add = (key, value, prior, period, good, dpV, dpC, mult, other) => out.push({ key, value: rd(value, dpV), change: value != null && prior != null ? rd((value - prior) * (mult || 1), dpC) : null, period, good, other });
    const yr = (rows, f, key, good, lag, dp, mult) => { const ok = rows.filter((r) => n(r[f]) != null); const x = ok[ok.length - 1], y = ok[ok.length - 1 - lag]; if (x) add(key, n(x[f]), y ? n(y[f]) : null, x.quarter || x.month, good, dp, mult ? 0 : dp, mult); };
    yr(spreads, 'EL', 'spread', 'down', 1, 1);
    yr(spreads, 'ggb', 'ggb10y', 'down', 1, 2, 100);
    yr(spreads, 'EL_IT', 'elit', 'down', 1, 1);
    yr(fiscal, 'debt_pc_gdp', 'debt', 'down', 4, 1);
    yr(fiscal, 'primary_4q_pc_gdp', 'primary', 'up', 4, 1);
    yr(fiscal, 'interest_4q_pc_gdp', 'interest', 'down', 4, 1);
    yr(macro, 'hicp_yy_EL', 'hicp', 'down', 12, 1);
    yr(macro, 'unemp_EL', 'unemp', 'down', 12, 1);
    yr(macro, 'esi_EL', 'esi', 'up', 12, 1);
    yr(gdp, 'gdp_yy_EL', 'gdp', 'up', 4, 1);
    // New Democracy's lead over the next party in the latest two full months
    const parties = polls.length ? Object.keys(polls[0]).filter((k) => k !== 'month' && k !== 'n_polls' && k !== 'ND') : [];
    const lead = (r) => { const xs = parties.map((k) => [k, n(r[k])]).filter((x) => x[1] != null).sort((a, b) => b[1] - a[1]); return xs.length && n(r.ND) != null ? [n(r.ND) - xs[0][1], xs[0][0]] : [null, null]; };
    const full = polls.filter((r) => n(r.n_polls) >= MIN_POLLS && n(r.ND) != null);
    const p1 = full[full.length - 1], p0 = full[full.length - 2];
    if (p1) { const [l1, who] = lead(p1); const [l0] = p0 ? lead(p0) : [null]; add('ndlead', l1, l0, p1.month, 'neutral', 1, 1, 1, PARTY[who] || who); }
    const h = holders.filter((r) => n(r.total) != null);
    const h1 = h[h.length - 1], h0 = h[h.length - 5];
    if (h1) add('nonres', (n(h1.nonresidents) / n(h1.total)) * 100, h0 ? (n(h0.nonresidents) / n(h0.total)) * 100 : null, h1.quarter, 'neutral', 1, 1);
    return out;
  },
});

// ---------- tiles ----------
const f = (spec) => d3.format(spec);
const KF = {
  spread: [(v) => f('~f')(v), (c) => f('+~f')(c) + ' bp'],
  ggb10y: [(v) => f('.2f')(v) + '%', (c) => f('+d')(c) + ' bp'],
  elit: [(v) => f('+~f')(v), (c) => f('+~f')(c) + ' bp'],
  ndlead: [(v) => f('+.1f')(v), (c) => f('+.1f')(c) + ' pp'],
  oatgap: [(v) => f('+d')(v)],
  ftsemib: [(v) => f(',d')(v), (c) => f('+.2f')(c) + '%'],
  athex: [(v) => f(',.2f')(v), (c) => f('+.2f')(c) + '%'],
  cds: [(v) => f('.1f')(v), (c) => f('+.1f')(c) + ' bp'],
  debt: [(v) => f('.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  primary: [(v) => f('+.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  interest: [(v) => f('.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  hicp: [(v) => f('.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  unemp: [(v) => f('.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  esi: [(v) => f('.1f')(v), (c) => f('+.1f')(c)],
  gdp: [(v) => f('+.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
  pollgap: [(v) => f('+.1f')(v), (c) => f('+.1f')(c) + ' pp'],
  bdi: [(v) => '€' + f(',d')(v), (c) => f('+,d')(c), 'bn'],
  nonres: [(v) => f('.1f')(v) + '%', (c) => f('+.1f')(c) + ' pp'],
};
// daily readings from Borsa Italiana first, the monthly Eurostat ones when the daily series did not load
dash.calc('gr-kd', {
  title: 'Daily market readings',
  description: 'Latest daily GGB–Bund spread, 10-year GGB yield and Greece minus Italy, with the change on the day before.',
  inputs: ['yields_daily', 'spreads_daily'],
  fn: (yd, sd) => {
    const n = (v) => (v === null || v === undefined || v === '' ? null : +v);
    const rd = (v, dp) => (v == null || Number.isNaN(v) ? null : Math.round(v * 10 ** dp) / 10 ** dp);
    const rows = yd.filter((r) => n(r.ggb10y) != null && n(r.spread_bp) != null).sort((x, y) => (x.date < y.date ? -1 : 1));
    const out = [];
    const x = rows[rows.length - 1], y = rows[rows.length - 2];
    if (x) {
      out.push({ key: 'spread', value: rd(n(x.spread_bp), 1), change: y ? rd(n(x.spread_bp) - n(y.spread_bp), 1) : null, period: x.date, good: 'down', daily: true });
      out.push({ key: 'ggb10y', value: rd(n(x.ggb10y), 2), change: y ? rd((n(x.ggb10y) - n(y.ggb10y)) * 100, 0) : null, period: x.date, good: 'down', daily: true });
    }
    const btp = new Map(sd.filter((r) => n(r.btp_bund) != null).map((r) => [r.date, n(r.btp_bund)]));
    const both = rows.filter((r) => btp.has(r.date));
    const b1 = both[both.length - 1], b0 = both[both.length - 2];
    if (b1) out.push({ key: 'elit', value: rd(n(b1.spread_bp) - btp.get(b1.date), 1), change: b0 ? rd(n(b1.spread_bp) - btp.get(b1.date) - (n(b0.spread_bp) - btp.get(b0.date)), 1) : null, period: b1.date, good: 'down', daily: true });
    return out;
  },
});
// the CDS quote and the Athex close each in their own reading, so one missing file blanks only its own tile
const lastTwoBy = (rows, f) => { const ok = rows.filter((r) => r[f] !== '' && r[f] != null).sort((x, y) => (x.date < y.date ? -1 : 1)); return [ok[ok.length - 1], ok[ok.length - 2]]; };
dash.calc('gr-kcds', {
  title: '5-year CDS, latest quote',
  description: 'Latest indicative 5-year CDS quote and its change on the previous quote, in basis points.',
  inputs: ['cds'],
  fn: (cds) => {
    const [x, y] = lastTwoBy(cds, 'cds5y');
    return x ? [{ key: 'cds', value: Math.round(+x.cds5y * 10) / 10, change: y ? Math.round((+x.cds5y - +y.cds5y) * 10) / 10 : null, period: x.date, good: 'down' }] : [];
  },
});
dash.calc('gr-kathex', {
  title: 'Athex Composite, latest close',
  description: 'Latest daily close of the Athex Composite and its percentage change on the day.',
  inputs: ['athex_daily'],
  fn: (rows) => {
    const [x, y] = lastTwoBy(rows, 'close');
    return x ? [{ key: 'athex', value: Math.round(+x.close * 100) / 100, change: y ? Math.round((+x.close / +y.close - 1) * 10000) / 100 : null, period: x.date, good: 'up' }] : [];
  },
});
const kpi = (key) => {
  for (const id of ['gr-kd', 'gr-kcds', 'gr-kathex']) {
    const d = dash.data(id);
    const r = d.status === 'ok' ? d.data.find((x) => x.key === key) : null;
    if (r) return r;
  }
  const k = dash.data('kpi'); return k.status === 'ok' ? (k.data || []).find((x) => x.key === key) : null;
};
// the tiles wait until every reading has settled, so a slow file does not leave a tile empty
const tileStatus = () => (['kpi', 'gr-kd', 'gr-kcds', 'gr-kathex'].some((id) => dash.data(id).status === 'loading') ? 'loading' : dash.data('kpi').status);
dash.draw('kvs', (el) => { const r = kpi(el.dataset.key); el.textContent = r && r.daily ? 'vs previous day' : 'vs previous month'; });
const markEl = (tag, cls, text, src, field, where) => { const e = mk(tag, cls, text); e.setAttribute('data-source', src); e.setAttribute('data-field', field); if (where) e.setAttribute('data-where', where); return e; };
dash.draw('kv', (el) => {
  const key = el.dataset.key;
  if (hold(el, tileStatus(), '')) return;
  const r = kpi(key);
  el.replaceChildren(r && r.value != null && KF[key] ? markEl('span', null, KF[key][0](r.value), 'kpi', 'value', 'key=' + key) : mk('span', null, '—'));
});
dash.draw('kc', (el) => {
  const key = el.dataset.key;
  if (hold(el, tileStatus(), '')) return;
  const r = kpi(key);
  el.classList.remove('good', 'bad');
  if (!r || r.change == null || !KF[key] || !KF[key][1]) { el.textContent = '—'; return; }
  if (r.good !== 'neutral' && r.change !== 0) el.classList.add((r.change < 0) === (r.good === 'down') ? 'good' : 'bad');
  el.replaceChildren(markEl('span', null, KF[key][1](r.change), 'kpi', 'change', 'key=' + key), document.createTextNode(KF[key][2] || ''));
});
dash.draw('kother', (el) => { if (hold(el, tileStatus(), '')) return; const r = kpi(el.dataset.key); el.textContent = r && r.other ? r.other : '—'; });
dash.draw('kp', (el) => {
  if (hold(el, tileStatus(), '')) return;
  const r = kpi(el.dataset.key);
  el.textContent = r && r.period ? fPeriod(r.period) : '—';
});

// ---------- header, narrative, news, calendar ----------
const narr = (sec) => { const d = dash.data('narrative'); return d.status === 'ok' ? d.data.find((r) => r.section === sec) : null; };
dash.draw('verdict', (el) => { if (hold(el, dash.data('narrative').status, 'The summary')) return; const r = narr('verdict'); el.textContent = r ? r.text : '—'; });
dash.draw('updated', (el) => { if (hold(el, dash.data('narrative').status, '')) return; const r = narr('verdict'); el.textContent = r && r.updated ? fDay(pD(r.updated)) : '—'; });
dash.draw('lastclose', (el) => {
  const d = dash.data('markets_daily');
  if (hold(el, d.status, '')) return;
  const last = d.data.map((r) => r.date).sort().pop();
  el.textContent = last ? fDay(pD(last)) : '—';
});
dash.draw('narr', (el) => {
  if (hold(el, dash.data('narrative').status, 'The narrative')) return;
  const sec = (el.getAttribute('data-where') || '').replace('section=', '');
  const r = narr(sec);
  const txt = r ? String(r.text || '') : '';
  if (el.tagName === 'P') { el.textContent = txt || '—'; return; }
  el.replaceChildren(...(txt ? txt.split(/\n\s*\n/).map((t) => mk('p', null, t.trim())) : [mk('p', null, '—')]));
});
dash.draw('news', (el) => {
  const d = dash.data('news');
  if (hold(el, d.status, 'News')) { emptyNote(el, false); return; }
  const tab = el.dataset.tab, lim = +el.dataset.limit || 8;
  const rows = d.data.filter((r) => tab === 'all' || r.tab === tab).sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0)).slice(0, lim);
  el.replaceChildren(...rows.map((r) => {
    const li = mk('li');
    const u = safeUrl(r.url);
    const t = mk(u ? 'a' : 'span', null, r.title);
    if (u) { t.href = u; t.target = '_blank'; t.rel = 'noopener'; }
    li.append(t, mk('p', 's', r.summary || ''), mk('p', 'm', fDay(pD(r.date)) + ' · ' + (r.source || '')));
    return li;
  }));
  emptyNote(el, !rows.length);
});
dash.draw('cal', (el) => {
  const d = dash.data('calendar');
  if (hold(el, d.status, 'The calendar')) { emptyNote(el, false); return; }
  const tab = el.dataset.tab, lim = +el.dataset.limit || 8, t = todayStr();
  const rows = d.data.filter((r) => (tab === 'all' || r.tab === tab) && String(r.date) >= t).sort((a, b) => (a.date < b.date ? -1 : 1)).slice(0, lim);
  el.replaceChildren(...rows.map((r) => {
    const li = mk('li');
    const body = mk('div');
    const why = mk('p', 'y', (r.why || '') + ' ');
    const u = safeUrl(r.url);
    if (u) { const a = mk('a', null, r.source || 'Source'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; a.style.color = 'inherit'; why.append(a); }
    body.append(mk('p', 'e', r.event), why);
    li.append(mk('span', 'w', r.when || fDay(pD(r.date))), body);
    return li;
  }));
  emptyNote(el, !rows.length);
});

// ---------- charts ----------
const LABELS = { saving_EL: 'Greece', saving_EA: 'Euro area', emp_yy_EL: 'Greece', emp_yy_EA: 'Euro area', hpi_yy_EL: 'Greece', hpi_yy_EA: 'Euro area', hicp_yy_EL: 'Greece', hicp_yy_EA: 'Euro area', unemp_EL: 'Greece', unemp_EA: 'Euro area', esi_EL: 'Greece', esi_EA: 'Euro area', primary_4q_pc_gdp: 'Primary balance', interest_4q_pc_gdp: 'Interest paid', balance_4q_pc_gdp: 'Overall balance', debt_pc_gdp: 'Debt', EL: 'Greece', IT: 'Italy', FR: 'France', ES: 'Spain', EL_IT: 'Greece minus Italy', EL_ES: 'Greece minus Spain' };
// poll columns: party names (EL is Greek Solution here, not the country code)
const PARTY = { ND: 'New Democracy', PASOK: 'PASOK', ELAS: 'Greek Left Alliance', EL: 'Greek Solution', KKE: 'KKE', PE: 'Course of Freedom', FL: 'Voice of Reason', NA: 'New Left', ELPIDA: 'Hope for Democracy', SYRIZA: 'SYRIZA', SE: 'Alliance of Greeks', M25: 'MeRA25', NIKI: 'Niki', DPK: 'Movement for Democracy', SP: 'Spartans' };
const MIN_POLLS = 6;
// a party's colour from the party profiles, for poll charts and legends
const pcolor = (k) => { const d = dash.data('parties'); const p = d.status === 'ok' ? d.data.find((x) => x.id === k) : null; return p && p.color ? p.color : null; };
const ref = (key) => { const d = dash.data('reference'); return d.status === 'ok' ? d.data.find((r) => r.key === key) : null; };

dash.draw('ch-line', (el) => {
  const ds = el.dataset.ds;
  if (hold(el, dash.data(ds).status, 'This chart')) return;
  const rows = dash.data(ds).data;
  const xk = el.dataset.x || 'month';
  const cols = el.dataset.cols.split(',');
  const ci = (el.dataset.colors || '').split(',').map(Number);
  const fm = d3.format(el.dataset.fmt || '.1f'), unit = el.dataset.unit || '';
  const C = COL();
  const series = cols.map((c, i) => ({ name: (ds === 'polls_monthly' ? PARTY[c] : LABELS[c]) || c, color: (ds === 'polls_monthly' && pcolor(c)) || C[(ci[i] ?? i) % C.length], pts: rows.map((r) => [parseX(r[xk]), N(r[c])]) }));
  const refs = el.dataset.ref != null ? [{ y: +el.dataset.ref }] : [];
  lineChart(el, { series, refs, yFmt: (v) => fm(v) + unit, h: el.classList.contains('sm') ? 200 : 260, tipFmt: xk === 'quarter' ? fQ : fMon });
});

dash.draw('ch-spreads', (el) => {
  if (hold(el, status(['spreads', 'reference']), 'This chart')) return;
  const rows = dash.data('spreads').data;
  const keys = el.dataset.keys.split(',');
  const C = COL();
  const series = keys.map((k, i) => ({ name: LABELS[k], color: C[i % C.length], width: k === 'EL' ? 2.6 : 1.6, pts: rows.map((r) => [pM(r.month), r[k]]) }));
  const a = ref('spread_gr_20y_avg');
  lineChart(el, { series, refs: a ? [{ y: +a.value, label: '20y avg ' + d3.format('.0f')(+a.value) }] : [], yFmt: (v) => d3.format('.0f')(v), h: 280, tipFmt: fMon });
});

dash.draw('ch-gaps', (el) => {
  if (hold(el, dash.data('spreads').status, 'This chart')) return;
  const rows = dash.data('spreads').data;
  const C = COL();
  lineChart(el, { series: [{ name: 'Greece minus Italy', color: C[1 % C.length], pts: rows.map((r) => [pM(r.month), r.EL_IT]) }, { name: 'Greece minus Spain', color: C[2 % C.length], pts: rows.map((r) => [pM(r.month), r.EL_ES]) }], refs: [{ y: 0 }], yFmt: (v) => d3.format('.0f')(v), h: 220, tipFmt: fMon });
});

// fixed colours for the two blocks: centre-right blue, centre-left red
const BLOCK = { cdx: '#2b5ca8', csx: '#d1453b' };
dash.draw('ch-coal', (el) => {
  if (hold(el, status(['polls_monthly', 'reference']), 'This chart')) return;
  const rows = dash.data('polls_monthly').data;
  const C = COL();
  const th = ref('bonus_threshold');
  const s = [['CSX', BLOCK.csx], ['CDX', BLOCK.cdx], ['FN', C[3 % C.length]]].map(([k, color]) => ({ name: LABELS[k], color, pts: rows.map((r) => [pM(r.month), N(r[k])]) }));
  lineChart(el, { series: s, refs: th ? [{ y: +th.value, label: d3.format('.0f')(+th.value) + '% bonus threshold' }] : [], zero: true, yFmt: (v) => d3.format('.0f')(v) + '%', valFmt: (v) => d3.format('.1f')(v), h: 280, tipFmt: fMon, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 6 : 3)) });
});

const latestFullPoll = () => { const d = dash.data('polls_monthly'); if (d.status !== 'ok') return null; const full = d.data.filter((r) => N(r.n_polls) >= MIN_POLLS); return full[full.length - 1] || null; };
dash.draw('pbar', (el) => {
  const r = latestFullPoll();
  const C = COL();
  const v = r ? N(r[el.dataset.col]) : null;
  el.style.width = v == null ? '0%' : Math.min(100, (v / 35) * 100) + '%';
  el.style.background = BLOCK[el.dataset.block] || C[(+el.dataset.c || 0) % C.length];
});
dash.draw('pbars', (el) => {
  if (hold(el, dash.data('polls_monthly').status, 'This chart')) return;
  const r = latestFullPoll();
  el.replaceChildren();
  if (!r) { el.append(mk('p', 'it-fail', 'No month with enough polls yet.')); return; }
  const C = COL();
  const order = ['ND', 'PASOK', 'ELAS', 'EL', 'KKE', 'PE'];
  const cols = Object.keys(r).filter((k) => k !== 'month' && k !== 'n_polls' && N(r[k]) != null).sort((a, b) => N(r[b]) - N(r[a]));
  for (const k of cols) {
    const v = N(r[k]), i = order.indexOf(k);
    const bar = mk('div', 'it-bar');
    const fill = mk('span', 'f'); fill.style.width = Math.min(100, (v / 40) * 100) + '%'; fill.style.background = pcolor(k) || (i >= 0 ? C[i % C.length] : 'var(--cds-chart-muted)');
    const t = mk('span', 't'); t.append(fill);
    bar.append(mk('span', null, PARTY[k] || k), t, markEl('span', 'n', d3.format('.1f')(v), 'polls_monthly', k, 'month=' + r.month));
    el.append(bar);
  }
});
dash.draw('pnum', (el) => {
  if (hold(el, dash.data('polls_monthly').status, '')) return;
  const r = latestFullPoll();
  const v = r ? N(r[el.dataset.col]) : null;
  el.replaceChildren(v == null ? mk('span', null, '—') : markEl('span', null, d3.format('.1f')(v), 'polls_monthly', el.dataset.col, 'month=' + r.month));
});
dash.draw('pn', (el) => { if (hold(el, dash.data('polls_monthly').status, '')) return; const r = latestFullPoll(); el.replaceChildren(r ? markEl('span', null, String(r.n_polls), 'polls_monthly', 'n_polls', 'month=' + r.month) : mk('span', null, '—')); });
dash.draw('pm', (el) => { if (hold(el, dash.data('polls_monthly').status, '')) return; const r = latestFullPoll(); el.textContent = r ? fMon(pM(r.month)) : '—'; });

dash.draw('ch-gdp', (el) => {
  if (hold(el, dash.data('gdp_quarterly').status, 'This chart')) return;
  const rows = dash.data('gdp_quarterly').data.filter((r) => r.quarter >= '2022-Q1');
  const C = COL();
  groupedBars(el, { cats: rows.map((r) => r.quarter), series: [{ name: 'Greece', color: C[0], vals: rows.map((r) => N(r.gdp_qq_EL)) }, { name: 'Euro area', color: C[4 % C.length], vals: rows.map((r) => N(r.gdp_qq_EA)) }], yFmt: (v) => d3.format('+.1f')(v) + '%', catFmt: (c) => c.slice(0, 4), catTip: (c) => c.replace('-', ' '), h: 240 });
});

// daily history: one line per measure, official values up to the last day released and press closes after it
const pressRows = () => (dash.data('markets_daily').status === 'ok' ? [...dash.data('markets_daily').data].sort((a, b) => (a.date < b.date ? -1 : 1)) : []);
function joined(offKey, pressKey, since, ds = 'yields_daily') {
  const off = [...dash.data(ds).data].filter((r) => N(r[offKey]) != null).sort((a, b) => (a.date < b.date ? -1 : 1));
  const last = off.length ? off[off.length - 1].date : '';
  const press = pressRows().filter((r) => r.date > last && N(r[pressKey]) != null);
  const pts = off.map((r) => [pD(r.date), N(r[offKey])]).concat(press.map((r) => [pD(r.date), N(r[pressKey]), 'press close']));
  const from = since ? pD(since) : null;
  return { pts: from ? pts.filter((p) => p[0] >= from) : pts, start: press.length ? pD(press[0].date) : null };
}
const pressMark = (...js) => { const st = js.map((j) => j.start).filter(Boolean).sort((a, b) => a - b)[0]; return st ? [{ x: st, label: 'Press closes' }] : []; };

dash.draw('ch-daily3y', (el) => {
  if (hold(el, status(['spreads_daily', 'reference']), 'This chart')) return;
  const C = COL();
  const rows = [...dash.data('spreads_daily').data].sort((x, y) => (x.date < y.date ? -1 : 1));
  const pts = (k) => rows.filter((r) => N(r[k]) != null).map((r) => [pD(r.date), N(r[k])]);
  const a = ref('spread_gr_20y_avg');
  lineChart(el, { series: [{ name: 'BTP', color: C[0], width: 1.8, pts: pts('btp_bund') }, { name: 'OAT', color: C[1 % C.length], width: 1.1, pts: pts('oat_bund') }, { name: 'Bono', color: C[2 % C.length], width: 1.1, pts: pts('bono_bund') }], refs: a ? [{ y: +a.value, label: 'Italy 20y avg ' + d3.format('.0f')(+a.value) }] : [], connectGaps: true, yFmt: (v) => d3.format('.0f')(v), valFmt: (v) => d3.format('~f')(v), h: 280, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 12 : 6)) });
});

dash.draw('ch-ydaily', (el) => {
  if (hold(el, dash.data('yields_daily').status, 'This chart')) return;
  const C = COL();
  const rows = [...dash.data('yields_daily').data].sort((x, y) => (x.date < y.date ? -1 : 1));
  const pts = (k) => rows.filter((r) => N(r[k]) != null).map((r) => [pD(r.date), N(r[k])]);
  const firstMot = rows.find((r) => r.btp_src === 'mot');
  lineChart(el, { series: [{ name: 'BTP', color: C[0], width: 1.6, pts: pts('btp10y') }, { name: 'Bund', color: C[3 % C.length], width: 1.6, pts: pts('bund10y') }], vrefs: firstMot ? [{ x: pD(firstMot.date), label: 'Borsa Italiana prices' }] : [], connectGaps: true, yFmt: (v) => d3.format('.1f')(v) + '%', valFmt: (v) => d3.format('.2f')(v), h: 220, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 12 : 6)) });
});

// Greece: daily spreads over the Bund (Greece worked out from GGB prices, the others from Borsa Italiana)
dash.draw('gr-ch-daily', (el) => {
  if (hold(el, status(['yields_daily', 'spreads_daily']), 'This chart')) return;
  const C = COL();
  const by = (ds) => [...dash.data(ds).data].sort((x, y) => (x.date < y.date ? -1 : 1));
  const pts = (rows, k) => rows.filter((r) => N(r[k]) != null).map((r) => [pD(r.date), N(r[k])]);
  const yd = by('yields_daily'), first = yd.length ? yd[0].date : '';
  const sd = by('spreads_daily').filter((r) => r.date >= first);
  lineChart(el, { series: [{ name: 'Greece', color: C[0], width: 1.8, pts: pts(yd, 'spread_bp') }, { name: 'Italy', color: C[1 % C.length], width: 1.1, pts: pts(sd, 'btp_bund') }, { name: 'Spain', color: C[2 % C.length], width: 1.1, pts: pts(sd, 'bono_bund') }, { name: 'France', color: C[3 % C.length], width: 1.1, pts: pts(sd, 'oat_bund') }], connectGaps: true, yFmt: (v) => d3.format('.0f')(v), valFmt: (v) => d3.format('.1f')(v), h: 280, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 6 : 3)) });
});
dash.draw('gr-ch-ydaily', (el) => {
  if (hold(el, dash.data('yields_daily').status, 'This chart')) return;
  const C = COL();
  const rows = [...dash.data('yields_daily').data].sort((x, y) => (x.date < y.date ? -1 : 1));
  const pts = (k) => rows.filter((r) => N(r[k]) != null).map((r) => [pD(r.date), N(r[k])]);
  lineChart(el, { series: [{ name: 'GGB', color: C[0], width: 1.6, pts: pts('ggb10y') }, { name: 'Bund', color: C[3 % C.length], width: 1.6, pts: pts('bund10y') }], connectGaps: true, yFmt: (v) => d3.format('.1f')(v) + '%', valFmt: (v) => d3.format('.2f')(v), h: 220, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 6 : 3)) });
});
// ---------- yield curve ----------
const TENORS = [3, 5, 7, 10, 15, 20, 30];
// one curve per series, x = years to maturity
function curveChart(el, cfg) {
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth || 600), H = cfg.h || 260, narrow = W < 520;
  const series = cfg.series.filter((s) => s.pts.some((p) => p[1] != null));
  const all = series.flatMap((s) => s.pts.filter((p) => p[1] != null));
  if (!all.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const [v0, v1] = d3.extent(all, (p) => p[1]);
  const pad = (v1 - v0) * 0.08 || 0.2;
  const y = d3.scaleLinear().domain([v0 - pad, v1 + pad]).nice(narrow ? 4 : 6);
  const yt = y.ticks(narrow ? 4 : 6);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const m = { t: 10, r: 14, b: 24, l: Math.ceil(measure(svg, yt.map(cfg.yFmt))) + 10 };
  const x = d3.scaleLinear().domain([0, 31]).range([m.l, W - m.r]);
  y.range([H - m.b, m.t]);
  const g = svg.append('g');
  g.selectAll('line.gr').data(yt).join('line').attr('class', 'gr').attr('x1', m.l).attr('x2', W - m.r).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
  g.selectAll('text.yl').data(yt).join('text').attr('class', 'tick yl').attr('x', m.l - 6).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end').text(cfg.yFmt);
  if (y.domain()[0] < 0 && y.domain()[1] > 0) g.append('line').attr('class', 'zero').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0));
  g.append('line').attr('class', 'axis').attr('x1', m.l).attr('x2', W - m.r).attr('y1', H - m.b).attr('y2', H - m.b);
  const xt = narrow ? [3, 5, 10, 15, 20, 30] : TENORS;
  g.selectAll('line.xt').data(xt).join('line').attr('class', 'axis xt').attr('x1', (t) => x(t)).attr('x2', (t) => x(t)).attr('y1', H - m.b).attr('y2', H - m.b + 4);
  g.selectAll('text.xl').data(xt).join('text').attr('class', 'tick xl').attr('x', (t) => x(t)).attr('y', H - 6).attr('text-anchor', 'middle').text((t) => t + 'y');
  const line = d3.line().defined((p) => p[1] != null).x((p) => x(p[0])).y((p) => y(p[1]));
  for (const s of series) {
    svg.append('path').attr('fill', 'none').attr('stroke-width', s.width || 2).attr('stroke-linejoin', 'round').style('stroke', s.color).style('stroke-dasharray', s.dash ? '5 4' : null).attr('d', line(s.pts.filter((p) => p[1] != null)));
    if (!s.dash) svg.append('g').selectAll('circle').data(s.pts.filter((p) => p[1] != null)).join('circle').attr('r', 2.6).attr('cx', (p) => x(p[0])).attr('cy', (p) => y(p[1])).style('fill', s.color);
  }
  const hair = svg.append('line').attr('class', 'hair').attr('y1', m.t).attr('y2', H - m.b).style('opacity', 0);
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  svg.append('rect').attr('x', m.l).attr('y', m.t).attr('width', Math.max(0, W - m.l - m.r)).attr('height', Math.max(0, H - m.t - m.b)).attr('fill', 'transparent')
    .on('pointermove', (ev) => {
      const [px] = d3.pointer(ev);
      const t = TENORS.reduce((b, k) => (Math.abs(x(k) - px) < Math.abs(x(b) - px) ? k : b), TENORS[0]);
      hair.attr('x1', x(t)).attr('x2', x(t)).style('opacity', 1);
      tip.replaceChildren(mk('b', null, t + '-year'));
      for (const s of series) { const p = s.pts.find((q) => q[0] === t); if (p && p[1] != null) { const row = mk('div'); const sw = mk('span'); sw.textContent = '■ '; sw.style.color = s.color; row.append(sw, document.createTextNode(s.name + ' ' + cfg.valFmt(p[1]))); tip.append(row); } }
      tip.hidden = false;
      const tw = tip.offsetWidth, left = x(t) + 12 + tw > W ? x(t) - 12 - tw : x(t) + 12;
      tip.style.left = Math.max(0, left) + 'px'; tip.style.top = m.t + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; hair.style('opacity', 0); });
}
const curveRows = (id, key) => (dash.data(id).status === 'ok' ? [...dash.data(id).data].filter((r) => N(r.y10) != null).sort((a, b) => (a[key] < b[key] ? -1 : 1)) : []);
// the latest day, the same day a month earlier (or the nearest day before it), and the same month a year earlier
function curveSet() {
  const d = curveRows('curve_daily', 'date'), mo = curveRows('curve_monthly', 'month');
  const last = d[d.length - 1];
  if (!last) return null;
  const ld = pD(last.date);
  const back = new Date(ld.getFullYear(), ld.getMonth() - 1, ld.getDate());
  const bs = back.getFullYear() + '-' + String(back.getMonth() + 1).padStart(2, '0') + '-' + String(back.getDate()).padStart(2, '0');
  const month = [...d].reverse().find((r) => r.date <= bs && r.date < last.date);
  const ym = (+last.date.slice(0, 4) - 1) + last.date.slice(4, 7);
  const year = mo.find((r) => r.month === ym) || null;
  return { last, month, year };
}
const ys = (r, p) => TENORS.map((t) => [t, r ? N(r[p + t]) : null]);
dash.draw('gr-curve', (el) => {
  if (hold(el, status(['curve_daily', 'curve_monthly']), 'This chart')) return;
  const C = COL(), s = curveSet();
  if (!s) { el.replaceChildren(mk('p', 'it-fail', 'No data yet.')); return; }
  const series = [{ name: fDay(pD(s.last.date)), color: C[0], width: 2.2, pts: ys(s.last, 'y') }];
  if (s.month) series.push({ name: fDay(pD(s.month.date)), color: C[2 % C.length], width: 1.6, pts: ys(s.month, 'y') });
  if (s.year) series.push({ name: fMon(pM(s.year.month)) + ' average', color: C[1 % C.length], width: 1.6, pts: ys(s.year, 'y') });
  series.push({ name: 'Bund, ' + fDay(pD(s.last.date)), color: C[3 % C.length], width: 1.6, dash: true, pts: ys(s.last, 'de') });
  curveChart(el, { series, yFmt: (v) => d3.format('.1f')(v) + '%', valFmt: (v) => d3.format('.2f')(v) + '%', h: 260 });
  const leg = el.previousElementSibling;
  if (leg && leg.classList.contains('it-leg')) leg.replaceChildren(...series.map((x) => { const sp = mk('span'); const i = mk('i'); if (x.dash) i.className = 'dash'; else i.style.background = x.color; if (x.dash) i.style.borderTopColor = x.color; sp.append(i, x.name); return sp; }));
});
dash.draw('gr-curve-sp', (el) => {
  if (hold(el, status(['curve_daily', 'curve_monthly']), 'This chart')) return;
  const C = COL(), s = curveSet();
  if (!s) { el.replaceChildren(mk('p', 'it-fail', 'No data yet.')); return; }
  const sp = (r) => TENORS.map((t) => [t, r && N(r['y' + t]) != null && N(r['de' + t]) != null ? Math.round((N(r['y' + t]) - N(r['de' + t])) * 100) : null]);
  const series = [{ name: fDay(pD(s.last.date)), color: C[0], width: 2.2, pts: sp(s.last) }];
  if (s.month) series.push({ name: fDay(pD(s.month.date)), color: C[2 % C.length], width: 1.6, pts: sp(s.month) });
  if (s.year) series.push({ name: fMon(pM(s.year.month)) + ' average', color: C[1 % C.length], width: 1.6, pts: sp(s.year) });
  curveChart(el, { series, yFmt: (v) => d3.format('d')(v), valFmt: (v) => d3.format('d')(v) + 'bp', h: 220 });
  const leg = el.previousElementSibling;
  if (leg && leg.classList.contains('it-leg')) leg.replaceChildren(...series.map((x) => { const sp2 = mk('span'); const i = mk('i'); i.style.background = x.color; sp2.append(i, x.name); return sp2; }));
});
dash.draw('gr-curve-sum', (el) => {
  if (hold(el, status(['curve_daily', 'curve_monthly']), '')) return;
  const s = curveSet();
  if (!s) { el.textContent = '—'; return; }
  const v = (r, p, t) => (r ? N(r[p + t]) : null);
  const bp = (a, b) => (a == null || b == null ? null : Math.round((a - b) * 100));
  const pc = (x) => d3.format('.2f')(x) + '%';
  const L = s.last, slope = bp(v(L, 'y', 30), v(L, 'y', 3)), slopeY = s.year ? bp(v(s.year, 'y', 30), v(s.year, 'y', 3)) : null;
  const de = bp(v(L, 'de', 30), v(L, 'de', 3));
  let t = 'On ' + fDay(pD(L.date)) + ' the Greek benchmark yields ran from ' + pc(v(L, 'y', 3)) + ' at 3 years to ' + pc(v(L, 'y', 10)) + ' at 10 and ' + pc(v(L, 'y', 30)) + ' at 30 years.';
  if (slope != null) t += ' The 3-to-30-year slope was ' + slope + 'bp' + (slopeY != null ? ', against ' + slopeY + 'bp in ' + fMon(pM(s.year.month)) : '') + (de != null ? ', and ' + de + 'bp on the Bund curve.' : '.');
  const s3 = bp(v(L, 'y', 3), v(L, 'de', 3)), s30 = bp(v(L, 'y', 30), v(L, 'de', 30));
  if (s3 != null && s30 != null) t += ' The spread over the Bund was ' + s3 + 'bp at 3 years and ' + s30 + 'bp at 30.';
  el.textContent = t;
});
// The Athex Composite (General Index) on its own
const gdRows = () => [...dash.data('athex_daily').data].filter((r) => N(r.close) != null).sort((x, y) => (x.date < y.date ? -1 : 1));
dash.draw('gr-ch-gd', (el) => {
  if (hold(el, dash.data('athex_daily').status, 'This chart')) return;
  const C = COL(), rows = gdRows();
  lineChart(el, { series: [{ name: 'Athex Composite', color: C[0], width: 1.6, pts: rows.map((r) => [pD(r.date), N(r.close)]) }], connectGaps: true, yFmt: (v) => d3.format(',.0f')(v), valFmt: (v) => d3.format(',.2f')(v), h: 240, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 6 : 3)) });
});
dash.draw('gr-gd-sum', (el) => {
  if (dash.data('athex_daily').status !== 'ok') return;
  const rows = gdRows();
  if (rows.length < 2) return;
  const last = rows[rows.length - 1], prev = rows[rows.length - 2];
  const yearAgo = [...rows].reverse().find((r) => r.date <= (+last.date.slice(0, 4) - 1) + last.date.slice(4));
  const ytdBase = [...rows].reverse().find((r) => r.date < last.date.slice(0, 4) + '-01-01');
  const pc = (a, b) => (b ? d3.format('+.1f')((N(a.close) / N(b.close) - 1) * 100) + '%' : 'n/a');
  el.textContent = 'Last close ' + d3.format(',.2f')(N(last.close)) + ' on ' + fDay(pD(last.date)) + '. ' + pc(last, prev) + ' on the day, ' + pc(last, ytdBase) + ' this year, ' + pc(last, yearAgo) + ' over twelve months.';
});
// The Athex Composite (General Index) and the MSCI Greece ETF, both rebased to 100 on their first common day
const grIdx = () => {
  const one = (ds) => new Map([...dash.data(ds).data].filter((r) => N(r.close) != null).map((r) => [r.date, N(r.close)]));
  const g = one('athex_daily'), e = one('equity_daily');
  const days = [...g.keys()].filter((d) => e.has(d)).sort();
  return { g, e, days };
};
dash.draw('gr-ch-athex', (el) => {
  if (hold(el, status(['athex_daily', 'equity_daily']), 'This chart')) return;
  const C = COL(), { g, e, days } = grIdx();
  if (!days.length) return;
  const b = days[0];
  const pts = (m) => days.map((d) => [pD(d), (m.get(d) / m.get(b)) * 100]);
  lineChart(el, { series: [{ name: 'Athex Composite', color: C[0], width: 1.8, pts: pts(g) }, { name: 'MSCI Greece ETF', color: C[1 % C.length], width: 1.2, pts: pts(e) }], connectGaps: true, yFmt: (v) => d3.format('.0f')(v), valFmt: (v) => d3.format('.1f')(v), h: 260, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 12 : 6)) });
});
dash.draw('gr-athex-sum', (el) => {
  if (status(['athex_daily', 'equity_daily']) !== 'ok') return;
  const { g, e, days } = grIdx();
  if (days.length < 30) return;
  const rg = [], re = [];
  for (let i = 1; i < days.length; i++) { rg.push(g.get(days[i]) / g.get(days[i - 1]) - 1); re.push(e.get(days[i]) / e.get(days[i - 1]) - 1); }
  const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length, mg = mean(rg), me = mean(re);
  let sgg = 0, see = 0, sge = 0, sdd = 0;
  for (let i = 0; i < rg.length; i++) { sgg += (rg[i] - mg) ** 2; see += (re[i] - me) ** 2; sge += (rg[i] - mg) * (re[i] - me); sdd += (re[i] - rg[i]) ** 2; }
  const corr = sge / Math.sqrt(sgg * see), te = Math.sqrt(sdd / rg.length) * Math.sqrt(252) * 100;
  const last = days[days.length - 1], ago = [...days].reverse().find((d) => d <= (+last.slice(0, 4) - 1) + last.slice(4));
  const ch = (m) => (m.get(last) / m.get(ago) - 1) * 100;
  el.textContent = 'Athex Composite ' + d3.format(',.2f')(g.get(last)) + ' on ' + fDay(pD(last)) + '. Since ' + fDay(pD(days[0])) + ' the daily moves of the ETF and the index correlate at ' + d3.format('.2f')(corr) + ', and the annualised gap between their daily returns is ' + d3.format('.1f')(te) + ' points.' + (ago ? ' Over twelve months the index is ' + d3.format('+.1f')(ch(g)) + '% and the ETF ' + d3.format('+.1f')(ch(e)) + '%, the ETF price falling on its dividend dates.' : '');
});
dash.draw('gr-ch-equity', (el) => {
  if (hold(el, dash.data('equity_daily').status, 'This chart')) return;
  const C = COL();
  const rows = [...dash.data('equity_daily').data].sort((x, y) => (x.date < y.date ? -1 : 1));
  const pts = rows.filter((r) => N(r.close) != null).map((r) => [pD(r.date), N(r.close)]);
  lineChart(el, { series: [{ name: 'MSCI Greece ETF', color: C[0], width: 1.6, pts }], connectGaps: true, yFmt: (v) => '€' + d3.format('.2f')(v), valFmt: (v) => '€' + d3.format('.4f')(v), h: 240, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 12 : 6)) });
});
dash.draw('gr-equity-sum', (el) => {
  if (dash.data('equity_daily').status !== 'ok') return;
  const rows = [...dash.data('equity_daily').data].filter((r) => N(r.close) != null).sort((x, y) => (x.date < y.date ? -1 : 1));
  if (rows.length < 2) return;
  const last = rows[rows.length - 1], prev = rows[rows.length - 2];
  const yearAgo = [...rows].reverse().find((r) => r.date <= (+last.date.slice(0, 4) - 1) + last.date.slice(4));
  const ytdBase = [...rows].reverse().find((r) => r.date < last.date.slice(0, 4) + '-01-01');
  const pc = (a, b) => (b ? d3.format('+.1f')((N(a.close) / N(b.close) - 1) * 100) + '%' : 'n/a');
  el.textContent = 'Last close €' + d3.format('.4f')(N(last.close)) + ' on ' + fDay(pD(last.date)) + '. ' + pc(last, prev) + ' on the day, ' + pc(last, ytdBase) + ' this year, ' + pc(last, yearAgo) + ' over twelve months.';
});
dash.draw('ch-mib', (el) => {
  if (hold(el, dash.data('ftsemib_daily').status, 'This chart')) return;
  const C = COL();
  const j = joined('ftsemib', 'ftsemib', null, 'ftsemib_daily');
  lineChart(el, { series: [{ name: 'FTSE MIB', color: C[0], width: 1.6, pts: j.pts }], connectGaps: true, yFmt: (v) => d3.format(',.0f')(v), valFmt: (v) => d3.format(',.2f')(v), h: 240, tipFmt: fDay, xFmt: d3.timeFormat('%b %y'), xTicks: (x, narrow) => x.ticks(d3.timeMonth.every(narrow ? 12 : 6)) });
});

dash.draw('tb-daily', (el) => {
  if (hold(el, dash.data('markets_daily').status, 'The table')) return;
  const rows = [...dash.data('markets_daily').data].sort((a, b) => (a.date < b.date ? 1 : -1)).slice(0, 15);
  const f2 = (v) => (v == null ? '' : d3.format('.2f')(v));
  el.replaceChildren(...rows.map((r) => {
    const tr = mk('tr'); tr.setAttribute('data-key', encodeURIComponent(r.date));
    const src = mk('td', 'src');
    const u = safeUrl(r.url);
    if (u) { const a = mk('a', null, r.source); a.href = u; a.target = '_blank'; a.rel = 'noopener'; src.append(a); } else src.textContent = r.source || '';
    tr.append(mk('td', null, fDay(pD(r.date))), mk('td', null, r.spread_bp == null ? '' : d3.format('~f')(r.spread_bp)), mk('td', null, f2(r.btp10y)), mk('td', null, f2(r.bund10y)), mk('td', null, f2(r.oat10y)), mk('td', null, r.ftsemib == null ? '' : d3.format(',~f')(r.ftsemib)), src);
    return tr;
  }));
});

dash.draw('tb-fc', (el) => {
  if (hold(el, dash.data('forecasts').status, 'The table')) return;
  const inds = el.dataset.ind.split(',');
  const fields = [...el.closest('table').querySelectorAll('th[data-field]')].map((th) => th.getAttribute('data-field'));
  const rows = dash.data('forecasts').data.filter((r) => inds.includes(r.indicator)).sort((a, b) => inds.indexOf(a.indicator) - inds.indexOf(b.indicator));
  el.replaceChildren(...rows.map((r) => {
    const tr = mk('tr'); tr.setAttribute('data-key', encodeURIComponent(r.indicator) + ',' + encodeURIComponent(r.source));
    for (const fd of fields) {
      if (fd === 'source') { const td = mk('td', 'src'); const u = safeUrl(r.url); if (u) { const a = mk('a', null, r.source); a.href = u; a.target = '_blank'; a.rel = 'noopener'; td.append(a); } else td.textContent = r.source; tr.append(td); }
      else if (fd === 'label') tr.append(mk('td', 'src', r.label));
      else if (fd === 'published') tr.append(mk('td', null, r.published ? fDay(pD(r.published)) : ''));
      else tr.append(mk('td', null, r[fd] == null ? '–' : d3.format('.1f')(r[fd])));
    }
    return tr;
  }));
});

dash.draw('ch-holders', (el) => {
  if (hold(el, dash.data('holders_quarterly').status, 'This chart')) return;
  const C = COL();
  const keys = ['other', 'households', 'insurers_pensions', 'banks', 'bdi', 'nonresidents'];
  const names = ['Funds and other', 'Households', 'Insurers and pensions', 'Banks', 'Bank of Greece', 'Non-residents'];
  const colors = [C[5 % C.length], C[4 % C.length], C[3 % C.length], C[2 % C.length], C[1 % C.length], C[0]];
  const rows = dash.data('holders_quarterly').data.map((r) => ({ date: pQ(r.quarter), nonresidents: N(r.nonresidents), bdi: N(r.bdi), banks: N(r.banks), insurers_pensions: N(r.insurers_pensions), households: N(r.households), other: (N(r.funds_otherfin) || 0) + (N(r.nfc) || 0) + (N(r.gov) || 0) })).filter((r) => r.nonresidents != null);
  stackChart(el, { rows, keys, names, colors, yFmt: (v) => d3.format(',d')(v), valFmt: (v) => d3.format(',.0f')(v), h: 320 });
});

// ---------- households, demand, jobs ----------
// diverging stacked bars: positive parts stack up from zero, negative parts down; a dot marks the total
function contribBars(el, cfg) {
  el.replaceChildren();
  const W = Math.max(280, el.clientWidth || 600), H = cfg.h || 280, narrow = W < 520;
  const rows = cfg.rows;
  if (!rows.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const cats = rows.map((r) => r.quarter);
  const segs = [];
  let lo = 0, hi = 0;
  for (const r of rows) {
    let up = 0, dn = 0;
    cfg.keys.forEach((k, i) => { const v = N(r[k]); if (v == null) return; const a = v >= 0 ? up : dn; const b = a + v; if (v >= 0) up = b; else dn = b; segs.push({ c: r.quarter, i, y0: a, y1: b }); });
    lo = Math.min(lo, dn, N(r[cfg.total]) ?? 0); hi = Math.max(hi, up, N(r[cfg.total]) ?? 0);
  }
  const y = d3.scaleLinear().domain([lo, hi]).nice(narrow ? 4 : 6);
  const yt = y.ticks(narrow ? 4 : 6);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const m = { t: 10, r: 8, b: 24, l: Math.ceil(measure(svg, yt.map(cfg.yFmt))) + 10 };
  const x = d3.scaleBand().domain(cats).range([m.l, W - m.r]).paddingInner(0.25);
  y.range([H - m.b, m.t]);
  svg.selectAll('line.gr').data(yt).join('line').attr('class', 'gr').attr('x1', m.l).attr('x2', W - m.r).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
  svg.selectAll('text.yl').data(yt).join('text').attr('class', 'tick').attr('x', m.l - 6).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end').text(cfg.yFmt);
  svg.selectAll('rect.sg').data(segs).join('rect').attr('class', 'sg').attr('x', (d) => x(d.c)).attr('width', x.bandwidth()).attr('y', (d) => y(Math.max(d.y0, d.y1))).attr('height', (d) => Math.abs(y(d.y0) - y(d.y1))).style('fill', (d) => cfg.colors[d.i]);
  svg.append('line').attr('class', 'zero').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(0)).attr('y2', y(0));
  const tot = rows.filter((r) => N(r[cfg.total]) != null);
  svg.selectAll('circle.tot').data(tot).join('circle').attr('class', 'tot').attr('r', narrow ? 2.6 : 3.4).attr('cx', (r) => x(r.quarter) + x.bandwidth() / 2).attr('cy', (r) => y(N(r[cfg.total]))).style('fill', 'var(--color-fg, #1a1a1a)').style('stroke', 'var(--color-bg, #fff)').style('stroke-width', 1);
  const q1 = cats.filter((c) => /Q1$/.test(c)), k = Math.ceil(q1.length / (narrow ? 4 : 7)) || 1;
  const mid = (c) => x(c) + x.bandwidth() / 2, lastC = cats[cats.length - 1];
  timeAxis(svg, { ticks: q1.filter((c, i) => i % k === 0).map((c) => ({ x: mid(c), label: c.slice(0, 4) })), lastX: mid(lastC), lastLabel: fPeriod(lastC), y0: H - m.b, H, W, left: m.l, right: W - m.r });
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  svg.append('g').selectAll('rect').data(rows).join('rect').attr('x', (r) => x(r.quarter)).attr('width', x.bandwidth()).attr('y', m.t).attr('height', Math.max(0, H - m.t - m.b)).attr('fill', 'transparent')
    .on('pointerenter', (ev, r) => {
      tip.replaceChildren(mk('b', null, fPeriod(r.quarter) + ', GDP ' + (N(r[cfg.total]) != null ? cfg.valFmt(N(r[cfg.total])) : 'n/a')));
      cfg.keys.forEach((kk, i) => { const v = N(r[kk]); if (v == null) return; const row = mk('div'); const sw = mk('span', null, '■ '); sw.style.color = cfg.colors[i]; row.append(sw, document.createTextNode(cfg.names[i] + ' ' + cfg.valFmt(v))); tip.append(row); });
      tip.hidden = false;
      const cx = x(r.quarter), tw = tip.offsetWidth;
      tip.style.left = Math.max(0, cx + tw + 20 > W ? cx - tw - 6 : cx + x.bandwidth() + 6) + 'px'; tip.style.top = m.t + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; });
}
const hhRows = (from) => [...dash.data('households_quarterly').data].filter((r) => r.quarter >= from).sort((a, b) => (a.quarter < b.quarter ? -1 : 1));
const qBars = (el, colES, colEA) => {
  if (hold(el, dash.data('households_quarterly').status, 'This chart')) return;
  const C = COL();
  const rows = hhRows('2022-Q1').filter((r) => N(r[colES]) != null || N(r[colEA]) != null);
  groupedBars(el, { cats: rows.map((r) => r.quarter), series: [{ name: 'Greece', color: C[0], vals: rows.map((r) => N(r[colES])) }, { name: 'Euro area', color: C[4 % C.length], vals: rows.map((r) => N(r[colEA])) }], yFmt: (v) => d3.format('+.1f')(v) + '%', catFmt: (c) => c.slice(0, 4), catTip: (c) => c.replace('-', ' '), h: 220 });
};
dash.draw('gr-ch-cons', (el) => qBars(el, 'cons_qq_EL', 'cons_qq_EA'));
dash.draw('gr-ch-rhdi', (el) => qBars(el, 'rhdi_qq_EL', 'rhdi_qq_EA'));
dash.draw('gr-ch-contrib', (el) => {
  if (hold(el, dash.data('contrib_quarterly').status, 'This chart')) return;
  const C = COL();
  const rows = [...dash.data('contrib_quarterly').data].filter((r) => r.quarter >= '2022-Q1').sort((a, b) => (a.quarter < b.quarter ? -1 : 1));
  contribBars(el, { rows, total: 'gdp', keys: ['households', 'government', 'investment', 'inventories', 'net_exports'], names: ['Households', 'Government', 'Fixed investment', 'Inventories', 'Net exports'], colors: [C[0], C[1 % C.length], C[2 % C.length], 'var(--cds-chart-muted, #9a9a9a)', C[3 % C.length]], yFmt: (v) => d3.format('+.1f')(v), valFmt: (v) => d3.format('+.2f')(v) + ' pp', h: 280 });
});
const moved = (v, unit = '%') => (v === 0 ? 'was flat' : (v > 0 ? 'rose ' : 'fell ') + d3.format('.1f')(Math.abs(v)) + unit);
const lastWith = (rows, col) => { const ok = rows.filter((r) => N(r[col]) != null); return ok[ok.length - 1] || null; };
const yearBefore = (rows, r, col) => { if (!r) return null; const q = (+r.quarter.slice(0, 4) - 1) + r.quarter.slice(4); const b = rows.find((x) => x.quarter === q); return b && N(b[col]) != null ? N(b[col]) : null; };
dash.draw('gr-hh-sum', (el) => {
  if (dash.data('households_quarterly').status !== 'ok') return;
  const rows = hhRows('2000-Q1'), pc = (v) => d3.format('+.1f')(v) + '%';
  const c = lastWith(rows, 'cons_qq_EL'), i = lastWith(rows, 'rhdi_qq_EL'), s = lastWith(rows, 'saving_EL');
  const parts = [];
  if (c) parts.push('Household spending ' + moved(N(c.cons_qq_EL)) + ' on the quarter in ' + fPeriod(c.quarter) + (N(c.cons_qq_EA) != null ? ', against ' + pc(N(c.cons_qq_EA)) + ' in the euro area.' : '.'));
  if (i) parts.push('Real disposable income per head ' + moved(N(i.rhdi_qq_EL)) + ' on the quarter in ' + fPeriod(i.quarter) + (N(i.rhdi_yy_EL) != null ? ' and ' + pc(N(i.rhdi_yy_EL)) + ' on a year earlier.' : '.'));
  if (s) { const b = yearBefore(rows, s, 'saving_EL'); parts.push('The saving rate was ' + d3.format('.1f')(N(s.saving_EL)) + '% of disposable income' + (b != null ? ', against ' + d3.format('.1f')(b) + '% a year earlier.' : '.')); }
  el.textContent = parts.join(' ');
});
dash.draw('gr-contrib-sum', (el) => {
  if (dash.data('contrib_quarterly').status !== 'ok') return;
  const rows = [...dash.data('contrib_quarterly').data].sort((a, b) => (a.quarter < b.quarter ? -1 : 1));
  const r = rows[rows.length - 1]; if (!r) return;
  const pp = (v) => d3.format('+.2f')(N(v)) + 'pp';
  el.textContent = 'In ' + fPeriod(r.quarter) + ' GDP ' + moved(N(r.gdp)) + ' on the quarter. Households added ' + pp(r.households) + ', government ' + pp(r.government) + ', fixed investment ' + pp(r.investment) + ', inventories ' + pp(r.inventories) + ' and net exports ' + pp(r.net_exports) + '.';
});
dash.draw('gr-jobs-sum', (el) => {
  if (dash.data('households_quarterly').status !== 'ok') return;
  const rows = hhRows('2000-Q1'), pc = (v) => d3.format('+.1f')(v) + '%';
  const e = lastWith(rows, 'emp_yy_EL'), h = lastWith(rows, 'hpi_yy_EL');
  const parts = [];
  if (e) parts.push('Employment ' + moved(N(e.emp_yy_EL)) + ' on a year earlier in ' + fPeriod(e.quarter) + (N(e.emp_qq_EL) != null ? ' (' + pc(N(e.emp_qq_EL)) + ' on the quarter)' : '') + (N(e.emp_yy_EA) != null ? ', against ' + pc(N(e.emp_yy_EA)) + ' in the euro area.' : '.'));
  if (h) parts.push('House prices ' + moved(N(h.hpi_yy_EL)) + ' on a year earlier in ' + fPeriod(h.quarter) + (N(h.hpi_yy_EA) != null ? ', against ' + pc(N(h.hpi_yy_EA)) + ' in the euro area.' : '.'));
  el.textContent = parts.join(' ');
});

// ---------- legends, tabs, printing ----------
// ---------- politics: government, parliament, projection, parties ----------
const EXTRA = {
  minling: { abbr: 'Min./Aut.', name: 'Linguistic minorities and autonomies', color: '#7a8b99' },
  misto: { abbr: 'Mixed', name: 'Mixed group', color: '#b5b5b5' },
  _abroad: { abbr: 'Abroad', name: 'Elected abroad, not projected', color: '#dedede' },
  _life: { abbr: 'For life', name: 'Senators for life', color: '#8f8f8f' },
};
const COAL = { cdx: 'Centre-right', csx: 'Centre-left', none: 'Outside both coalitions' };
const partyMap = () => Object.fromEntries((dash.data('parties').status === 'ok' ? dash.data('parties').data : []).map((p) => [p.id, p]));
const who = (id, pm) => pm[id] || EXTRA[id] || { abbr: id, name: id, color: '#999' };
const imgOk = (u) => typeof u === 'string' && (/^data:image\/(png|jpe?g|webp|gif);base64,/.test(u) || /^\/_blob\/[0-9a-f]+$/.test(u));
// lists inside a JSON row arrive as JSON text in the dashboard and as arrays in the PC page
const asList = (v) => { if (Array.isArray(v)) return v; if (typeof v === 'string' && v.trim().startsWith('[')) { try { const x = JSON.parse(v); return Array.isArray(x) ? x : []; } catch (e) { return []; } } return []; };
const textOn = (hex) => { const m = /^#?([0-9a-f]{6})$/i.exec(hex || ''); if (!m) return '#fff'; const v = parseInt(m[1], 16); const l = (0.299 * (v >> 16) + 0.587 * ((v >> 8) & 255) + 0.114 * (v & 255)) / 255; return l > 0.6 ? '#1a1a1a' : '#fff'; };
const initials = (name) => String(name).split(/\s+and\s+|\s+/).filter((w) => /^[A-Z]/.test(w)).slice(0, 2).map((w) => w[0]).join('');
// a round picture of a person, or their initials in the party colour when no picture was supplied
function face(url, name, color, cls) {
  if (imgOk(url)) { const i = document.createElement('img'); i.src = url; i.alt = name; i.className = cls; return i; }
  const s = mk('span', cls + ' it-ini', initials(name)); s.style.background = color; s.style.color = textOn(color); s.setAttribute('aria-hidden', 'true'); return s;
}
function badge(p) {
  if (imgOk(p.logo)) { const i = document.createElement('img'); i.src = p.logo; i.alt = p.abbr + ' logo'; i.className = 'it-logo'; return i; }
  const s = mk('span', 'it-logo it-abbr', p.abbr); s.style.background = p.color; s.style.color = textOn(p.color); return s;
}

// seats each list would win on the latest poll average under the Stabilicum
dash.calc('seatproj', {
  title: 'Projected seats under the Stabilicum',
  description: 'Seats per list on the latest poll average: 3% list and 10% coalition thresholds, the best list under 3% in each coalition rescued if at least 1%, a 70-deputy and 35-senator bonus for the leading coalition at 42% or more, capped at 220 and 113, all allocated nationally by largest remainders.',
  inputs: ['poll_latest', 'parties', 'electoral_rules'],
  fn: (poll, parties, rules) => {
    const coalOf = Object.fromEntries(parties.map((p) => [p.id, p.coalition]));
    const lr = (total, votes) => {
      const keys = Object.keys(votes), sum = keys.reduce((s, k) => s + votes[k], 0);
      const q = Object.fromEntries(keys.map((k) => [k, (votes[k] * total) / sum]));
      const seats = Object.fromEntries(keys.map((k) => [k, Math.floor(q[k])]));
      let left = total - keys.reduce((s, k) => s + seats[k], 0);
      for (const k of keys.slice().sort((a, b) => (q[b] - seats[b]) - (q[a] - seats[a]))) { if (left <= 0) break; seats[k] += 1; left -= 1; }
      return seats;
    };
    const out = [];
    for (const r of rules) {
      const lists = poll.map((p, i) => ({ id: p.party_id, v: +p.share, c: coalOf[p.party_id] && coalOf[p.party_id] !== 'none' ? coalOf[p.party_id] : null, i }));
      const coal = {};
      for (const l of lists) if (l.c) (coal[l.c] = coal[l.c] || []).push(l);
      const ctot = Object.fromEntries(Object.entries(coal).map(([c, m]) => [c, m.reduce((s, l) => s + l.v, 0)]));
      const qual = {};
      for (const [c, m] of Object.entries(coal)) {
        if (ctot[c] < +r.coalition_threshold) continue;
        const q = {};
        for (const l of m) if (l.v >= +r.list_threshold) q[l.id] = l.v;
        const below = m.filter((l) => l.v < +r.list_threshold && l.v >= +r.rescue_min).sort((a, b) => b.v - a.v || a.i - b.i);
        if (below.length) q[below[0].id] = below[0].v;
        if (Object.keys(q).length) qual[c] = q;
      }
      for (const l of lists) if (!l.c && l.v >= +r.list_threshold) qual[l.id] = { [l.id]: l.v };
      const all = { ...ctot };
      for (const l of lists) if (!l.c) all[l.id] = l.v;
      const lead = Object.keys(all).sort((a, b) => all[b] - all[a])[0];
      const win = all[lead] >= +r.bonus_threshold && qual[lead] ? lead : null;
      const dom = +r.seats_total - +r.abroad;
      const block = Object.fromEntries(Object.entries(qual).map(([k, q]) => [k, Object.values(q).reduce((s, v) => s + v, 0)]));
      const seats = lr(dom - (win ? +r.bonus : 0), block);
      if (win) {
        seats[win] += +r.bonus;
        if (seats[win] > +r.cap) {
          const extra = seats[win] - +r.cap; seats[win] = +r.cap;
          const others = { ...block }; delete others[win];
          const add = lr(extra, others);
          for (const k in add) seats[k] += add[k];
        }
      }
      for (const [k, q] of Object.entries(qual)) { const s = lr(seats[k], q); for (const id in s) out.push({ chamber: r.chamber, id, seats: s[id], block: k, lead: null, lead_share: null }); }
      out.push({ chamber: r.chamber, id: '_abroad', seats: +r.abroad, block: '', lead: null, lead_share: null });
      if (+r.life) out.push({ chamber: r.chamber, id: '_life', seats: +r.life, block: '', lead: null, lead_share: null });
      out.push({ chamber: r.chamber, id: '_summary', seats: win ? seats[win] : 0, block: win || '', lead, lead_share: Math.round(all[lead] * 10) / 10 });
    }
    return out;
  },
});

// seats held by the governing groups in each chamber today
dash.calc('govseats', {
  title: 'Government seats today',
  description: 'Sum of the seats of the groups marked as governing (Fratelli d\'Italia, Lega, Forza Italia, Noi Moderati) and of all seats, per chamber.',
  inputs: ['parliament'],
  fn: (parliament) => ['Chamber', 'Senate'].map((chamber) => {
    const rows = parliament.filter((r) => r.chamber === chamber);
    return { chamber, gov: rows.filter((r) => r.side === 'gov').reduce((s, r) => s + +r.seats, 0), total: rows.reduce((s, r) => s + +r.seats, 0) };
  }),
});

// rows of seats left to right for a hemicycle chart
function hemiRows(chamber, mode, pm) {
  if (mode === 'now') {
    return dash.data('parliament').data.filter((r) => r.chamber === chamber).sort((a, b) => a.order - b.order)
      .map((r) => ({ id: r.party_id, label: r.group, seats: +r.seats }));
  }
  const rows = dash.data('seatproj').data.filter((r) => r.chamber === chamber && r.id !== '_summary' && r.seats > 0);
  const order = ['avs', 'm5s', 'pd', 'pe', 'iv', 'az', '_abroad', '_life', 'scn', 'nm', 'fi', 'fdi', 'lega', 'fn'];
  return rows.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id)).map((r) => ({ id: r.id, label: who(r.id, pm).name_it || who(r.id, pm).name, seats: +r.seats }));
}
function hemicycle(el, rows, pm) {
  el.replaceChildren();
  const n = rows.reduce((s, r) => s + r.seats, 0);
  if (!n) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const W = Math.max(260, Math.min(el.clientWidth || 420, 560));
  const nRows = Math.max(4, Math.round(Math.sqrt(n / 2.6)));
  const inner = 0.38, R = W / 2 - 6, H = R + 10;
  const radii = d3.range(nRows).map((i) => inner + ((1 - inner) * i) / (nRows - 1));
  const tot = d3.sum(radii);
  const counts = radii.map((r) => Math.floor((n * r) / tot));
  for (let left = n - d3.sum(counts), i = nRows - 1; left > 0; left -= 1, i = (i - 1 + nRows) % nRows) counts[i] += 1;
  const seats = [];
  radii.forEach((r, i) => { const c = counts[i]; for (let j = 0; j < c; j += 1) { const t = c === 1 ? Math.PI / 2 : Math.PI - (Math.PI * j) / (c - 1); seats.push({ t, r }); } });
  seats.sort((a, b) => b.t - a.t || a.r - b.r);
  const gap = ((1 - inner) * R) / (nRows - 1);
  const dot = Math.max(1.6, Math.min(gap * 0.4, d3.min(radii.map((r, i) => (Math.PI * r * R) / Math.max(1, counts[i] - 1))) * 0.42));
  const fill = [];
  for (const row of rows) for (let s = 0; s < row.seats; s += 1) fill.push(row);
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('viewBox', `0 0 ${W} ${H}`);
  const cx = W / 2, cy = H - 4;
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  svg.selectAll('circle').data(seats).join('circle')
    .attr('cx', (d) => cx + R * d.r * Math.cos(d.t)).attr('cy', (d) => cy - R * d.r * Math.sin(d.t)).attr('r', dot)
    .attr('fill', (d, i) => who(fill[i].id, pm).color)
    .each(function (d, i) { this.__row = fill[i]; })
    .on('pointerenter', function (ev) {
      const row = this.__row;
      tip.replaceChildren(mk('b', null, row.label), mk('div', null, row.seats + ' seats'));
      tip.hidden = false;
      const [mx, my] = d3.pointer(ev, el);
      tip.style.left = Math.max(0, Math.min(mx + 10, W - tip.offsetWidth)) + 'px'; tip.style.top = Math.max(0, my - 40) + 'px';
    })
    .on('pointerleave', () => { tip.hidden = true; });
  svg.append('line').attr('class', 'ref').attr('x1', cx).attr('x2', cx).attr('y1', cy - R - 2).attr('y2', cy - R * inner + 6);
  svg.append('text').attr('class', 'hemi-n').attr('x', cx).attr('y', cy - 8).attr('text-anchor', 'middle').text(n);
  const leg = mk('div', 'it-hleg');
  for (const row of rows) {
    const w = who(row.id, pm);
    const s = mk('span'); const sw = mk('i'); sw.style.background = w.color;
    s.append(sw, document.createTextNode((w.abbr || row.label) + ' ' + row.seats)); s.title = row.label;
    leg.append(s);
  }
  el.append(leg);
}
dash.draw('hemi', (el) => {
  const mode = el.dataset.mode, chamber = el.dataset.chamber;
  const st = mode === 'now' ? status(['parliament', 'parties']) : status(['seatproj', 'parties']);
  if (hold(el, st, 'This chart')) return;
  hemicycle(el, hemiRows(chamber, mode, partyMap()), partyMap());
});
// one line under each hemicycle with the count that matters
dash.draw('hemi-sum', (el) => {
  const mode = el.dataset.mode, chamber = el.dataset.chamber;
  if (hold(el, mode === 'now' ? status(['govseats', 'electoral_rules']) : status(['seatproj', 'electoral_rules']), '')) return;
  const rules = dash.data('electoral_rules').status === 'ok' ? dash.data('electoral_rules').data.find((r) => r.chamber === chamber) : null;
  const majority = rules ? Math.floor((+rules.seats_total + +rules.life) / 2) + 1 : null;
  const parts = [];
  if (mode === 'now') {
    const g = dash.data('govseats').data.find((r) => r.chamber === chamber);
    if (!g) { el.textContent = '—'; return; }
    parts.push(mk('span', null, 'Government groups hold '), markEl('b', null, String(g.gov), 'govseats', 'gov', 'chamber=' + chamber),
      mk('span', null, ' of '), markEl('span', null, String(g.total), 'govseats', 'total', 'chamber=' + chamber), mk('span', null, ' seats'));
    if (majority) parts.push(mk('span', null, ', and ' + majority + ' is a majority.'));
    else parts.push(mk('span', null, '.'));
  } else {
    const s = dash.data('seatproj').data.find((r) => r.chamber === chamber && r.id === '_summary');
    if (!s) { el.textContent = '—'; return; }
    const name = COAL[s.lead] || (who(s.lead, partyMap()).name_it || s.lead);
    if (s.block) {
      parts.push(mk('span', null, name + ' leads with ' + s.lead_share + '% and takes the bonus, for '),
        markEl('b', null, String(s.seats), 'seatproj', 'seats', 'chamber=' + chamber + '&id=_summary'), mk('span', null, ' seats'));
      if (majority) parts.push(mk('span', null, ' against ' + majority + ' needed for a majority.'));
    } else {
      parts.push(mk('span', null, 'No coalition reaches 42%, so seats are shared proportionally. ' + name + ' leads with ' + s.lead_share + '%.'));
    }
  }
  el.replaceChildren(...parts);
});

dash.draw('pm-card', (el) => {
  if (hold(el, status(['government', 'parties']), 'The government card')) return;
  const pm = partyMap();
  const rows = dash.data('government').data;
  const p = rows.find((r) => r.role === 'Prime Minister');
  if (!p) { el.replaceChildren(mk('p', 'it-fail', 'No data yet.')); return; }
  const party = who(p.party_id, pm);
  const card = mk('div', 'it-pm');
  card.append(face(party.photo, p.name, party.color, 'it-face lg'));
  const body = mk('div');
  body.append(mk('p', 'lb', p.role), mk('p', 'it-pm-name', p.name),
    mk('p', 'muted', (party.name_it ? party.name_it + ' · ' : '') + 'in office since ' + fDay(pD(p.since))));
  if (p.note) body.append(mk('p', 'muted', p.note));
  const deps = rows.filter((r) => r.role !== 'Prime Minister');
  if (deps.length) body.append(mk('p', 'muted', deps.map((d) => d.role + ' ' + d.name + (who(d.party_id, pm).abbr ? ' (' + who(d.party_id, pm).abbr + ')' : '')).join(' · ')));
  card.append(body);
  el.replaceChildren(card);
});

dash.draw('party-cards', (el) => {
  if (hold(el, status(['parties', 'parliament', 'poll_latest']), 'The party list')) return;
  const parties = dash.data('parties').data;
  const parl = dash.data('parliament').data;
  const poll = Object.fromEntries(dash.data('poll_latest').data.map((r) => [r.party_id, r]));
  const rank = { cdx: 0, csx: 1, none: 2 };
  const list = parties.slice().sort((a, b) => (rank[a.coalition] - rank[b.coalition]) || ((poll[b.id] ? +poll[b.id].share : 0) - (poll[a.id] ? +poll[a.id].share : 0)));
  const cards = list.map((p) => {
    const c = mk('article', 'it-party');
    c.style.borderTopColor = p.color;
    const head = mk('div', 'it-party-h');
    const names = mk('div');
    names.append(mk('h3', null, p.name_it), mk('p', 'muted', p.name_en + (p.tag ? ' · ' + p.tag : '')));
    head.append(badge(p), names);
    const lead = mk('div', 'it-party-l');
    const lt = mk('div'); lt.append(mk('p', 'it-party-ln', p.leader), mk('p', 'muted', p.leader_role));
    lead.append(face(p.photo, p.leader, p.color, 'it-face'), lt);
    const meta = mk('p', 'it-party-m');
    const chip = mk('span', 'it-chip', COAL[p.coalition] || p.coalition);
    meta.append(chip);
    if (p.eu_group) meta.append(mk('span', 'muted', 'EU: ' + p.eu_group));
    if (poll[p.id]) { const s = mk('span'); s.append(document.createTextNode('Poll '), markEl('b', null, d3.format('.1f')(+poll[p.id].share), 'poll_latest', 'share', 'party_id=' + p.id), document.createTextNode('%')); meta.append(s); }
    for (const ch of ['Chamber', 'Senate']) {
      const g = parl.find((r) => r.chamber === ch && r.party_id === p.id);
      if (g) { const s = mk('span'); s.append(document.createTextNode(ch + ' '), markEl('b', null, String(g.seats), 'parliament', 'seats', 'chamber=' + ch + '&party_id=' + p.id)); meta.append(s); }
    }
    const ul = mk('ul', 'it-party-b');
    for (const b of asList(p.bullets).slice(0, 3)) ul.append(mk('li', null, String(b)));
    const src = mk('p', 'it-party-s');
    src.append(document.createTextNode('Reviewed ' + fDay(pD(p.reviewed)) + '. Sources: '));
    asList(p.sources).filter((s) => s && typeof s === 'object').forEach((s, i) => {
      const u = safeUrl(s.url);
      if (i) src.append(document.createTextNode(', '));
      if (u) { const a = mk('a', null, s.label); a.href = u; a.target = '_blank'; a.rel = 'noopener'; src.append(a); } else src.append(document.createTextNode(s.label));
    });
    c.append(head, lead, meta, ul, src);
    return c;
  });
  el.replaceChildren(...cards);
});
dash.draw('poll-src', (el) => {
  if (hold(el, dash.data('poll_latest').status, '')) return;
  const r = dash.data('poll_latest').data[0];
  if (!r) { el.textContent = '—'; return; }
  el.textContent = r.source;
});
dash.draw('parl-src', (el) => {
  if (hold(el, dash.data('parliament').status, '')) return;
  const d = dash.data('parliament').data;
  const asOf = (ch) => d.filter((r) => r.chamber === ch).map((r) => r.as_of).sort().pop();
  el.textContent = 'Seat counts are from camera.it as of ' + fDay(pD(asOf('Chamber'))) + ' and senato.it as of ' + fDay(pD(asOf('Senate'))) + '.';
});

// ---------- nominal GDP in US dollars, Greece and peers ----------
const gdpYear = (rows) => { const ys = [...new Set(rows.map((r) => +r.year))].sort((a, b) => a - b); const cap = new Date().getFullYear() - 1; return ys.filter((y) => y <= cap).pop() || ys[ys.length - 1]; };
dash.draw('gdpusd-year', (el) => { if (hold(el, dash.data('gdp_usd').status, '')) return; el.textContent = String(gdpYear(dash.data('gdp_usd').data)); });
dash.draw('ch-gdpusd', (el) => {
  if (hold(el, dash.data('gdp_usd').status, 'This chart')) return;
  const all = dash.data('gdp_usd').data;
  const yr = gdpYear(all);
  const val = (iso, y) => { const r = all.find((q) => q.iso === iso && +q.year === y); return r ? N(r.gdp_usd_bn) : null; };
  const rows = all.filter((r) => +r.year === yr && r.iso !== 'USA' && N(r.gdp_usd_bn) != null).sort((a, b) => N(b.gdp_usd_bn) - N(a.gdp_usd_bn));
  el.replaceChildren();
  if (!rows.length) { el.append(mk('p', 'it-fail', 'No data yet.')); return; }
  const W = Math.max(280, el.clientWidth || 600), bh = 22, gap = 6, H = rows.length * (bh + gap) + 6;
  const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', el.getAttribute('aria-label') || 'Chart');
  const fv = (v) => '$' + d3.format(',.0f')(v) + 'bn';
  const l = Math.ceil(measure(svg, rows.map((q) => q.country))) + 12, r = Math.ceil(measure(svg, rows.map((q) => fv(N(q.gdp_usd_bn))))) + 14;
  const x = d3.scaleLinear().domain([0, d3.max(rows, (q) => N(q.gdp_usd_bn))]).range([l, W - r]);
  const C = COL();
  const tip = mk('div', 'it-tip'); tip.hidden = true; el.append(tip);
  rows.forEach((q, i) => {
    const y0 = 3 + i * (bh + gap), v = N(q.gdp_usd_bn), it = q.iso === 'GRC';
    svg.append('text').attr('class', 'tick' + (it ? ' latest' : '')).attr('x', l - 8).attr('y', y0 + bh / 2).attr('dy', '0.32em').attr('text-anchor', 'end').text(q.country);
    const bar = svg.append('rect').attr('x', l).attr('y', y0).attr('width', Math.max(1, x(v) - l)).attr('height', bh).attr('rx', 2).attr('class', it ? 'own' : 'peer');
    if (it) bar.style('fill', C[0]);
    const t = svg.append('text').attr('class', 'end').attr('x', x(v) + 5).attr('y', y0 + bh / 2).attr('dy', '0.32em').text(fv(v));
    if (it) t.style('fill', C[0]);
    bar.on('pointerenter', () => {
      tip.replaceChildren(mk('b', null, q.country));
      for (const [y, lab] of [[yr - 1, String(yr - 1)], [yr, String(yr)], [yr + 1, (yr + 1) + ', IMF projection']]) { const vv = val(q.iso, y); if (vv != null) tip.append(mk('div', null, lab + ' ' + fv(vv))); }
      tip.hidden = false; tip.style.left = Math.max(0, Math.min(W - tip.offsetWidth, x(v) + 8)) + 'px'; tip.style.top = y0 + 'px';
    }).on('pointerleave', () => { tip.hidden = true; });
  });
});
// ---------- next scheduled Eurostat release under a chart heading ----------
dash.draw('next', (el) => {
  const d = dash.data('releases');
  const keys = el.dataset.key.split(','), today = todayStr();
  const r = d.status === 'ok' ? d.data.filter((x) => keys.includes(x.chart) && x.date >= today).sort((a, b) => (a.date < b.date ? -1 : 1))[0] : null;
  el.textContent = r ? 'Next Eurostat release ' + (r.date === today ? 'today' : fDay(pD(r.date))) : '';
  if (r) el.title = r.release;
});
// legend for party charts, in party colours
dash.draw('pleg', (el) => {
  el.replaceChildren(...el.dataset.cols.split(',').map((k) => { const s = mk('span'); const i = mk('i'); i.style.background = pcolor(k) || 'var(--cds-chart-muted)'; s.append(i, PARTY[k] || k); return s; }));
});
// party profiles, largest in the latest full month of polls first
dash.draw('gr-party-cards', (el) => {
  if (hold(el, dash.data('parties').status, 'The party list')) return;
  const r = dash.data('polls_monthly').status === 'ok' ? latestFullPoll() : null;
  const share = (k) => (r && N(r[k]) != null ? N(r[k]) : -1);
  const list = dash.data('parties').data.slice().sort((a, b) => share(b.id) - share(a.id));
  el.replaceChildren(...list.map((p) => {
    const c = mk('article', 'it-party');
    c.style.borderTopColor = p.color;
    const head = mk('div', 'it-party-h');
    const names = mk('div');
    names.append(mk('h3', null, p.name_gr), mk('p', 'muted', p.name_en + (p.tag ? ' · ' + p.tag : '')));
    head.append(badge(p), names);
    const lead = mk('div', 'it-party-l');
    const lt = mk('div'); lt.append(mk('p', 'it-party-ln', p.leader), mk('p', 'muted', p.leader_role));
    lead.append(face(p.photo, p.leader, p.color, 'it-face'), lt);
    const meta = mk('p', 'it-party-m');
    if (p.eu_group) meta.append(mk('span', 'muted', 'EU: ' + p.eu_group));
    if (share(p.id) >= 0) { const s = mk('span'); s.append(document.createTextNode('Polls ' + fMon(pM(r.month)) + ' '), markEl('b', null, d3.format('.1f')(share(p.id)), 'polls_monthly', p.id, 'month=' + r.month), document.createTextNode('%')); meta.append(s); }
    const ul = mk('ul', 'it-party-b');
    for (const b of asList(p.bullets).slice(0, 3)) ul.append(mk('li', null, String(b)));
    const src = mk('p', 'it-party-s');
    src.append(document.createTextNode('Reviewed ' + fDay(pD(p.reviewed)) + '. Sources: '));
    asList(p.sources).filter((s) => s && typeof s === 'object').forEach((s, i) => {
      const u = safeUrl(s.url);
      if (i) src.append(document.createTextNode(', '));
      if (u) { const a = mk('a', null, s.label); a.href = u; a.target = '_blank'; a.rel = 'noopener'; src.append(a); } else src.append(document.createTextNode(s.label));
    });
    c.append(head, lead, meta, ul, src);
    return c;
  }));
});
// ---------- Greek parliament, government and seat projection ----------
// parties without a profile card: a name and a neutral colour for the hemicycles
const GR_EXTRA = {
  IND: { abbr: 'Ind.', name: 'Independents', color: '#a3a3a3' }, NIKI: { abbr: 'NIKI', name: 'Niki', color: '#6f8fb3' },
  SE: { abbr: 'SE', name: 'Alliance of Greeks', color: '#4a4a4a' }, M25: { abbr: 'M25', name: 'MeRA25', color: '#d9704a' },
  DPK: { abbr: 'DPK', name: 'Movement for Democracy', color: '#3c5aa6' }, SP: { abbr: 'SP', name: 'Spartans', color: '#5b5b5b' },
};
const grMap = () => { const m = { ...GR_EXTRA }; for (const [k, p] of Object.entries(partyMap())) m[k] = { ...p, name: p.name_en }; return m; };
// seats each party would win on the latest full month of polls under Law 4654/2020: a 3% threshold, and a bonus for the
// first party of 20 seats at 25% plus one per further half point, up to 50 at 40%; the other seats are shared in
// proportion to the votes of the parties over the threshold, by largest remainder
dash.calc('gr-seatproj', {
  title: 'Projected seats on the latest poll average',
  description: 'Seats per party under the Greek electoral law (Law 4654/2020) applied to the latest full month of poll averages, taken as shares of the valid vote.',
  inputs: ['polls_monthly', 'electoral_rules'],
  fn: (polls, rules) => {
    const n = (v) => (v === null || v === undefined || v === '' ? null : +v);
    const R = rules[0];
    const full = polls.filter((r) => n(r.n_polls) >= MIN_POLLS);
    const r = full[full.length - 1];
    if (!r || !R) return [];
    const shares = Object.keys(r).filter((k) => k !== 'month' && k !== 'n_polls' && n(r[k]) != null).map((k) => ({ id: k, share: n(r[k]) }));
    shares.sort((a, b) => b.share - a.share);
    const lead = shares[0];
    const bonus = lead.share >= +R.bonus_from ? Math.min(+R.bonus_max, +R.bonus_base + Math.floor((lead.share - +R.bonus_from) / +R.bonus_step + 1e-9)) : 0;
    const inn = shares.filter((s) => s.share >= +R.threshold);
    const rest = +R.seats_total - bonus, tot = inn.reduce((s, x) => s + x.share, 0);
    for (const s of inn) { const q = (s.share / tot) * rest; s.seats = Math.floor(q); s.rem = q - s.seats; }
    let left = rest - inn.reduce((s, x) => s + x.seats, 0);
    for (const s of inn.slice().sort((a, b) => b.rem - a.rem)) { if (left <= 0) break; s.seats += 1; left -= 1; }
    lead.seats = (lead.seats || 0) + bonus;
    const out = shares.map((s) => ({ id: s.id, share: s.share, seats: s.seats || 0, month: r.month }));
    out.push({ id: '_summary', lead: lead.id, lead_share: lead.share, bonus, seats: lead.seats, majority: +R.majority, month: r.month,
      out: shares.filter((s) => s.share < +R.threshold && s.share >= 1).map((s) => s.id).join(',') });
    return out;
  },
});
dash.calc('gr-govseats', {
  title: 'Government seats today',
  description: 'Seats of the governing group and of all groups in the Hellenic Parliament.',
  inputs: ['parliament'],
  fn: (parl) => [{ gov: parl.filter((r) => r.side === 'gov').reduce((s, r) => s + +r.seats, 0), total: parl.reduce((s, r) => s + +r.seats, 0) }],
});
const GR_ORDER = ['KKE', 'NA', 'M25', 'PE', 'SYRIZA', 'ELAS', 'PASOK', 'ELPIDA', 'IND', 'DPK', 'NIKI', 'ND', 'EL', 'FL', 'SP', 'SE'];
dash.draw('gr-hemi', (el) => {
  const mode = el.dataset.mode;
  if (hold(el, mode === 'now' ? status(['parliament', 'parties']) : status(['gr-seatproj', 'parties']), 'This chart')) return;
  const pm = grMap();
  const rows = mode === 'now'
    ? dash.data('parliament').data.slice().sort((a, b) => a.order - b.order).map((r) => ({ id: r.party_id, label: r.group, seats: +r.seats }))
    : dash.data('gr-seatproj').data.filter((r) => r.id !== '_summary' && r.seats > 0).sort((a, b) => GR_ORDER.indexOf(a.id) - GR_ORDER.indexOf(b.id))
      .map((r) => ({ id: r.id, label: (pm[r.id] && pm[r.id].name) || r.id, seats: +r.seats }));
  hemicycle(el, rows, pm);
});
dash.draw('gr-hemi-sum', (el) => {
  const mode = el.dataset.mode;
  if (hold(el, mode === 'now' ? status(['gr-govseats', 'electoral_rules']) : status(['gr-seatproj', 'electoral_rules']), '')) return;
  const R = dash.data('electoral_rules').data[0];
  const pm = grMap();
  const parts = [];
  if (mode === 'now') {
    const g = dash.data('gr-govseats').data[0];
    parts.push(mk('span', null, 'New Democracy holds '), markEl('b', null, String(g.gov), 'gr-govseats', 'gov'), mk('span', null, ' of '),
      markEl('span', null, String(g.total), 'gr-govseats', 'total'), mk('span', null, ' sitting MPs, and ' + R.majority + ' is a majority.'));
  } else {
    const s = dash.data('gr-seatproj').data.find((r) => r.id === '_summary');
    if (!s) { el.textContent = 'No month with enough polls yet.'; return; }
    const name = (pm[s.lead] && pm[s.lead].name) || s.lead;
    if (s.bonus) parts.push(mk('span', null, name + ' leads with ' + d3.format('.1f')(s.lead_share) + '% and takes a bonus of ' + s.bonus + ' seats, for '),
      markEl('b', null, String(s.seats), 'gr-seatproj', 'seats', 'id=_summary'), mk('span', null, ' seats against ' + s.majority + ' needed for a majority.'));
    else parts.push(mk('span', null, name + ' leads with ' + d3.format('.1f')(s.lead_share) + '%, under the 25% needed for a bonus, so all seats are shared proportionally. ' + name + ' wins '),
      markEl('b', null, String(s.seats), 'gr-seatproj', 'seats', 'id=_summary'), mk('span', null, ' against ' + s.majority + ' needed for a majority.'));
    const out = (s.out || '').split(',').filter(Boolean).map((k) => (pm[k] && pm[k].name) || k);
    if (out.length) parts.push(mk('span', null, ' Below the 3% threshold: ' + out.join(', ') + '.'));
  }
  el.replaceChildren(...parts);
});
dash.draw('gr-pm-card', (el) => {
  if (hold(el, status(['government', 'parties']), 'The government card')) return;
  const pm = grMap();
  const rows = dash.data('government').data;
  const p = rows.find((r) => r.role === 'Prime Minister');
  if (!p) { el.replaceChildren(mk('p', 'it-fail', 'No data yet.')); return; }
  const party = pm[p.party_id] || { color: '#999' };
  const card = mk('div', 'it-pm');
  card.append(face(party.photo, p.name, party.color, 'it-face lg'));
  const body = mk('div');
  body.append(mk('p', 'lb', p.role), mk('p', 'it-pm-name', p.name), mk('p', 'muted', (party.name_gr ? party.name_gr + ' · ' : '') + 'in office since ' + fDay(pD(p.since))));
  if (p.note) body.append(mk('p', 'muted', p.note));
  for (const d of rows.filter((r) => r.role !== 'Prime Minister')) body.append(mk('p', 'muted', d.role + ' ' + d.name + (d.note ? '. ' + d.note : '')));
  const src = mk('p', 'it-party-s'); src.append(document.createTextNode('Sources: '));
  rows.forEach((r, i) => { const u = safeUrl(r.url); if (i) src.append(document.createTextNode(', ')); if (u) { const a2 = mk('a', null, r.source); a2.href = u; a2.target = '_blank'; a2.rel = 'noopener'; src.append(a2); } else src.append(document.createTextNode(r.source)); });
  body.append(src);
  card.append(body);
  el.replaceChildren(card);
});
dash.draw('gr-parl-src', (el) => {
  if (hold(el, dash.data('parliament').status, '')) return;
  const d = dash.data('parliament').data;
  el.textContent = 'Seat counts are from the Hellenic Parliament as of ' + fDay(pD(d.map((r) => r.as_of).sort().pop())) + '.';
});
dash.draw('gr-proj-month', (el) => {
  if (hold(el, dash.data('gr-seatproj').status, '')) return;
  const s = dash.data('gr-seatproj').data.find((r) => r.id === '_summary');
  el.textContent = s ? fMon(pM(s.month)) : '—';
});
function paintLegends() {
  const C = COL();
  for (const i of document.querySelectorAll('.it-leg i[data-c]')) i.style.background = C[(+i.dataset.c || 0) % C.length];
  for (const i of document.querySelectorAll('.it-leg i[data-block]')) i.style.background = BLOCK[i.dataset.block];
}
paintLegends();
dash.onData(paintLegends);

const tabs = [...document.querySelectorAll('.it-tabs [data-tab]')];
const secs = [...document.querySelectorAll('section[data-section]')];
let current = 'overview';
function show(id, link) {
  if (!secs.some((s) => s.id === id)) id = 'overview';
  current = id;
  for (const s of secs) s.hidden = s.id !== id;
  for (const b of tabs) { b.setAttribute('aria-selected', String(b.dataset.tab === id)); b.tabIndex = b.dataset.tab === id ? 0 : -1; }
  if (link) dash.setLink(id);
}
for (const b of tabs) {
  b.addEventListener('click', () => show(b.dataset.tab, true));
  b.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const i = tabs.indexOf(b), j = (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    show(tabs[j].dataset.tab, true); tabs[j].focus();
  });
}
show((location.hash || '').slice(1) || 'overview', false);
window.addEventListener('hashchange', () => show((location.hash || '').slice(1), false));
window.addEventListener('beforeprint', () => { for (const s of secs) s.hidden = false; });
window.addEventListener('afterprint', () => show(current, false));
}
