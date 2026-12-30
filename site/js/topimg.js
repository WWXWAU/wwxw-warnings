/* West WX Watchers — "share the top spots" image maker (25 Dec 2026, Tom: "I like this concept [the World page's map + table
   image]. Have this possible to download on the Obs page and Rainfall page not just the table").
   One panel for every page: Top 10 / Top 25, Square (1080×1080) / Story (1080×1920), Table / Map + table, a preview,
   and Share (phones) / Download / Copy. The map is its own small map drawn off screen (land, sea, borders, states)
   with the spots numbered, so it doesn't depend on what the page's own map is showing.

   WWXW_TOP.open({
     title: 'Hottest today',              // big header line
     sub: 'Western Australia',            // where (shown with "Top N" and when)
     when: 'Fri 25 Dec 3:40pm AWST',
     colour: '#C2410C',                   // header colour
     scale: 'temp' | 'rain' | 'wind' | 'plain',   // dot colours
     unit: '°C',
     credit: 'BoM, DPIRD & DWER stations',
     file: 'WWXW-Hottest-today',          // file name start
     logo: dataUri or url,                // light-on-dark logo
     rows: function (n) { return [{ nm, pl, v, vt, la, lng }] }   // top n, best first; vt = value text (optional)
   }) */
(function () {
  if (window.WWXW_TOP) return;
  var TC = [[-50, '#4c1d95'], [-30, '#5b21b6'], [-20, '#1e40af'], [-10, '#2563eb'], [0, '#60a5fa'], [10, '#5eead4'], [18, '#a3e635'], [25, '#facc15'], [30, '#fb923c'], [35, '#ef4444'], [40, '#b91c1c'], [45, '#7f1d1d']];
  var RC = [[0, '#bae6fd'], [5, '#38bdf8'], [15, '#2563eb'], [30, '#16a34a'], [60, '#eab308'], [100, '#ef4444'], [200, '#a21caf']];
  var GC = [[0, '#a7f3d0'], [40, '#34d399'], [60, '#facc15'], [80, '#f97316'], [100, '#dc2626'], [130, '#9d174d']];
  function step(sc, v) { var c = sc[0][1]; for (var i = 0; i < sc.length; i++) if (v >= sc[i][0]) c = sc[i][1]; return c; }
  function dot(scale, v) { return scale === 'temp' ? step(TC, v) : scale === 'rain' ? step(RC, v) : scale === 'wind' ? step(GC, v) : '#0E7C86'; }
  function fitText(x, t, w) { t = String(t == null ? '' : t); if (x.measureText(t).width <= w) return t; while (t.length > 1 && x.measureText(t + '…').width > w) t = t.slice(0, -1); return t + '…'; }
  function isDark() { var t = document.documentElement.getAttribute('data-theme'); if (t) return t === 'dark'; try { return localStorage.getItem('wwxw-theme') === 'dark'; } catch (e) { return false; } }
  function loadMapLib() {
    return new Promise(function (ok) {
      if (window.maplibregl) return ok(true);
      var s = document.createElement('script'); s.src = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js';
      s.onload = function () { ok(!!window.maplibregl); }; s.onerror = function () { ok(false); }; document.head.appendChild(s);
    });
  }

  // ---- the map: drawn straight onto a canvas from a small coastline / border file (site/js/basemap.json, Natural Earth,
  // public domain). 25 Dec (Tom: "speed it up making image"): no map engine, no tiles to download, so it's near instant.
  var BASE_URL = (function () { try { var s = document.currentScript && document.currentScript.src; if (s) return s.replace(/topimg\.js.*$/, 'basemap.json'); } catch (e) {} return 'https://westweatherwatchers.com/js/basemap.json'; })();
  var baseP = null;
  function base() {
    if (!baseP) baseP = fetch(BASE_URL).then(function (r) { return r.json(); }).then(function (j) {
      var dec = function (list) { return list.map(function (e) { var out = [], x = e[0], y = e[1]; out.push([x / j.s, y / j.s]); for (var i = 2; i < e.length; i += 2) { x += e[i]; y += e[i + 1]; out.push([x / j.s, y / j.s]); } return out; }); };
      var bb = function (list) { return list.map(function (r) { var a = 180, b = -180, c = 90, d = -90; r.forEach(function (q) { if (q[0] < a) a = q[0]; if (q[0] > b) b = q[0]; if (q[1] < c) c = q[1]; if (q[1] > d) d = q[1]; }); r.bb = [a, b, c, d]; return r; }); };
      return { land: bb(dec(j.land)), b0: bb(dec(j.b0)), b1: bb(dec(j.b1)) };   // 30 Dec: each ring's box, so rings off the picture are skipped
    }).catch(function () { baseP = null; return null; });
    return baseP;
  }
  base();   // fetch it as soon as the page loads, so the first image is quick too
  // 30 Dec (Tom: "can't read the numbers; need place names"): reference towns for the map, most important first
  var PLACES = 'Perth,-31.95,115.86;Darwin,-12.46,130.84;Adelaide,-34.93,138.6;Melbourne,-37.81,144.96;Sydney,-33.87,151.21;Brisbane,-27.47,153.03;Hobart,-42.88,147.33;Canberra,-35.28,149.13;Broome,-17.96,122.24;Port Hedland,-20.31,118.6;Karratha,-20.74,116.85;Kalgoorlie,-30.75,121.47;Geraldton,-28.78,114.61;Carnarvon,-24.88,113.66;Albany,-35.02,117.88;Esperance,-33.86,121.89;Bunbury,-33.33,115.64;Kununurra,-15.77,128.74;Exmouth,-21.93,114.13;Newman,-23.36,119.73;Alice Springs,-23.7,133.88;Cairns,-16.92,145.77;Townsville,-19.26,146.82;Mount Isa,-20.73,139.49;Katherine,-14.47,132.26;Tennant Creek,-19.65,134.19;Derby,-17.3,123.63;Halls Creek,-18.22,127.67;Fitzroy Crossing,-18.19,125.57;Tom Price,-22.69,117.79;Paraburdoo,-23.2,117.67;Onslow,-21.64,115.11;Meekatharra,-26.6,118.5;Mount Magnet,-28.06,117.85;Leonora,-28.88,121.33;Laverton,-28.63,122.4;Wiluna,-26.59,120.22;Norseman,-32.2,121.78;Merredin,-31.48,118.28;Northam,-31.65,116.67;Narrogin,-32.93,117.18;Katanning,-33.69,117.55;Busselton,-33.65,115.35;Mandurah,-32.53,115.72;Margaret River,-33.95,115.07;Manjimup,-34.24,116.15;Kalbarri,-27.71,114.16;Denham,-25.93,113.53;Coral Bay,-23.14,113.77;Gascoyne Junction,-25.05,115.21;Marble Bar,-21.17,119.74;Wyndham,-15.49,128.12;Eucla,-31.68,128.88;Southern Cross,-31.23,119.33;Moora,-30.64,116.0;Jurien Bay,-30.3,115.04;Lake Grace,-33.1,118.46;Ravensthorpe,-33.58,120.05;Warburton,-26.13,126.58;Giles,-25.03,128.3;Yulara,-25.24,130.99;Port Augusta,-32.49,137.77;Ceduna,-32.13,133.68;Coober Pedy,-29.01,134.75;Mildura,-34.19,142.16;Broken Hill,-31.95,141.47;Dubbo,-32.25,148.6;Bourke,-30.09,145.94;Rockhampton,-23.38,150.51;Mackay,-21.14,149.19;Longreach,-23.44,144.25;Charleville,-26.4,146.24;Birdsville,-25.9,139.35;Weipa,-12.63,141.88;Normanton,-17.67,141.08;Cloncurry,-20.71,140.51;London,51.51,-0.13;Paris,48.86,2.35;Madrid,40.42,-3.7;Rome,41.9,12.5;Berlin,52.52,13.4;Moscow,55.76,37.62;Cairo,30.04,31.24;Lagos,6.52,3.38;Nairobi,-1.29,36.82;Johannesburg,-26.2,28.05;Cape Town,-33.92,18.42;Riyadh,24.71,46.68;Dubai,25.2,55.27;Tehran,35.69,51.39;Karachi,24.86,67.0;Delhi,28.61,77.21;Mumbai,19.08,72.88;Kolkata,22.57,88.36;Bangkok,13.76,100.5;Singapore,1.35,103.82;Jakarta,-6.21,106.85;Manila,14.6,120.98;Hong Kong,22.32,114.17;Beijing,39.9,116.4;Shanghai,31.23,121.47;Tokyo,35.68,139.69;Seoul,37.57,126.98;Auckland,-36.85,174.76;Los Angeles,34.05,-118.24;Phoenix,33.45,-112.07;Denver,39.74,-104.99;Chicago,41.88,-87.63;New York,40.71,-74.01;Houston,29.76,-95.37;Miami,25.76,-80.19;Mexico City,19.43,-99.13;Bogota,4.71,-74.07;Lima,-12.05,-77.04;Sao Paulo,-23.55,-46.63;Rio de Janeiro,-22.91,-43.17;Buenos Aires,-34.6,-58.38;Santiago,-33.45,-70.67;Toronto,43.65,-79.38;Anchorage,61.22,-149.9;Reykjavik,64.15,-21.94;Istanbul,41.01,28.98;Baghdad,33.31,44.36;Kinshasa,-4.44,15.27;Addis Ababa,9.03,38.74;Khartoum,15.5,32.56;Algiers,36.75,3.06;Casablanca,33.57,-7.59;Dakar,14.72,-17.47'.split(';').map(function (t) { var a = t.split(','); return [a[0], +a[1], +a[2]]; });
  var mercY = function (la) { la = Math.max(-85, Math.min(85, la)); return Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)); };
  function snapMap(rows, w, h, dark) {
    w *= 2; h *= 2;   // callers pass half size (the old map's pixel ratio 2)
    return base().then(function (B) {
      var land = dark ? '#1B323B' : '#F3F6F4', water = dark ? '#0E2229' : '#C9E2EA', border = dark ? '#4E6E78' : '#9AAFB5', coast = dark ? '#2C4954' : '#B5CBD1';
      var pts = rows.filter(function (r) { return r.la != null && r.lng != null; });
      var x0 = 180, x1 = -180, y0 = 90, y1 = -90;
      pts.forEach(function (r) { x0 = Math.min(x0, r.lng); x1 = Math.max(x1, r.lng); y0 = Math.min(y0, r.la); y1 = Math.max(y1, r.la); });
      if (!pts.length) { x0 = -170; x1 = 190; y0 = -55; y1 = 75; }
      var minSpan = 2.6; if (x1 - x0 < minSpan) { var cx = (x0 + x1) / 2; x0 = cx - minSpan / 2; x1 = cx + minSpan / 2; }
      if (y1 - y0 < minSpan * 0.8) { var cy = (y0 + y1) / 2; y0 = cy - minSpan * 0.4; y1 = cy + minSpan * 0.4; }
      var pad = 50, X = function (lo) { return lo * Math.PI / 180; }, mx0 = X(x0), mx1 = X(x1), my0 = mercY(y0), my1 = mercY(y1);
      var k = Math.min((w - 2 * pad) / Math.max(mx1 - mx0, 1e-6), (h - 2 * pad) / Math.max(my1 - my0, 1e-6));
      var maxK = (w / (X(4)));  k = Math.min(k, maxK);   // never closer than ~4 degrees across
      var cxm = (mx0 + mx1) / 2, cym = (my0 + my1) / 2;
      var px = function (lo, la) { return [w / 2 + (X(lo) - cxm) * k, h / 2 - (mercY(la) - cym) * k]; };
      var c = document.createElement('canvas'); c.width = w; c.height = h; var x = c.getContext('2d');
      x.fillStyle = water; x.fillRect(0, 0, w, h);
      if (B) {
        var vx0 = cxm - w / 2 / k, vx1 = cxm + w / 2 / k, vy0 = cym - h / 2 / k, vy1 = cym + h / 2 / k;   // the view, in radians / mercator
        var lo0 = vx0 * 180 / Math.PI - 1, lo1 = vx1 * 180 / Math.PI + 1, la0 = Math.atan(Math.sinh(vy0)) * 180 / Math.PI - 1, la1 = Math.atan(Math.sinh(vy1)) * 180 / Math.PI + 1;
        var vis = function (r, sh) { var b = r.bb; return !b || (b[1] + sh >= lo0 && b[0] + sh <= lo1 && b[3] >= la0 && b[2] <= la1); };
        var path = function (ring, shift) { if (!vis(ring, shift)) return; for (var i = 0; i < ring.length; i++) { var q = px(ring[i][0] + shift, ring[i][1]); if (i) x.lineTo(q[0], q[1]); else x.moveTo(q[0], q[1]); } };
        var shifts = [0]; if (x1 > 170) shifts.push(360); if (x0 < -170) shifts.push(-360);
        x.fillStyle = land; x.strokeStyle = coast; x.lineWidth = 1.2; x.beginPath();
        shifts.forEach(function (sh) { B.land.forEach(function (r) { path(r, sh); x.closePath(); }); }); x.fill(); x.stroke();
        x.strokeStyle = border; x.setLineDash([7, 5]); x.lineWidth = 1.2; x.beginPath(); shifts.forEach(function (sh) { B.b1.forEach(function (r) { path(r, sh); }); }); x.stroke();
        x.setLineDash([]); x.lineWidth = 1.8; x.beginPath(); shifts.forEach(function (sh) { B.b0.forEach(function (r) { path(r, sh); }); }); x.stroke();
      }
      var at = rows.map(function (r) { if (r.la == null || r.lng == null) return null; var q = px(r.lng, r.la); return { x: q[0] / w, y: q[1] / h }; });
      var lab = PLACES.map(function (pl) { var q = px(pl[2], pl[1]); return { n: pl[0], x: q[0] / w, y: q[1] / h }; }).filter(function (l) { return l.x > 0.02 && l.x < 0.98 && l.y > 0.03 && l.y < 0.97; });
      return { c: c, at: at, lab: lab };
    });
  }

  // ---- numbered markers, pushed apart until none overlap, each tied back to a small dot on its real spot
  function markers(x, rows, at, X0, Y0, MW, MH, R, scale, dark, lab) {
    var P = [];
    rows.forEach(function (r, i) { var a = at[i]; if (!a) return; var px = X0 + a.x * MW, py = Y0 + a.y * MH; P.push({ i: i, ox: px, oy: py, x: px, y: py, c: dot(scale, r.v) }); });
    var gap = R * 2 + 3, lo = { x: X0 + R + 2, y: Y0 + R + 2 }, hi = { x: X0 + MW - R - 2, y: Y0 + MH - R - 2 };
    for (var it = 0; it < 400; it++) {
      var moved = false;
      for (var a = 0; a < P.length; a++) for (var b = a + 1; b < P.length; b++) {
        var p = P[a], q = P[b], dx = q.x - p.x, dy = q.y - p.y, d = Math.sqrt(dx * dx + dy * dy);
        if (d >= gap) continue;
        if (d < 0.01) { var ang = (b * 2.39996) % (2 * Math.PI); dx = Math.cos(ang); dy = Math.sin(ang); d = 1; }   // exactly on top: split in a set direction
        var push = (gap - d) / 2 + 0.3, ux = dx / d, uy = dy / d;
        p.x -= ux * push; p.y -= uy * push; q.x += ux * push; q.y += uy * push; moved = true;
      }
      P.forEach(function (p) { p.x += (p.ox - p.x) * 0.02; p.y += (p.oy - p.y) * 0.02; p.x = Math.max(lo.x, Math.min(hi.x, p.x)); p.y = Math.max(lo.y, Math.min(hi.y, p.y)); });
      if (!moved && it > 20) break;
    }
    var edge = dark ? '#16303A' : '#FFFFFF', line = dark ? 'rgba(226,238,240,.75)' : 'rgba(14,42,51,.7)';
    // place names: up to 12, never over a marker, its line or another name
    if (lab && lab.length) {
      var fs = Math.round(R * 0.72), boxes = P.map(function (p) { return [p.x - R - 4, p.y - R - 4, p.x + R + 4, p.y + R + 4]; }), shown = 0;
      P.forEach(function (p) { boxes.push([Math.min(p.x, p.ox) - 3, Math.min(p.y, p.oy) - 3, Math.max(p.x, p.ox) + 3, Math.max(p.y, p.oy) + 3]); });
      x.font = '600 ' + fs + 'px Lexend, sans-serif'; x.textBaseline = 'middle';
      var hit = function (b) { return boxes.some(function (o) { return b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]; }); };
      lab.forEach(function (l) {
        if (shown >= 12) return;
        var lx = X0 + l.x * MW, ly = Y0 + l.y * MH, tw = x.measureText(l.n).width;
        var opts = [[lx + 7, ly, 'left'], [lx - 7, ly, 'right']], ok = null;
        opts.some(function (o) { var b = o[2] === 'left' ? [o[0] - 10, ly - fs * 0.6, o[0] + tw + 2, ly + fs * 0.6] : [o[0] - tw - 2, ly - fs * 0.6, o[0] + 10, ly + fs * 0.6];
          if (b[0] < X0 || b[2] > X0 + MW || hit(b)) return false; ok = [o, b]; return true; });
        if (!ok) return;
        boxes.push(ok[1]); shown++;
        x.fillStyle = dark ? '#9DB6BD' : '#4A6470'; x.beginPath(); x.arc(lx, ly, Math.max(2.5, R * 0.14), 0, 7); x.fill();
        x.textAlign = ok[0][2]; x.lineWidth = Math.max(3, fs * 0.28); x.strokeStyle = dark ? 'rgba(14,34,41,.9)' : 'rgba(255,255,255,.92)'; x.strokeText(l.n, ok[0][0], ly);
        x.fillStyle = dark ? '#C9DADF' : '#2F4650'; x.fillText(l.n, ok[0][0], ly);
      });
      x.textAlign = 'left';
    }
    var lum = function (h) { var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(h || ''); if (!m) return 1; return (0.299 * parseInt(m[1], 16) + 0.587 * parseInt(m[2], 16) + 0.114 * parseInt(m[3], 16)) / 255; };
    P.forEach(function (p) {   // lines and real-spot dots first, under every marker
      if (Math.hypot(p.x - p.ox, p.y - p.oy) < R * 0.6) return;
      x.strokeStyle = line; x.lineWidth = 1.6; x.beginPath(); x.moveTo(p.ox, p.oy); x.lineTo(p.x, p.y); x.stroke();
      x.fillStyle = line; x.beginPath(); x.arc(p.ox, p.oy, 3.2, 0, 7); x.fill();
    });
    P.slice().reverse().forEach(function (p) {   // number 1 drawn last, on top
      x.fillStyle = p.c; x.strokeStyle = edge; x.lineWidth = 3; x.beginPath(); x.arc(p.x, p.y, R, 0, 7); x.fill(); x.stroke();
      x.fillStyle = lum(p.c) < 0.55 ? '#FFFFFF' : '#0b1a20'; x.font = '800 ' + Math.round(R * (p.i >= 9 ? 0.9 : 1.05)) + 'px Lexend, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';   // white on dark markers
      x.fillText(String(p.i + 1), p.x, p.y + 1);
    });
    x.textAlign = 'left';
  }

  // ---- the picture
  var _fontsP = null, _logoP = {};
  function fontsP() { if (!_fontsP) _fontsP = document.fonts && document.fonts.load ? Promise.all([document.fonts.load('800 30px Lexend'), document.fonts.load('500 20px Lexend')]).catch(function () {}) : Promise.resolve(); return _fontsP; }
  function logoP(u) { if (!u) return Promise.resolve(null); if (!_logoP[u]) _logoP[u] = new Promise(function (ok) { var i = new Image(); i.onload = function () { ok(i); }; i.onerror = function () { delete _logoP[u]; ok(null); }; i.src = u; }); return _logoP[u]; }
  try { fontsP(); } catch (e) {}
  // draw() -> PNG blob (as before); drawC() -> the canvas itself, so the preview shows before the PNG is encoded
  function draw(cfg, o) { return drawC(cfg, o).then(function (c) { return new Promise(function (ok) { c.toBlob(function (b) { ok(b); }, 'image/png'); }); }); }
  function drawC(cfg, o) {
    var seen = [], rows = (cfg.rows(o.n * 2) || []).filter(function (r) {   // the same station from two networks (same name, same place) once
      var nm = String(r.nm || '').toLowerCase().replace(/[^a-z0-9]/g, '');
      if (seen.some(function (q) { return q.nm === nm && Math.abs(q.la - r.la) < 0.05 && Math.abs(q.lng - r.lng) < 0.05; })) return false;
      seen.push({ nm: nm, la: r.la, lng: r.lng }); return true;
    }).slice(0, o.n), story = o.sz === 'st', withMap = o.m === 1, dark = isDark();
    var W = 1080, H = story ? 1920 : 1080, HEAD = story ? 214 : 132, FOOT = story ? 64 : 50, body = H - HEAD - FOOT;
    var mapH = withMap ? Math.round(body * (story ? 0.42 : (o.n > 10 ? 0.40 : 0.45))) : 0;
    var fonts = fontsP(), logo = logoP(cfg.logo);   // 30 Dec: loaded once, not per image
    return Promise.all([fonts, logo, withMap ? snapMap(rows, W / 2, mapH / 2, dark) : null]).then(function (a) {
      var LOGO = a[1], mapC = a[2];
      var bg = dark ? '#16303A' : '#FFFFFF', alt = dark ? '#1B3843' : '#F2F7F8', tx = dark ? '#E2EEF0' : '#0E2A33', mu = dark ? '#9DB6BD' : '#4A6470', ln = dark ? '#28434D' : '#DCE6E9';
      var c = document.createElement('canvas'); c.width = W; c.height = H; var x = c.getContext('2d');
      x.fillStyle = bg; x.fillRect(0, 0, W, H);
      x.fillStyle = cfg.colour || '#0E7C86'; x.fillRect(0, 0, W, HEAD);
      x.fillStyle = '#fff'; x.textBaseline = 'alphabetic'; x.textAlign = 'left';
      var lh = story ? 92 : 70, lw = LOGO ? LOGO.naturalWidth * lh / LOGO.naturalHeight : 0;
      if (lw > 300) { lw = 300; lh = LOGO.naturalHeight * lw / LOGO.naturalWidth; }
      if (LOGO) x.drawImage(LOGO, story ? 34 : W - lw - 30, story ? 22 : (HEAD - lh) / 2, lw, lh);
      var line2 = [cfg.sub, 'Top ' + o.n, cfg.when].filter(Boolean).join('  ·  ');
      if (story) {
        x.font = '800 44px Lexend, sans-serif'; x.fillText(fitText(x, cfg.title, W - 70), 36, 168);
        x.font = '500 22px Lexend, sans-serif'; x.globalAlpha = 0.9; x.fillText(fitText(x, line2, W - 70), 36, 198); x.globalAlpha = 1;
      } else {
        x.font = '800 38px Lexend, sans-serif'; x.fillText(fitText(x, cfg.title, W - lw - 80), 34, 62);
        x.font = '500 20px Lexend, sans-serif'; x.globalAlpha = 0.9; x.fillText(fitText(x, line2, W - lw - 80), 34, 98); x.globalAlpha = 1;
      }
      if (withMap) {
        x.fillStyle = dark ? '#0E2229' : '#C9E2EA'; x.fillRect(0, HEAD, W, mapH);
        if (mapC) { x.drawImage(mapC.c, 0, HEAD, W, mapH); markers(x, rows, mapC.at, 0, HEAD, W, mapH, story ? (o.n > 10 ? 24 : 30) : (o.n > 10 ? 18 : 23), cfg.scale, dark, mapC.lab); }
        x.fillStyle = ln; x.fillRect(0, HEAD + mapH, W, 2);
      }
      var ty = HEAD + mapH + (withMap ? 2 : 0), th = H - FOOT - ty, cols = (!story && withMap && o.n > 10) ? 2 : 1;
      var per = Math.ceil(o.n / cols), rh = story ? th / per : Math.min(th / per, 100), cw = W / cols;
      var big = rh >= 58 && cols === 1, pad = 26, sc = Math.max(0.85, Math.min(story ? 1.9 : 1.35, rh / (big ? 70 : 38)));
      rows.forEach(function (r, i) {
        var col = Math.floor(i / per), j = i % per, x0 = col * cw, y = ty + j * rh, mid = y + rh / 2, TW = cw;
        if (j % 2) { x.fillStyle = alt; x.fillRect(x0, y, TW, rh); }
        var fz = function (n) { return Math.round(n * sc) + 'px'; };
        x.fillStyle = i < 3 ? tx : mu; x.font = (big ? '800 ' + fz(26) : '700 ' + fz(17)) + ' Lexend, sans-serif'; x.textAlign = 'right'; x.textBaseline = 'middle';
        var rkw = (big ? 34 : 26) * sc;
        x.fillText(String(i + 1), x0 + pad + rkw, mid);
        var nx = x0 + pad + rkw + (big ? 22 : 16) * sc, vx = x0 + TW - pad;
        if (r.flag) { x.textAlign = 'left'; x.font = fz(big ? 30 : 20) + ' "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif'; x.fillText(r.flag, nx - 4 * sc, mid + 1); nx += (big ? 46 : 32) * sc; }
        var vt = r.vt != null ? String(r.vt) : String(r.v), unit = cfg.unit || '';
        x.textAlign = 'right'; x.font = '600 ' + (big ? fz(18) : fz(13)) + ' Lexend, sans-serif'; var uw = unit ? x.measureText(unit).width + 4 : 0; x.fillStyle = mu; if (unit) x.fillText(unit, vx, mid + (big ? 3 : 2) * sc);
        x.font = (big ? '800 ' + fz(30) : '700 ' + fz(19)) + ' Lexend, sans-serif'; x.fillStyle = tx; x.fillText(vt, vx - uw, mid);
        var vw = x.measureText(vt).width + uw;
        x.fillStyle = dot(cfg.scale, r.v); x.beginPath(); x.arc(vx - vw - (big ? 16 : 12) * sc, mid, (big ? 8 : 6) * sc, 0, 7); x.fill();
        x.textAlign = 'left'; var room = vx - vw - (big ? 34 : 24) * sc - nx;
        if (big) {
          x.fillStyle = tx; x.font = '600 ' + fz(23) + ' Lexend, sans-serif'; x.fillText(fitText(x, r.nm, room), nx, r.pl ? mid - 12 * sc : mid);
          if (r.pl) { x.fillStyle = mu; x.font = '400 ' + fz(17) + ' Lexend, sans-serif'; x.fillText(fitText(x, r.pl, room), nx, mid + 15 * sc); }
        } else if (cols === 2) {
          x.fillStyle = tx; x.font = '600 ' + fz(16) + ' Lexend, sans-serif'; x.fillText(fitText(x, r.nm, room), nx, mid);
        } else {
          x.fillStyle = tx; x.font = '600 ' + fz(16) + ' Lexend, sans-serif'; var nm = fitText(x, r.nm, room * 0.7); x.fillText(nm, nx, mid);
          if (r.pl) { var w1 = x.measureText(nm).width; x.fillStyle = mu; x.font = '400 ' + fz(14) + ' Lexend, sans-serif'; x.fillText(fitText(x, r.pl, room - w1 - 10), nx + w1 + 10, mid); }
        }
      });
      if (cols === 2) { x.fillStyle = ln; x.fillRect(cw - 1, ty, 2, per * rh); }
      if (!rows.length) { x.fillStyle = mu; x.font = '500 24px Lexend, sans-serif'; x.textBaseline = 'middle'; x.fillText('Nothing to show.', 34, ty + 60); }
      x.fillStyle = dark ? '#10232A' : '#EEF4F5'; x.fillRect(0, H - FOOT, W, FOOT);
      x.textBaseline = 'middle'; x.textAlign = 'right'; x.fillStyle = mu; x.font = '400 ' + (story ? 15 : 13) + 'px Lexend, sans-serif';
      x.fillText((cfg.credit || '') + (withMap ? (cfg.credit ? ' · ' : '') + 'Map: Natural Earth' : ''), W - 30, H - FOOT / 2);
      return c;
    });
  }

  // ---- the panel
  var css = '.wwxt-bg{position:fixed;inset:0;z-index:99999;background:rgba(8,20,24,.55);display:flex;align-items:center;justify-content:center;padding:12px;font:13px/1.4 Lexend,"Segoe UI",Arial,sans-serif}'
    + '.wwxt{background:var(--surface,#fff);color:var(--text,#0E2A33);border-radius:16px;width:min(440px,100%);max-height:calc(100vh - 24px);overflow:auto;padding:14px 16px 16px;box-shadow:0 10px 40px rgba(0,0,0,.3)}'
    + '[data-theme=dark] .wwxt,.wwxt.dk{background:#16303A;color:#E2EEF0}'
    + '.wwxt h3{margin:0 0 8px;font-size:15px;font-weight:700;display:flex;align-items:center}.wwxt h3 button{margin-left:auto;border:0;background:none;font-size:20px;line-height:1;cursor:pointer;color:inherit}'
    + '.wwxt .r{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:5px 0}.wwxt .r b{width:54px;font-size:11.5px;font-weight:600;opacity:.75}'
    + '.wwxt .p{border:1px solid #C9D8DC;background:transparent;color:inherit;border-radius:999px;padding:2px 10px;font:500 12px Lexend,"Segoe UI",Arial,sans-serif;cursor:pointer}'
    + '.wwxt .p[aria-pressed=true]{background:#0E7C86;border-color:#0E7C86;color:#fff;font-weight:600}'
    + '.wwxt img{display:block;width:100%;max-height:52vh;object-fit:contain;border-radius:10px;border:1px solid #C9D8DC;margin:8px 0;min-height:80px;background:rgba(127,127,127,.08)}'
    + '.wwxt .a{display:flex;gap:6px;flex-wrap:wrap;align-items:center}.wwxt .g{border:0;background:#0E7C86;color:#fff;border-radius:999px;padding:5px 14px;font:600 12.5px Lexend,"Segoe UI",Arial,sans-serif;cursor:pointer}'
    + '.wwxt .m{font-size:12px;opacity:.75}';
  var O = { n: 10, sz: 'sq', m: 1 };
  try { var sv = JSON.parse(localStorage.getItem('wwxw-topimg') || '{}'); if (sv.n) O.n = sv.n; if (sv.sz) O.sz = sv.sz; if (sv.m != null) O.m = sv.m; } catch (e) {}

  function open(cfg) {
    if (!document.getElementById('wwxt-css')) { var st = document.createElement('style'); st.id = 'wwxt-css'; st.textContent = css; document.head.appendChild(st); }
    var bgd = document.createElement('div'); bgd.className = 'wwxt-bg';
    bgd.innerHTML = '<div class="wwxt' + (isDark() ? ' dk' : '') + '" role="dialog" aria-label="Share image"><h3>Share image<button type="button" aria-label="Close">×</button></h3>'
      + '<div class="r"><b>Show</b><button class="p" data-n="10">Top 10</button><button class="p" data-n="25">Top 25</button></div>'
      + '<div class="r"><b>Size</b><button class="p" data-sz="sq">Square</button><button class="p" data-sz="st">Story</button></div>'
      + '<div class="r"><b>Layout</b><button class="p" data-m="0">Table</button><button class="p" data-m="1">Map + table</button></div>'
      + '<img alt="Preview of the image"><div class="a"><button class="g" data-act="share">Share</button><button class="g" data-act="dl">Download PNG</button><button class="g" data-act="copy">Copy</button><span class="m"></span></div></div>';
    document.body.appendChild(bgd);
    var box = bgd.firstChild, img = box.querySelector('img'), msg = box.querySelector('.m'), blob = null, blobP = null, url = null, busy = 0;
    var touch = window.matchMedia && window.matchMedia('(pointer:coarse)').matches;
    var inApp = false; try { inApp = sessionStorage.getItem('wwxwApp') === '1' || window.top !== window; } catch (e) { inApp = true; }
    if (!touch || !navigator.share) box.querySelector('[data-act=share]').style.display = 'none';
    if (!(navigator.clipboard && window.ClipboardItem) || touch) box.querySelector('[data-act=copy]').style.display = 'none';
    function close() { if (url) URL.revokeObjectURL(url); bgd.remove(); }
    bgd.addEventListener('click', function (e) { if (e.target === bgd) close(); });
    box.querySelector('h3 button').onclick = close;
    function mark() {
      [].forEach.call(box.querySelectorAll('[data-n]'), function (b) { b.setAttribute('aria-pressed', +b.dataset.n === O.n); });
      [].forEach.call(box.querySelectorAll('[data-sz]'), function (b) { b.setAttribute('aria-pressed', b.dataset.sz === O.sz); });
      [].forEach.call(box.querySelectorAll('[data-m]'), function (b) { b.setAttribute('aria-pressed', +b.dataset.m === O.m); });
    }
    function make() {
      mark(); try { localStorage.setItem('wwxw-topimg', JSON.stringify(O)); } catch (e) {}
      var me = ++busy; msg.textContent = 'Making the image…'; blob = null;
      blobP = drawC(cfg, { n: O.n, sz: O.sz, m: O.m }).then(function (c) {
        if (me !== busy) return null;
        // 30 Dec (Tom: still a bit slow in the app): show the canvas straight away; the PNG is made after, for the buttons
        c.className = 'wwxt-pv'; c.style.cssText = 'display:block;width:100%;height:auto;max-height:52vh;object-fit:contain;border-radius:10px;border:1px solid #C9D8DC;margin:8px 0';
        var old = box.querySelector('.wwxt-pv') || img; old.replaceWith(c); msg.textContent = '';
        return new Promise(function (ok) { (window.requestAnimationFrame || setTimeout)(function () { c.toBlob(function (b) { ok(b); }, 'image/png'); }); });
      }).then(function (b) {
        if (me !== busy || !b) return null; blob = b; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(b); return b;
      }).catch(function () { if (me === busy) msg.textContent = 'Couldn\'t make the image.'; return null; });
    }
    box.addEventListener('click', function (e) {
      var b = e.target.closest('[data-n],[data-sz],[data-m],[data-act]'); if (!b) return;
      if (b.dataset.n) O.n = +b.dataset.n; if (b.dataset.sz) O.sz = b.dataset.sz; if (b.dataset.m) O.m = +b.dataset.m;
      if (!b.dataset.act) return make();
      if (!blob) { if (blobP) { msg.textContent = 'One moment…'; blobP.then(function (x) { if (x) { msg.textContent = ''; b.click(); } }); } return; }
      var name = (cfg.file || 'WWXW-Top') + '-Top-' + O.n + (O.sz === 'st' ? '-Story' : '') + '.png';
      var dl = function () { var a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove(); msg.textContent = inApp ? '' : 'Saved.'; };
      if (b.dataset.act === 'dl') return dl();
      if (b.dataset.act === 'copy') return navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]).then(function () { msg.textContent = 'Copied. Paste it into a post.'; }, dl);
      var f; try { f = new File([blob], name, { type: 'image/png' }); } catch (er) { return dl(); }
      if (navigator.canShare && navigator.canShare({ files: [f] })) navigator.share({ files: [f], title: 'West WX Watchers' }).catch(function (er) { if (!er || er.name !== 'AbortError') dl(); });
      else dl();
    });
    make();
  }
  window.WWXW_TOP = { open: open, draw: draw, drawC: drawC };
})();
