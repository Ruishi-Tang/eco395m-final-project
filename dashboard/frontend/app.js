'use strict';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
/** Return a string escaped for insertion into HTML text or attributes. */
const escapeHTML = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const finite = (value) => typeof value === 'number' && Number.isFinite(value);
/** Return a two-decimal English number label, or a dash for a missing value. */
const fmt = (value) =>
  finite(value)
    ? value.toLocaleString('en-US', { maximumFractionDigits: 2, minimumFractionDigits: 2 })
    : '—';
const monthLabel = (month) => String(month || '').replace('-', '.');
const validMonth = (month) => /^\d{4}-(0[1-9]|1[0-2])$/.test(month || '');
/** Return map SVG coordinates for longitude and latitude in degrees. */
const project = (lon, lat) => [
  600 + lon * 3.18 * Math.cos(((lat * Math.PI) / 180) * 0.38),
  300 - lat * 3.3,
];
// Label positions are geographic layout only; coverage always comes from the catalog.
const labelPositions = {
  USA: [-98, 38],
  FRA: [2.5, 47],
  JPN: [138, 37],
  CHL: [-72, -32],
  NZL: [172, -41],
};
// Camera framing only; country boundaries and infrastructure remain source geometry.
const countryFrames = {
  USA: [-126, 24, -66, 50],
  FRA: [-6, 41, 10, 52],
  JPN: [128, 30, 147, 46],
  CHL: [-77, -57, -65, -17],
  NZL: [165, -48, 180, -33],
};
const palette = [
  '#adc9df',
  '#aeb9c4',
  '#c39f88',
  '#b1a8ca',
  '#8db9bc',
  '#d5c48e',
  '#91abd0',
  '#c8a8b9',
];
const countryCategories = [
  { id: 'crude_oil', name: 'Crude oil' },
  { id: 'gasoline', name: 'Gasoline' },
  { id: 'gas', name: 'Natural gas' },
  { id: 'derivatives', name: 'Derivatives' },
];
/** Return the display category for a series metadata record. */
function categoryOf(series) {
  if (['crude_oil', 'gasoline'].includes(series.product)) return series.product;
  if (['natural_gas', 'lng', 'natural_gas_gaseous'].includes(series.product)) return 'gas';
  return 'derivatives';
}
const state = {
  ready: false,
  country: null,
  product: null,
  detailSeries: null,
  detailMore: false,
  compareProduct: null,
  mode: 'index',
  selected: [],
  barMonth: null,
  response: null,
};
let catalog = { countries: [], products: [], series: [] };
let countries = new Map(),
  metadata = new Map(),
  products = new Map();
let view = [0, 0, 1200, 560],
  viewAnimation = 0,
  loadSequence = 0,
  detailSequence = 0,
  compareSequence = 0;
let loadController, detailController, compareController;

