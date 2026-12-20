'use strict';
// Small chart helpers with no dependencies. Every chart shows its values on hover and keyboard focus.

const $ = id => document.getElementById(id);
const number = v => v == null ? '–' : Math.round(v).toLocaleString('en-US');
const money = v => v == null ? '–' : '$' + number(v);
const compact = v => v == null ? '–' : (v < 10000 ? number(v)
  : v.toLocaleString('en-US', { notation: 'compact', maximumSignificantDigits: 3 }));
const compactMoney = v => v == null ? '–' : '$' + compact(v);
const percent = v => (v > 0 && v < 0.01 ? '<1' : Math.round(v * 100)) + '%';

// Text always goes in as text, never as HTML: place names come from the dataset
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// columns: [heading, row => text or node, isText]
function table(columns, rows) {
  const cell = (tag, content, isText) => {
    const node = el(tag, {}, content);
    if (isText) node.className = 'text';
    if (tag === 'th') node.scope = 'col';
    return node;
  };
  return el('table', {},
    el('thead', {}, el('tr', {}, ...columns.map(([heading, , isText]) => cell('th', heading, isText)))),
    el('tbody', {}, ...rows.map(row => el('tr', {}, ...columns.map(([, get, isText]) => cell('td', get(row), isText))))));
}

// ---------- tooltip ----------

function showTip(x, y, value, lines) {
  const tip = $('tip');
  tip.replaceChildren(el('b', {}, value), ...lines.map(line => el('div', {}, line)));
  tip.hidden = false;
  const box = tip.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - box.width - 8)) + 'px';
  tip.style.top = (y + 18 + box.height > innerHeight ? y - box.height - 10 : y + 18) + 'px';
}

function hideTip() {
  $('tip').hidden = true;
}

function withTip(node, value, lines) {
  if (node.tagName !== 'BUTTON') {
    node.setAttribute('tabindex', '0');
    node.setAttribute('role', 'img');
  }
  node.setAttribute('aria-label', [lines[0], value, ...lines.slice(1)].join(', '));
  node.addEventListener('pointermove', e => showTip(e.clientX, e.clientY, value, lines));
  node.addEventListener('pointerleave', hideTip);
  node.addEventListener('focus', () => {
    if (!node.matches(':focus-visible')) return;
    const box = node.getBoundingClientRect();
    showTip(box.left + box.width / 2, box.bottom - 12, value, lines);
  });
  node.addEventListener('blur', hideTip);
  return node;
}

// ---------- bars ----------

// items: [{ name, value, label, full, tip, state: 'picked' | 'dim' }]
function barChart(items) {
  const max = Math.max(...items.map(i => i.value));
  return items.map(item => {
    const fill = el('div', { className: 'bar-fill' });
    fill.style.setProperty('--share', item.value / max);
    const row = el('div', { className: 'bar ' + (item.state || '') }, el('span', {}, item.name),
      el('div', { className: 'bar-area' }, fill, el('span', { className: 'bar-value' }, item.label)));
    return withTip(row, item.full, [item.name, ...(item.tip || [])]);
  });
}

// items: [{ name, value }], shown as shares of the total
function columnChart(items) {
  const max = Math.max(...items.map(i => i.value));
  const total = items.reduce((sum, i) => sum + i.value, 0);
  return [
    el('div', { className: 'columns' }, ...items.map(item => {
      const fill = el('div', { className: 'column-fill' });
      fill.style.setProperty('--share', item.value / max);
      return withTip(el('div', { className: 'column' }, el('span', {}, percent(item.value / total)), fill),
        number(item.value) + ' listings', [item.name, percent(item.value / total) + ' of listings']);
    })),
    el('div', { className: 'column-names' }, ...items.map(item =>
      // Let a range such as $100K-$250K break after the dash
      el('span', {}, item.name.replace('-', '-\u200b')))),
  ];
}

// ---------- donut ----------

// items: [{ name, value, color }]
function donutChart(items, { center, caption, unit }) {
  items = items.filter(i => i.value > 0);
  const total = items.reduce((sum, i) => sum + i.value, 0);
  const point = (radius, angle) => `${100 + radius * Math.sin(angle)} ${100 - radius * Math.cos(angle)}`;
  let angle = 0;
  const arcs = items.map(item => {
    // A full ring cannot be drawn as a single arc, so stop just short of it
    const sweep = Math.min(item.value / total * 2 * Math.PI, 2 * Math.PI - 0.0001);
    const end = angle + sweep;
    const large = sweep > Math.PI ? 1 : 0;
    const path = svg('path', {
      d: `M${point(96, angle)} A96 96 0 ${large} 1 ${point(96, end)} L${point(64, end)} A64 64 0 ${large} 0 ${point(64, angle)} Z`,
      fill: item.color, stroke: 'var(--surface)', 'stroke-width': items.length > 1 ? 2 : 0,
    });
    angle = end;
    return withTip(path, `${number(item.value)} ${unit}`, [item.name, percent(item.value / total) + ' of the total']);
  });
  return el('div', { className: 'donut' },
    svg('svg', { viewBox: '0 0 200 200' }, ...arcs,
      svg('text', { x: 100, y: 102, class: 'donut-value' }, center),
      svg('text', { x: 100, y: 122, class: 'donut-label' }, caption)),
    el('ul', { className: 'donut-legend' }, ...items.map(item => {
      const key = el('i');
      key.style.background = item.color;
      return el('li', {}, el('span', {}, key, item.name), el('b', {}, percent(item.value / total)));
    })));
}

