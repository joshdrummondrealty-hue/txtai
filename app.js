'use strict';

const state = {
  map: null, layers: {}, activeLayer: 'satellite',
  parcelLayer: null, selectedMarker: null,
  settings: {}, debounceTimer: null, suggestController: null,
};

const TILE_LAYERS = {
  satellite: {
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: '© Esri, Maxar, Earthstar Geographics', maxZoom: 20,
  },
  street: {
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors', maxZoom: 19,
  },
  topo: {
    url: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
    attribution: '© OpenTopoMap contributors', maxZoom: 17,
  },
};

document.addEventListener('DOMContentLoaded', () => { loadSettings(); initMap(); bindUI(); });

function loadSettings() {
  try { state.settings = JSON.parse(localStorage.getItem('landsearch_settings') || '{}'); }
  catch (_) { state.settings = {}; }
  state.activeLayer = state.settings.defaultLayer || 'satellite';
  const dk = document.getElementById('default-layer');
  const uk = document.getElementById('unit-pref');
  if (dk) dk.value = state.settings.defaultLayer || 'satellite';
  if (uk) uk.value = state.settings.units || 'imperial';
  if (state.settings.regridKey) document.getElementById('regrid-key').value = state.settings.regridKey;
}

function saveSettings() {
  state.settings.regridKey    = document.getElementById('regrid-key').value.trim();
  state.settings.defaultLayer = document.getElementById('default-layer').value;
  state.settings.units        = document.getElementById('unit-pref').value;
  localStorage.setItem('landsearch_settings', JSON.stringify(state.settings));
  const msg = document.getElementById('settings-saved');
  msg.classList.remove('hidden');
  setTimeout(() => msg.classList.add('hidden'), 2000);
}

function initMap() {
  const map = L.map('map', { center: [39.5, -98.35], zoom: 5, zoomControl: false });
  state.map = map;
  Object.entries(TILE_LAYERS).forEach(([key, cfg]) => {
    state.layers[key] = L.tileLayer(cfg.url, { attribution: cfg.attribution, maxZoom: cfg.maxZoom, subdomains: 'abc' });
  });
  state.layers[state.activeLayer].addTo(map);
  updateLayerBtns(state.activeLayer);
  state.parcelLayer = L.geoJSON(null, {
    style: () => ({ color: '#3fb950', weight: 1.5, fillColor: 'rgba(63,185,80,.12)', fillOpacity: 1 }),
    onEachFeature: (feat, layer) => {
      layer.on('click', () => { const c = layer.getBounds().getCenter(); handleMapClick(c.lat, c.lng); });
    },
  }).addTo(map);
  map.on('click', e => handleMapClick(e.latlng.lat, e.latlng.lng));
}

function switchLayer(key) {
  if (key === state.activeLayer) return;
  state.map.removeLayer(state.layers[state.activeLayer]);
  state.layers[key].addTo(state.map);
  state.activeLayer = key;
  updateLayerBtns(key);
}

function updateLayerBtns(active) {
  document.querySelectorAll('.layer-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.layer === active));
}

function bindUI() {
  const input = document.getElementById('search-input');
  input.addEventListener('input', () => {
    clearTimeout(state.debounceTimer);
    const q = input.value.trim();
    if (!q) { hideSuggestions(); return; }
    state.debounceTimer = setTimeout(() => fetchSuggestions(q), 320);
  });
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { hideSuggestions(); executeSearch(input.value.trim()); }
    if (e.key === 'Escape') { hideSuggestions(); input.blur(); }
  });
  document.getElementById('clear-search').addEventListener('click', () => { input.value = ''; hideSuggestions(); input.focus(); });
  document.querySelectorAll('.layer-btn').forEach(btn => btn.addEventListener('click', () => switchLayer(btn.dataset.layer)));
  document.getElementById('gps-btn').addEventListener('click', locateUser);
  document.getElementById('locate-btn').addEventListener('click', locateUser);
  document.getElementById('zoom-in').addEventListener('click',  () => state.map.zoomIn());
  document.getElementById('zoom-out').addEventListener('click', () => state.map.zoomOut());
  document.getElementById('close-sidebar').addEventListener('click', closeSidebar);
  document.getElementById('settings-btn').addEventListener('click', openSettings);
  document.getElementById('close-settings').addEventListener('click', closeSettings);
  document.getElementById('save-settings').addEventListener('click', saveSettings);
  document.getElementById('backdrop').addEventListener('click', () => { closeSidebar(); closeSettings(); });
  document.addEventListener('click', e => { if (!e.target.closest('.search-wrapper')) hideSuggestions(); });
}