/** Return a stable color and dash pattern for a catalog series ID. */
function seriesStyle(id) {
  const category = categoryOf(metadata.get(id) || {});
  const ids = catalog.series
      .filter((s) => categoryOf(s) === category)
      .map((s) => s.id)
      .sort(),
    index = Math.max(0, ids.indexOf(id)),
    group = Math.floor(index / palette.length);
  return {
    color: palette[index % palette.length],
    dash: group === 0 ? '' : group === 1 ? '7 4' : group === 2 ? '2 4' : `${8 + group * 2} 3 2 3`,
  };
}
/** Return the chart color assigned to a series ID. */
function color(id) {
  return seriesStyle(id).color;
}
/** Return an SVG legend swatch for a series ID. */
function seriesSwatch(id) {
  const style = seriesStyle(id);
  return (
    '<svg class="series-swatch" width="26" height="10" viewBox="0 0 26 10" ' +
    `aria-hidden="true"><path d="M1 5H25" stroke="${style.color}` +
    `" stroke-width="2" stroke-dasharray="${style.dash}"/></svg>`
  );
}
/** Return whether a series is marked as a market benchmark. */
function isBenchmark(series) {
  return ['benchmark', 'international_benchmark'].includes(series.market_scope);
}
/** Return the country or benchmark label associated with a series. */
function countryName(series) {
  // Display the associated market without changing the benchmark's source metadata.
  const code =
    !series.country_code && series.reference_for?.length === 1
      ? series.reference_for[0]
      : series.country_code;
  return code &&
    (!isBenchmark(series) ||
      series.market_scope !== 'international_benchmark' ||
      series.reference_for?.includes(code))
    ? catalog.countries.find((c) => c.code === code)?.name || code
    : 'Global benchmark';
}
// Presentation choices only: retain every original series in the database.
const gasolineDisplay = new Map([
  [
    'US_gasoline_regular_tax_inclusive',
    {
      tier: 'Regular',
      definition: 'EIA Regular: AKI 85 to below 88; official retail price including taxes.',
    },
  ],
  [
    'US_gasoline_premium_tax_inclusive',
    {
      tier: 'Premium',
      definition: 'EIA Premium: AKI above 90; official retail price including taxes.',
    },
  ],
  [
    'FR_gasoline_SP95_composite',
    {
      tier: 'Regular',
      definition: 'SP95-E5 / E10 composite, RON 95; source price excluding taxes.',
    },
  ],
  [
    'FR_gasoline_Super_SP98',
    { tier: 'Premium', definition: 'SP98, RON 98; source price excluding taxes.' },
  ],
  [
    'JP_regular',
    {
      tier: 'Regular',
      definition:
        'Regular gasoline; project estimate excluding taxes. ' +
        'Tax assumptions need verification. JPY is Japanese yen.',
    },
  ],
  [
    'JP_premium',
    {
      tier: 'Premium',
      definition:
        'Premium gasoline; project estimate excluding taxes. ' +
        'Tax assumptions need verification. JPY is Japanese yen.',
    },
  ],
  [
    'NZ_gasoline_Regular_Petrol',
    { tier: 'Regular', definition: 'Regular Petrol as defined by the source; excluding taxes.' },
  ],
  [
    'NZ_gasoline_Premium_Petrol_95R',
    { tier: 'Premium', definition: 'Premium Petrol 95R, RON 95; source price excluding taxes.' },
  ],
  [
    'CL_gasoline_93_equal_weight',
    {
      tier: 'Regular',
      definition:
        'RON 93, grouped as Regular here; average pump price across 16 monitored regions.',
    },
  ],
  [
    'CL_gasoline_97_equal_weight',
    {
      tier: 'Premium',
      definition:
        'RON 97, grouped as Premium here; average pump price across 16 monitored regions.',
    },
  ],
]);
/** Return the configured gasoline tier for a series, or null. */
function gasolineTier(series) {
  return gasolineDisplay.get(series.id)?.tier || null;
}
/** Return catalog series allowed by the current presentation rules. */
function displayedSeries() {
  return catalog.series.filter((s) => s.product !== 'gasoline' || gasolineDisplay.has(s.id));
}
/** Sort and return the supplied series by country, then gasoline tier. */
function orderGasoline(series) {
  return series.sort(
    (a, b) =>
      a.country_code.localeCompare(b.country_code) ||
      (gasolineTier(a) === 'Regular' ? 0 : 1) - (gasolineTier(b) === 'Regular' ? 0 : 1),
  );
}
/** Return whether a series belongs in the default visible selection. */
function isPrimarySeries(series) {
  if (series.product === 'gasoline') return gasolineDisplay.has(series.id);
  if (categoryOf(series) === 'gas' && series.country_code === 'US')
    return /Henry_Hub/.test(series.id);
  if (series.product === 'crude_oil' && series.market_scope === 'international_benchmark')
    return Boolean(series.reference_for?.length);
  return true;
}
/** Return a series label with original grade, market and optional country. */
function fullSeriesLabel(series, withCountry = true) {
  const parts = [series.name || series.id];
  if (series.original_grade && !parts[0].includes(series.original_grade))
    parts.push(series.original_grade);
  if (series.octane_value != null)
    parts.push(
      [series.octane_system, series.octane_value].filter((v) => v != null && v !== '').join(' '),
    );
  if (series.market_name && !parts.join(' ').includes(series.market_name))
    parts.push(series.market_name);
  return (withCountry ? countryName(series) + ' · ' : '') + parts.join(' · ');
}
/** Return a short product label with an optional country prefix. */
function seriesLabel(series, withCountry = true) {
  const names = {
    propane: 'Propane',
    butanes: 'Butanes',
    n_butane: 'n-Butane',
    isobutane: 'Isobutane',
    ethane: 'Ethane',
    lng: 'LNG',
    natural_gas_gaseous: 'Gaseous natural gas',
  };
  let name =
    names[series.product] || products.get(series.product) || series.product_name || series.product;
  if (series.product === 'crude_oil')
    name = /WTI/i.test(series.id)
      ? 'WTI'
      : /Brent/i.test(series.id)
        ? 'Brent'
        : /Dubai/i.test(series.id)
          ? 'Dubai crude'
          : 'Crude oil';
  if (series.product === 'natural_gas') name = /LNG/i.test(series.id) ? 'LNG' : 'Natural gas';
  if (series.product === 'gasoline') {
    name = gasolineTier(series) || 'Gasoline';
  }
  return (withCountry ? countryName(series) + ' / ' : '') + name;
}
/** Return definition and unit notes for a series in the requested display mode. */
function seriesHelp(series, mode = 'native') {
  const conversion =
    mode === 'usd' && series.currency !== 'USD'
      ? ' Converted to USD using monthly exchange rates.'
      : '';
  if (gasolineDisplay.has(series.id)) {
    const definition = gasolineDisplay.get(series.id).definition;
    return (
      (mode === 'usd' ? definition.replace('JPY is Japanese yen.', '') : definition) + conversion
    );
  }
  const notes = [];
  if (/Henry_Hub/.test(series.id))
    notes.push('Henry Hub: spot reference price at the US natural gas trading hub.');
  else if (/PEG/.test(series.id))
    notes.push('PEG: spot reference price for the French natural gas market.');
  else if (categoryOf(series) === 'gas')
    notes.push(
      series.product === 'natural_gas_gaseous'
        ? 'Average gaseous natural gas import price; a different measure from hub spot prices.'
        : 'LNG means liquefied natural gas. This is an import price, ' +
          'a different measure from hub spot prices.',
    );
  if (/Dubai/i.test(series.id))
    notes.push(
      'Dubai crude is an international benchmark associated with New Zealand, ' +
        'not a domestic crude transaction price.',
    );
  if (/Brent/i.test(series.id))
    notes.push(
      'Brent is a North Sea crude benchmark, shown as an additional international ' +
        'reference rather than a sample country import price.',
    );
  const unit =
    mode === 'usd' ? `USD / ${series.standard_unit}` : `${series.currency} / ${series.unit}`;
  return [seriesLabel(series), unit, ...notes, conversion].filter(Boolean).join('\n');
}
/** Return escaped help-button HTML for a description and accessible label. */
function helpButton(description, label = 'Details') {
  return (
    `<button type="button" class="help-tip" data-help="${escapeHTML(description)}` +
    `" aria-label="${escapeHTML(label)}">?</button>`
  );
}
let activeHelp = null;
/** Hide the active help tooltip and remove its accessibility association. */
function hideHelp() {
  if (activeHelp) activeHelp.removeAttribute('aria-describedby');
  activeHelp = null;
  $('#help-tooltip').hidden = true;
}
/** Show and position the tooltip described by the supplied help button. */
function showHelp(button) {
  if (!button?.dataset.help) return;
  hideHelp();
  activeHelp = button;
  const tip = $('#help-tooltip');
  tip.textContent = button.dataset.help;
  tip.hidden = false;
  button.setAttribute('aria-describedby', 'help-tooltip');
  const anchor = button.getBoundingClientRect(),
    box = tip.getBoundingClientRect();
  const left = Math.max(
    12,
    Math.min(innerWidth - box.width - 12, anchor.left + anchor.width / 2 - box.width / 2),
  );
  const top =
    anchor.bottom + 10 + box.height <= innerHeight - 12
      ? anchor.bottom + 10
      : Math.max(12, anchor.top - box.height - 10);
  tip.style.left = left + 'px';
  tip.style.top = top + 'px';
}
/** Return an escaped source link for series metadata, or its source name. */
function sourceLink(series) {
  const name = escapeHTML(series.source_name || 'Source unavailable');
  try {
    const url = new URL(series.source_url);
    if (['https:', 'http:'].includes(url.protocol))
      return (
        `<a href="${escapeHTML(url.href)}" target="_blank" ` +
        `rel="noopener noreferrer">${name}</a>`
      );
  } catch (_) {
    /* Missing or non-web source: retain its name. */
  }
  return name;
}
/** Fetch a JSON path with an optional abort signal; reject failed HTTP responses. */
async function getJSON(path, signal) {
  const response = await fetch(path, {
    signal,
    headers: { Accept: 'application/json' },
    cache: 'no-store',
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
/** Return a price-query URL for IDs, mode and YYYY-MM bounds, using the selected base month. */
function priceURL(ids, mode, start, end) {
  const params = new URLSearchParams({ mode, start_month: start, end_month: end });
  ids.forEach((id) => params.append('series_ids', id));
  if (mode === 'index') params.set('base_month', $('#base-month').value);
  return '/api/prices?' + params.toString();
}
/** Update the status message and its retry-button and visibility options. */
function setStatus(text, { retry = false, hidden = false } = {}) {
  $('#data-status-text').textContent = text;
  $('#data-status').hidden = hidden;
  $('#retry-data').hidden = !retry;
}
/** Clear comparison results and the selected month, then display a message. */
function emptyCompare(message) {
  state.response = null;
  $('#chart-tooltip').hidden = true;
  $('#line-chart').innerHTML = `<p class="empty-state">${escapeHTML(message)}</p>`;
  $('#bar-chart').innerHTML = '';
  state.barMonth = null;
  $('.bar-panel').hidden = true;
  $('#bar-month-label').textContent = '';
  $('#bar-unit').textContent = '';
  $('#chart-unit').textContent = '';
}
/** Load status and catalog data into state, then refresh controls and charts. */
async function loadData() {
  const sequence = ++loadSequence;
  loadController?.abort();
  loadController = new AbortController();
  detailController?.abort();
  compareController?.abort();
  ++detailSequence;
  ++compareSequence;
  state.ready = false;
  state.selected = [];
  state.country = null;
  catalog = { countries: [], products: [], series: [] };
  countries = new Map();
  metadata = new Map();
  products = new Map();
  closeCountry();
  renderMaps();
  $('#landing-countries').textContent = '';
  $('#series-picker').innerHTML = '';
  $('#price-sources').innerHTML = '<p>Awaiting data</p>';
  $('#chart-error').textContent = '';
  $('#mode-note').textContent = '';
  $('#compare-product').innerHTML = '<option>Awaiting data</option>';
  ['compare-product', 'start-date', 'end-date', 'base-month'].forEach(
    (id) => ($('#' + id).disabled = true),
  );
  AtlasMonthPicker.sync();
  $$('[data-mode]').forEach((button) => (button.disabled = true));
  emptyCompare('Connecting to data…');
  setStatus('Connecting to data…');
  try {
    const status = await getJSON('/api/status', loadController.signal);
    if (sequence !== loadSequence) return;
    if (!status.ready) {
      const message =
        status.status === 'unavailable'
          ? 'Database connection failed. Please retry.'
          : 'Awaiting data';
      setStatus(message, { retry: true });
      emptyCompare(message);
      return;
    }
    const result = await getJSON('/api/catalog', loadController.signal);
    if (sequence !== loadSequence) return;
    const observed = (result.series || []).filter((s) => Number(s.observation_count) > 0 && s.id);
    if (!observed.length) {
      setStatus('Awaiting data', { retry: true });
      emptyCompare('Awaiting data');
      return;
    }
    catalog = {
      ...result,
      series: observed,
      countries: result.countries || [],
      products: result.products || [],
    };
    metadata = new Map(observed.map((s) => [s.id, s]));
    const coverage = new Set(
      observed.filter((s) => s.country_code && s.map_id).map((s) => s.map_id),
    );
    countries = new Map(
      catalog.countries
        .filter(
          (c) =>
            coverage.has(c.map_id) &&
            observed.some((s) => s.country_code === c.code && s.map_id === c.map_id),
        )
        .map((c) => [c.map_id, c]),
    );
    const presentProducts = new Set(observed.map((s) => s.product));
    products = new Map(
      catalog.products.filter((p) => presentProducts.has(p.id)).map((p) => [p.id, p.name]),
    );
    observed.forEach((s) => {
      if (!products.has(s.product)) products.set(s.product, s.product_name || s.product);
    });
    state.ready = true;
    const presentCategories = countryCategories.filter((category) =>
      observed.some((s) => categoryOf(s) === category.id),
    );
    state.compareProduct = presentCategories.some(
      (category) => category.id === state.compareProduct,
    )
      ? state.compareProduct
      : presentCategories[0].id;
    state.selected = defaultCompareSeries();
    const first =
      catalog.first_month ||
      observed
        .map((s) => s.first_month)
        .filter(validMonth)
        .sort()[0];
    const last =
      catalog.last_month ||
      observed
        .map((s) => s.last_month)
        .filter(validMonth)
        .sort()
        .at(-1);
    ['start-date', 'end-date'].forEach((id) => {
      const input = $('#' + id);
      input.min = first;
      input.max = last;
      input.value = id === 'start-date' ? first : last;
      input.disabled = false;
    });
    $('#base-month').disabled = false;
    AtlasMonthPicker.sync();
    $('#compare-product').disabled = false;
    $('#compare-product').innerHTML = presentCategories
      .map(({ id, name }) => `<option value="${id}">${name}</option>`)
      .join('');
    $('#compare-product').value = state.compareProduct;
    $$('[data-mode]').forEach((button) => (button.disabled = false));
    $('#landing-countries').innerHTML = [...countries.values()]
      .map((c) => `<span>${escapeHTML(c.name)}</span>`)
      .join('');
    renderMaps();
    renderSources();
    setStatus('', { hidden: true });
    renderCompare();
  } catch (error) {
    if (error.name === 'AbortError' || sequence !== loadSequence) return;
    state.ready = false;
    setStatus('Could not load data. Please retry.', { retry: true });
    emptyCompare('Could not load data. Please retry.');
  }
}

/** Return map SVG markup, optionally making covered countries interactive. */
function svgMap(interactive = false) {
  let grid = '';
  for (let lat = -60; lat <= 60; lat += 30) {
    const points = [];
    for (let lon = -180; lon <= 180; lon += 5) points.push(project(lon, lat).join(','));
    grid += `<polyline points="${points.join(' ')}" class="grid-line"/>`;
  }
  for (let lon = -150; lon < 180; lon += 30) {
    const points = [];
    for (let lat = -65; lat <= 80; lat += 3) points.push(project(lon, lat).join(','));
    grid += `<polyline points="${points.join(' ')}" class="grid-line"/>`;
  }
  const paths = (window.ATLAS_MAP || [])
    .map((feature) => {
      const covered = countries.get(feature.id);
      return (
        `<path d="${feature.d}" class="country ${covered ? 'included' : ''}" ` +
        `${
          interactive && covered
            ? `data-country="${escapeHTML(feature.id)}` +
              `" role="button" tabindex="0" aria-label="View ${escapeHTML(covered.name)}` +
              '" aria-expanded="false"'
            : ''
        }` +
        '/>'
      );
    })
    .join('');
  const labels = [...countries]
    .filter(([id]) => labelPositions[id])
    .map(([id, country]) => {
      const [x, y] = project(...labelPositions[id]);
      return (
        `<circle class="map-marker" cx="${x}" cy="${y}" r="3"/><text x="${x + 9}" y="` +
        `${y - 10}" class="map-label">${escapeHTML(country.name)}</text>`
      );
    })
    .join('');
  return (
    '<svg viewBox="0 0 1200 560" ' +
    (interactive
      ? 'id="atlas-svg" role="group" aria-label="World energy price map"'
      : 'aria-hidden="true"') +
    ` xmlns="http://www.w3.org/2000/svg"><g>${grid}${paths}` +
    '<g data-infrastructure="pipelines" aria-hidden="true">' +
    `${AtlasInfrastructure.markup('pipelines')}` +
    '</g><g data-infrastructure="fields" aria-hidden="true">' +
    `${AtlasInfrastructure.markup('fields')}</g>${labels}</g></svg>`
  );
}
/** Render both maps from catalog coverage and attach selection and drag handlers. */
function renderMaps() {
  $('#landing-map').innerHTML = svgMap();
  $('#world-map').innerHTML = svgMap(true);
  $$('[data-country]').forEach((path) => {
    path.onclick = () => selectCountry(path.dataset.country);
    path.onkeydown = (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        selectCountry(path.dataset.country);
      }
    };
  });
  cancelAnimationFrame(viewAnimation);
  setView([0, 0, 1200, 560]);
  let drag = null;
  const svg = $('#atlas-svg');
  svg.onpointerdown = (event) => {
    if (event.target.closest('[data-country]')) return;
    cancelAnimationFrame(viewAnimation);
    drag = { x: event.clientX, y: event.clientY, view: [...view] };
    svg.setPointerCapture(event.pointerId);
  };
  svg.onpointermove = (event) => {
    if (!drag) return;
    const rect = svg.getBoundingClientRect();
    setView([
      drag.view[0] - ((event.clientX - drag.x) * drag.view[2]) / rect.width,
      drag.view[1] - ((event.clientY - drag.y) * drag.view[3]) / rect.height,
      view[2],
      view[3],
    ]);
  };
  svg.onpointerup = svg.onpointercancel = () => (drag = null);
}
/** Apply an [x, y, width, height] view box to map state and the map SVG. */
function setView(next) {
  view = next;
  $('#atlas-svg')?.setAttribute('viewBox', next.join(' '));
}
/** Animate the map toward a target view box, respecting reduced-motion settings. */
function animateView(target) {
  cancelAnimationFrame(viewAnimation);
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    setView(target);
    return;
  }
  const from = [...view],
    started = performance.now();
  /** Advance the map animation using the supplied animation-frame timestamp. */
  function frame(now) {
    const progress = Math.min(1, (now - started) / 650),
      ease = 1 - Math.pow(1 - progress, 3);
    setView(from.map((value, index) => value + (target[index] - value) * ease));
    if (progress < 1) viewAnimation = requestAnimationFrame(frame);
  }
  viewAnimation = requestAnimationFrame(frame);
}
/** Scale the current map view by a factor while retaining its center. */
function zoom(factor) {
  cancelAnimationFrame(viewAnimation);
  const width = Math.min(1600, Math.max(24, view[2] * factor)),
    height = (width * view[3]) / view[2];
  setView([view[0] + (view[2] - width) / 2, view[1] + (view[3] - height) / 2, width, height]);
}
/** Frame a map country ID while reserving space for its details panel. */
function focusCountry(id) {
  $('#app').classList.add('country-focus');
  document.body.classList.add('map-focused');
  $('#exit-country-focus').hidden = false;
  const svg = $('#atlas-svg'),
    bounds = svg.getBoundingClientRect(),
    panel = $('#country-panel');
  const frame = countryFrames[id];
  let box;
  if (frame) {
    const [west, south, east, north] = frame,
      points = [
        [west, south],
        [west, north],
        [east, south],
        [east, north],
      ].map(([lon, lat]) => project(lon, lat));
    const xs = points.map((p) => p[0]),
      ys = points.map((p) => p[1]);
    box = {
      x: Math.min(...xs),
      y: Math.min(...ys),
      width: Math.max(...xs) - Math.min(...xs),
      height: Math.max(...ys) - Math.min(...ys),
    };
  } else box = svg.querySelector(`[data-country="${CSS.escape(id)}"]`).getBBox();
  const aspect = bounds.width / bounds.height,
    narrow = window.innerWidth <= 760;
  const reserved = narrow
    ? 0
    : Math.min(0.45, (panel.getBoundingClientRect().width + 65) / bounds.width);
  const usableWidth = 1 - reserved,
    usableHeight = narrow ? 0.72 : 0.82;
  const width = Math.max(
      (box.width * 1.18) / usableWidth,
      ((box.height * 1.18) / usableHeight) * aspect,
    ),
    height = width / aspect;
  const xCenter = narrow
    ? 0.5
    : panel.classList.contains('panel-left')
      ? 0.5 + reserved / 2
      : 0.5 - reserved / 2;
  const yCenter = narrow ? 0.56 : 0.5;
  animateView([
    box.x + box.width / 2 - width * xCenter,
    box.y + box.height / 2 - height * yCenter,
    width,
    height,
  ]);
}
/** Load fixed geographic layers into the maps and update their loading status. */
async function loadInfrastructure() {
  try {
    await AtlasInfrastructure.load();
    $$('[data-infrastructure]').forEach((group) => {
      group.innerHTML = AtlasInfrastructure.markup(group.dataset.infrastructure);
    });
    $('#infrastructure-status').hidden = true;
  } catch (_) {
    $('#infrastructure-status').textContent = 'Map layers could not load. Please refresh.';
    $('#infrastructure-status').hidden = false;
  }
}
/** Return displayed series belonging to, or referenced by, the selected country. */
function countrySeries() {
  const country = countries.get(state.country);
  return country
    ? displayedSeries().filter(
        (s) => s.country_code === country.code || (s.reference_for || []).includes(country.code),
      )
    : [];
}
/** Return a compact series label for the country-detail selector. */
function detailLabel(series) {
  return seriesLabel(series, false).replace(/\s*\(mass basis\)/g, '');
}
/** Select a covered map country ID and display its available prices. */
function selectCountry(id) {
  if (!countries.has(id)) return;
  if (state.country !== id) state.detailMore = false;
  state.country = id;
  const available = countrySeries();
  if (!available.some((s) => categoryOf(s) === state.product))
    state.product = countryCategories.find((c) =>
      available.some((s) => categoryOf(s) === c.id),
    )?.id;
  $$('[data-country]').forEach((el) => {
    const selected = el.dataset.country === id;
    el.classList.toggle('selected', selected);
    el.setAttribute('aria-expanded', String(selected));
  });
  const panel = $('#country-panel');
  panel.classList.toggle('panel-left', (labelPositions[id]?.[0] ?? 0) > 0);
  panel.hidden = false;
  renderCountry();
  focusCountry(id);
  $('#country-detail-heading').focus({ preventScroll: true });
}
/** Close country details, cancel pending queries and optionally restore map focus. */
function closeCountry(restoreFocus = false) {
  hideHelp();
  const previous = state.country;
  state.country = null;
  ++detailSequence;
  detailController?.abort();
  $('#country-panel').hidden = true;
  const wasFocused = $('#app').classList.contains('country-focus');
  $('#app').classList.remove('country-focus');
  document.body.classList.remove('map-focused');
  $('#exit-country-focus').hidden = true;
  $$('[data-country]').forEach((el) => {
    el.classList.remove('selected');
    el.setAttribute('aria-expanded', 'false');
  });
  if (wasFocused) animateView([0, 0, 1200, 560]);
  if (restoreFocus && previous)
    $$('[data-country]')
      .find((el) => el.dataset.country === previous)
      ?.focus({ preventScroll: true });
}
/** Render the selected country and product controls, then request its prices. */
function renderCountry() {
  hideHelp();
  const country = countries.get(state.country);
  if (!country) return;
  const all = countrySeries(),
    categorySeries = all.filter((s) => categoryOf(s) === state.product);
  if (state.product === 'gasoline') orderGasoline(categorySeries);
  const extra = categorySeries.filter((s) => !isPrimarySeries(s));
  const available = categorySeries.filter((s) => state.detailMore || isPrimarySeries(s));
  if (!available.some((s) => s.id === state.detailSeries)) state.detailSeries = available[0]?.id;
  $('#country-panel').innerHTML =
    '<div class="panel-top"><div><h2 id="country-detail-heading" tabindex="-1">' +
    `${escapeHTML(country.name)}</h2><p class="country-en">Country overview</p></div>` +
    '<div class="panel-actions"><span class="country-code">' +
    `${escapeHTML(country.code)}` +
    '</span><button class="icon-button" id="close-country" aria-label="Close ' +
    'country details">×</button></div></div>' +
    '<div class="product-list country-categories" aria-label="Product categories">' +
    `${countryCategories
      .map(
        (category) =>
          `<button data-country-product="${category.id}" class="` +
          `${state.product === category.id ? 'active' : ''}" aria-pressed="` +
          `${state.product === category.id}" ` +
          `${all.some((s) => categoryOf(s) === category.id) ? '' : 'disabled'}>` +
          `${category.name}</button>`,
      )
      .join('')}` +
    `</div><div class="detail-selector" ${available.length ? '' : 'hidden'}` +
    '><select id="detail-series" class="native-select" aria-label="Select a series" ' +
    `${available.length < 2 ? 'hidden' : ''}>` +
    `${available
      .map(
        (s) =>
          `<option value="${escapeHTML(s.id)}" ` +
          `${s.id === state.detailSeries ? 'selected' : ''}>${escapeHTML(detailLabel(s))}` +
          '</option>',
      )
      .join('')}` +
    '</select><button id="detail-help" type="button" class="help-tip" ' +
    'aria-label="Series details">?</button></div>' +
    `${
      extra.length
        ? '<label class="detail-more"><input id="detail-more" type="checkbox" ' +
          `${state.detailMore ? 'checked' : ''}>More series</label>`
        : ''
    }` +
    '<div id="country-values"></div><div class="panel-details" ' +
    `${available.length ? '' : 'hidden'}` +
    '><h3 class="source-heading">Source</h3><div id="detail-basis"></div></div>';
  $('#close-country').onclick = () => closeCountry(true);
  $$('[data-country-product]').forEach(
    (button) =>
      (button.onclick = () => {
        state.product = button.dataset.countryProduct;
        state.detailMore = false;
        renderCountry();
      }),
  );
  $('#detail-series').onchange = (event) => {
    state.detailSeries = event.target.value;
    loadCountryPrices();
  };
  if ($('#detail-more'))
    $('#detail-more').onchange = (event) => {
      state.detailMore = event.target.checked;
      renderCountry();
    };
  loadCountryPrices();
}
/** Fetch the selected series and render its latest price and detail chart. */
async function loadCountryPrices() {
  const series = metadata.get(state.detailSeries);
  if (!series) {
    ++detailSequence;
    detailController?.abort();
    $('#country-values').innerHTML =
      '<p class="panel-loading">No price series available for this selection.</p>';
    return;
  }
  const sequence = ++detailSequence;
  detailController?.abort();
  detailController = new AbortController();
  const start = series.first_month,
    end = series.last_month;
  const mode = countries.get(state.country)?.code === 'JP' ? 'usd' : 'native';
  $('#detail-basis').innerHTML = `<p>${sourceLink(series)}</p>`;
  $('#detail-series').title =
    series.product === 'gasoline' ? seriesHelp(series, mode) : fullSeriesLabel(series, false);
  $('#detail-help').dataset.help = seriesHelp(series, mode);
  $('#country-values').innerHTML = '<p class="panel-loading">Loading prices…</p>';
  try {
    const response = await getJSON(
      priceURL([series.id], mode, start, end),
      detailController.signal,
    );
    if (sequence !== detailSequence) return;
    const result = response.series.find((s) => s.id === series.id),
      values = result?.values || [],
      months = response.months || [];
    let latest = values.length - 1;
    while (latest >= 0 && !finite(values[latest])) latest--;
    const unit =
      result?.display_unit ||
      (mode === 'usd'
        ? `USD / ${series.standard_unit}`
        : [series.currency, series.unit].filter(Boolean).join(' / '));
    const singleSeries = $('#detail-series').hidden;
    $('#country-values').innerHTML =
      `${singleSeries ? `<h3 class="series-name">${escapeHTML(detailLabel(series))}</h3>` : ''}` +
      '<div class="latest-price"><div class="price-preview"><strong>' +
      `${latest < 0 ? '—' : fmt(values[latest])}</strong><span>${escapeHTML(unit)}` +
      '</span></div><p class="panel-meta">' +
      `${latest < 0 ? 'No price available' : 'Latest · ' + monthLabel(months[latest])}` +
      '</p></div>' +
      `${
        latest < 0
          ? ''
          : '<div class="detail-reading" aria-live="polite"><span id="detail-month">' +
            'Monthly price</span><span id="detail-value">' +
            'Hover or click the chart</span></div><div class="panel-chart">' +
            `${detailChart(values, color(series.id))}</div><div class="detail-range"><span>` +
            `${escapeHTML(monthLabel(months[0]))}</span><span>` +
            `${escapeHTML(monthLabel(months.at(-1)))}</span></div>`
      }`;
    if (latest >= 0) bindDetailChart(months, values, unit, latest);
  } catch (error) {
    if (error.name === 'AbortError' || sequence !== detailSequence) return;
    $('#country-values').innerHTML =
      '<p class="panel-loading">Could not load prices.</p>' +
      '<button class="text-button" id="retry-detail">Reload</button>';
    $('#retry-detail').onclick = loadCountryPrices;
  }
}
/** Return detail-chart SVG for monthly values and a stroke color, preserving gaps. */
function detailChart(values, stroke) {
  const numbers = values.filter(finite);
  if (!numbers.length) return '';
  let low = Math.min(...numbers),
    high = Math.max(...numbers);
  const pad = (high - low || Math.abs(high) * 0.1 || 1) * 0.1;
  low -= pad;
  high += pad;
  let path = '',
    open = false,
    dots = '';
  values.forEach((value, index) => {
    if (!finite(value)) {
      open = false;
      return;
    }
    const x = values.length === 1 ? 160 : 8 + (index / (values.length - 1)) * 304,
      y = 100 - ((value - low) / (high - low)) * 90;
    path += `${open ? 'L' : 'M'}${x.toFixed(2)},${y.toFixed(2)}`;
    open = true;
    if (!finite(values[index - 1]) && !finite(values[index + 1]))
      dots += `<circle cx="${x}" cy="${y}" r="2.5" fill="${stroke}"/>`;
  });
  return (
    '<svg id="detail-chart" viewBox="0 0 320 120" preserveAspectRatio="none" ' +
    'role="slider" tabindex="0" aria-label="Monthly prices; use the left and ' +
    'right arrow keys to select a month" aria-valuemin="0" aria-valuemax="' +
    `${values.length - 1}" data-low="${low}" data-high="${high}` +
    `"><path d="M8 110H312" stroke="#ffffff17"/><path d="${path}` +
    `" fill="none" stroke="${stroke}` +
    `" stroke-width="1.8" vector-effect="non-scaling-stroke"/>${dots}` +
    '<line class="detail-crosshair" x1="0" x2="0" y1="6" y2="110" ' +
    `visibility="hidden"/><circle class="detail-marker" r="3.5" fill="${stroke}` +
    '" visibility="hidden"/></svg>'
  );
}