// ---------- line ----------

function niceTicks(min, max, count) {
  const rough = (max - min || 1) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map(m => m * power).find(s => s >= rough);
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-6; v += step) ticks.push(v);
  return ticks;
}

/* points: [{ x, y, low, high }] sorted by x; low and high draw a shaded band.
   options: formatX, formatY, tip(point) => [value, ...lines], mark (an x to highlight), zero, label */
function lineChart(container, points, options) {
  const width = container.clientWidth;
  if (!width || points.length < 2) return;
  const height = 250, left = 52, right = 16, top = 14, bottom = 28;
  const lows = points.map(p => p.low ?? p.y), highs = points.map(p => p.high ?? p.y);
  const max = Math.max(...highs), min = options.zero ? 0 : Math.min(...lows);
  const yTicks = niceTicks(min, max, 4);
  const y0 = Math.min(min, yTicks[0]), y1 = Math.max(max, yTicks.at(-1));
  const x0 = points[0].x, x1 = points.at(-1).x;
  const sx = x => left + (x - x0) / (x1 - x0) * (width - left - right);
  const sy = y => height - bottom - (y - y0) / (y1 - y0) * (height - top - bottom);
  const path = (get, list = points) => list.map(p => `${sx(p.x).toFixed(1)} ${sy(get(p)).toFixed(1)}`).join('L');

  const chart = svg('svg', { viewBox: `0 0 ${width} ${height}`, height, role: 'img', tabindex: 0, 'aria-label': options.label });
  for (const tick of yTicks) {
    chart.append(svg('line', { x1: left, x2: width - right, y1: sy(tick), y2: sy(tick), stroke: 'var(--line)' }),
      svg('text', { x: left - 8, y: sy(tick) + 4, 'text-anchor': 'end' }, options.formatY(tick)));
  }
  for (const tick of niceTicks(x0, x1, width < 420 ? 3 : 5)) {
    chart.append(svg('text', { x: sx(tick), y: height - 8, 'text-anchor': 'middle' }, options.formatX(tick)));
  }
  const banded = points[0].low != null;
  // Only shade down to the axis when the axis starts at zero
  if (banded || options.zero) chart.append(svg('path', {
    d: banded ? `M${path(p => p.high)}L${path(p => p.low, [...points].reverse())}Z`
      : `M${path(p => p.y)}L${sx(x1)} ${sy(y0)}L${sx(x0)} ${sy(y0)}Z`,
    fill: 'var(--series)', opacity: banded ? 0.18 : 0.1,
  }));
  chart.append(svg('path', { d: 'M' + path(p => p.y), fill: 'none', stroke: 'var(--series)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
  if (options.mark) {
    chart.append(svg('circle', { cx: sx(options.mark.x), cy: sy(options.mark.y), r: 6, fill: 'var(--accent)', stroke: 'var(--surface)', 'stroke-width': 2 }));
  }

  const hair = svg('line', { y1: top, y2: height - bottom, stroke: 'var(--axis)', visibility: 'hidden' });
  const dot = svg('circle', { r: 5, fill: 'var(--series)', stroke: 'var(--surface)', 'stroke-width': 2, visibility: 'hidden' });
  chart.append(hair, dot);
  let current = points.length - 1;
  const select = (index, clientY) => {
    current = Math.max(0, Math.min(points.length - 1, index));
    const p = points[current], box = chart.getBoundingClientRect();
    hair.setAttribute('x1', sx(p.x)); hair.setAttribute('x2', sx(p.x));
    dot.setAttribute('cx', sx(p.x)); dot.setAttribute('cy', sy(p.y));
    for (const node of [hair, dot]) node.setAttribute('visibility', 'visible');
    const [value, ...lines] = options.tip(p);
    showTip(box.left + sx(p.x), clientY ?? box.top + sy(p.y), value, lines);
  };
  const clear = () => {
    for (const node of [hair, dot]) node.setAttribute('visibility', 'hidden');
    hideTip();
  };
  chart.addEventListener('pointermove', e => {
    const x = x0 + (e.clientX - chart.getBoundingClientRect().left - left) / (width - left - right) * (x1 - x0);
    let nearest = 0;
    points.forEach((p, i) => { if (Math.abs(p.x - x) < Math.abs(points[nearest].x - x)) nearest = i; });
    select(nearest, e.clientY);
  });
  chart.addEventListener('pointerleave', clear);
  chart.addEventListener('blur', clear);
  chart.addEventListener('focus', () => { if (chart.matches(':focus-visible')) select(current); });
  chart.addEventListener('keydown', e => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    select(current + step);
  });
  container.classList.add('line-chart');
  container.replaceChildren(chart);
}
