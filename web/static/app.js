'use strict';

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

function tile(label, value, detail) {
  return el('div', { className: 'card tile' }, el('span', {}, label), el('b', {}, value),
    ...(detail ? [el('small', {}, detail)] : []));
}

// ---------- price estimate ----------

const EXAMPLES = [
  { name: 'New York City', state: 'New York', city: 'New York City', zip: '10025', bedrooms: 2, bathrooms: 1, sqft: 900 },
  { name: 'Austin', state: 'Texas', city: 'Austin', zip: '78704', bedrooms: 2, bathrooms: 2, sqft: 1100 },
  { name: 'Cleveland', state: 'Ohio', city: 'Cleveland', zip: '44109', bedrooms: 3, bathrooms: 1, sqft: 1200 },
];
// Ignore answers that arrive after the person has already changed the place
let placeRequest = 0;
let estimateRequest = 0;
let lastEstimate = null;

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

async function useExample(example) {
  $('state').value = example.state;
  await loadCities();
  $('city').value = example.city;
  await loadZips();
  if ($('zip').dataset.city !== example.city || $('zip').disabled) return;
  if ([...$('zip').options].some(o => o.value === example.zip)) $('zip').value = example.zip;
  for (const id of ['bedrooms', 'bathrooms', 'sqft']) $(id).value = example[id];
  $('acre_lot').value = '';
  showSquareMetres();
  $('form').requestSubmit();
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
  const request = ++estimateRequest;
  const button = $('form').querySelector('.primary');
  button.disabled = true;
  button.textContent = 'Estimating…';
  $('result').classList.add('busy');
  try {
    const estimate = await api('estimate', home);
    if (request === estimateRequest) {
      lastEstimate = { home, ...estimate };
      renderEstimate();
    }
  } catch (e) {
    if (request === estimateRequest) showError('form-error', e.message);
  } finally {
    if (request === estimateRequest) {
      button.disabled = false;
      button.textContent = 'Estimate price';
      $('result').classList.remove('busy');
    }
  }
}

function renderEstimate() {
  const r = lastEstimate, home = r.home;
  $('result-empty').hidden = true;
  $('result-body').hidden = false;
  $('r-title').textContent = `${home.bedrooms} bed, ${home.bathrooms} bath, ${number(home.sqft)} sqft in ${home.city}, ${home.state} ${home.zip_code}`;
  $('r-mid').textContent = money(r.mid);
  $('r-low').textContent = money(r.low);
  $('r-high').textContent = money(r.high);
  $('r-dot').style.left = (r.high > r.low ? (r.mid - r.low) / (r.high - r.low) * 100 : 50) + '%';
  $('r-limited').hidden = !r.limited_data;
  $('r-limited').textContent = 'There are few homes in the data for this zip code, so this estimate is less reliable.';
  $('r-facts').replaceChildren(
    ...(r.monthly_payment == null ? [] : [tile('Monthly payment', money(r.monthly_payment), `20% down, 30 years at ${r.mortgage_rate}%, before taxes and insurance`)]),
    tile('Price per sqft', money(r.mid / home.sqft), `${money(r.mid / home.sqft / 0.092903)} per m²`),
    tile('Homes learned from', number(r.homes_in_zip), `in zip code ${home.zip_code}`));
  renderCurve();
  $('r-curve-table').replaceChildren(table([['Size (sqft)', p => number(p.sqft)], ['Low', p => money(p.low)],
    ['Estimate', p => money(p.mid)], ['High', p => money(p.high)]], r.curve));
  $('r-similar').replaceChildren(r.similar_homes.length
    ? table([
      ['Size', h => number(h.sqft) + ' sqft'], ['Beds', h => number(h.bedrooms)], ['Baths', h => number(h.bathrooms)],
      ['Lot', h => h.acre_lot == null ? '–' : h.acre_lot + ' acres'], ['Price', h => money(h.price)],
    ], r.similar_homes)
    : el('p', { className: 'sub' }, 'No homes of a similar size in the data.'));
}

function renderCurve() {
  if (!lastEstimate) return;
  const { home, mid, curve } = lastEstimate;
  lineChart($('r-curve'), curve.map(p => ({ x: p.sqft, y: p.mid, low: p.low, high: p.high })), {
    formatX: v => number(v) + ' sqft', formatY: compactMoney, zero: true, mark: { x: home.sqft, y: mid },
    label: 'Estimated price by home size',
    tip: p => [compactMoney(p.y), number(p.x) + ' sqft', `Range ${compactMoney(p.low)} to ${compactMoney(p.high)}`],
  });
}

