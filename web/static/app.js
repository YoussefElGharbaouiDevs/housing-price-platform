'use strict';

const $ = id => document.getElementById(id);
const number = v => v == null ? '–' : Math.round(v).toLocaleString('en-US');
const money = v => v == null ? '–' : '$' + number(v);
const compact = v => v == null ? '–' : (v < 10000 ? number(v)
  : v.toLocaleString('en-US', { notation: 'compact', maximumSignificantDigits: 3 }));
const compactMoney = v => v == null ? '–' : '$' + compact(v);

// Text always goes in as text, never as HTML: place names come from the dataset
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, body) {
  let response;
  try {
    response = await fetch('/api/' + path, body && {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error('The server could not be reached. Check that it is running, then try again.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Something went wrong. Please try again.');
  }
  return data;
}

function showError(id, message) {
  $(id).textContent = message || '';
  $(id).hidden = !message;
}

// columns: [heading, row => text, isText]
function table(columns, rows) {
  return el('table', {},
    el('thead', {}, el('tr', {}, ...columns.map(([h, , text]) => {
      const th = el('th', { scope: 'col' }, h);
      if (text) th.className = 'text';
      return th;
    }))),
    el('tbody', {}, ...rows.map(row => el('tr', {},
      ...columns.map(([, get, text]) => el('td', { className: text ? 'text' : '' }, get(row)))))));
}

// ---------- tooltip ----------

function withTip(node, value, lines) {
  const show = (x, y) => {
    $('tip').replaceChildren(el('b', {}, value), ...lines.map(line => el('div', {}, line)));
    $('tip').hidden = false;
    const box = $('tip').getBoundingClientRect();
    $('tip').style.left = Math.max(8, Math.min(x + 14, innerWidth - box.width - 8)) + 'px';
    $('tip').style.top = (y + 18 + box.height > innerHeight ? y - box.height - 10 : y + 18) + 'px';
  };
  const hide = () => { $('tip').hidden = true; };
  node.tabIndex = 0;
  node.setAttribute('role', 'img');
  node.setAttribute('aria-label', [lines[0], value, ...lines.slice(1)].join(', '));
  node.addEventListener('pointermove', e => show(e.clientX, e.clientY));
  node.addEventListener('pointerleave', hide);
  node.addEventListener('focus', () => {
    if (!node.matches(':focus-visible')) return;
    const box = node.getBoundingClientRect();
    show(box.left + box.width / 2, box.bottom - 12);
  });
  node.addEventListener('blur', hide);
  return node;
}

// items: [{ name, value, label, full, tip: [lines] }]
function barChart(items) {
  const max = Math.max(...items.map(i => i.value));
  return items.map(item => {
    const fill = el('div', { className: 'bar-fill' });
    fill.style.setProperty('--share', item.value / max);
    const row = el('div', { className: 'bar' }, el('span', {}, item.name),
      el('div', { className: 'bar-area' }, fill, el('span', { className: 'bar-value' }, item.label)));
    return withTip(row, item.full, [item.name, ...(item.tip || [])]);
  });
}

// ---------- price estimate ----------

// Ignore answers that arrive after the person has already changed the place
let placeRequest = 0;

function resetSelect(select, text) {
  select.replaceChildren(el('option', { value: '' }, text));
  select.disabled = true;
}

async function loadCities() {
  const request = ++placeRequest;
  const state = $('state').value;
  $('city').value = '';
  $('city').disabled = true;
  $('city').placeholder = state ? 'Loading cities…' : 'Choose a state first';
  $('city-list').replaceChildren();
  resetSelect($('zip'), 'Choose a city first');
  showError('form-error');
  if (!state) return;
  try {
    const cities = await api('places?' + new URLSearchParams({ state }));
    if (request !== placeRequest) return;
    $('city-list').replaceChildren(...cities.map(c => el('option', { value: c })));
    $('city').disabled = false;
    $('city').placeholder = 'Type to search';
  } catch (e) {
    if (request === placeRequest) showError('form-error', e.message);
  }
}

async function loadZips() {
  const request = ++placeRequest;
  const typed = $('city').value.trim().toLowerCase();
  const city = [...$('city-list').options].map(o => o.value).find(c => c.toLowerCase() === typed);
  resetSelect($('zip'), 'Choose a city first');
  if (!city) return;
  $('city').removeAttribute('aria-invalid');
  showError('form-error');
  try {
    const zips = await api('places?' + new URLSearchParams({ state: $('state').value, city }));
    if (request !== placeRequest) return;
    $('city').value = city;
    $('zip').replaceChildren(...zips.map(z =>
      el('option', { value: z.zip_code }, `${z.zip_code} (${number(z.homes)} ${z.homes === 1 ? 'home' : 'homes'})`)));
    $('zip').dataset.city = city;
    $('zip').disabled = false;
  } catch (e) {
    if (request === placeRequest) showError('form-error', e.message);
  }
}

const FIELD_HELP = {
  state: 'Choose a state.',
  city: 'Choose a city from the list.',
  bedrooms: 'Bedrooms must be a whole number from 1 to 10.',
  bathrooms: 'Bathrooms must be a whole number from 1 to 10.',
  sqft: 'Size must be between 200 and 15,000 sqft.',
  acre_lot: 'Lot size must be between 0 and 100,000 acres.',
};

function firstInvalid() {
  let first = null;
  for (const id of Object.keys(FIELD_HELP)) {
    // A zip code is only ever offered once the city is a known one
    const bad = id === 'city' ? !$('zip').value : !$(id).checkValidity();
    if (bad && !first) first = id;
    $(id).removeAttribute('aria-invalid');
  }
  if (first) $(first).setAttribute('aria-invalid', 'true');
  return first;
}

async function submitEstimate(event) {
  event.preventDefault();
  const invalid = firstInvalid();
  showError('form-error', invalid && FIELD_HELP[invalid]);
  if (invalid) {
    $(invalid).focus();
    return;
  }
  const home = {
    state: $('state').value, city: $('zip').dataset.city, zip_code: $('zip').value,
    bedrooms: +$('bedrooms').value, bathrooms: +$('bathrooms').value, sqft: +$('sqft').value,
    acre_lot: $('acre_lot').value === '' ? null : +$('acre_lot').value,
  };
  const button = $('form').querySelector('button');
  button.disabled = true;
  button.textContent = 'Estimating…';
  $('result').classList.add('busy');
  try {
    renderEstimate(home, await api('estimate', home));
  } catch (e) {
    showError('form-error', e.message);
  } finally {
    button.disabled = false;
    button.textContent = 'Estimate price';
    $('result').classList.remove('busy');
  }
}

function renderEstimate(home, r) {
  $('result-empty').hidden = true;
  $('result-body').hidden = false;
  $('r-title').textContent = `${home.bedrooms} bed, ${home.bathrooms} bath, ${number(home.sqft)} sqft in ${home.city}, ${home.state} ${home.zip_code}`;
  $('r-mid').textContent = money(r.mid);
  $('r-low').textContent = money(r.low);
  $('r-high').textContent = money(r.high);
  $('r-dot').style.left = (r.high > r.low ? (r.mid - r.low) / (r.high - r.low) * 100 : 50) + '%';
  $('r-limited').hidden = !r.limited_data;
  $('r-limited').textContent = 'There are few homes in the data for this zip code, so this estimate is less reliable.';
  $('r-payment').textContent = r.monthly_payment == null ? ''
    : `About ${money(r.monthly_payment)} a month with 20% down, over 30 years at ${r.mortgage_rate}%. Taxes and insurance not included.`;
  $('r-similar').replaceChildren(r.similar_homes.length
    ? table([
      ['Size', h => number(h.sqft) + ' sqft'], ['Beds', h => number(h.bedrooms)], ['Baths', h => number(h.bathrooms)],
      ['Lot', h => h.acre_lot == null ? '–' : h.acre_lot + ' acres'], ['Price', h => money(h.price)],
    ], r.similar_homes)
    : el('p', { className: 'sub' }, 'No homes of a similar size in the data.'));
}

// ---------- market dashboard ----------

const METRICS = {
  avg_price: { title: 'Average listing price', short: compactMoney, full: money },
  avg_price_per_sqft: { title: 'Average price per sqft', short: money, full: money },
  est_monthly_payment: { title: 'Estimated monthly payment on an average-priced home', short: money, full: money },
  total_listings: { title: 'Number of listings', short: compact, full: number },
};
// Same limits as gold_affordability.sql
const TIERS = [['$', 'Under $1,000'], ['$$', '$1,000 to $1,999'], ['$$$', '$2,000 to $3,499'], ['$$$$', '$3,500 and over']];
const TOP_STATES = 15;
let market = null;
let allStates = false;

function renderStates() {
  const key = $('state-metric').value;
  const metric = METRICS[key];
  const rows = market.states.filter(s => s[key] != null).sort((a, b) => b[key] - a[key]);
  const shown = allStates ? rows : rows.slice(0, TOP_STATES);
  $('states-title').textContent = metric.title + (allStates ? ', all states' : `, top ${TOP_STATES} states`);
  $('states-chart').replaceChildren(...barChart(shown.map(s => ({
    name: s.state, value: s[key], label: metric.short(s[key]), full: metric.full(s[key]),
    tip: key === 'total_listings' ? [] : [number(s.total_listings) + ' listings'],
  }))));
  $('states-more').textContent = allStates ? `Show top ${TOP_STATES}` : `Show all ${rows.length}`;
}

function renderTiers() {
  const tiers = TIERS.map(([code, name]) => ({ name, states: market.states.filter(s => s.affordability_tier === code).length }))
    .filter(t => t.states);
  const total = tiers.reduce((sum, t) => sum + t.states, 0);
  // Three shades are enough while no state is in the lowest tier
  const shade = i => Math.min(i + 1 + (3 - Math.min(3, tiers.length)), 3);
  const bar = el('div', { className: 'tiers' }, ...tiers.map((t, i) => {
    const block = el('div', { className: 'tier' }, String(t.states));
    block.style.cssText = `flex:${t.states};background:var(--tier-${shade(i)});color:var(--tier-${shade(i)}-ink)`;
    return withTip(block, `${t.states} states and territories`, [t.name + ' a month', Math.round(t.states / total * 100) + '% of the total']);
  }));
  const legend = el('ul', { className: 'legend' }, ...tiers.map((t, i) => {
    const key = el('i');
    key.style.background = `var(--tier-${shade(i)})`;
    return el('li', {}, key, t.name);
  }));
  $('tiers').replaceChildren(bar, legend);
  $('tiers-table').replaceChildren(table([['Monthly payment', t => t.name, true], ['States', t => String(t.states)]], tiers));
  $('tiers-note').textContent = `Principal and interest on each state's average price, with 20% down over 30 years at ${market.overview.current_mortgage_rate}%.`;
}

function renderSegments() {
  const known = market.segments.filter(s => s.bedroom_segment !== 'Unknown');
  const unknown = market.segments.find(s => s.bedroom_segment === 'Unknown');
  const charts = [
    ['Average price', 'avg_price', compactMoney, money],
    ['Number of listings', 'total_listings', compact, number],
    ['Average size (sqft)', 'avg_sqft', number, number],
  ];
  $('segments').replaceChildren(...charts.map(([title, key, short, full]) => el('div', { className: 'card' },
    el('p', { className: 'chart-title' }, title),
    ...barChart(known.map(s => ({ name: s.bedroom_segment, value: s[key], label: short(s[key]), full: full(s[key]) }))))));
  $('segments-table').replaceChildren(table([
    ['Bedrooms', s => s.bedroom_segment, true], ['Average price', s => money(s.avg_price)],
    ['Listings', s => number(s.total_listings)], ['Average size (sqft)', s => number(s.avg_sqft)],
  ], known));
  $('segments-note').textContent = unknown
    ? `${number(unknown.total_listings)} listings with no bedroom count, mostly land, are not shown here.` : '';
}

let cityRequest = 0;

async function renderCities() {
  const request = ++cityRequest;
  const params = new URLSearchParams({ sort: $('city-sort').value });
  if ($('city-state').value) params.set('state', $('city-state').value);
  $('cities').classList.add('busy');
  try {
    const rows = await api('cities?' + params);
    if (request !== cityRequest) return;
    $('cities').replaceChildren(rows.length
      ? table([
        ['City', c => c.city, true], ['State', c => c.state, true], ['Listings', c => number(c.total_listings)],
        ['Median price', c => money(c.median_price)], ['Price per sqft', c => money(c.avg_price_per_sqft)],
        ['Average size (sqft)', c => number(c.avg_sqft)],
      ], rows)
      : el('p', { className: 'sub' }, 'No cities with enough listings in this state.'));
  } catch (e) {
    if (request === cityRequest) $('cities').replaceChildren(el('p', { className: 'error' }, e.message));
  } finally {
    if (request === cityRequest) $('cities').classList.remove('busy');
  }
}

async function loadMarket() {
  if (market) return;
  showError('market-error');
  let data;
  try {
    data = await api('dashboard');
  } catch (e) {
    showError('market-error', e.message);
    return;
  }
  if (market) return;
  market = data;
  const o = market.overview;
  $('kpis').replaceChildren(...[
    ['Median price', money(o.national_median_price)],
    ['Average price', money(o.national_avg_price)],
    ['Price per sqft', money(o.national_avg_price_per_sqft)],
    ['Listings', number(o.total_listings)],
    ['Mortgage rate', o.current_mortgage_rate == null ? '–' : o.current_mortgage_rate + '%'],
    ['Case-Shiller index', o.current_case_shiller_index == null ? '–' : o.current_case_shiller_index.toFixed(1)],
  ].map(([label, value]) => el('div', { className: 'card' }, el('span', {}, label), el('b', {}, value))));
  $('states-table').replaceChildren(table([
    ['State', s => s.state, true], ['Listings', s => number(s.total_listings)], ['Average price', s => money(s.avg_price)],
    ['Price per sqft', s => money(s.avg_price_per_sqft)], ['Monthly payment', s => money(s.est_monthly_payment)],
  ], market.states));
  $('city-state').append(...market.states.map(s => el('option', { value: s.state }, s.state)));
  $('market-body').hidden = false;
  renderStates();
  renderTiers();
  renderSegments();
  renderCities();
}

// ---------- start ----------

function showView() {
  const name = location.hash === '#market' ? 'market' : 'estimate';
  for (const view of ['estimate', 'market']) $('view-' + view).hidden = view !== name;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  $('tip').hidden = true;
  if (name === 'market') loadMarket();
  scrollTo(0, 0);
}

function showSquareMetres() {
  const sqft = +$('sqft').value;
  $('sqm').textContent = sqft > 0 ? `About ${number(sqft * 0.092903)} m²` : '';
}

$('state').addEventListener('change', loadCities);
$('city').addEventListener('input', loadZips);
$('sqft').addEventListener('input', showSquareMetres);
$('form').addEventListener('submit', submitEstimate);
$('state-metric').addEventListener('change', renderStates);
$('states-more').addEventListener('click', () => { allStates = !allStates; renderStates(); });
$('city-state').addEventListener('change', renderCities);
$('city-sort').addEventListener('change', renderCities);
addEventListener('hashchange', showView);

showSquareMetres();
showView();
api('places')
  .then(states => $('state').append(...states.map(s => el('option', { value: s }, s))))
  .catch(e => showError('form-error', e.message));