function locateUser() {
  if (!navigator.geolocation) { alert('Geolocation not supported.'); return; }
  showLoading('Getting your location…');
  navigator.geolocation.getCurrentPosition(
    pos => { state.map.setView([pos.coords.latitude, pos.coords.longitude], 16); handleMapClick(pos.coords.latitude, pos.coords.longitude); },
    err => { hideLoading(); alert('Location error: ' + err.message); },
    { enableHighAccuracy: true, timeout: 10000 }
  );
}

async function fetchSuggestions(query) {
  if (state.suggestController) state.suggestController.abort();
  state.suggestController = new AbortController();
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(query)}&format=json&limit=6&addressdetails=1`,
      { signal: state.suggestController.signal, headers: { 'Accept-Language': 'en' } });
    renderSuggestions(await res.json());
  } catch (e) { if (e.name !== 'AbortError') console.warn('Suggestion error', e); }
}

function renderSuggestions(results) {
  const ul = document.getElementById('suggestions');
  ul.innerHTML = '';
  if (!results.length) { hideSuggestions(); return; }
  results.forEach(r => {
    const li = document.createElement('li');
    const parts = r.display_name.split(', ');
    li.innerHTML = `<span class="sug-icon"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg></span><span class="sug-text"><span class="sug-main">${escHtml(parts.slice(0,2).join(', '))}</span><span class="sug-sub">${escHtml(parts.slice(2).join(', '))}</span></span>`;
    li.addEventListener('click', () => { document.getElementById('search-input').value = r.display_name; hideSuggestions(); flyToResult(r); });
    ul.appendChild(li);
  });
  ul.classList.remove('hidden');
}

function hideSuggestions() { document.getElementById('suggestions').classList.add('hidden'); }

async function executeSearch(query) {
  if (!query) return;
  showLoading('Searching…');
  try {
    const res  = await fetch(`https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(query)}&format=json&limit=1&addressdetails=1`, { headers: { 'Accept-Language': 'en' } });
    const data = await res.json();
    if (!data.length) { hideLoading(); alert('No results found.'); return; }
    flyToResult(data[0]);
  } catch (e) { hideLoading(); console.error(e); }
}

function flyToResult(r) {
  const lat = parseFloat(r.lat), lng = parseFloat(r.lon);
  state.map.flyTo([lat, lng], 16, { animate: true, duration: 1.2 });
  setTimeout(() => handleMapClick(lat, lng), 1400);
}

async function handleMapClick(lat, lng) {
  showLoading('Loading property data…');
  document.getElementById('click-hint').style.opacity = '0';
  placeMarker(lat, lng);
  try {
    const [nominatim, fcc, overpass, elevation, regrid] = await Promise.allSettled([
      fetchNominatim(lat, lng), fetchFCC(lat, lng), fetchOverpass(lat, lng),
      fetchElevation(lat, lng), fetchRegrid(lat, lng),
    ]);
    const data = {
      lat, lng,
      nominatim: nominatim.status === 'fulfilled' ? nominatim.value : null,
      fcc:       fcc.status       === 'fulfilled' ? fcc.value       : null,
      overpass:  overpass.status  === 'fulfilled' ? overpass.value  : null,
      elevation: elevation.status === 'fulfilled' ? elevation.value : null,
      regrid:    regrid.status    === 'fulfilled' ? regrid.value    : null,
    };
    renderParcelPolygons(data.overpass, data.regrid);
    renderSidebar(data);
  } catch (e) { console.error(e); } finally { hideLoading(); }
}

async function fetchNominatim(lat, lng) {
  const res = await fetch(`https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lng}&format=json&addressdetails=1&extratags=1`, { headers: { 'Accept-Language': 'en' } });
  if (!res.ok) throw new Error('Nominatim');
  return res.json();
}

async function fetchFCC(lat, lng) {
  const res = await fetch(`https://geo.fcc.gov/api/census/block/find?latitude=${lat}&longitude=${lng}&format=json&showall=true`);
  if (!res.ok) throw new Error('FCC');
  return res.json();
}

async function fetchOverpass(lat, lng) {
  const query = `[out:json][timeout:20];(way(around:400,${lat},${lng})["landuse"];way(around:400,${lat},${lng})["natural"~"^(wood|water|grassland|scrub|beach)$"];way(around:400,${lat},${lng})["boundary"="cadastral"];way(around:200,${lat},${lng})["building"];relation(around:400,${lat},${lng})["landuse"];);out body;>;out skel qt;`;
  const res = await fetch('https://overpass-api.de/api/interpreter', {
    method: 'POST', body: 'data=' + encodeURIComponent(query),
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  });
  if (!res.ok) throw new Error('Overpass');
  return osmToGeoJSON(await res.json());
}