// ---------- market dashboard ----------

// Column and row of each state on the tile map
const TILES = {
  Alaska: ['AK', 0, 0], Maine: ['ME', 10, 0], Vermont: ['VT', 9, 1], 'New Hampshire': ['NH', 10, 1],
  Washington: ['WA', 0, 2], Idaho: ['ID', 1, 2], Montana: ['MT', 2, 2], 'North Dakota': ['ND', 3, 2], Minnesota: ['MN', 4, 2],
  Illinois: ['IL', 5, 2], Wisconsin: ['WI', 6, 2], Michigan: ['MI', 7, 2], 'New York': ['NY', 8, 2], 'Rhode Island': ['RI', 9, 2], Massachusetts: ['MA', 10, 2],
  Oregon: ['OR', 0, 3], Nevada: ['NV', 1, 3], Wyoming: ['WY', 2, 3], 'South Dakota': ['SD', 3, 3], Iowa: ['IA', 4, 3],
  Indiana: ['IN', 5, 3], Ohio: ['OH', 6, 3], Pennsylvania: ['PA', 7, 3], 'New Jersey': ['NJ', 8, 3], Connecticut: ['CT', 9, 3],
  California: ['CA', 0, 4], Utah: ['UT', 1, 4], Colorado: ['CO', 2, 4], Nebraska: ['NE', 3, 4], Missouri: ['MO', 4, 4],
  Kentucky: ['KY', 5, 4], 'West Virginia': ['WV', 6, 4], Virginia: ['VA', 7, 4], Maryland: ['MD', 8, 4], Delaware: ['DE', 9, 4],
  Arizona: ['AZ', 1, 5], 'New Mexico': ['NM', 2, 5], Kansas: ['KS', 3, 5], Arkansas: ['AR', 4, 5], Tennessee: ['TN', 5, 5],
  'North Carolina': ['NC', 6, 5], 'South Carolina': ['SC', 7, 5], 'District of Columbia': ['DC', 8, 5],
  Oklahoma: ['OK', 3, 6], Louisiana: ['LA', 4, 6], Mississippi: ['MS', 5, 6], Alabama: ['AL', 6, 6], Georgia: ['GA', 7, 6],
  Hawaii: ['HI', 0, 7], Texas: ['TX', 3, 7], Florida: ['FL', 8, 7],
};
const METRICS = {
  median_price: { title: 'Median price', short: compactMoney, full: money },
  avg_price_per_sqft: { title: 'Price per sqft', short: money, full: money },
  est_monthly_payment: { title: 'Estimated monthly payment', short: money, full: money },
  total_listings: { title: 'Number of listings', short: compact, full: number },
};
// Same limits as gold_affordability.sql
const TIERS = [['$', 'Under $1,000'], ['$$', '$1,000 to $1,999'], ['$$$', '$2,000 to $3,499'], ['$$$$', '$3,500 and over']];
const SHADES = 5;
let market = null;
let place = '';

function choosePlace(state) {
  place = state;
  $('place').value = state;
  $('clear').hidden = !state;
  hideTip();
  renderPlace();
  renderCities();
}

function renderKpis() {
  const o = market.overview;
  const us = {
    median_price: o.national_median_price, avg_price: o.national_avg_price, avg_price_per_sqft: o.national_avg_price_per_sqft,
    est_monthly_payment: o.est_monthly_payment, total_listings: o.total_listings,
  };
  const here = place ? market.states.find(s => s.state === place) : us;
  const compare = key => {
    if (!place || !here[key] || !us[key]) return '';
    const change = Math.round((here[key] / us[key] - 1) * 100);
    return change === 0 ? 'Same as the US' : `${Math.abs(change)}% ${change > 0 ? 'above' : 'below'} the US`;
  };
  $('kpis').replaceChildren(
    tile('Median price', money(here.median_price), compare('median_price')),
    tile('Average price', money(here.avg_price), compare('avg_price')),
    tile('Price per sqft', money(here.avg_price_per_sqft), compare('avg_price_per_sqft')),
    tile('Monthly payment', money(here.est_monthly_payment), compare('est_monthly_payment')),
    tile('Listings', number(here.total_listings), place ? percent(here.total_listings / us.total_listings) + ' of the US' : ''),
    tile('Mortgage rate', o.current_mortgage_rate == null ? '–' : o.current_mortgage_rate + '%', place ? 'National, 30 years' : ''));
}