/**
 * Bind pointer and keyboard readings to a chart of months, values and units.
 * The latest valid index supplies the initial accessible reading.
 */
function bindDetailChart(months, values, unit, latest) {
  const svg = $('#detail-chart'),
    crosshair = svg.querySelector('.detail-crosshair'),
    marker = svg.querySelector('.detail-marker');
  const low = Number(svg.dataset.low),
    high = Number(svg.dataset.high);
  let pinned = null,
    current = latest;
  /** Update the detail reading at a month index; null restores its unselected state. */
  function show(index) {
    if (index === null) {
      current = latest;
      $('#detail-month').textContent = 'Monthly price';
      $('#detail-value').textContent = 'Hover or click the chart';
      crosshair.setAttribute('visibility', 'hidden');
      marker.setAttribute('visibility', 'hidden');
      svg.setAttribute('aria-valuenow', String(latest));
      svg.setAttribute(
        'aria-valuetext',
        `${monthLabel(months[latest])}, ${fmt(values[latest])} ${unit}`,
      );
      return;
    }
    current = index;
    $('#detail-month').textContent = monthLabel(months[index]);
    $('#detail-value').textContent = finite(values[index])
      ? `${fmt(values[index])} ${unit}`
      : 'Missing';
    const x = values.length === 1 ? 160 : 8 + (index / (values.length - 1)) * 304;
    crosshair.setAttribute('x1', String(x));
    crosshair.setAttribute('x2', String(x));
    crosshair.setAttribute('visibility', 'visible');
    marker.setAttribute('visibility', finite(values[index]) ? 'visible' : 'hidden');
    if (finite(values[index])) {
      marker.setAttribute('cx', String(x));
      marker.setAttribute('cy', String(100 - ((values[index] - low) / (high - low)) * 90));
    }
    svg.setAttribute('aria-valuenow', String(index));
    svg.setAttribute(
      'aria-valuetext',
      `${monthLabel(months[index])}, ` +
        (finite(values[index]) ? `${fmt(values[index])} ${unit}` : 'Missing'),
    );
  }
  const indexAt = (event) => {
    const bounds = svg.getBoundingClientRect(),
      x = ((event.clientX - bounds.left) / bounds.width) * 320;
    return Math.max(
      0,
      Math.min(values.length - 1, Math.round(((x - 8) / 304) * (values.length - 1))),
    );
  };
  svg.onpointermove = (event) => show(indexAt(event));
  svg.onpointerleave = () => show(pinned);
  svg.onclick = (event) => {
    pinned = indexAt(event);
    show(pinned);
  };
  svg.onfocus = () => show(pinned ?? latest);
  svg.onblur = () => show(pinned);
  svg.onkeydown = (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape'].includes(event.key)) return;
    event.preventDefault();
    if (event.key === 'Escape') {
      pinned = null;
      show(null);
      return;
    }
    pinned =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? values.length - 1
          : Math.max(
              0,
              Math.min(values.length - 1, current + (event.key === 'ArrowLeft' ? -1 : 1)),
            );
    show(pinned);
  };
  show(null);
}