async function fetchElevation(lat, lng) {
  const res = await fetch(`https://api.open-elevation.com/api/v1/lookup?locations=${lat},${lng}`);
  if (!res.ok) throw new Error('Elevation');
  const data = await res.json();
  return data.results?.[0]?.elevation ?? null;
}

async function fetchRegrid(lat, lng) {
  const key = state.settings.regridKey;
  if (!key) return null;
  const res = await fetch(`https://app.regrid.com/api/v2/parcels/point?lat=${lat}&lon=${lng}&token=${key}&return_geometry=true&return_field_labels=true`);
  if (!res.ok) return null;
  return res.json();
}

function osmToGeoJSON(osm) {
  const nodes = {}; const features = [];
  osm.elements.forEach(el => { if (el.type === 'node') nodes[el.id] = [el.lon, el.lat]; });
  osm.elements.forEach(el => {
    if (el.type === 'way' && el.nodes) {
      const coords = el.nodes.map(id => nodes[id]).filter(Boolean);
      if (coords.length < 3) return;
      if (coords[0][0] !== coords[coords.length-1][0]) coords.push(coords[0]);
      features.push({ type: 'Feature', properties: el.tags || {}, geometry: { type: 'Polygon', coordinates: [coords] } });
    }
  });
  return { type: 'FeatureCollection', features };
}

function renderParcelPolygons(overpassGeoJSON, regridData) {
  state.parcelLayer.clearLayers();
  if (regridData?.parcels?.features?.length) { state.parcelLayer.addData(regridData.parcels); return; }
  if (overpassGeoJSON?.features?.length) state.parcelLayer.addData(overpassGeoJSON);
}

function placeMarker(lat, lng) {
  if (state.selectedMarker) state.map.removeLayer(state.selectedMarker);
  state.selectedMarker = L.marker([lat, lng], { icon: L.divIcon({ className: 'prop-marker', iconSize: [14,14] }), zIndexOffset: 1000 }).addTo(state.map);
}

function renderSidebar(data) {
  const { lat, lng, nominatim: nom, fcc, elevation, regrid } = data;
  const el = document.getElementById('property-content');
  const addr    = nom?.address || {};
  const regProp = regrid?.parcels?.features?.[0]?.properties;
  const units   = state.settings.units || 'imperial';
  const street  = [addr.house_number, addr.road].filter(Boolean).join(' ');
  const city    = addr.city || addr.town || addr.village || addr.county || '';
  const fullAddr = [street, city, addr.state, addr.postcode].filter(Boolean).join(', ');
  const county   = fcc?.County?.name  || addr.county || '—';
  const stateFull= fcc?.State?.name   || addr.state  || '—';
  const fips     = fcc?.Block?.FIPS   || '—';
  const tract    = fcc?.Block?.FIPS   ? fcc.Block.FIPS.slice(0,11) : '—';
  const landUse  = regProp?.usedesc || data.overpass?.features?.[0]?.properties?.landuse || data.overpass?.features?.[0]?.properties?.building || '—';
  const acres    = regProp?.ll_gisacre ? formatArea(parseFloat(regProp.ll_gisacre), units) : '—';
  const owner    = regProp?.owner     || '—';
  const apn      = regProp?.parcelnumb|| '—';
  const zoning   = regProp?.zoning    || '—';
  const elevStr  = elevation != null ? (units==='imperial' ? `${Math.round(elevation*3.28084).toLocaleString()} ft` : `${Math.round(elevation).toLocaleString()} m`) : '—';
  const dataSource = regProp ? 'Regrid (parcel data)' : 'OpenStreetMap / Nominatim / FCC';

  el.innerHTML = `
    <div class="prop-address">${escHtml(fullAddr || nom?.display_name || 'Unknown Location')}</div>
    <div class="prop-coords">${lat.toFixed(6)}, ${lng.toFixed(6)}</div>
    <div class="info-grid">
      <div class="info-card"><div class="label">County</div><div class="value" title="${escHtml(county)}">${escHtml(county)}</div></div>
      <div class="info-card"><div class="label">State</div><div class="value">${escHtml(stateFull)}</div></div>
      <div class="info-card"><div class="label">Acreage</div><div class="value accent">${escHtml(acres)}</div></div>
      <div class="info-card"><div class="label">Elevation</div><div class="value">${escHtml(elevStr)}</div></div>
      ${owner !== '—' ? `<div class="info-card full"><div class="label">Owner</div><div class="value">${escHtml(owner)}</div></div>` : ''}
    </div>
    <div class="section-title">Parcel</div>
    <div class="data-row"><span class="key">APN / Parcel #</span><span class="val mono">${escHtml(apn)}</span></div>
    <div class="data-row"><span class="key">Zoning</span><span class="val">${escHtml(zoning)}</span></div>
    <div class="data-row"><span class="key">Land Use</span><span class="val">${escHtml(String(landUse))}</span></div>
    <div class="section-title">Census</div>
    <div class="data-row"><span class="key">FIPS Block</span><span class="val mono">${escHtml(fips)}</span></div>
    <div class="data-row"><span class="key">Census Tract</span><span class="val mono">${escHtml(tract)}</span></div>
    ${fcc?.Congressional?.districtId ? `<div class="data-row"><span class="key">Congressional District</span><span class="val">${escHtml(fcc.Congressional.districtId)}</span></div>` : ''}
    <div class="section-title">Location</div>
    <div class="data-row"><span class="key">Latitude</span><span class="val mono">${lat.toFixed(7)}</span></div>
    <div class="data-row"><span class="key">Longitude</span><span class="val mono">${lng.toFixed(7)}</span></div>
    ${addr.country ? `<div class="data-row"><span class="key">Country</span><span class="val">${escHtml(addr.country)}</span></div>` : ''}
    <div class="action-row">
      <button class="action-btn outline" onclick="copyCoords(${lat},${lng})">Copy Coords</button>
      <button class="action-btn outline" onclick="openStreetView(${lat},${lng})">Street View</button>
      <button class="action-btn filled" onclick="shareProp(${lat},${lng})">Share</button>
    </div>
    <div class="parcel-source"><div class="dot"></div>Data: ${escHtml(dataSource)}${!state.settings.regridKey ? ' — <a href="#" onclick="openSettings();return false;" style="color:var(--accent2)">Add Regrid key</a> for owner data' : ''}</div>
  `;
  openSidebar();
}