function renderMap() {
  const key = $('metric').value, metric = METRICS[key];
  const states = market.states.filter(s => s[key] != null);
  const sorted = states.filter(s => TILES[s.state]).map(s => s[key]).sort((a, b) => a - b);
  // Five groups with about the same number of states in each
  const limits = Array.from({ length: SHADES - 1 }, (_, i) => sorted[Math.floor(sorted.length * (i + 1) / SHADES)]);
  const shade = value => 1 + limits.filter(limit => value >= limit).length;

  $('map-title').textContent = metric.title + ' by state';
  $('map').replaceChildren(...states.filter(s => TILES[s.state]).map(s => {
    const [code, column, row] = TILES[s.state];
    const button = el('button', { type: 'button', className: 'state' + (place && place !== s.state ? ' dim' : '') }, code);
    button.style.cssText = `grid-area:${row + 1}/${column + 1};background:var(--seq-${shade(s[key])});color:var(--seq-${shade(s[key])}-ink)`;
    button.setAttribute('aria-pressed', String(place === s.state));
    button.dataset.state = s.state;
    return withTip(button, metric.full(s[key]), [s.state, number(s.total_listings) + ' listings']);
  }));
  const names = [`Under ${metric.short(limits[0])}`,
    ...limits.slice(1).map((limit, i) => `${metric.short(limits[i])} to ${metric.short(limit)}`), `${metric.short(limits.at(-1))} and over`];
  $('map-legend').replaceChildren(el('ul', { className: 'legend' }, ...names.map((name, i) => {
    const swatch = el('i');
    swatch.style.background = `var(--seq-${i + 1})`;
    return el('li', {}, swatch, name);
  })));

  // The top 15, plus the chosen state when it ranks lower
  const ranked = [...states].sort((a, b) => b[key] - a[key]).map((s, i) => ({ ...s, rank: i + 1 }));
  const shown = ranked.filter(s => s.rank <= 15 || s.state === place);
  $('rank-title').textContent = 'Top 15: ' + metric.title.toLowerCase();
  $('rank').replaceChildren(...barChart(shown.map(s => ({
    name: s.state === 'District of Columbia' ? 'Washington, DC' : s.state, value: s[key], label: metric.short(s[key]), full: metric.full(s[key]),
    tip: [`Number ${s.rank} of ${ranked.length}`], state: !place ? '' : s.state === place ? 'picked' : 'dim',
  }))));
}

// Totals for one dimension, for the chosen state or the whole country
function mixOf(dimension) {
  const totals = new Map();
  for (const row of market.mix) {
    if (row.dimension !== dimension || (place && row.state !== place)) continue;
    totals.set(row.label, (totals.get(row.label) || 0) + row.total_listings);
  }
  return [...totals].map(([name, value]) => ({ name, value }));
}

function renderMix() {
  // Colours belong to the category, so they stay the same when the place changes
  const statusColors = { 'For sale': 'var(--cat-1)', Sold: 'var(--cat-2)', 'Ready to build': 'var(--cat-3)', Other: 'var(--cat-4)' };
  const bedroomLabels = ['1 bedroom', '2 bedrooms', '3 bedrooms', '4 bedrooms', '5 or more'];
  // Each label's order comes from the API, but a small state can lack some of them
  const inOrder = (items, labels) => labels.map(name => items.find(i => i.name === name)).filter(Boolean);
  const status = inOrder(mixOf('status'), Object.keys(statusColors));
  const bedrooms = inOrder(mixOf('bedrooms'), bedroomLabels);
  const prices = mixOf('price');
  const total = items => items.reduce((sum, i) => sum + i.value, 0);

  $('mix-title').textContent = `What is on the market in ${place || 'the US'}`;
  $('status').replaceChildren(donutChart(status.map(i => ({ ...i, color: statusColors[i.name] })),
    { center: compact(total(status)), caption: 'listings', unit: 'listings' }));
  $('bedrooms-mix').replaceChildren(donutChart(bedrooms.map(i => ({ ...i, color: `var(--seq-${bedroomLabels.indexOf(i.name) + 1})` })),
    { center: compact(total(bedrooms)), caption: 'homes', unit: 'homes' }));
  $('prices').replaceChildren(...columnChart(prices));
  const rows = [['Status', status], ['Bedrooms', bedrooms], ['Price', prices]]
    .flatMap(([group, items]) => items.map(i => ({ group, ...i, share: i.value / total(items) })));
  $('mix-table').replaceChildren(table([['Group', r => r.group, true], ['Category', r => r.name, true],
    ['Listings', r => number(r.value)], ['Share', r => percent(r.share)]], rows));
}

