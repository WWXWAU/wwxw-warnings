/* West WX Watchers: "Show my location" button for the maps (2 Jan 2027, Tom).
 * Used by Rainfall, Live Obs, Cyclones (Apps Script pages, loaded from westweatherwatchers.com/js/locate.js)
 * and Rivers and Farm (site pages, call wwxwLocate({ getMap, zoom })).
 * Tap the target button: a blue dot at your location and the map flies there. Tap again: dot off.
 * Remembered on this phone/browser: if it was on, the dot comes back next time (without moving the map).
 * Where the location comes from, first that answers:
 *   1. a parent frame of ours (the app, or the westweatherwatchers.com page around an Apps Script map) answers
 *      { wwxwLoc } with an ack within 1.5 s, then the position;
 *   2. the page's own navigator.geolocation (the website opened on its own).
 */
(function () {
  if (window.wwxwLocate) return;
  var KEY = 'wwxwLocOn', cfg = null, mk = null, btn = null, busy = false, last = null;
  function store(v) { try { if (v) localStorage.setItem(KEY, '1'); else localStorage.removeItem(KEY); } catch (e) {} }
  function stored() { try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; } }
  function css() {
    if (document.getElementById('wwxwLocCss')) return;
    var s = document.createElement('style'); s.id = 'wwxwLocCss';
    s.textContent = '.wwxw-loc-btn svg{display:block;margin:auto}.wwxw-loc-btn.on{color:#1a73e8 !important}.wwxw-loc-btn.busy svg{animation:wwxwLocSpin 1s linear infinite}'
      + '@keyframes wwxwLocSpin{to{transform:rotate(360deg)}}'
      + '.wwxw-loc-dot{width:16px;height:16px;border-radius:50%;background:#1a73e8;border:3px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.25);position:relative}'
      + '.wwxw-loc-dot:after{content:"";position:absolute;left:50%;top:50%;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;background:rgba(26,115,232,.22);animation:wwxwLocPulse 2s ease-out infinite}'
      + '@keyframes wwxwLocPulse{0%{transform:scale(.4);opacity:1}100%{transform:scale(1.4);opacity:0}}'
      + '.wwxw-loc-msg{position:absolute;left:50%;top:10px;transform:translateX(-50%);z-index:20;max-width:86%;background:rgba(20,30,36,.92);color:#fff;font:13px/1.4 Lexend,Segoe UI,Arial,sans-serif;padding:8px 12px;border-radius:10px;text-align:center}';
    document.head.appendChild(s);
  }
  function say(t) {
    var m = cfg && cfg.getMap(); if (!m) return;
    var d = document.createElement('div'); d.className = 'wwxw-loc-msg'; d.textContent = t;
    m.getContainer().appendChild(d); setTimeout(function () { d.remove(); }, 4500);
  }
  function ancestors() { var a = [], w = window; try { while (w.parent && w.parent !== w && a.length < 4) { w = w.parent; a.push(w); } } catch (e) {} return a; }
  function locate(cb) {
    var done = false, acked = false, id = 'WL' + Date.now() + Math.random().toString(36).slice(2, 6);
    var fin = function (r) { if (done) return; done = true; window.removeEventListener('message', on); cb(r); };
    var own = function () {
      if (!navigator.geolocation) { fin({ code: 2 }); return; }
      navigator.geolocation.getCurrentPosition(function (p) { fin({ lat: p.coords.latitude, lng: p.coords.longitude }); },
        function (e) { fin({ code: e && e.code || 2 }); }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
    };
    var on = function (e) {
      var d = e.data || {}; if (d.wwxwLocId !== id) return;
      if (d.ack) { acked = true; return; }
      fin(d.lat != null ? { lat: +d.lat, lng: +d.lng } : { code: d.code || 2 });
    };
    var up = ancestors();
    if (!up.length) { own(); return; }
    window.addEventListener('message', on);
    up.forEach(function (w) { try { w.postMessage({ wwxwLoc: 1, id: id }, '*'); } catch (e) {} });
    setTimeout(function () { if (!acked && !done) own(); }, 1500);
    setTimeout(function () { fin({ code: 3 }); }, 25000);
  }
  function show(ll, fly) {
    var m = cfg.getMap(); if (!m || !window.maplibregl) return;
    last = ll;
    if (!mk) { var el = document.createElement('div'); el.className = 'wwxw-loc-dot'; el.title = 'You are here'; mk = new maplibregl.Marker({ element: el }).setLngLat(ll).addTo(m); }
    else mk.setLngLat(ll);
    if (fly) {
      try { window.waMoved = true; } catch (e) {}
      m.flyTo({ center: ll, zoom: Math.max(m.getZoom(), cfg.zoom || 8), duration: 1200 });
    }
  }
  function off() { if (mk) { mk.remove(); mk = null; } btn.classList.remove('on'); store(false); }
  function go(fly, quiet) {
    if (busy) return; busy = true; btn.classList.add('busy');
    locate(function (r) {
      busy = false; btn.classList.remove('busy');
      if (r.lat == null) {
        if (!quiet) say(r.code === 1 ? 'Location is turned off for this app or site. Allow it in your settings to see where you are.' : 'Couldn\'t find your location just now. Try again in a moment.');
        if (r.code === 1) off();
        return;
      }
      btn.classList.add('on'); store(true); show([r.lng, r.lat], fly);
    });
  }
  function build() {
    var m = cfg.getMap(); css();
    m.addControl({
      onAdd: function () {
        var d = document.createElement('div'); d.className = 'maplibregl-ctrl maplibregl-ctrl-group';
        d.innerHTML = '<button type="button" class="wwxw-loc-btn" title="Show my location" aria-label="Show my location">'
          + '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">'
          + '<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/><circle cx="12" cy="12" r="8"/></svg></button>';
        btn = d.firstChild;
        btn.addEventListener('click', function () {
          if (btn.classList.contains('on')) {
            var mm = cfg.getMap(), c = mm.getCenter();
            // on and the dot is off screen: fly back to it; on and in view: turn it off
            if (last && !mm.getBounds().contains(last)) { mm.flyTo({ center: last, zoom: Math.max(mm.getZoom(), cfg.zoom || 8), duration: 1000 }); return; }
            off(); return;
          }
          go(true, false);
        });
        return d;
      },
      onRemove: function () {}
    }, 'top-right');
    if (stored()) go(false, true);
  }
  window.wwxwLocate = function (c) {
    if (cfg) return; cfg = c;
    var tries = 0, iv = setInterval(function () {
      tries++;
      var m = cfg.getMap();
      if (m && m.addControl && window.maplibregl) { clearInterval(iv); try { build(); } catch (e) { if (window.console) console.log('locate: ' + e.message); } }
      else if (tries > 1200) clearInterval(iv);
    }, 250);
  };
  // Apps Script pages: loaded with data-auto; the map is the page's global map (Rainfall, Live Obs) or gmap (Cyclones)
  var me = document.currentScript;
  if (me && me.getAttribute('data-auto') !== null) {
    var z = +me.getAttribute('data-zoom') || 8;
    window.wwxwLocate({ zoom: z, getMap: function () { return window.map && window.map.addControl ? window.map : window.gmap && window.gmap.addControl ? window.gmap : null; } });
  }
})();
