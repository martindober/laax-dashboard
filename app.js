/* LAAX home dashboard. Runs fully in the TV browser.
 * Live by itself: clock, weather (Open-Meteo), roundshot webcams.
 * From data.json (refreshed by the GitHub Action): lifts, snow, house climate,
 * and the Larnags gatecam frame (its URL changes per frame, so the job resolves it).
 */
(function () {
  "use strict";

  // --- Locations ---------------------------------------------------------
  var VALLEY = { name: "Laax Dorf", lat: 46.8103, lon: 9.2586, elev: 1020 };
  var MOUNTAIN = { name: "Crap Sogn Gion", lat: 46.834, lon: 9.216, elev: 2228 };

  // Roundshot cams used by live.laax.com. The /cams/<id> URL redirects to the
  // latest full image, so a cache-busting query gives us a fresh frame.
  var CAMS = [
    { id: 44, name: "Crap Sogn Gion Park", alt: "2202 m" },
    { id: 45, name: "Crap Sogn Gion Plaun", alt: "2228 m" },
    { id: 46, name: "Crap Masegn", alt: "2455 m" }
  ];

  var WEATHER_MS = 10 * 60 * 1000; // 10 min
  var CAM_MS = 3 * 60 * 1000;      // 3 min
  var DATA_MS = 5 * 60 * 1000;     // 5 min

  // WMO weather codes to short German text.
  var WMO = {
    0: "Klar", 1: "Meist klar", 2: "Teils bewoelkt", 3: "Bedeckt",
    45: "Nebel", 48: "Reifnebel",
    51: "Leichter Niesel", 53: "Niesel", 55: "Starker Niesel",
    56: "Gefrierender Niesel", 57: "Gefrierender Niesel",
    61: "Leichter Regen", 63: "Regen", 65: "Starker Regen",
    66: "Gefrierender Regen", 67: "Gefrierender Regen",
    71: "Leichter Schneefall", 73: "Schneefall", 75: "Starker Schneefall",
    77: "Schneegriesel",
    80: "Regenschauer", 81: "Regenschauer", 82: "Heftige Schauer",
    85: "Schneeschauer", 86: "Starke Schneeschauer",
    95: "Gewitter", 96: "Gewitter mit Hagel", 99: "Gewitter mit Hagel"
  };
  function wmoText(c) { return WMO[c] != null ? WMO[c] : "-"; }

  function $(id) { return document.getElementById(id); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }

  // --- Clock -------------------------------------------------------------
  var DAYS = ["Sonntag","Montag","Dienstag","Mittwoch","Donnerstag","Freitag","Samstag"];
  var MONTHS = ["Januar","Februar","Maerz","April","Mai","Juni","Juli","August",
                "September","Oktober","November","Dezember"];
  function tickClock() {
    var d = new Date();
    $("time").textContent = pad(d.getHours()) + ":" + pad(d.getMinutes());
    $("date").textContent = DAYS[d.getDay()] + ", " + d.getDate() + ". " +
      MONTHS[d.getMonth()] + " " + d.getFullYear();
  }

  // --- Weather -----------------------------------------------------------
  function fetchWeather(loc, elId) {
    var url = "https://api.open-meteo.com/v1/forecast?latitude=" + loc.lat +
      "&longitude=" + loc.lon + "&elevation=" + loc.elev +
      "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,snowfall" +
      "&daily=snowfall_sum&timezone=Europe%2FZurich&forecast_days=1";
    fetch(url).then(function (r) { return r.json(); }).then(function (j) {
      var c = j.current || {};
      var box = $(elId);
      box.querySelector(".temp").textContent =
        (c.temperature_2m != null ? Math.round(c.temperature_2m) : "-") + "\u00b0";
      box.querySelector(".cond").textContent = wmoText(c.weather_code);
      var snow = (j.daily && j.daily.snowfall_sum && j.daily.snowfall_sum[0]) || 0;
      box.querySelector(".meta").textContent =
        "Wind " + (c.wind_speed_10m != null ? Math.round(c.wind_speed_10m) : "-") +
        " km/h \u00b7 Neuschnee " + (Math.round(snow * 10) / 10) + " cm";
    }).catch(function () {
      var box = $(elId);
      box.querySelector(".cond").textContent = "Wetter nicht erreichbar";
    });
  }
  function loadWeather() {
    fetchWeather(VALLEY, "wx-valley");
    fetchWeather(MOUNTAIN, "wx-mountain");
  }

  // --- Webcams -----------------------------------------------------------
  function camTile(cls, name, alt, imgId) {
    var el = document.createElement("div");
    el.className = cls;
    var img = document.createElement("img");
    img.alt = name;
    if (imgId) img.id = imgId;
    el.appendChild(img);
    var cap = document.createElement("div");
    cap.className = "caption";
    cap.innerHTML = "<b" + (imgId ? " id='" + imgId + "-name'" : "") + ">" + name +
      "</b><span class='alt'" + (imgId ? " id='" + imgId + "-alt'" : "") + ">" + alt + "</span>";
    el.appendChild(cap);
    return { el: el, img: img };
  }
  function buildCams() {
    var grid = $("cams");
    CAMS.forEach(function (cam) {
      var t = camTile("cam round", cam.name, cam.alt);
      t.img.dataset.src = "https://laax.roundshot.com/cams/" + cam.id;
      grid.appendChild(t.el);
    });
    // Fourth tile: the Larnags gatecam, URL supplied by data.json.
    var g = camTile("cam", "Laax Murschetg", "1100 m", "cam-gate");
    grid.appendChild(g.el);
  }
  function refreshCams() {
    var imgs = document.querySelectorAll(".cam.round img");
    for (var i = 0; i < imgs.length; i++) {
      imgs[i].src = imgs[i].dataset.src + "?t=" + Date.now();
    }
  }

  // --- data.json (lifts, snow, house, gatecam) ---------------------------
  function co2Class(ppm) {
    if (ppm == null) return "off";
    if (ppm < 800) return "ok";
    if (ppm < 1200) return "warn";
    return "bad";
  }
  function humClass(h) {
    if (h == null) return "off";
    if (h >= 40 && h <= 60) return "ok";
    if (h >= 30 && h <= 70) return "warn";
    return "bad";
  }
  function setTile(id, cls, value, unit) {
    var t = $(id);
    t.className = "tile " + cls;
    var v = t.querySelector(".v");
    if (value == null || value === "") {
      v.innerHTML = "<small>keine Verbindung</small>";
    } else {
      v.innerHTML = value + (unit ? " <small>" + unit + "</small>" : "");
    }
  }
  function timeAgo(iso) {
    if (!iso) return null;
    var then = new Date(iso).getTime();
    if (isNaN(then)) return null;
    var min = Math.round((Date.now() - then) / 60000);
    if (min < 1) return "gerade eben";
    if (min < 60) return "vor " + min + " Min";
    var h = Math.round(min / 60);
    return "vor " + h + " Std";
  }
  function loadData() {
    fetch("data.json?t=" + Date.now()).then(function (r) { return r.json(); }).then(function (d) {
      var lifts = d.lifts || {};
      $("lifts-open").innerHTML = (lifts.open != null ? lifts.open : "-") +
        " <small>/ " + (lifts.total != null ? lifts.total : "-") + "</small>";
      $("lifts-note").textContent = lifts.note || "";

      var snow = d.snow || {};
      var pistes = d.pistes || {};
      $("pistes-open").innerHTML = (pistes.open_km != null ? pistes.open_km : "-") +
        " <small>/ " + (pistes.total_km != null ? pistes.total_km : 216) + " km</small>";
      $("snow-note").textContent = "Schnee Tal " + (snow.valley_cm != null ? snow.valley_cm : "-") +
        " cm \u00b7 Berg " + (snow.mountain_cm != null ? snow.mountain_cm : "-") + " cm";

      var h = d.house || {};
      setTile("tile-temp", h.temp_c != null ? "ok" : "off",
        h.temp_c != null ? Math.round(h.temp_c * 10) / 10 : null, "\u00b0C");
      setTile("tile-hum", humClass(h.humidity), h.humidity, "%");
      setTile("tile-co2", co2Class(h.co2_ppm), h.co2_ppm, "ppm");

      var g = d.gatecam || {};
      var gi = $("cam-gate");
      if (gi && g.url) gi.src = g.url;
      if (g.name && $("cam-gate-name")) $("cam-gate-name").textContent = g.name;
      if (g.alt && $("cam-gate-alt")) $("cam-gate-alt").textContent = g.alt;

      var stamp = $("stamp");
      var ago = timeAgo(d.updated);
      stamp.textContent = ago ? ("Daten " + ago) : "Daten: Zeit unbekannt";
      stamp.className = "stamp" + (ago && /Std/.test(ago) ? " stale" : "");
    }).catch(function () {
      $("stamp").textContent = "data.json nicht gefunden";
      $("stamp").className = "stamp stale";
    });
  }

  // --- Boot --------------------------------------------------------------
  buildCams();
  refreshCams();
  loadWeather();
  loadData();
  tickClock();

  setInterval(tickClock, 15 * 1000);
  setInterval(refreshCams, CAM_MS);
  setInterval(loadWeather, WEATHER_MS);
  setInterval(loadData, DATA_MS);
})();