function renderPlace() {
  renderKpis();
  renderMap();
  renderMix();
}

function renderNational() {
  const tiers = TIERS.map(([code, name], i) => ({
    name, value: market.states.filter(s => s.affordability_tier === code).length, color: i === 0 ? 'var(--cat-3)' : `var(--warm-${i})`,
  })).filter(t => t.value);
  const total = tiers.reduce((sum, t) => sum + t.value, 0);
  $('tiers').replaceChildren(donutChart(tiers, { center: String(total), caption: 'regions', unit: 'states and territories' }));
  $('tiers-table').replaceChildren(table([['Monthly payment', t => t.name, true], ['States and territories', t => String(t.value)]], tiers));
  $('tiers-note').textContent = `Monthly payments cover principal and interest on each state's average price, with 20% down over 30 years at ${market.overview.current_mortgage_rate}%.`;

  const segments = market.segments.filter(s => s.bedroom_segment !== 'Unknown');
  for (const [id, key, short, full] of [['segment-price', 'avg_price', compactMoney, money], ['segment-size', 'avg_sqft', number, number]]) {
    $(id).className = 'short';
    $(id).replaceChildren(...barChart(segments.map(s => ({ name: s.bedroom_segment, value: s[key], label: short(s[key]), full: full(s[key]) }))));
  }
  $('segments-table').replaceChildren(table([['Bedrooms', s => s.bedroom_segment, true], ['Average price', s => money(s.avg_price)],
    ['Listings', s => number(s.total_listings)], ['Average size (sqft)', s => number(s.avg_sqft)]], segments));
  $('states-table').replaceChildren(table([
    ['State', s => s.state, true], ['Listings', s => number(s.total_listings)], ['Median price', s => money(s.median_price)],
    ['Price per sqft', s => money(s.avg_price_per_sqft)], ['Monthly payment', s => money(s.est_monthly_payment)],
  ], market.states));
}