/** Return displayed series for the selected comparison product. */
function availableSeries() {
  const series = displayedSeries().filter((s) => categoryOf(s) === state.compareProduct);
  return state.compareProduct === 'gasoline' ? orderGasoline(series) : series;
}
/** Return IDs of the first three primary series for the current product. */
function defaultCompareSeries() {
  return availableSeries()
    .filter(isPrimarySeries)
    .slice(0, 3)
    .map((s) => s.id);
}
/** Render comparison choices and discard selected IDs outside the current product. */
function renderPicker() {
  hideHelp();
  const available = availableSeries();
  state.selected = state.selected.filter((id) => available.some((s) => s.id === id));
  const moreOpen = $('#more-series')?.open || false;
  const primary = available.filter(isPrimarySeries),
    extra = available.filter((s) => !isPrimarySeries(s));
  const chip = (s) => {
    const checked = state.selected.includes(s.id) ? 'checked' : '';
    const title = s.product === 'gasoline' ? seriesHelp(s) : fullSeriesLabel(s);
    const help = ['gasoline', 'crude_oil', 'gas'].includes(categoryOf(s))
      ? helpButton(seriesHelp(s), seriesLabel(s) + ' details')
      : '';
    return (
      '<span class="series-option"><label class="series-chip ' +
      `${checked}" title="${escapeHTML(title)}">` +
      `<input type="checkbox" value="${escapeHTML(s.id)}" ${checked}>` +
      `${seriesSwatch(s.id)}${escapeHTML(seriesLabel(s))}</label>${help}</span>`
    );
  };
  $('#series-picker').innerHTML =
    primary.map(chip).join('') +
    (extra.length
      ? `<details id="more-series" class="more-series" ${moreOpen ? 'open' : ''}` +
        '><summary>More series</summary><div class="series-picker">' +
        `${extra.map(chip).join('')}</div></details>`
      : '');
  $$('#series-picker input').forEach(
    (input) =>
      (input.onchange = () => {
        state.selected = $$('#series-picker input:checked').map((el) => el.value);
        renderCompare();
      }),
  );
}
/** Validate selected dates and series, fetch their prices and render the comparison. */
async function renderCompare() {
  const sequence = ++compareSequence;
  compareController?.abort();
  compareController = new AbortController();
  $('#chart-error').textContent = '';
  $('#chart-tooltip').hidden = true;
  $$('[data-mode]').forEach((button) => {
    button.classList.toggle('active', button.dataset.mode === state.mode);
    button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode));
  });
  $('#base-month-label').hidden = state.mode !== 'index';
  AtlasMonthPicker.sync();
  if (!state.ready) {
    emptyCompare('Awaiting data');
    return;
  }
  renderPicker();
  const start = $('#start-date').value,
    end = $('#end-date').value;
  if (
    !validMonth(start) ||
    !validMonth(end) ||
    start > end ||
    start < $('#start-date').min ||
    end > $('#end-date').max
  ) {
    emptyCompare('Select valid months within the available range.');
    $('#chart-error').textContent = 'Start month must not be after end month.';
    return;
  }
  if (state.mode === 'index' && !validMonth($('#base-month').value)) {
    emptyCompare('Select a valid base month.');
    return;
  }
  if (!state.selected.length) {
    emptyCompare('Select at least one series to compare.');
    return;
  }
  emptyCompare('Loading prices…');
  $('#mode-note').textContent =
    state.mode === 'index'
      ? `Base month: ${monthLabel($('#base-month').value)} = 100`
      : state.mode === 'usd'
        ? 'USD in standard units; months without conversion data remain blank.'
        : 'Original currency and units.';
  try {
    const response = await getJSON(
      priceURL(state.selected, state.mode, start, end),
      compareController.signal,
    );
    if (sequence !== compareSequence) return;
    response.series = (response.series || [])
      .filter((s) => state.selected.includes(s.id))
      .map((s) => ({
        ...s,
        values: (response.months || []).map((_, i) => (finite(s.values?.[i]) ? s.values[i] : null)),
      }));
    state.response = response;
    const warnings = [...new Set(response.series.map((s) => s.warning).filter(Boolean))];
    $('#chart-error').textContent = warnings.join('; ');
    renderCharts();
  } catch (error) {
    if (error.name === 'AbortError' || sequence !== compareSequence) return;
    emptyCompare('Could not load prices');
    $('#chart-error').innerHTML =
      'Prices are temporarily unavailable. ' +
      '<button class="text-button" id="retry-prices">Reload</button>';
    $('#retry-prices').onclick = renderCompare;
  }
}
/** Return current response series grouped by compatible display units. */
function chartGroups() {
  const response = state.response;
  if (!response) return [];
  const groups = new Map();
  response.series.forEach((series) => {
    const meta = metadata.get(series.id) || {};
    const key =
      response.mode === 'index'
        ? 'index'
        : response.mode === 'native'
          ? JSON.stringify([meta.currency ?? series.currency, meta.unit ?? series.unit])
          : JSON.stringify([
              meta.standard_unit || series.display_unit || series.id,
              series.display_unit || 'USD',
            ]);
    const label =
      response.mode === 'index'
        ? `${monthLabel(response.base_month || $('#base-month').value)} = 100`
        : series.display_unit || [series.currency, series.unit].filter(Boolean).join(' / ');
    if (!groups.has(key)) groups.set(key, { label, series: [] });
    groups.get(key).series.push(series);
  });
  return [...groups.values()];
}
/** Render grouped history charts and the currently selected same-month comparison. */
function renderCharts() {
  const response = state.response;
  if (!response) return;
  const groups = chartGroups(),
    months = response.months || [];
  if (!groups.length || !months.length) {
    emptyCompare('No prices available in this range.');
    return;
  }
  $('#chart-unit').textContent =
    groups.length > 1
      ? response.mode === 'native'
        ? 'Grouped by currency and unit'
        : 'Grouped by standard unit'
      : groups[0].label;
  const narrow = window.innerWidth < 760,
    split = groups.length > 1;
  $('#line-chart').innerHTML =
    `<div class="${split ? 'native-chart-grid' : 'single-chart'}">` +
    `${groups
      .map((group, index) => {
        const width = split || narrow ? 440 : 1100;
        const height = split || narrow ? 280 : 340;
        const title = split ? `<p class="native-title">${escapeHTML(group.label)}</p>` : '';
        const legend = group.series
          .map((s) => {
            const label = seriesLabel(metadata.get(s.id) || s);
            return `<span>${seriesSwatch(s.id)}${escapeHTML(label)}</span>`;
          })
          .join('');
        return (
          '<section class="chart-group">' +
          title +
          lineChart(group, index, width, height) +
          `<div class="chart-legend">${legend}</div></section>`
        );
      })
      .join('')}` +
    '</div>';
  bindChartHover(groups);
  renderBars();
}
/** Return a group history SVG using its group index and requested pixel dimensions. */
function lineChart(group, groupIndex, width, height) {
  const months = state.response.months,
    numbers = group.series.flatMap((s) => s.values).filter(finite);
  if (!numbers.length) return '<p class="empty-state">No prices available in this range.</p>';
  let low = Math.min(...numbers),
    high = Math.max(...numbers);
  const pad = (high - low || Math.abs(high) * 0.1 || 1) * 0.15;
  low -= pad;
  high += pad;
  const left = 65,
    right = width - 25,
    top = 26,
    bottom = height - 40;
  let svg = '';
  for (let j = 0; j <= 4; j++) {
    const y = top + ((bottom - top) * j) / 4,
      value = high - ((high - low) * j) / 4;
    svg +=
      `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}` +
      `" class="chart-grid"/><text x="${left - 10}" y="${y + 4}" text-anchor="end">` +
      escapeHTML(
        value.toLocaleString('en-US', {
          maximumFractionDigits: Math.abs(value) >= 100 ? 0 : 1,
        }),
      ) +
      '</text>';
  }
  const ticks = Math.min(width < 500 ? 2 : 5, months.length - 1);
  for (let j = 0; j <= ticks; j++) {
    const index = ticks ? Math.round(((months.length - 1) * j) / ticks) : 0,
      x =
        months.length === 1
          ? (left + right) / 2
          : left + (index / (months.length - 1)) * (right - left);
    svg +=
      `<text x="${x}" y="${height - 10}" text-anchor="` +
      `${j === ticks && ticks ? 'end' : 'middle'}">` +
      `${escapeHTML(monthLabel(months[index]))}</text>`;
  }
  group.series.forEach((series) => {
    const style = seriesStyle(series.id);
    let path = '',
      open = false;
    series.values.forEach((value, index) => {
      if (!finite(value)) {
        open = false;
        return;
      }
      const x =
          months.length === 1
            ? (left + right) / 2
            : left + (index / (months.length - 1)) * (right - left),
        y = bottom - ((value - low) / (high - low)) * (bottom - top);
      path += `${open ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`;
      open = true;
      if (!finite(series.values[index - 1]) && !finite(series.values[index + 1]))
        svg += `<circle cx="${x}" cy="${y}" r="3" fill="${style.color}"/>`;
    });
    svg +=
      `<path d="${path}" class="series-line" stroke="${style.color}" ` +
      `stroke-dasharray="${style.dash}"/>`;
  });
  return (
    `<svg class="chart-svg" viewBox="0 0 ${width} ${height}` +
    `" tabindex="0" role="slider" aria-label="${escapeHTML(group.label)}` +
    ' price history; use the arrow keys to select a month, then Enter to ' +
    `compare" aria-valuemin="0" aria-valuemax="${months.length - 1}" aria-valuenow="` +
    `${months.length - 1}" aria-valuetext="${monthLabel(months.at(-1))}" data-group="` +
    `${groupIndex}" data-width="${width}">${svg}` +
    `<line class="chart-selection" x1="0" x2="0" y1="${top}" y2="${bottom}` +
    '" stroke="#adc9df" stroke-width="1" stroke-dasharray="4 4" ' +
    `visibility="hidden"/><rect x="${left}" y="${top}" width="${right - left}` +
    `" height="${bottom - top}" fill="transparent" class="chart-hit"/></svg>`
  );
}
/** Bind grouped charts to pointer tooltips, keyboard readings and month selection. */
function bindChartHover(groups) {
  const response = state.response;
  $$('.chart-svg').forEach((svg) => {
    let current = Math.max(0, response.months.indexOf(state.barMonth));
    const width = Number(svg.dataset.width),
      group = groups[Number(svg.dataset.group)];
    const indexAt = (event) => {
      const rect = svg.getBoundingClientRect(),
        x = ((event.clientX - rect.left) / rect.width) * width;
      return Math.max(
        0,
        Math.min(
          response.months.length - 1,
          Math.round(((x - 65) / (width - 90)) * (response.months.length - 1)),
        ),
      );
    };
    const describe = (index) => {
      current = index;
      svg.setAttribute('aria-valuenow', String(index));
      svg.setAttribute('aria-valuetext', monthLabel(response.months[index]));
    };
    const select = (index) => {
      describe(index);
      state.barMonth = response.months[index];
      $('#chart-tooltip').hidden = true;
      renderBars();
      markChartMonth();
    };
    describe(state.barMonth ? current : response.months.length - 1);
    svg.onpointermove = (event) => {
      const index = indexAt(event),
        tip = $('#chart-tooltip');
      describe(index);
      tip.innerHTML =
        `<p class="tooltip-date">${escapeHTML(monthLabel(response.months[index]))}</p>` +
        group.series
          .map(
            (series) =>
              `<p><span style="color:${color(series.id)}">` +
              `${escapeHTML(seriesLabel(metadata.get(series.id) || series))}</span>　` +
              `${finite(series.values[index]) ? fmt(series.values[index]) : 'Missing'} ` +
              `${escapeHTML(group.label)}</p>`,
          )
          .join('');
      tip.hidden = false;
      tip.style.left =
        Math.max(8, Math.min(innerWidth - tip.offsetWidth - 12, event.clientX + 16)) + 'px';
      tip.style.top =
        Math.max(10, Math.min(innerHeight - tip.offsetHeight - 12, event.clientY - 20)) + 'px';
    };
    svg.onpointerleave = svg.onblur = () => ($('#chart-tooltip').hidden = true);
    svg.onclick = (event) => select(indexAt(event));
    svg.onkeydown = (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter', ' '].includes(event.key)) return;
      event.preventDefault();
      if (event.key === 'Enter' || event.key === ' ') {
        select(current);
        return;
      }
      describe(
        event.key === 'Home'
          ? 0
          : event.key === 'End'
            ? response.months.length - 1
            : Math.max(
                0,
                Math.min(
                  response.months.length - 1,
                  current + (event.key === 'ArrowLeft' ? -1 : 1),
                ),
              ),
      );
    };
  });
  markChartMonth();
}
/** Position selection markers at the current comparison month, or hide them. */
function markChartMonth() {
  const months = state.response?.months || [],
    index = months.indexOf(state.barMonth);
  $$('.chart-svg').forEach((svg) => {
    const line = svg.querySelector('.chart-selection'),
      width = Number(svg.dataset.width);
    line.setAttribute('visibility', index < 0 ? 'hidden' : 'visible');
    const x =
      months.length === 1 ? (width + 40) / 2 : 65 + (index / (months.length - 1)) * (width - 90);
    line.setAttribute('x1', String(x));
    line.setAttribute('x2', String(x));
  });
}
/** Render same-month bars from the selected month, retaining missing values. */
function renderBars() {
  const index = state.response?.months.indexOf(state.barMonth) ?? -1;
  $('.bar-panel').hidden = index < 0;
  if (index < 0) return;
  const groups = chartGroups();
  $('#bar-month-label').textContent = monthLabel(state.barMonth);
  $('#bar-unit').textContent =
    groups.length > 1
      ? 'Grouped by unit; bar lengths are not comparable across groups.'
      : groups[0]?.label || '';
  $('#bar-chart').innerHTML = groups
    .map((group) => {
      const values = group.series.map((s) => s.values[index]).filter(finite),
        low = Math.min(0, ...values),
        high = Math.max(0, ...values),
        span = high - low || 1,
        zero = ((0 - low) / span) * 100;
      return (
        '<section class="bar-group">' +
        `${groups.length > 1 ? `<p class="native-title">${escapeHTML(group.label)}</p>` : ''}` +
        `${group.series
          .map((series) => {
            const value = series.values[index],
              position = finite(value) ? ((value - low) / span) * 100 : zero;
            return (
              '<div class="bar-row"><span>' +
              `${escapeHTML(seriesLabel(metadata.get(series.id) || series))}` +
              `</span><div class="bar-track"><span class="bar-zero" style="left:${zero}` +
              `%"></span><div class="bar-fill" style="left:${Math.min(zero, position)}%;width:` +
              `${Math.abs(position - zero)}%;background:${color(series.id)}` +
              `"></div></div><span class="bar-value">${finite(value) ? fmt(value) : 'Missing'}` +
              '</span></div>'
            );
          })
          .join('')}` +
        '</section>'
      );
    })
    .join('');
}
/** Render a deduplicated source table for the currently displayed series. */
function renderSources() {
  const rows = new Map(),
    countryOrder = ['US', 'FR', 'JP', 'CL', 'NZ'];
  displayedSeries().forEach((series) => {
    const codes =
      series.market_scope === 'international_benchmark'
        ? series.reference_for?.length
          ? series.reference_for
          : [null]
        : series.country_code
          ? [series.country_code]
          : series.reference_for?.length
            ? series.reference_for
            : [null];
    codes.forEach((code) => {
      const category = categoryOf(series),
        reference = !series.country_code;
      const key = JSON.stringify([
        code,
        category,
        series.source_name,
        series.source_url,
        reference,
      ]);
      if (rows.has(key)) return;
      const name = code
        ? catalog.countries.find((country) => country.code === code)?.name || code
        : 'Global benchmark';
      rows.set(key, { code, category, name, reference, series });
    });
  });
  const sorted = [...rows.values()].sort((a, b) => {
    const order = (code) =>
      countryOrder.includes(code) ? countryOrder.indexOf(code) : countryOrder.length;
    return (
      order(a.code) - order(b.code) ||
      countryCategories.findIndex((c) => c.id === a.category) -
        countryCategories.findIndex((c) => c.id === b.category) ||
      a.series.source_name.localeCompare(b.series.source_name)
    );
  });
  $('#price-sources').innerHTML = sorted.length
    ? '<div class="sources-table-wrap"><table class="sources-table"><thead><tr>' +
      '<th scope="col">Country</th><th scope="col">Category</th><th scope="col">' +
      'Source</th></tr></thead><tbody>' +
      `${sorted
        .map(
          (row) =>
            `<tr><td>${escapeHTML(row.name)}</td><td>` +
            `${countryCategories.find((c) => c.id === row.category).name}` +
            `${row.reference ? ' (benchmark)' : ''}</td><td>${sourceLink(row.series)}` +
            '</td></tr>',
        )
        .join('')}` +
      '</tbody></table></div>'
    : '<p>Awaiting data</p>';
}
/** Display a named application page and synchronize navigation and the URL hash. */
function showPage(page) {
  hideHelp();
  AtlasMonthPicker.close();
  $('#chart-tooltip').hidden = true;
  $('#landing').hidden = true;
  $('#app').hidden = false;
  $$('.page').forEach((section) => {
    section.hidden = section.id !== page;
    section.classList.toggle('active', section.id === page);
  });
  $$('[data-page]').forEach((button) => {
    button.classList.toggle('active', button.dataset.page === page);
    button.setAttribute('aria-current', button.dataset.page === page ? 'page' : 'false');
  });
  if (page === 'compare') renderCompare();
  if (page === 'explore') {
    closeCountry();
    setView([0, 0, 1200, 560]);
  }
  window.scrollTo({ top: 0, behavior: 'instant' });
  history.replaceState(null, '', '#' + page);
}
$('#enter').onclick = () => showPage('explore');
$('#home').onclick = () => {
  AtlasMonthPicker.close();
  $('#landing').hidden = false;
  $('#app').hidden = true;
  $('#chart-tooltip').hidden = true;
  history.replaceState(null, '', location.pathname);
};
$$('[data-page]').forEach((button) => (button.onclick = () => showPage(button.dataset.page)));
$('#retry-data').onclick = loadData;
$('#exit-country-focus').onclick = () => closeCountry(true);
$('#zoom-in').onclick = () => zoom(0.75);
$('#zoom-out').onclick = () => zoom(1.33);
$('#compare-product').onchange = (event) => {
  state.compareProduct = event.target.value;
  state.selected = defaultCompareSeries();
  if ($('#more-series')) $('#more-series').open = false;
  renderCompare();
};
$$('[data-mode]').forEach(
  (button) =>
    (button.onclick = () => {
      state.mode = button.dataset.mode;
      renderCompare();
    }),
);
['start-date', 'end-date', 'base-month'].forEach(
  (id) => ($('#' + id).onchange = () => renderCompare()),
);
$$('[data-sources]').forEach((button) => (button.onclick = () => $('#sources-dialog').showModal()));
$('#close-sources').onclick = () => $('#sources-dialog').close();
$('#sources-dialog').onclick = (event) => {
  if (event.target === $('#sources-dialog')) {
    const rect = event.target.getBoundingClientRect();
    if (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
      event.target.close();
  }
};
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !$('#country-panel').hidden && !$('#sources-dialog').open)
    closeCountry(true);
});
document.addEventListener('pointerover', (event) => {
  const button = event.target.closest?.('.help-tip');
  if (button) showHelp(button);
});
document.addEventListener('pointerout', (event) => {
  const button = event.target.closest?.('.help-tip');
  if (button && !button.contains(event.relatedTarget) && document.activeElement !== button)
    hideHelp();
});
document.addEventListener('focusin', (event) => {
  const button = event.target.closest?.('.help-tip');
  if (button) showHelp(button);
});
document.addEventListener('focusout', (event) => {
  if (event.target.closest?.('.help-tip')) hideHelp();
});
document.addEventListener('click', (event) => {
  const button = event.target.closest?.('.help-tip');
  if (button) {
    event.preventDefault();
    showHelp(button);
  } else hideHelp();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') hideHelp();
});
document.addEventListener('scroll', hideHelp, true);
window.addEventListener('resize', hideHelp);
let lastNarrow = window.innerWidth < 760;
window.addEventListener('resize', () => {
  const narrow = window.innerWidth < 760;
  if (narrow !== lastNarrow) {
    lastNarrow = narrow;
    renderCharts();
  }
  if (state.country) focusCountry(state.country);
});
renderMaps();
const initial = location.hash.slice(1);
if (['explore', 'compare', 'about'].includes(initial)) showPage(initial);
loadData();
loadInfrastructure();
