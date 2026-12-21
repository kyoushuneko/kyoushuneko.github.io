/* Licensed Kyoushuneko Merchants directory & world map (/where-to-buy/).
   Uses self-hosted d3-geo + topojson-client (zero third-party CDN calls). */
(function () {
  var initEl = document.getElementById('merchant-init');
  var box = document.getElementById('map');
  var stage = document.getElementById('map-stage');
  var list = document.getElementById('seller-list');
  var regionBar = document.getElementById('region-btns');
  var countryBar = document.getElementById('country-chips');
  var searchInput = document.getElementById('merchant-search');
  var searchClear = document.getElementById('merchant-search-clear');
  var nearestBtn = document.getElementById('merchant-nearest');
  var statusEl = document.getElementById('merchant-status');
  var countryCountEl = document.getElementById('merchant-country-count');
  var tooltipEl = document.getElementById('map-tooltip');
  var finderEl = document.querySelector('.seller-finder');
  if (!initEl || !list || !regionBar) return;

  var cfg;
  try { cfg = JSON.parse(initEl.textContent || '{}'); } catch (e) { return; }

  var VIEWS = cfg.views || { World: [[-165, -50], [178, 72]] };
  var OFFICIAL_STORES = Array.isArray(cfg.officialStores) ? cfg.officialStores : [];
  var MERCHANTS_API = cfg.apiUrl || '';
  var WORLD_URL = cfg.worldUrl || '/assets/world-110m.json';
  var REGION_ORDER = ['Europe', 'North America', 'Oceania', 'Australia', 'Asia', 'South America', 'Other'];
  var COUNTRY_ALIASES = {
    'united kingdom': 'UK',
    'u.k.': 'UK',
    'great britain': 'UK',
    'gb': 'UK',
    'uk': 'UK',
    'united states': 'USA',
    'united states of america': 'USA',
    'u.s.a.': 'USA',
    'u.s.': 'USA',
    'us': 'USA',
    'usa': 'USA'
  };
  var SEARCH_EXPANSIONS = {
    'UK': 'uk united kingdom britain england',
    'USA': 'usa us united states america'
  };
  var BASE_W = 1000, BASE_H = 520;

  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var merchants = [];
  var landPathD = '';
  var baseProj = null;
  var currentVb = null;
  var animRaf = 0;

  var state = {
    region: 'World',
    country: '',
    query: '',
    nearest: null,
    activeId: null
  };

  function normalizeCountry(c) {
    var raw = String(c || '').trim();
    if (!raw) return '';
    return COUNTRY_ALIASES[raw.toLowerCase()] || raw;
  }

  function merchantHref(m) {
    var keys = ['url', 'href', 'otherUrls', 'fb', 'ig', 'tiktok'];
    for (var i = 0; i < keys.length; i++) {
      var v = String(m[keys[i]] || '').trim();
      if (/^https?:\/\//i.test(v)) return v;
    }
    var em = String(m.customerEmail || m.email || '').trim();
    return em && em.indexOf('@') > 0 ? 'mailto:' + em : '';
  }

  function safeLogo(v) {
    var s = String(v || '').trim();
    if (/^data:image\/(webp|jpeg|jpg|png);base64,[A-Za-z0-9+/=]+$/i.test(s)) return s;
    if (/^(https?:\/\/|\/icons\/)/i.test(s)) return s;
    return '';
  }

  function storeInitials(name) {
    var w = String(name || '').match(/[A-Za-z0-9]+/g) || [];
    return (w.length >= 2 ? w[0][0] + w[1][0] : (w[0] || '').slice(0, 2)).toUpperCase() || 'KM';
  }

  function makeLogoNode(name, logo, size) {
    if (logo) {
      var wrap = document.createElement('span');
      wrap.className = 'seller-logo';
      var img = document.createElement('img');
      img.src = logo;
      img.alt = '';
      img.width = size || 40;
      img.height = size || 40;
      img.loading = 'lazy';
      img.decoding = 'async';
      img.addEventListener('error', function () {
        wrap.replaceWith(makeLogoNode(name, '', size));
      });
      wrap.appendChild(img);
      return wrap;
    }
    var fb = document.createElement('span');
    fb.className = 'seller-logo seller-logo-fallback';
    fb.setAttribute('aria-hidden', 'true');
    fb.textContent = storeInitials(name);
    return fb;
  }

  function haversineKm(lat1, lng1, lat2, lng2) {
    var R = 6371;
    var toRad = Math.PI / 180;
    var dLat = (lat2 - lat1) * toRad;
    var dLng = (lng2 - lng1) * toRad;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * toRad) * Math.cos(lat2 * toRad) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function formatDistance(km) {
    if (km == null || !isFinite(km)) return '';
    if (km < 10) return '< 10 km';
    if (km < 100) return '~' + (Math.round(km / 5) * 5) + ' km';
    if (km < 1000) return '~' + (Math.round(km / 10) * 10) + ' km';
    return '~' + (Math.round(km / 100) * 100).toLocaleString() + ' km';
  }

  function normalizeRow(m, id) {
    var name = String(m.store || m.name || '').trim();
    if (!name) return null;
    var countryRaw = String(m.country || '').trim();
    var country = normalizeCountry(countryRaw);
    var city = String(m.city || '').trim();
    var st = String(m.state || '').trim();
    var place = String(m.location || m.place || [city, st, countryRaw].filter(Boolean).join(', ')).trim();
    var region = String(m.region || 'Other').trim() || 'Other';
    var lat = typeof m.lat === 'number' && isFinite(m.lat) ? m.lat : null;
    var lng = typeof m.lng === 'number' && isFinite(m.lng) ? m.lng : null;
    var searchHay = [
      name, place, city, st, countryRaw, country, region,
      SEARCH_EXPANSIONS[country] || ''
    ].join(' ').toLowerCase();
    return {
      id: id,
      name: name,
      logo: safeLogo(m.logo),
      href: merchantHref(m),
      place: place,
      city: city,
      state: st,
      country: country,
      countryRaw: countryRaw,
      region: region,
      lat: lat,
      lng: lng,
      official: Boolean(m.official),
      searchHay: searchHay
    };
  }

  function buildMerchantList(rawList) {
    var seen = {};
    var rows = [];
    for (var i = 0; i < rawList.length; i++) {
      var item = rawList[i];
      var name = String(item.store || item.name || '').trim();
      if (!name) continue;
      seen[name.toLowerCase().replace(/[^a-z0-9]/g, '')] = true;
      var norm = normalizeRow(item, 0);
      if (norm) rows.push(norm);
    }
    for (var j = 0; j < OFFICIAL_STORES.length; j++) {
      var off = OFFICIAL_STORES[j];
      var key = String(off.store || off.name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
      if (!seen[key]) {
        var offNorm = normalizeRow(off, 0);
        if (offNorm) rows.push(offNorm);
      }
    }
    rows.sort(function (a, b) {
      var ra = REGION_ORDER.indexOf(a.region), rb = REGION_ORDER.indexOf(b.region);
      return (ra < 0 ? 9 : ra) - (rb < 0 ? 9 : rb) || a.name.localeCompare(b.name);
    });
    for (var k = 0; k < rows.length; k++) rows[k].id = k;
    return rows;
  }

  function getFiltered() {
    var q = state.query.trim().toLowerCase();
    var terms = q ? q.split(/\s+/).filter(Boolean) : [];
    var out = merchants.filter(function (m) {
      if (state.region !== 'World' && m.region !== state.region) return false;
      if (state.country && m.country !== state.country) return false;
      for (var i = 0; i < terms.length; i++) {
        if (m.searchHay.indexOf(terms[i]) === -1) return false;
      }
      return true;
    });
    if (state.nearest) {
      var uLat = state.nearest.lat, uLng = state.nearest.lng;
      out = out.slice().sort(function (a, b) {
        var da = a.lat != null && a.lng != null ? haversineKm(uLat, uLng, a.lat, a.lng) : Infinity;
        var db = b.lat != null && b.lng != null ? haversineKm(uLat, uLng, b.lat, b.lng) : Infinity;
        return da - db || a.name.localeCompare(b.name);
      });
    }
    return out;
  }

  function updateCountryCount() {
    if (!countryCountEl) return;
    var set = {};
    for (var i = 0; i < merchants.length; i++) {
      if (merchants[i].country) set[merchants[i].country] = true;
    }
    var n = Object.keys(set).length;
    if (n > 0) countryCountEl.textContent = String(n);
  }

  function renderRegionButtons() {
    var counts = { World: merchants.length };
    var regionsUsed = [];
    for (var i = 0; i < merchants.length; i++) {
      var r = merchants[i].region;
      if (!counts[r]) { counts[r] = 0; regionsUsed.push(r); }
      counts[r]++;
    }
    if (state.region !== 'World' && !counts[state.region]) state.region = 'World';
    regionBar.innerHTML = '';
    var listRegions = ['World'].concat(regionsUsed);
    for (var j = 0; j < listRegions.length; j++) {
      var reg = listRegions[j];
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'region-btn';
      btn.dataset.region = reg;
      btn.setAttribute('aria-pressed', String(reg === state.region));
      var label = reg === 'World' ? 'All regions' : reg;
      btn.appendChild(document.createTextNode(label + ' '));
      var badge = document.createElement('span');
      badge.className = 'btn-count';
      badge.textContent = '(' + counts[reg] + ')';
      btn.appendChild(badge);
      regionBar.appendChild(btn);
    }
  }

  function renderCountryChips() {
    if (!countryBar) return;
    var pool = state.region === 'World' ? merchants : merchants.filter(function (m) { return m.region === state.region; });
    var counts = {};
    for (var i = 0; i < pool.length; i++) {
      var c = pool[i].country;
      if (!c) continue;
      counts[c] = (counts[c] || 0) + 1;
    }
    var countries = Object.keys(counts).sort(function (a, b) {
      return counts[b] - counts[a] || a.localeCompare(b);
    });
    if (state.country && !counts[state.country]) state.country = '';
    countryBar.innerHTML = '';
    if (countries.length <= 1) {
      countryBar.hidden = true;
      return;
    }
    countryBar.hidden = false;
    for (var j = 0; j < countries.length; j++) {
      var cName = countries[j];
      var chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'country-chip';
      chip.dataset.country = cName;
      chip.setAttribute('aria-pressed', String(state.country === cName));
      chip.textContent = cName + ' (' + counts[cName] + ')';
      countryBar.appendChild(chip);
    }
  }

  function renderList(filtered) {
    list.innerHTML = '';
    if (!filtered.length) {
      var empty = document.createElement('li');
      empty.className = 'finder-empty';
      empty.textContent = 'No licensed merchants match your filter.';
      list.appendChild(empty);
      return;
    }
    for (var i = 0; i < filtered.length; i++) {
      var m = filtered[i];
      var li = document.createElement('li');
      li.dataset.i = String(m.id);
      li.dataset.region = m.region;
      if (m.official) li.dataset.official = '1';
      if (m.id === state.activeId) li.classList.add('on');

      var row;
      if (m.href) {
        row = document.createElement('a');
        row.href = m.href;
        if (!/^mailto:/i.test(m.href)) {
          row.target = '_blank';
          row.rel = 'noopener';
        }
      } else {
        row = document.createElement('div');
      }
      row.className = 'seller-row';
      row.appendChild(makeLogoNode(m.name, m.logo, 40));

      var meta = document.createElement('div');
      meta.className = 'seller-meta';
      var titleEl = document.createElement('strong');
      titleEl.textContent = m.name;
      meta.appendChild(titleEl);

      var placeText = m.place;
      if (state.nearest && m.lat != null && m.lng != null) {
        var dist = formatDistance(haversineKm(state.nearest.lat, state.nearest.lng, m.lat, m.lng));
        placeText = placeText ? placeText + ' · ' + dist : dist;
      }
      var sp = document.createElement('span');
      sp.textContent = placeText;
      meta.appendChild(sp);
      row.appendChild(meta);

      var chev = document.createElement('span');
      chev.className = 'seller-open';
      chev.setAttribute('aria-hidden', 'true');
      chev.textContent = '›';
      row.appendChild(chev);

      li.appendChild(row);
      list.appendChild(li);
    }
  }

  function updateStatus(filteredCount, extraMsg) {
    if (!statusEl) return;
    if (extraMsg) {
      statusEl.textContent = extraMsg;
      return;
    }
    var parts = ['Showing ' + filteredCount + ' of ' + merchants.length + ' licensed merchants'];
    if (state.nearest) parts.push('sorted nearest to you');
    statusEl.textContent = parts.join(' · ');
  }

  /* ---- Map projection & smooth viewBox animation ---- */
  function initBaseProjection(worldTopo) {
    if (!window.d3 || !window.topojson) return false;
    var land = window.topojson.feature(worldTopo, worldTopo.objects.land);
    baseProj = window.d3.geoNaturalEarth1().fitExtent([[12, 12], [BASE_W - 12, BASE_H - 12]], land);
    landPathD = window.d3.geoPath(baseProj)(land);
    return Boolean(landPathD);
  }

  function projectLngLat(lng, lat) {
    if (!baseProj) return null;
    return baseProj([lng, lat]);
  }

  function boxToViewBox(minX, minY, maxX, maxY, padFrac) {
    var W = (box && box.clientWidth) || 640;
    var H = (box && box.clientHeight) || 380;
    var aspect = W / Math.max(H, 1);
    var bw = Math.max(maxX - minX, 20);
    var bh = Math.max(maxY - minY, 14);
    var pad = padFrac != null ? padFrac : 0.12;
    bw *= (1 + pad * 2);
    bh *= (1 + pad * 2);
    var cx = (minX + maxX) / 2;
    var cy = (minY + maxY) / 2;
    if (bw / bh > aspect) {
      bh = bw / aspect;
    } else {
      bw = bh * aspect;
    }
    bw = Math.min(bw, BASE_W);
    bh = Math.min(bh, BASE_H * 1.15);
    return [cx - bw / 2, cy - bh / 2, bw, bh];
  }

  function viewBoxForRegion(reg) {
    var v = VIEWS[reg] || VIEWS.World;
    var corners = [v[0], v[1], [v[0][0], v[1][1]], [v[1][0], v[0][1]]];
    var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (var i = 0; i < corners.length; i++) {
      var xy = projectLngLat(corners[i][0], corners[i][1]);
      if (!xy) continue;
      if (xy[0] < minX) minX = xy[0];
      if (xy[1] < minY) minY = xy[1];
      if (xy[0] > maxX) maxX = xy[0];
      if (xy[1] > maxY) maxY = xy[1];
    }
    if (!isFinite(minX)) return [0, 0, BASE_W, BASE_H];
    return boxToViewBox(minX, minY, maxX, maxY, 0.04);
  }

  function viewBoxForPoints(pts) {
    if (!pts.length) return viewBoxForRegion(state.region);
    var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (var i = 0; i < pts.length; i++) {
      var xy = projectLngLat(pts[i].lng, pts[i].lat);
      if (!xy) continue;
      if (xy[0] < minX) minX = xy[0];
      if (xy[1] < minY) minY = xy[1];
      if (xy[0] > maxX) maxX = xy[0];
      if (xy[1] > maxY) maxY = xy[1];
    }
    if (!isFinite(minX)) return viewBoxForRegion(state.region);
    if (maxX - minX < 18 && maxY - minY < 12) {
      minX -= 10; maxX += 10; minY -= 7; maxY += 7;
    }
    return boxToViewBox(minX, minY, maxX, maxY, 0.2);
  }

  /* Deterministically nudge overlapping pins apart by a few pixels so every merchant stays clickable. */
  function spreadPins(pts, vb, W, H, minSepPx) {
    var scale = Math.min(W / vb[2], H / vb[3]);
    var items = [];
    for (var i = 0; i < pts.length; i++) {
      var m = pts[i];
      var xy = projectLngLat(m.lng, m.lat);
      if (!xy) continue;
      var sx = (xy[0] - vb[0]) * scale;
      var sy = (xy[1] - vb[1]) * scale;
      items.push({ m: m, origBx: xy[0], origBy: xy[1], origSx: sx, origSy: sy, sx: sx, sy: sy });
    }
    /* First place exact/co-located points on a tiny fixed ring so pairwise repulsion has clean vectors. */
    var used = new Array(items.length);
    for (var a = 0; a < items.length; a++) {
      if (used[a]) continue;
      var stack = [a];
      for (var b = a + 1; b < items.length; b++) {
        if (!used[b] && Math.hypot(items[b].sx - items[a].sx, items[b].sy - items[a].sy) < 1.5) {
          stack.push(b);
          used[b] = true;
        }
      }
      if (stack.length > 1) {
        var r = minSepPx * (stack.length === 2 ? 0.52 : 0.62);
        for (var u = 0; u < stack.length; u++) {
          var ang = (u * Math.PI * 2 / stack.length) - Math.PI / 2;
          var p = items[stack[u]];
          p.sx += Math.cos(ang) * r;
          p.sy += Math.sin(ang) * r;
        }
      }
    }
    /* Iterative symmetric repulsion in screen px keeps nearby pins (UK, Poland, US Midwest) distinct. */
    for (var iter = 0; iter < 10; iter++) {
      var moved = false;
      for (var p1 = 0; p1 < items.length; p1++) {
        for (var p2 = p1 + 1; p2 < items.length; p2++) {
          var dx = items[p2].sx - items[p1].sx;
          var dy = items[p2].sy - items[p1].sy;
          var d = Math.hypot(dx, dy);
          if (d < minSepPx) {
            var ux, uy;
            if (d < 0.001) {
              var fa = (p1 + p2) * 2.39996;
              ux = Math.cos(fa);
              uy = Math.sin(fa);
            } else {
              ux = dx / d;
              uy = dy / d;
            }
            var push = (minSepPx - d) * 0.52;
            items[p1].sx -= ux * push;
            items[p1].sy -= uy * push;
            items[p2].sx += ux * push;
            items[p2].sy += uy * push;
            moved = true;
          }
        }
      }
      if (!moved) break;
    }
    return items.map(function (it) {
      return {
        m: it.m,
        bx: it.origBx + (it.sx - it.origSx) / scale,
        by: it.origBy + (it.sy - it.origSy) / scale
      };
    });
  }

  function showTooltip(text, bx, by) {
    if (!tooltipEl || !box || !currentVb) return;
    var W = box.clientWidth, H = box.clientHeight;
    if (!W || !H) return;
    var scale = Math.min(W / currentVb[2], H / currentVb[3]);
    var offX = (W - currentVb[2] * scale) / 2;
    var offY = (H - currentVb[3] * scale) / 2;
    var sx = offX + (bx - currentVb[0]) * scale;
    var sy = offY + (by - currentVb[1]) * scale;
    tooltipEl.textContent = text;
    tooltipEl.hidden = false;
    var tw = tooltipEl.offsetWidth || 120;
    var left = Math.max(8, Math.min(W - tw - 8, sx - tw / 2));
    var top = sy - 38;
    if (top < 8) top = sy + 16;
    tooltipEl.style.left = left.toFixed(1) + 'px';
    tooltipEl.style.top = top.toFixed(1) + 'px';
  }

  function hideTooltip() {
    if (tooltipEl) tooltipEl.hidden = true;
  }

  function drawMap(vbOverride) {
    if (!box || !landPathD || !baseProj) return;
    var W = box.clientWidth, H = box.clientHeight;
    if (!W || !H) return;
    var vb = vbOverride || currentVb || viewBoxForRegion(state.region);
    currentVb = vb;
    var filtered = getFiltered();
    var geoMerchants = filtered.filter(function (m) { return m.lat != null && m.lng != null; });
    var isPhone = window.matchMedia && window.matchMedia('(max-width: 899px)').matches;
    var scale = Math.min(W / vb[2], H / vb[3]);
    var pxToVb = 1 / scale;
    var isWorld = vb[2] > 600;
    var pinRPx = isWorld ? (isPhone ? 4 : 5) : (isPhone ? 5.5 : 6.5);
    var hitRPx = isPhone ? (isWorld ? 13 : 14) : 12;
    var minSepPx = isPhone ? (isWorld ? 9.5 : 13) : 12.5;
    var pins = spreadPins(geoMerchants, vb, W, H, minSepPx);

    var svgNS = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('width', String(W));
    svg.setAttribute('height', String(H));
    svg.setAttribute('viewBox', vb.map(function (n) { return n.toFixed(2); }).join(' '));
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');

    var landEl = document.createElementNS(svgNS, 'path');
    landEl.setAttribute('class', 'land');
    landEl.setAttribute('vector-effect', 'non-scaling-stroke');
    landEl.setAttribute('d', landPathD);
    svg.appendChild(landEl);

    /* Render invisible 24-28px tap targets underneath visible dots so no halo covers a neighbor's dot. */
    var hitsLayer = document.createElementNS(svgNS, 'g');
    var dotsLayer = document.createElementNS(svgNS, 'g');
    svg.appendChild(hitsLayer);
    svg.appendChild(dotsLayer);

    pins.forEach(function (p) {
      var m = p.m;
      var tip = m.name + (m.place ? ' · ' + m.place : '');
      function onEnter() {
        showTooltip(tip, p.bx, p.by);
        highlightListRow(m.id, true);
        highlightPinForMerchant(m.id, true);
      }
      function onLeave() {
        hideTooltip();
        highlightListRow(m.id, false);
        highlightPinForMerchant(-1, false);
      }
      function onPick() { selectMerchant(m.id, true); }

      var hit = document.createElementNS(svgNS, 'circle');
      hit.setAttribute('class', 'pin-hit');
      hit.setAttribute('cx', p.bx.toFixed(2));
      hit.setAttribute('cy', p.by.toFixed(2));
      hit.setAttribute('r', (hitRPx * pxToVb).toFixed(2));
      hit.dataset.i = String(m.id);
      hit.addEventListener('mouseenter', onEnter);
      hit.addEventListener('mouseleave', onLeave);
      hit.addEventListener('click', onPick);
      hitsLayer.appendChild(hit);

      var g = document.createElementNS(svgNS, 'g');
      g.setAttribute('class', 'pin-group' + (m.id === state.activeId ? ' on' : ''));
      g.setAttribute('role', 'button');
      g.setAttribute('tabindex', '0');
      g.setAttribute('aria-label', m.name + (m.place ? ' (' + m.place + ')' : '') + ' — highlight in list');
      g.dataset.i = String(m.id);

      var dot = document.createElementNS(svgNS, 'circle');
      dot.setAttribute('class', 'pin');
      dot.setAttribute('vector-effect', 'non-scaling-stroke');
      dot.setAttribute('cx', p.bx.toFixed(2));
      dot.setAttribute('cy', p.by.toFixed(2));
      dot.setAttribute('r', (pinRPx * pxToVb).toFixed(2));
      g.appendChild(dot);

      var title = document.createElementNS(svgNS, 'title');
      title.textContent = m.name + (m.place ? ' (' + m.place + ')' : '');
      g.appendChild(title);

      g.addEventListener('mouseenter', onEnter);
      g.addEventListener('mouseleave', onLeave);
      g.addEventListener('focus', onEnter);
      g.addEventListener('blur', onLeave);
      g.addEventListener('click', onPick);
      g.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(); }
      });
      dotsLayer.appendChild(g);
    });

    box.innerHTML = '';
    box.appendChild(svg);
  }

  function animateToViewBox(nextVb) {
    if (!nextVb) return;
    if (animRaf) { cancelAnimationFrame(animRaf); animRaf = 0; }
    if (reduceMotion || !currentVb) {
      drawMap(nextVb);
      return;
    }
    var from = currentVb.slice();
    var start = performance.now();
    var dur = 320;
    var svg = box && box.querySelector('svg');
    if (!svg) { drawMap(nextVb); return; }
    function step(now) {
      var t = Math.min(1, (now - start) / dur);
      var ease = 1 - Math.pow(1 - t, 3);
      var cur = [
        from[0] + (nextVb[0] - from[0]) * ease,
        from[1] + (nextVb[1] - from[1]) * ease,
        from[2] + (nextVb[2] - from[2]) * ease,
        from[3] + (nextVb[3] - from[3]) * ease
      ];
      currentVb = cur;
      svg.setAttribute('viewBox', cur.map(function (n) { return n.toFixed(2); }).join(' '));
      if (t < 1) {
        animRaf = requestAnimationFrame(step);
      } else {
        animRaf = 0;
        drawMap(nextVb);
      }
    }
    animRaf = requestAnimationFrame(step);
  }

  function highlightListRow(id, on) {
    var li = list.querySelector('li[data-i="' + id + '"]');
    if (li) li.classList.toggle('hot', Boolean(on));
  }

  function highlightPinForMerchant(id, on) {
    if (!box) return;
    box.querySelectorAll('.pin-group').forEach(function (g) {
      g.classList.toggle('hot', Boolean(on) && g.dataset.i === String(id));
    });
  }

  function selectMerchant(id, scrollRow) {
    hideTooltip();
    state.activeId = id;
    list.querySelectorAll('li[data-i]').forEach(function (li) {
      li.classList.toggle('on', Number(li.dataset.i) === id);
    });
    if (box) {
      box.querySelectorAll('.pin-group').forEach(function (g) {
        g.classList.toggle('on', Number(g.dataset.i) === id);
      });
    }
    if (scrollRow) {
      var li = list.querySelector('li[data-i="' + id + '"]');
      if (li && typeof list.scrollTo === 'function') {
        var targetTop = li.offsetTop - Math.max(0, (list.clientHeight - li.offsetHeight) / 2);
        list.scrollTo({ top: Math.max(0, targetTop), behavior: reduceMotion ? 'auto' : 'smooth' });
      }
    }
  }

  function syncUI(opts) {
    var filtered = getFiltered();
    renderList(filtered);
    updateStatus(filtered.length);
    if (opts && opts.zoom) {
      var target = state.country
        ? viewBoxForPoints(filtered.filter(function (m) { return m.lat != null && m.lng != null; }))
        : viewBoxForRegion(state.region);
      animateToViewBox(target);
    } else {
      drawMap(currentVb);
    }
  }

  /* ---- Event bindings ---- */
  regionBar.addEventListener('click', function (e) {
    var b = e.target.closest('.region-btn');
    if (!b) return;
    state.region = b.dataset.region;
    state.country = '';
    regionBar.querySelectorAll('.region-btn').forEach(function (x) {
      x.setAttribute('aria-pressed', String(x.dataset.region === state.region));
    });
    renderCountryChips();
    syncUI({ zoom: true });
  });

  if (countryBar) {
    countryBar.addEventListener('click', function (e) {
      var c = e.target.closest('.country-chip');
      if (!c) return;
      state.country = state.country === c.dataset.country ? '' : c.dataset.country;
      countryBar.querySelectorAll('.country-chip').forEach(function (x) {
        x.setAttribute('aria-pressed', String(x.dataset.country === state.country));
      });
      syncUI({ zoom: true });
    });
  }

  if (searchInput) {
    searchInput.addEventListener('input', function () {
      state.query = searchInput.value || '';
      if (searchClear) searchClear.hidden = !state.query;
      syncUI({ zoom: false });
    });
  }
  if (searchClear && searchInput) {
    searchClear.addEventListener('click', function () {
      searchInput.value = '';
      state.query = '';
      searchClear.hidden = true;
      syncUI({ zoom: false });
      searchInput.focus();
    });
  }

  if (nearestBtn) {
    nearestBtn.addEventListener('click', function () {
      if (state.nearest) {
        state.nearest = null;
        nearestBtn.setAttribute('aria-pressed', 'false');
        syncUI({ zoom: false });
        return;
      }
      if (!navigator.geolocation) {
        updateStatus(getFiltered().length, 'Location is not supported by this browser.');
        return;
      }
      nearestBtn.disabled = true;
      updateStatus(getFiltered().length, 'Checking your approximate location in your browser…');
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          nearestBtn.disabled = false;
          state.nearest = { lat: pos.coords.latitude, lng: pos.coords.longitude };
          nearestBtn.setAttribute('aria-pressed', 'true');
          syncUI({ zoom: false });
        },
        function () {
          nearestBtn.disabled = false;
          nearestBtn.setAttribute('aria-pressed', 'false');
          updateStatus(getFiltered().length, 'Location permission declined — showing default order.');
        },
        { enableHighAccuracy: false, timeout: 8000, maximumAge: 600000 }
      );
    });
  }

  list.addEventListener('mouseover', function (e) {
    var li = e.target.closest('li[data-i]');
    if (!li) return;
    highlightPinForMerchant(Number(li.dataset.i), true);
  });
  list.addEventListener('mouseleave', function () {
    highlightPinForMerchant(-1, false);
  });
  list.addEventListener('focusin', function (e) {
    var li = e.target.closest('li[data-i]');
    if (!li) return;
    highlightPinForMerchant(Number(li.dataset.i), true);
  });
  list.addEventListener('focusout', function () {
    highlightPinForMerchant(-1, false);
  });
  list.addEventListener('click', function (e) {
    var li = e.target.closest('li[data-i]');
    if (!li) return;
    selectMerchant(Number(li.dataset.i), false);
  });

  function applyMerchants(rawList, keepView) {
    merchants = buildMerchantList(rawList);
    updateCountryCount();
    renderRegionButtons();
    renderCountryChips();
    var filtered = getFiltered();
    renderList(filtered);
    updateStatus(filtered.length);
    if (landPathD) {
      drawMap(keepView && currentVb ? currentVb : viewBoxForRegion(state.region));
    }
  }

  /* ---- Initial hydration ---- */
  applyMerchants(Array.isArray(cfg.merchants) ? cfg.merchants : [], false);

  if (box && window.d3 && window.topojson) {
    fetch(WORLD_URL)
      .then(function (r) { if (!r.ok) throw new Error('world'); return r.json(); })
      .then(function (w) {
        if (!initBaseProjection(w)) throw new Error('proj');
        currentVb = viewBoxForRegion(state.region);
        drawMap(currentVb);
        if (window.ResizeObserver) {
          new ResizeObserver(function () {
            currentVb = state.country
              ? viewBoxForPoints(getFiltered().filter(function (m) { return m.lat != null && m.lng != null; }))
              : viewBoxForRegion(state.region);
            drawMap(currentVb);
          }).observe(box);
        }
      })
      .catch(function () {
        if (stage) stage.hidden = true;
        if (finderEl) finderEl.classList.add('no-map');
      });
  } else {
    if (stage) stage.hidden = true;
    if (finderEl) finderEl.classList.add('no-map');
  }

  if (MERCHANTS_API) {
    fetch(MERCHANTS_API)
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.ok) return;
        var u = String(d.updated || '').slice(0, 10), t = document.getElementById('merchant-verified-date');
        if (/^\d{4}-\d{2}-\d{2}$/.test(u) && u > (cfg.updated || '') && t) {
          cfg.updated = u; t.textContent = u; t.dateTime = u; t.parentNode.hidden = false;
        }
        if (Array.isArray(d.merchants) && d.merchants.length) applyMerchants(d.merchants, true);
      })
      .catch(function () {});
  }
})();