function escHtml(s) {
  if (s == null) return '';
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#039;');
}

function formatArea(acres, units) {
  if (units === 'metric') { const ha = acres * 0.404686; return ha < 1 ? `${(ha*10000).toFixed(0)} m²` : `${ha.toFixed(2)} ha`; }
  return acres < 1 ? `${(acres*43560).toFixed(0)} sq ft` : `${acres.toFixed(2)} ac`;
}

function copyCoords(lat, lng) {
  navigator.clipboard.writeText(`${lat.toFixed(7)}, ${lng.toFixed(7)}`).then(() => alert('Copied!')).catch(() => prompt('Coordinates:', `${lat.toFixed(7)}, ${lng.toFixed(7)}`));
}
function openStreetView(lat, lng) { window.open(`https://www.google.com/maps?layer=c&cbll=${lat},${lng}`, '_blank', 'noopener'); }
function shareProp(lat, lng) {
  const url = `${location.origin}${location.pathname}?lat=${lat}&lng=${lng}`;
  if (navigator.share) navigator.share({ title: 'Property Location', url });
  else navigator.clipboard.writeText(url).then(() => alert('Link copied!')).catch(() => prompt('Share:', url));
}

function openSidebar()  { document.getElementById('sidebar').classList.remove('hidden'); document.getElementById('backdrop').classList.remove('hidden'); }
function closeSidebar() { document.getElementById('sidebar').classList.add('hidden');    document.getElementById('backdrop').classList.add('hidden'); }
function openSettings() { document.getElementById('settings-panel').classList.remove('hidden'); document.getElementById('backdrop').classList.remove('hidden'); }
function closeSettings(){ document.getElementById('settings-panel').classList.add('hidden'); if (document.getElementById('sidebar').classList.contains('hidden')) document.getElementById('backdrop').classList.add('hidden'); }
function showLoading(msg) { const el = document.getElementById('loading'); el.querySelector('span').textContent = msg || 'Loading…'; el.classList.remove('hidden'); }
function hideLoading()    { document.getElementById('loading').classList.add('hidden'); }

(function checkDeepLink() {
  const p = new URLSearchParams(location.search);
  const lat = parseFloat(p.get('lat')), lng = parseFloat(p.get('lng'));
  if (!isNaN(lat) && !isNaN(lng)) {
    document.addEventListener('DOMContentLoaded', () => { state.map.setView([lat,lng],16); setTimeout(()=>handleMapClick(lat,lng),600); }, {once:true});
  }
})();