function trendSeries(id) {
  return market.trends.filter(t => t.series_id === id).map(t => {
    const [year, month] = t.month.split('-').map(Number);
    return { x: year + (month - 1) / 12, y: t.value, year,
      name: new Date(year, month - 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' }) };
  });
}

function renderTrends() {
  const years = +$('period').value;
  const charts = [
    ['trend-rate', 'MORTGAGE30US', '30-year mortgage rate', v => +v.toFixed(2) + '%'],
    ['trend-index', 'CSUSHPINSA', 'Case-Shiller home price index', v => String(+v.toFixed(1))],
  ];
  for (const [id, series, label, format] of charts) {
    const all = trendSeries(series);
    if (!all.length) continue;
    const from = all.at(-1).x - years;
    lineChart($(id), all.filter(p => p.x >= from), { label, formatX: v => String(Math.round(v)), formatY: format, zero: series === 'MORTGAGE30US', tip: p => [format(p.y), p.name] });
  }
  const yearly = new Map();
  for (const [, series] of charts) {
    for (const p of trendSeries(series)) {
      if (!yearly.has(p.year)) yearly.set(p.year, { year: p.year, MORTGAGE30US: [], CSUSHPINSA: [] });
      yearly.get(p.year)[series].push(p.y);
    }
  }
  const average = (values, format) => values.length ? format(values.reduce((a, b) => a + b, 0) / values.length) : '–';
  $('trend-table').replaceChildren(table([['Year', r => String(r.year), true],
    ['Mortgage rate', r => average(r.MORTGAGE30US, charts[0][3])], ['Case-Shiller index', r => average(r.CSUSHPINSA, charts[1][3])]],
  [...yearly.values()].sort((a, b) => b.year - a.year)));
}

let cityRequest = 0;

async function renderCities() {
  const request = ++cityRequest;
  const sort = $('city-sort').value;
  const params = new URLSearchParams({ sort, limit: 10 });
  if (place) params.set('state', place);
  $('cities-title').textContent = `Top cities in ${place || 'the US'}`;
  $('cities').classList.add('busy');
  try {
    const rows = await api('cities?' + params);
    if (request !== cityRequest) return;
    const max = Math.max(...rows.map(r => r[sort]));
    const bar = city => {
      const node = el('span', { className: 'cell-bar' });
      node.style.setProperty('--share', city[sort] / max);
      return node;
    };
    $('cities').replaceChildren(rows.length
      ? table([
        ['City', c => c.city, true], ...(place ? [] : [['State', c => c.state, true]]),
        [$('city-sort').selectedOptions[0].textContent, bar, true],
        ['Listings', c => number(c.total_listings)], ['Median price', c => money(c.median_price)],
        ['Price per sqft', c => money(c.avg_price_per_sqft)], ['Average size (sqft)', c => number(c.avg_sqft)],
      ], rows)
      : el('p', { className: 'sub' }, 'No cities with enough listings here.'));
  } catch (e) {
    if (request === cityRequest) $('cities').replaceChildren(el('p', { className: 'error' }, e.message));
  } finally {
    if (request === cityRequest) $('cities').classList.remove('busy');
  }
}

async function loadMarket() {
  if (market) {
    renderTrends();
    return;
  }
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
  $('place').append(...market.states.map(s => el('option', { value: s.state }, s.state)));
  $('market-body').hidden = false;
  renderPlace();
  renderNational();
  renderTrends();
  renderCities();
}

// ---------- explore: the analytical cube ----------

const DIMENSIONS = { state: 'State', status: 'Status', price_band: 'Asking price', bedrooms: 'Bedrooms', size_band: 'Size' };
const CUBE_FORMATS = {
  median_price: compactMoney, avg_price: compactMoney, avg_price_per_sqft: money, listings: number,
};
const cube = { rows: 'state', cols: 'bedrooms', filters: {} };
let cubeRequest = 0;

function fillDimensions() {
  for (const [id, other] of [['rows', 'cols'], ['cols', 'rows']]) {
    $('cube-' + id).replaceChildren(...Object.entries(DIMENSIONS).filter(([key]) => key !== cube[other])
      .map(([key, name]) => el('option', { value: key, selected: key === cube[id] }, name)));
  }
}

async function loadCube() {
  const request = ++cubeRequest;
  fillDimensions();
  const measure = $('cube-measure').value;
  const shown = [cube.rows, cube.cols];
  const filters = Object.fromEntries(Object.entries(cube.filters).filter(([key, value]) => value && !shown.includes(key)));
  $('cube-card').classList.add('busy');
  try {
    const data = await api('cube?' + new URLSearchParams({ rows: cube.rows, cols: cube.cols, measure, ...filters }));
    if (request !== cubeRequest) return;
    showError('cube-error');
    $('cube-card').hidden = false;
    renderCube(data, measure, filters);
  } catch (e) {
    if (request !== cubeRequest) return;
    showError('cube-error', e.message);
    $('cube-card').hidden = true;
  } finally {
    if (request === cubeRequest) $('cube-card').classList.remove('busy');
  }
}

function renderCube(data, measure, filters) {
  const format = CUBE_FORMATS[measure];
  const cells = new Map(data.cells.map(c => [c.row + '|' + c.col, c]));
  // Leave out rows and columns with nothing in them
  const rows = data.labels[cube.rows].filter(r => cells.has(r + '|All'));
  const cols = data.labels[cube.cols].filter(c => cells.has('All|' + c));
  const values = data.cells.filter(c => c.row !== 'All' && c.col !== 'All' && c.value != null).map(c => c.value).sort((a, b) => a - b);
  const limits = [...new Set(Array.from({ length: SHADES - 1 }, (_, i) => values[Math.floor(values.length * (i + 1) / SHADES)]))];
  const shade = value => 1 + limits.filter(limit => value >= limit).length;

  const name = $('cube-measure').selectedOptions[0].textContent;
  const where = Object.values(filters);
  $('cube-title').textContent = `${name} by ${DIMENSIONS[cube.rows].toLowerCase()} and ${DIMENSIONS[cube.cols].toLowerCase()}`
    + (where.length ? ': ' + where.join(', ') : '');

  $('cube-filters').replaceChildren(...Object.entries(DIMENSIONS).filter(([key]) => key !== cube.rows && key !== cube.cols)
    .map(([key, label]) => {
      const select = el('select', {}, el('option', { value: '' }, 'All'),
        ...data.labels[key].map(v => el('option', { value: v, selected: v === filters[key] }, v)));
      select.dataset.filter = key;
      return el('label', {}, label, select);
    }));

  const cell = (row, col) => {
    const c = cells.get(row + '|' + col);
    const td = el('td', {}, c && c.value != null ? format(c.value) : '–');
    if (row === 'All' || col === 'All') td.className = 'total';
    else if (c && c.value != null) td.style.cssText = `background:var(--seq-${shade(c.value)});color:var(--seq-${shade(c.value)}-ink)`;
    if (c) {
      const place = [row, col].filter(v => v !== 'All').join(', ') || 'Everything';
      td.addEventListener('pointermove', e => showTip(e.clientX, e.clientY, c.value == null ? 'Not known' : format(c.value),
        [place, number(c.listings) + ' listings']));
      td.addEventListener('pointerleave', hideTip);
    }
    return td;
  };
  const head = text => el('th', { scope: 'col' }, text);
  const line = (row, title) => el('tr', {}, el('th', { scope: 'row' }, title), ...cols.map(c => cell(row, c)), cell(row, 'All'));
  $('cube-table').replaceChildren(rows.length
    ? el('table', {}, el('thead', {}, el('tr', {}, head(DIMENSIONS[cube.rows]), ...cols.map(head), head('All'))),
      el('tbody', {}, line('All', 'All'), ...rows.map(r => line(r, r))))
    : el('p', { className: 'sub' }, 'No listings match these choices.'));
  $('cube-legend').replaceChildren(...(limits.length && rows.length ? [el('ul', { className: 'legend' },
    ...[`Under ${format(limits[0])}`, ...limits.map((l, i) => i + 1 < limits.length ? `${format(l)} to ${format(limits[i + 1])}` : `${format(l)} and over`)]
      .map((text, i) => {
        const swatch = el('i');
        swatch.style.background = `var(--seq-${i + 1})`;
        return el('li', {}, swatch, text);
      }))] : []));
}

// ---------- live ----------

const LIVE_SECONDS = 5;
const EVENT_KINDS = {
  new: ['New', 'var(--cat-1)'], sold: ['Sold', 'var(--cat-2)'], removed: ['Removed', 'var(--field)'],
  cut: ['Price cut', 'var(--cat-3)'], rise: ['Price rise', 'var(--cat-4)'],
};
let liveTimer;
let liveData = null;

function ago(seconds) {
  if (seconds < 60) return seconds + ' s ago';
  if (seconds < 3600) return Math.floor(seconds / 60) + ' min ago';
  return Math.floor(seconds / 3600) + ' h ago';
}

function eventRow(e) {
  const changed = e.event === 'price_change';
  const [label, color] = EVENT_KINDS[changed ? (e.price < e.old_price ? 'cut' : 'rise') : e.event];
  const kind = el('span', { className: 'kind' }, label);
  kind.style.setProperty('--kind', color);
  return el('li', {}, kind,
    el('span', {}, `${e.city}, ${e.state}`, el('small', {}, `${e.bedrooms} bed, ${number(e.sqft)} sqft`)),
    el('span', { className: 'right' }, money(e.price), el('small', {}, (changed ? `was ${money(e.old_price)}, ` : '') + ago(e.seconds_ago))));
}

function renderLive() {
  const d = liveData;
  const active = d.events.length > 0 && d.events[0].seconds_ago < 60;
  $('live-dot').className = active ? 'on' : '';
  $('live-status').textContent = active ? 'Live' : 'No changes in the last minute';
  $('live-kpis').replaceChildren(
    tile('All listings', number(d.total_listings), 'historical and live'),
    tile('Live listings', number(d.live_listings)),
    tile('For sale now', number(d.for_sale)), tile('Sold', number(d.sold)),
    tile('Typical delay', d.typical_delay == null ? '–' : d.typical_delay + ' s', 'to reach the warehouse'));
  $('live-events').replaceChildren(...(d.events.length ? d.events.map(eventRow)
    : [el('li', {}, 'No changes yet. They appear here as they happen.')]));
  // Leave a chart alone while someone is reading it
  if (!$('live-activity').matches(':hover') && d.activity.some(a => a.changes)) {
    lineChart($('live-activity'), d.activity.map(a => ({ x: a.minute, y: a.changes })), {
      label: 'Changes per minute over the last 30 minutes', zero: true,
      formatX: v => `${-v} min ago`, formatY: v => String(+v.toFixed(1)), tip: p => [p.y + ' changes', `${-p.x} min ago`],
    });
  }
  if (!$('live-layers').matches(':hover') && d.live_listings) {
    const first = !$('live-layers').childElementCount;
    $('live-layers').replaceChildren(donutChart([
      { name: 'Daily batch', value: d.from_batch, color: 'var(--cat-1)' },
      { name: 'Live stream', value: d.from_speed, color: 'var(--cat-2)' },
    ], { center: compact(d.live_listings), caption: 'live listings', unit: 'listings' }));
    $('live-layers').classList.toggle('still', !first);
  }
  $('live-merge').textContent = d.last_merge
    ? 'Last merged by the daily batch on ' + new Date(d.last_merge).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })
    : 'The daily batch has not merged any live listings yet.';
}

async function refreshLive() {
  clearTimeout(liveTimer);
  if (location.hash !== '#live') return;
  if (!document.hidden) {
    try {
      liveData = await api('live');
      showError('live-error');
      $('live-body').hidden = false;
      if (location.hash === '#live') renderLive();
    } catch (e) {
      showError('live-error', e.message);
      $('live-body').hidden = true;
    }
  }
  clearTimeout(liveTimer);
  liveTimer = setTimeout(refreshLive, LIVE_SECONDS * 1000);
}

// ---------- start ----------

function showView() {
  const name = ['market', 'explore', 'live'].find(view => location.hash === '#' + view) || 'estimate';
  for (const node of document.querySelectorAll('[data-view]')) node.hidden = node.dataset.view !== name;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + name) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  hideTip();
  if (name === 'market') loadMarket();
  else if (name === 'live') refreshLive();
  else if (name === 'explore') loadCube();
  else renderCurve();
  scrollTo(0, 0);
}

function showSquareMetres() {
  const sqft = +$('sqft').value;
  $('sqm').textContent = sqft > 0 ? `About ${number(sqft * 0.092903)} m²` : '';
}

function labelThemeButton() {
  $('theme').textContent = document.documentElement.dataset.theme === 'dark' ? 'Light mode' : 'Dark mode';
}

$('theme').addEventListener('click', () => {
  const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = theme;
  localStorage.setItem('theme', theme);
  labelThemeButton();
});
$('examples').append(...EXAMPLES.map(example => {
  const button = el('button', { type: 'button' }, example.name);
  button.addEventListener('click', () => useExample(example));
  return button;
}));
$('state').addEventListener('change', loadCities);
$('city').addEventListener('input', loadZips);
$('sqft').addEventListener('input', showSquareMetres);
for (const side of ['rows', 'cols']) {
  $('cube-' + side).addEventListener('change', e => { cube[side] = e.target.value; loadCube(); });
}
$('cube-measure').addEventListener('change', loadCube);
$('cube-filters').addEventListener('change', e => { cube.filters[e.target.dataset.filter] = e.target.value; loadCube(); });
$('form').addEventListener('submit', submitEstimate);
$('place').addEventListener('change', () => choosePlace($('place').value));
$('clear').addEventListener('click', () => { choosePlace(''); $('place').focus(); });
$('map').addEventListener('click', e => {
  const state = e.target.dataset.state;
  if (!state) return;
  choosePlace(state === place ? '' : state);
  // The map is redrawn, so put keyboard focus back on the same state
  $('map').querySelector(`[data-state="${CSS.escape(state)}"]`).focus({ preventScroll: true });
});
$('metric').addEventListener('change', renderMap);
$('period').addEventListener('change', renderTrends);
$('city-sort').addEventListener('change', renderCities);
addEventListener('hashchange', showView);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshLive(); });
let resizeTimer;
addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { renderCurve(); if (market) renderTrends(); if (liveData) renderLive(); }, 150);
});

labelThemeButton();
showSquareMetres();
showView();
api('places')
  .then(states => $('state').append(...states.map(s => el('option', { value: s }, s))))
  .catch(e => showError('form-error', e.message));
