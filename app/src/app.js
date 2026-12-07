/* Sanctuary Architect: guide browser.
 * Guides live in the GitHub repo (guides/index.json + guides/<class>/<slug>.html).
 * Load order for everything: live repo -> on-device cache -> copy bundled with the app.
 */
(function () {
  "use strict";

  var DEFAULTS = { repo: "CaustiSyn/Sanctuary-Architect", ref: "HEAD", token: "", theme: "dark", sort: "best" };
  var TYPES = [
    ["Leveling", "Leveling"], ["Endgame", "All Endgame"], ["Overall", "Overall"],
    ["Speedfarming", "Speedfarm"], ["Bossing", "Bossing"], ["Endgame Push", "Pit Push"]
  ];
  var ORIGINS = [["meta", "Meta guides"], ["ai", "AI-crafted (off-meta)"]];
  var TIERS = ["S+", "S", "A+", "A", "B+", "B", "C", "D"];
  var TIER_CHIPS = [["S", ["S+", "S"]], ["A", ["A+", "A"]], ["B", ["B+", "B"]], ["C/D", ["C", "D"]]];
  var FOCUS = { "Speedfarming": "speedfarming", "Bossing": "bossing", "Endgame Push": "pushing", "Overall": "overall", "Leveling": "overall" };

  var cfg = loadCfg();
  var state = { index: null, classes: {}, crests: {}, f: { cls: new Set(), type: new Set(), tier: new Set(), origin: new Set(), by: new Set() }, source: "" };
  var $ = function (id) { return document.getElementById(id); };

  /* ---------------- storage ---------------- */
  function loadCfg() {
    var c = Object.assign({}, DEFAULTS);
    try { Object.assign(c, JSON.parse(localStorage.getItem("sa-cfg") || "{}")); } catch (e) {}
    return c;
  }
  function saveCfg() { try { localStorage.setItem("sa-cfg", JSON.stringify(cfg)); } catch (e) {} }

  var dbp = null;
  function db() {
    if (dbp) return dbp;
    dbp = new Promise(function (res, rej) {
      try {
        var r = indexedDB.open("sanctuary-architect", 1);
        r.onupgradeneeded = function () { r.result.createObjectStore("kv"); };
        r.onsuccess = function () { res(r.result); };
        r.onerror = function () { rej(r.error); };
      } catch (e) { rej(e); }
    });
    return dbp;
  }
  function cacheGet(k) {
    return db().then(function (d) {
      return new Promise(function (res) {
        var q = d.transaction("kv").objectStore("kv").get(k);
        q.onsuccess = function () { res(q.result); }; q.onerror = function () { res(undefined); };
      });
    }).catch(function () { return undefined; });
  }
  function cachePut(k, v) {
    return db().then(function (d) {
      return new Promise(function (res) {
        var t = d.transaction("kv", "readwrite"); t.objectStore("kv").put(v, k);
        t.oncomplete = res; t.onerror = res;
      });
    }).catch(function () {});
  }

  /* ---------------- network ---------------- */
  function remoteUrl(path) {
    var ref = cfg.ref || "HEAD";
    if (cfg.token) return "https://api.github.com/repos/" + cfg.repo + "/contents/" + path + "?ref=" + encodeURIComponent(ref);
    return "https://raw.githubusercontent.com/" + cfg.repo + "/" + ref + "/" + path + "?t=" + Date.now();
  }
  function fetchRemote(path) {
    var opts = { cache: "no-store" };
    if (cfg.token) opts.headers = { "Authorization": "Bearer " + cfg.token, "Accept": "application/vnd.github.raw" };
    return fetch(remoteUrl(path), opts).then(function (r) {
      if (!r.ok) throw new Error(path + ": HTTP " + r.status);
      return r.text();
    });
  }
  function fetchBundled(path) {
    return fetch("bundled/" + path).then(function (r) { if (!r.ok) throw new Error("not bundled"); return r.text(); });
  }
  /* live -> cache -> bundled; caches live results */
  function load(path, key) {
    key = key || path;
    return fetchRemote(path).then(function (t) { cachePut(key, t); return { text: t, from: "live" }; })
      .catch(function (err) {
        return cacheGet(key).then(function (t) {
          if (t) return { text: t, from: "cache", err: err };
          return fetchBundled(path).then(function (b) { return { text: b, from: "bundled", err: err }; });
        });
      });
  }

  /* ---------------- data ---------------- */
  function refresh() {
    $("refreshBtn").classList.add("spin");
    status("Loading guides…");
    return Promise.all([
      load("guides/index.json"),
      load("skill/assets/classes.json").catch(function () { return { text: "{}" }; }),
      load("skill/assets/crests.json").catch(function () { return { text: "{}" }; })
    ]).then(function (r) {
      state.index = JSON.parse(r[0].text);
      state.classes = JSON.parse(r[1].text);
      state.crests = JSON.parse(r[2].text);
      state.source = r[0].from;
      if (r[0].err) console.warn(r[0].err);
      buildFilters();
      render();
    }).catch(function (e) {
      status("Could not load guides. Check your connection or the repository in Settings. (" + e.message + ")");
    }).finally(function () { $("refreshBtn").classList.remove("spin"); });
  }

  function cur() { return (state.index && state.index.current_season) || {}; }
  function isCurrent(g) {
    var c = cur(); if (!c.season_number || !g.season_number) return true;
    if (g.season_number >= c.season_number) return true;
    /* before the new season launches, last season's guides still count as current */
    return c.starts && Date.now() < Date.parse(c.starts) && c.previous && g.season_number >= c.previous.season_number;
  }
  function clsInfo(name) { return state.classes[name] || state.classes._default || { color: "#c9a15a", color2: "#3b2a21", crest: "diamond" }; }
  function tierRank(g) { var i = TIERS.indexOf(String(g || "").trim()); return i < 0 ? 99 : i; }
  function tierLetter(g) { var l = String(g || "").charAt(0).toUpperCase(); return "SABCD".indexOf(l) > -1 ? l : "D"; }
  function gradeFor(g) {
    var k = $("tierFor").value;
    if (k === "starter") return (g.stage_grades || {}).starter;
    return k === "focus" ? g.tier : (g.grades || {})[k];
  }
  /* how good the build is on its Starter gear: easier-to-start builds win ties */
  function starterRank(g) { return tierRank((g.stage_grades || {}).starter); }
  /* mean tier rank over the four content vectors: breaks ties between two builds of one tier */
  function breadth(g) {
    var v = ["speedfarming", "bossing", "pushing", "overall"].map(function (k) { return tierRank((g.grades || {})[k]); }).filter(function (r) { return r < 99; });
    return v.length ? v.reduce(function (a, b) { return a + b; }, 0) / v.length : 99;
  }
  function patchKey(p) {
    var n = (String(p || "").split("(")[0].match(/\d+/g) || []).map(Number);
    while (n.length < 4) n.push(0);
    n.push(/pre/i.test(String(p || "")) ? 0 : 1);
    return n;
  }
  function cmpArr(a, b) { for (var i = 0; i < Math.max(a.length, b.length); i++) { var d = (a[i] || 0) - (b[i] || 0); if (d) return d; } return 0; }
  /* newest version first: season, then patch, then research date */
  function cmpVersion(a, b) {
    return ((b.season_number || 0) - (a.season_number || 0)) || cmpArr(patchKey(b.patch), patchKey(a.patch)) || String(b.updated).localeCompare(String(a.updated));
  }
  function byId(id) {
    var all = (state.index.guides || []).concat(state.index.history || []);
    for (var i = 0; i < all.length; i++) if (all[i].id === id) return all[i];
    return null;
  }
  /* merge_candidates: a live guide that looks like an older version of another one */
  function newerOf(g) {
    var c = (state.index.merge_candidates || []).filter(function (m) { return m.older === g.id && !m.same_version; })[0];
    return c ? byId(c.newer) : null;
  }

  /* ---------------- filters ---------------- */
  function chip(label, pressed, color, onClick) {
    var b = document.createElement("button");
    b.className = "chip"; b.type = "button"; b.setAttribute("aria-pressed", pressed ? "true" : "false");
    if (color) { b.style.setProperty("--c", color); b.innerHTML = '<span class="dot"></span>'; }
    b.appendChild(document.createTextNode(label));
    b.onclick = function () { onClick(); b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true"); render(); };
    return b;
  }
  function toggle(set, v) { if (set.has(v)) set.delete(v); else set.add(v); }
  function buildFilters() {
    var names = Object.keys(state.classes).filter(function (k) { return k.charAt(0) !== "_"; });
    (state.index.guides || []).forEach(function (g) { if (names.indexOf(g["class"]) < 0) names.push(g["class"]); });
    var fc = $("fClass"); fc.innerHTML = "";
    names.forEach(function (n) { fc.appendChild(chip(n, state.f.cls.has(n), clsInfo(n).color, function () { toggle(state.f.cls, n); })); });
    var ft = $("fType"); ft.innerHTML = "";
    TYPES.forEach(function (t) { ft.appendChild(chip(t[1], state.f.type.has(t[0]), null, function () { toggle(state.f.type, t[0]); })); });
    /* Submitted by: one chip per person (or Claude) who submitted a current build */
    var fs = $("fBy"), subs = state.index.submitters || [];
    if (fs) {
      fs.innerHTML = "";
      fs.parentNode.hidden = !subs.length;
      subs.forEach(function (p) { fs.appendChild(chip(p.name + " (" + p.builds + ")", state.f.by.has(p.login), null, function () { toggle(state.f.by, p.login); })); });
    }
    var fo = $("fOrigin"); fo.innerHTML = "";
    ORIGINS.forEach(function (o) { fo.appendChild(chip(o[1], state.f.origin.has(o[0]), o[0] === "ai" ? "#5fb3e8" : null, function () { toggle(state.f.origin, o[0]); })); });
    var fr = $("fTier"); fr.innerHTML = "";
    TIER_CHIPS.forEach(function (t) {
      fr.appendChild(chip(t[0], state.f.tier.has(t[0]), getComputedStyle(document.documentElement).getPropertyValue("--tier-" + t[1][1].charAt(0)).trim(), function () { toggle(state.f.tier, t[0]); }));
    });
    var c = cur();
    $("seasonPill").textContent = c.season_number ? "Season " + c.season_number + (c.season_name ? ": " + c.season_name : "") + (c.patch ? " · " + c.patch : "") : "";
  }

  function matches(g, words) {
    var f = state.f;
    if (f.cls.size && !f.cls.has(g["class"])) return false;
    if (f.type.size) {
      var types = g.types || [g.purpose];
      var ok = Array.from(f.type).some(function (t) {
        return t === "Endgame" ? types.some(function (x) { return x !== "Leveling"; }) : types.indexOf(t) > -1;
      });
      if (!ok) return false;
    }
    if (f.origin.size && !f.origin.has(g.ai_crafted ? "ai" : "meta")) return false;
    if (f.by.size && !f.by.has(g.submitter) && !f.by.has(g.updater)) return false;
    if (f.tier.size) {
      var gr = gradeFor(g);
      var okT = TIER_CHIPS.some(function (t) { return f.tier.has(t[0]) && t[1].indexOf(String(gr || "").trim()) > -1; });
      if (!okT) return false;
    }
    if ($("curOnly").checked && !isCurrent(g)) return false;
    if (words.length) {
      var hay = [g.build_name, g["class"], g.archetype, g.purpose, g.tagline, g.ai_crafted ? "ai-crafted ai off-meta offmeta theorycraft" : "meta", (g.types || []).join(" "), (g.keywords || []).join(" "), g.season, g.submitted_by, g.updated_by, (g.contributors || []).join(" "), (g.versions || []).map(function (v) { return v.build_name; }).join(" ")].join(" ").toLowerCase();
      if (!words.every(function (w) { return hay.indexOf(w) > -1; })) return false;
    }
    return true;
  }

  /* ---------------- render ---------------- */
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function crestSvg(k) { return '<svg viewBox="0 0 64 64" fill="currentColor" aria-hidden="true">' + (state.crests[k] || state.crests.diamond || "") + "</svg>"; }
  function status(t) { $("status").textContent = t || ""; }

  function render() {
    if (!state.index) return;
    var words = $("q").value.toLowerCase().split(/\s+/).filter(Boolean);
    var pool = (state.index.guides || []).concat($("showOld").checked ? (state.index.history || []) : []);
    var list = pool.filter(function (g) { return matches(g, words); });
    var sort = $("sort").value;
    var tier = function (a, b) { return tierRank(gradeFor(a)) - tierRank(gradeFor(b)) || breadth(a) - breadth(b); };
    var name = function (a, b) { return a.build_name.localeCompare(b.build_name); };
    /* sinks: demo guides, then older merged versions, then last season's builds */
    var sink = function (g) { return (g.demo ? 4 : 0) + (g.superseded_by ? 2 : 0) + (isCurrent(g) ? 0 : 1); };
    list.sort(function (a, b) {
      if (sort === "updated") return String(b.updated).localeCompare(String(a.updated)) || name(a, b);
      if (sort === "season") return cmpVersion(a, b) || tier(a, b) || name(a, b);
      if (sort === "class") return a["class"].localeCompare(b["class"]) || sink(a) - sink(b) || tier(a, b) || name(a, b);
      if (sort === "by") return byName(a).localeCompare(byName(b)) || sink(a) - sink(b) || tier(a, b) || name(a, b);
      if (sort === "name") return name(a, b) || cmpVersion(a, b);
      if (sort === "tier") return tier(a, b) || cmpVersion(a, b) || name(a, b);
      /* Recommended: current, real builds first; then tier for the chosen content; then the
         build that is stronger on Starter gear (less gear-gated); then how well it does
         everywhere else; then the newest research. */
      return sink(a) - sink(b) || tierRank(gradeFor(a)) - tierRank(gradeFor(b)) || starterRank(a) - starterRank(b) ||
        breadth(a) - breadth(b) || cmpVersion(a, b) || name(a, b);
    });
    var total = (state.index.guides || []).length;
    var older = (state.index.history || []).length;
    $("count").textContent = list.length + " of " + pool.length + " build" + (pool.length === 1 ? "" : "s") + (older && !$("showOld").checked ? " · " + older + " older version" + (older === 1 ? "" : "s") + " hidden" : "");
    var grid = $("grid");
    if (!list.length) {
      grid.innerHTML = '<div class="empty">' + (total ? "No builds match these filters." : "No guides in the repository yet.") + "</div>";
    } else {
      var groupBy = sort === "class" ? function (g) { return g["class"]; } : sort === "season" ? function (g) { return g.season_number ? "Season " + g.season_number : "Unknown season"; } : sort === "by" ? function (g) { return "Submitted by " + byName(g); } : null;
      var last = null, html = "";
      list.forEach(function (g) {
        if (groupBy && groupBy(g) !== last) {
          last = groupBy(g);
          var n = list.filter(function (x) { return groupBy(x) === last; }).length;
          html += '<h2 class="ghead">' + esc(last) + " <small>" + n + " build" + (n === 1 ? "" : "s") + "</small></h2>";
        }
        html += cardHtml(g);
      });
      grid.innerHTML = html;
    }
    var src = { live: "", cache: "Offline: showing guides saved on this device.", bundled: "Offline: showing guides bundled with the app." }[state.source] || "";
    status(src);
  }

  /* who submitted the build: the latest update's submitter when it differs from the original */
  function byName(g) { return g.submitted_by || "Unknown"; }
  function bylineHtml(g) {
    if (!g.submitted_by && !g.updated_by) return "";
    var latest = g.updated_by || g.submitted_by;
    var merged = (g.versions || []).length > 0;
    var first = g.updated_by ? g.submitted_by : g.first_submitted_by;
    var txt = (merged || g.updated_by ? "Latest update by " : "Submitted by ") + "<b>" + esc(latest) + "</b>" +
      (first && first !== latest ? ' <span class="muted">· first by ' + esc(first) + "</span>" : "");
    var tip = (g.contributors || []).length > 1 ? ' title="Contributors: ' + esc(g.contributors.join(", ")) + '"' : "";
    var nu = (g.nuances || []).length ? '<span class="nu" title="' + esc("Submitter's preferences:\n• " + g.nuances.join("\n• ")) + '">★ ' + g.nuances.length + " preference" + (g.nuances.length === 1 ? "" : "s") + "</span>" : "";
    return '<div class="byline"' + tip + ">" + txt + nu + "</div>";
  }

  var CLASS_ICONS = ["barbarian", "druid", "necromancer", "paladin", "rogue", "sorcerer", "spiritborn", "warlock"];
  function cardHtml(g) {
    var c = clsInfo(g["class"]), gr = gradeFor(g) || "–";
    var outdated = !isCurrent(g);
    var tags = (g.types || [g.purpose]).map(function (t, i) {
      var lbl = t === "Endgame Push" ? "Pit Push" : t;
      return '<span class="tag' + (i === 0 ? " focus" : "") + '">' + esc(lbl) + "</span>";
    }).join("");
    if (g.ai_crafted) tags += '<span class="tag ai" title="Derived by the theorycraft engine from game data, not from a meta guide">AI-crafted · Off-meta</span>';
    if (g.demo) tags += '<span class="tag warn">Demo</span>';
    var sg = g.stage_grades || {}, sn = g.stage_names || [];
    if (sn.length) {
      var ks = Object.keys(sg);
      tags += '<span class="tag gear" title="' + esc("Grade with each gear stage: " + ks.map(function (k, i) { return (sn[i] || k) + " " + sg[k]; }).join(" · ") +
        (g.mythic_final ? "\nEndgame Final uses a Mythic Unique." : "")) + '">Gear ' + esc(ks.map(function (k) { return sg[k]; }).join(" → ")) + (g.mythic_final ? " · Mythic" : "") + "</span>";
    }
    if (g.superseded_by) {
      var cur = byId(g.superseded_by);
      tags += '<span class="tag old link" data-open="' + esc(g.superseded_by) + '" title="Merged into a newer version of this build. Open the current guide.">Older version · current: ' + esc(cur ? cur.build_name : g.superseded_by) + " ▶</span>";
    } else if (outdated) tags += '<span class="tag warn">Outdated: S' + esc(g.season_number) + "</span>";
    var nv = !g.superseded_by && newerOf(g);
    if (nv) tags += '<span class="tag warn link" data-open="' + esc(nv.id) + '" title="Looks like an older version of a newer build (same skills and items). Open the newer one.">Newer version: ' + esc(nv.build_name) + " ▶</span>";
    var vers = g.versions || [];
    if (vers.length || g.changelog_count) {
      var n = vers.length || g.changelog_count;
      var tip = "Change log: " + (g.last_change || "") + (vers.length ? "\nOlder versions: " + vers.map(function (v) { return v.version; }).join("; ") : "");
      tags += '<span class="tag ver" data-open="' + esc(g.id) + '" data-page="changelog" title="' + esc(tip) + '">📜 ' + n + " older version" + (n === 1 ? "" : "s") + "</span>";
    }
    var grades = [["speedfarming", "Farm"], ["bossing", "Boss"], ["pushing", "Push"], ["overall", "Overall"]].map(function (k) {
      var v = (g.grades || {})[k[0]] || "–";
      return "<div>" + k[1] + '<b style="color:var(--tier-' + tierLetter(v) + ')">' + esc(v) + "</b></div>";
    }).join("");
    var known = CLASS_ICONS.indexOf(String(g["class"]).toLowerCase()) > -1;
    var emblem = '<div class="emb" aria-hidden="true">' +
      (c.portrait_url ? '<img src="' + esc(c.portrait_url) + '" alt="" referrerpolicy="no-referrer" loading="lazy" onerror="this.remove()">' :
        known ? '<i style="--ico:url(\'icons/' + esc(String(g["class"]).toLowerCase()) + '.webp\')"></i>' : crestSvg(c.crest)) + "</div>";
    return '<a class="card' + (g.superseded_by ? " archived" : "") + '" href="' + esc(guideHash(g.id)) + '" data-id="' + esc(g.id) + '" style="--c:' + esc(c.color) + ";--c2:" + esc(c.color2 || "#222") + '">' +
      '<div class="banner">' + emblem + '<div class="bt"><div class="cls">' + esc(g["class"]) + (g.archetype ? " · " + esc(g.archetype) : "") + "</div><h3>" + esc(g.build_name) + "</h3></div>" +
      '<div class="tierbadge" style="--tc:var(--tier-' + tierLetter(gr) + ')" title="Tier for the selected content"><small>Tier</small><span>' + esc(gr) + "</span></div></div>" +
      '<div class="body"><div class="tags">' + tags + "</div>" +
      (g.tagline ? '<div class="tagline">' + esc(g.tagline.replace(/\*\*/g, "")) + "</div>" : "") +
      bylineHtml(g) +
      '<div class="meta">' + esc(g.season) + (g.patch ? " · " + esc(g.patch) : "") + " · updated " + esc(g.updated) + "</div>" +
      '<div class="grades">' + grades + "</div></div></a>";
  }

  /* ---------------- viewer + tabs ---------------- */
  /* Every guide chapter has its own URL: #guide=<id>&page=<chapter>[&sec=<section>].
     Opening that URL (new tab, bookmark, reload) lands on that chapter, and the browser tab
     title names the chapter and the build.

     In a browser the browser's own tabs and history do the work, so there is one view.
     The desktop app (a Tauri webview) has no browser chrome, so it gets its own tab strip:
     each tab is a guide frame of its own (or the builds list), with its own Back/Forward,
     and the open tabs come back after a restart. Add ?tabs=1 to the web URL to try the
     tab strip in a browser. */
  var APP_NAME = "Sanctuary Architect";
  var PUBLIC_APP = "https://caustisyn.github.io/Sanctuary-Architect/app/";
  var isTauri = !!(window.__TAURI_INTERNALS__ || window.__TAURI__);
  var TABS = isTauri || /[?&]tabs=1(&|$)/.test(location.search);
  var WIN = (function () { try { return window.__TAURI_INTERNALS__.metadata.currentWindow.label || "main"; } catch (e) { return "main"; } })();
  var TABS_KEY = "sa-tabs";
  var tabs = [], act = null, tabSeq = 0, closedTabs = [];

  function parseHash(h) {
    var o = {};
    String(h || "").replace(/^#/, "").split("&").forEach(function (kv) {
      var i = kv.indexOf("="); if (i < 1) return;
      try { o[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); } catch (e) {}
    });
    return o.guide ? { guide: o.guide, page: o.page || "", sec: o.sec || "" } : null;
  }
  function guideHash(id, page, sec) {
    return "#guide=" + encodeURIComponent(id) + (page ? "&page=" + encodeURIComponent(page) : "") + (page && sec ? "&sec=" + encodeURIComponent(sec) : "");
  }
  function locHash(l) { return l && l.guide ? guideHash(l.guide, l.page, l.sec) : ""; }
  function appBase() { return location.href.split("#")[0]; }
  /* the link to share: the public web app in the desktop app (its own URL only works inside it) */
  function shareUrl(l) { return (isTauri ? PUBLIC_APP : appBase().replace(/([?&])tabs=1(&|$)/, "$1").replace(/[?&]$/, "")) + locHash(l); }
  function setTitle(t) {
    document.title = t;
    /* desktop app: the window title follows too (no-op in a browser) */
    try { var T = window.__TAURI_INTERNALS__; if (T && T.invoke) T.invoke("plugin:window|set_title", { label: WIN, value: t }).catch(function () {}); } catch (e) {}
  }
  function guideById(id) { return state.index ? byId(id) : null; }

  /* ---- tab objects ---- */
  function makeTab(loc) {
    return { id: ++tabSeq, loc: loc || { guide: null, page: "", sec: "" }, title: "", short: "", back: [], fwd: [], frame: null,
      loaded: null, ready: false, pending: null, quietUntil: 0, restoreY: 0, season: "", opener: null };
  }
  function tabOf(win) { for (var i = 0; i < tabs.length; i++) if (tabs[i].frame && tabs[i].frame.contentWindow === win) return tabs[i]; return null; }
  function frameFor(t) {
    if (t.frame) return t.frame;
    var f = $("frame");
    if (f && !f.getAttribute("data-tab")) t.frame = f;
    else {
      f = document.createElement("iframe");
      f.title = "Build guide";
      f.setAttribute("sandbox", "allow-scripts allow-popups allow-popups-to-escape-sandbox");
      $("vframes").appendChild(f);
      t.frame = f;
    }
    f.setAttribute("data-tab", t.id);
    f.classList.toggle("bg", t !== act);
    return f;
  }
  function toFrame(t, msg) { try { if (t && t.frame) t.frame.contentWindow.postMessage(msg, "*"); } catch (e) {} }
  function toGuide(msg) { toFrame(act, msg); }
  function sameLoc(a, b) { return (a.guide || null) === (b.guide || null) && (a.page || "") === (b.page || ""); }
  function tabTitle(t) {
    if (!t.loc.guide) return { full: APP_NAME, short: "Builds" };
    var g = guideById(t.loc.guide), name = g ? g.build_name : (t.short || t.loc.guide);
    return { full: (t.chapter ? t.chapter + " · " : "") + name + " · " + APP_NAME, short: (t.chapter ? t.chapter + " · " : "") + name };
  }

  /* Script handed to each guide frame in tab mode: middle-click, Ctrl/Shift-click and right-click
     on chapter and build links are sent up to the app, which opens them in a tab or a window
     (a webview opens nothing on its own). Also forwards tab shortcuts and the scroll position. */
  var FRAME_TABS_JS = "(" + function () {
    var P = window.parent, A = window.SB_APP || {};
    function post(m) { try { P.postMessage(m, "*"); } catch (e) {} }
    function link(e) { return e.target && e.target.closest ? e.target.closest('a[data-guide], a[data-h], a[href^="#"]') : null; }
    function target(a) {
      if (!a) return null;
      var g = a.getAttribute("data-guide"); if (g) return { guide: g, page: "", sec: "" };
      var h = a.getAttribute("data-h") || a.getAttribute("href") || "";
      if (h.charAt(0) !== "#") return null;
      var p = h.replace(/^#\/?/, "").split("/");
      return { guide: A.id, page: p[0] || "", sec: p[1] || "" };
    }
    window.addEventListener("mousedown", function (e) {
      if (e.button === 1 && link(e)) e.preventDefault(); /* no autoscroll on a link */
      post({ type: "sb-tab-dismiss" });
    }, true);
    window.addEventListener("auxclick", function (e) {
      if (e.button !== 1) return;
      var t = target(link(e)); if (!t) return;
      e.preventDefault(); e.stopPropagation();
      post({ type: "sb-tab-open", loc: t, how: e.shiftKey ? "tab-fg" : "tab" });
    }, true);
    window.addEventListener("click", function (e) {
      if (!(e.ctrlKey || e.metaKey || e.shiftKey) || e.button) return;
      var t = target(link(e)); if (!t) return;
      e.preventDefault(); e.stopImmediatePropagation();
      post({ type: "sb-tab-open", loc: t, how: (e.ctrlKey || e.metaKey) ? (e.shiftKey ? "tab-fg" : "tab") : "window" });
    }, true);
    window.addEventListener("contextmenu", function (e) {
      var t = target(link(e)); if (!t) return;
      e.preventDefault(); e.stopPropagation();
      post({ type: "sb-tab-menu", loc: t, x: e.clientX, y: e.clientY });
    }, true);
    /* mouse back/forward buttons: the app's per-tab history, not the webview's */
    window.addEventListener("mouseup", function (e) {
      if (e.button === 3 || e.button === 4) { e.preventDefault(); post({ type: "sb-tab-key", key: e.button === 3 ? "ArrowLeft" : "ArrowRight", alt: true }); }
    }, true);
    window.addEventListener("keydown", function (e) {
      var k = e.key, c = e.ctrlKey || e.metaKey;
      var mine = (c && /^(t|w|T|W|Tab|PageUp|PageDown|[1-9])$/.test(k)) || (e.altKey && !c && (k === "ArrowLeft" || k === "ArrowRight")) || (c && k === "F4");
      if (!mine) return;
      e.preventDefault(); e.stopPropagation();
      post({ type: "sb-tab-key", key: k, ctrl: c, shift: e.shiftKey, alt: e.altKey });
    }, true);
    var q = 0;
    window.addEventListener("scroll", function () {
      if (q) return; q = setTimeout(function () { q = 0; post({ type: "sb-tab-scroll", y: Math.round(window.scrollY) }); }, 400);
    }, { passive: true });
    window.addEventListener("message", function (e) {
      var d = e.data || {};
      if (d.type === "sb-tab" && d.cmd === "scroll" && d.y > 0) {
        [80, 400, 1200].forEach(function (ms) { setTimeout(function () { if (Math.abs(window.scrollY - d.y) > 4) window.scrollTo(0, d.y); }, ms); });
      }
    });
  }.toString() + ")();";

  /* ---- navigation inside a tab ---- */
  function openGuide(id, push, pageId, sec) {
    var loc = { guide: id, page: pageId || "", sec: sec || "" };
    if (!guideById(id)) { status("That guide is not in the index yet."); return; }
    if (!TABS && push !== false) history.pushState({ guide: id }, "", guideHash(id, pageId, sec));
    navigate(act, loc, push !== false);
  }
  function navigate(t, loc, record) {
    if (TABS && record && !sameLoc(t.loc, loc)) { t.back.push(t.loc); if (t.back.length > 50) t.back.shift(); t.fwd = []; }
    show(t, loc);
  }
  function show(t, loc) {
    var prevGuide = t.loc.guide;
    t.loc = { guide: loc.guide || null, page: loc.page || "", sec: loc.sec || "" };
    if (prevGuide !== t.loc.guide) t.chapter = "";
    if (!t.loc.guide) {
      if (t.frame) { t.frame.srcdoc = ""; }
      t.loaded = null; t.ready = false;
    } else {
      var g = guideById(t.loc.guide);
      if (!g) { status("That guide is not in the index yet."); }
      else if (t.loaded === g.id && !t.ready) t.pending = t.loc.page ? { page: t.loc.page, sec: t.loc.sec } : null;
      else if (t.loaded === g.id && t.ready) {
        t.quietUntil = Date.now() + 1000;
        toFrame(t, t.loc.page ? { type: "sb-cmd", cmd: "goto", page: t.loc.page, sec: t.loc.sec } : { type: "sb-cmd", cmd: "home" });
      } else if (t === act || !TABS) loadInto(t, g);
    }
    if (t === act) paint();
    else renderTabs();
    saveTabs();
  }
  function loadInto(t, g) {
    var f = frameFor(t), key = Date.now() + ":" + t.id;
    t.loaded = g.id; t.ready = false; t.loadKey = key;
    t.pending = t.loc.page ? { page: t.loc.page, sec: t.loc.sec } : null;
    t.quietUntil = Date.now() + 3000;
    f.srcdoc = '<p style="font-family:serif;color:#9b8a74;padding:20px">Loading…</p>';
    load(g.path, "guide:" + g.id + "@" + g.updated).then(function (r) {
      if (t.loadKey !== key) return;
      var html = r.text;
      /* carry the app theme into the guide */
      var theme = cfg.theme === "light" ? "light" : "dark";
      html = html.replace('<html lang="en" data-theme="dark">', '<html lang="en" data-theme="' + theme + '">');
      /* The guide frame is sandboxed (no storage of its own), so the app remembers the guide's
         choices (skill tree level, Paragon points, gear tab) and hands them back on open. */
      html = html.replace("<head>", "<head><script>window.SB_STORE=" + JSON.stringify(guideStore()).replace(/</g, "\\u003c") +
        ";window.SB_APP=" + JSON.stringify({ base: appBase(), id: g.id, tabs: TABS }).replace(/</g, "\\u003c") + ";" +
        (TABS ? FRAME_TABS_JS.replace(/<\//g, "<\\/") : "") + "</script>");
      f.srcdoc = html;
    }).catch(function (e) {
      if (t.loadKey !== key) return;
      f.srcdoc = '<p style="font-family:serif;color:#c9302a;padding:20px">Could not load this guide (' + esc(e.message) + ").</p>";
    });
  }
  function closeGuide() { show(act, { guide: null }); }
  function goBack(t) {
    t = t || act; if (!t.back.length) return;
    t.fwd.push(t.loc); show(t, t.back.pop());
  }
  function goFwd(t) {
    t = t || act; if (!t.fwd.length) return;
    t.back.push(t.loc); show(t, t.fwd.pop());
  }

  /* ---- painting the active tab ---- */
  function paint() {
    var t = act, g = t.loc.guide && guideById(t.loc.guide);
    tabs.forEach(function (x) { if (x.frame) x.frame.classList.toggle("bg", x !== t); });
    if (g) {
      if (t.loaded !== g.id) loadInto(t, g);
      $("vtitle").textContent = g.build_name + " · " + g["class"];
      $("openWeb").href = "https://github.com/" + cfg.repo + "/blob/" + (cfg.ref === "HEAD" ? "HEAD" : cfg.ref) + "/" + g.path;
      if ($("vseason")) $("vseason").textContent = t.season || "";
      $("viewer").hidden = false; document.documentElement.classList.add("viewing");
    } else {
      $("viewer").hidden = true; document.documentElement.classList.remove("viewing");
    }
    setTitle(tabTitle(t).full);
    if (TABS) {
      var h = locHash(t.loc);
      try { history.replaceState(null, "", h || location.pathname + location.search); } catch (e) {}
      if ($("navBack")) { $("navBack").disabled = !t.back.length; $("navFwd").disabled = !t.fwd.length; }
      if ($("tNavBack")) { $("tNavBack").disabled = !t.back.length; $("tNavFwd").disabled = !t.fwd.length; }
    }
    renderTabs();
  }

  /* ---- tab strip ---- */
  function openTab(loc, how, opener) {
    if (how === "window") return openWindow(loc);
    var t = makeTab(), at = tabs.indexOf(opener || act);
    t.opener = (opener || act) ? (opener || act).id : null;
    /* like a browser: tabs opened from a tab line up right after it, in the order opened */
    for (var i = at + 1; i < tabs.length && tabs[i].opener === t.opener; i++) at = i;
    if (!loc.guide) { at = tabs.length - 1; t.opener = null; } /* a blank new tab goes at the end */
    tabs.splice(at + 1, 0, t);
    t.loc = { guide: loc.guide || null, page: loc.page || "", sec: loc.sec || "" };
    if (how === "tab-fg" || !act) activate(t);
    else {
      if (t.loc.guide) loadInto(t, guideById(t.loc.guide));
      renderTabs(); flash(t); saveTabs();
    }
    return t;
  }
  function activate(t) {
    if (!t) return;
    if (act && act !== t) tabs.forEach(function (x) { if (x.opener === act.id && x !== t) x.openerStale = true; });
    act = t;
    paint();
    saveTabs();
    var el = document.querySelector('.tab[data-tab="' + t.id + '"]'); if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function closeTab(t) {
    var i = tabs.indexOf(t); if (i < 0) return;
    closedTabs.push({ loc: t.loc, i: i, title: t.chapter }); if (closedTabs.length > 20) closedTabs.shift();
    tabs.splice(i, 1);
    if (t.frame) { if (t.frame.id === "frame") { t.frame.srcdoc = ""; t.frame.removeAttribute("data-tab"); t.frame.classList.add("bg"); } else t.frame.remove(); }
    if (!tabs.length) {
      if (WIN !== "main" && isTauri) { try { window.__TAURI_INTERNALS__.invoke("plugin:window|close", { label: WIN }); } catch (e) {} }
      tabs.push(makeTab());
    }
    if (t === act) {
      /* go to the tab this one was opened from if it is next door, else the one on the right */
      var op = tabs.filter(function (x) { return x.id === t.opener; })[0];
      activate(op && !t.openerStale ? op : tabs[Math.min(i, tabs.length - 1)]);
    } else { renderTabs(); saveTabs(); }
  }
  function reopenClosed() {
    var c = closedTabs.pop(); if (!c) return;
    var t = makeTab(); t.loc = c.loc; t.chapter = c.title || "";
    tabs.splice(Math.min(c.i, tabs.length), 0, t); activate(t);
  }
  function flash(t) {
    var el = document.querySelector('.tab[data-tab="' + t.id + '"]');
    if (el) { el.classList.remove("new"); void el.offsetWidth; el.classList.add("new"); }
  }
  function renderTabs() {
    if (!TABS) return;
    var box = $("tabs"); if (!box) return;
    box.innerHTML = tabs.map(function (t) {
      var tt = tabTitle(t), g = t.loc.guide && guideById(t.loc.guide), c = g ? clsInfo(g["class"]).color : "";
      return '<div class="tab' + (t === act ? " on" : "") + '" role="tab" aria-selected="' + (t === act) + '" draggable="true" data-tab="' + t.id + '" title="' + esc(tt.short) + '">' +
        (g ? '<span class="tdot" style="--c:' + esc(c) + '"></span>' : '<span class="thome">⌂</span>') +
        '<span class="tt">' + esc(tt.short) + '</span><button class="tx" type="button" tabindex="-1" aria-label="Close tab" title="Close tab (Ctrl+W)">×</button></div>';
    }).join("");
  }
  function tabById(id) { id = +id; for (var i = 0; i < tabs.length; i++) if (tabs[i].id === id) return tabs[i]; return null; }

  /* ---- new window (desktop: a second app window; browser: a browser window) ---- */
  function openWindow(loc) {
    var h = locHash(loc);
    if (isTauri) {
      try {
        window.__TAURI_INTERNALS__.invoke("open_window", { target: h }).catch(function (e) { status("Could not open a new window (" + e + ")."); });
      } catch (e) { status("Could not open a new window."); }
      return;
    }
    window.open(appBase() + h, "_blank", "noopener");
  }

  /* ---- persistence: the main window's tabs come back after a restart ---- */
  var saveTimer = 0, restoring = false;
  function tabsSnapshot() {
    return JSON.stringify({ v: 1, active: tabs.indexOf(act), tabs: tabs.map(function (t) {
      return { guide: t.loc.guide, page: t.loc.page, sec: t.loc.sec, y: t.scrollY || 0, ch: t.chapter || "" };
    }) });
  }
  function saveTabs(now) {
    if (!TABS || WIN !== "main" || restoring || !act) return;
    clearTimeout(saveTimer);
    var w = function () { try { localStorage.setItem(TABS_KEY, tabsSnapshot()); } catch (e) {} };
    if (now) w(); else saveTimer = setTimeout(w, 300);
  }
  function restoreTabs(initial) {
    var saved = null;
    if (WIN === "main") { try { saved = JSON.parse(localStorage.getItem(TABS_KEY) || "null"); } catch (e) {} }
    restoring = true;
    tabs.length = 0; act = null;
    if (saved && saved.tabs && saved.tabs.length) {
      saved.tabs.forEach(function (s) {
        var t = makeTab({ guide: s.guide && guideById(s.guide) ? s.guide : null, page: s.page || "", sec: s.sec || "" });
        t.chapter = s.guide ? s.ch || "" : ""; t.restoreY = t.scrollY = +s.y || 0;
        tabs.push(t);
      });
      act = tabs[Math.max(0, Math.min(saved.active | 0, tabs.length - 1))];
      /* a link opened from outside (or a reload on another chapter) wins over the saved one */
      if (initial && guideById(initial.guide) && !sameLoc(initial, act.loc)) { act = tabs[tabs.length - 1]; restoring = false; openTab(initial, "tab-fg"); return; }
    } else {
      act = makeTab(initial && guideById(initial.guide) ? initial : null); tabs.push(act);
    }
    restoring = false;
    paint(); saveTabs();
  }

  /* ---- right-click menu ---- */
  function showMenu(x, y, items) {
    var m = $("ctxmenu");
    m.innerHTML = items.map(function (it, i) {
      return it === "-" ? '<div class="sep" role="separator"></div>' :
        '<button type="button" role="menuitem" data-i="' + i + '"' + (it[2] ? " disabled" : "") + ">" + esc(it[0]) + (it[3] ? '<kbd>' + esc(it[3]) + "</kbd>" : "") + "</button>";
    }).join("");
    m._items = items; m.hidden = false;
    var w = m.offsetWidth, h = m.offsetHeight;
    m.style.left = Math.max(4, Math.min(x, window.innerWidth - w - 4)) + "px";
    m.style.top = Math.max(4, Math.min(y, window.innerHeight - h - 4)) + "px";
    var b = m.querySelector("button:not([disabled])"); if (b) b.focus();
  }
  function hideMenu() { var m = $("ctxmenu"); if (m && !m.hidden) { m.hidden = true; m._items = null; } }
  function copyText(text) {
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.top = "-1000px";
      document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); } catch (e) {} ta.remove();
    }
    try { if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).catch(fallback); return; } } catch (e) {}
    fallback();
  }
  function linkMenu(x, y, loc, from) {
    showMenu(x, y, [
      ["Open in new tab", function () { openTab(loc, "tab", from); }],
      ["Open in new window", function () { openWindow(loc); }],
      "-",
      ["Copy link", function () { copyText(shareUrl(loc)); status("Link copied."); setTimeout(function () { if ($("status").textContent === "Link copied.") status(""); }, 1500); }]
    ]);
  }
  function tabMenu(x, y, t) {
    showMenu(x, y, [
      ["New tab", function () { openTab({ guide: null }, "tab-fg", t); }, false, "Ctrl+T"],
      ["Duplicate", function () { var n = openTab(t.loc, "tab-fg", t); n.chapter = t.chapter; n.restoreY = t.scrollY || 0; renderTabs(); }],
      ["Move to new window", function () { var l = t.loc; openWindow(l); closeTab(t); }, !t.loc.guide],
      "-",
      ["Close tab", function () { closeTab(t); }, false, "Ctrl+W"],
      ["Close other tabs", function () { tabs.slice().forEach(function (x) { if (x !== t) closeTab(x); }); activate(t); }, tabs.length < 2],
      ["Close tabs to the right", function () { tabs.slice(tabs.indexOf(t) + 1).forEach(closeTab); }, tabs.indexOf(t) === tabs.length - 1],
      ["Reopen closed tab", reopenClosed, !closedTabs.length, "Ctrl+Shift+T"]
    ]);
  }

  /* ---- keyboard: the same shortcuts as a browser ---- */
  function tabKey(k, ctrl, shift, alt) {
    if (!TABS) return false;
    if (alt && !ctrl && k === "ArrowLeft") { goBack(); return true; }
    if (alt && !ctrl && k === "ArrowRight") { goFwd(); return true; }
    if (!ctrl) return false;
    var i = tabs.indexOf(act);
    if (k === "t" || k === "T") { if (shift) reopenClosed(); else openTab({ guide: null }, "tab-fg"); return true; }
    if (k === "w" || k === "W" || k === "F4") { closeTab(act); return true; }
    if (k === "Tab" || k === "PageDown" || k === "PageUp") {
      var d = (k === "PageUp" || (k === "Tab" && shift)) ? -1 : 1;
      activate(tabs[(i + d + tabs.length) % tabs.length]); return true;
    }
    if (/^[1-9]$/.test(k)) { activate(k === "9" ? tabs[tabs.length - 1] : tabs[Math.min(+k - 1, tabs.length - 1)]); return true; }
    return false;
  }

  /* Values the guide pages ask us to remember: keys start with "sb-", values are short strings.
     localStorage, with a cookie as the fallback when storage is blocked. */
  var GS_KEY = "sa-guide-store";
  function guideStore() {
    var o = {};
    try { o = JSON.parse(localStorage.getItem(GS_KEY) || "{}") || {}; } catch (e) {
      try { var m = document.cookie.match(/(?:^|; )sa-guide-store=([^;]*)/); if (m) o = JSON.parse(decodeURIComponent(m[1])) || {}; } catch (e2) {}
    }
    return o;
  }
  function rememberForGuide(k, v) {
    if (typeof k !== "string" || !/^sb-[^\u0000-\u001f]{1,160}$/.test(k) || String(v).length > 200) return;
    var o = guideStore(); delete o[k]; o[k] = String(v); /* newest last, so the trim keeps what is in use */
    var keys = Object.keys(o); if (keys.length > 400) keys.slice(0, keys.length - 400).forEach(function (x) { delete o[x]; });
    var json = JSON.stringify(o);
    try { localStorage.setItem(GS_KEY, json); } catch (e) {
      try { document.cookie = GS_KEY + "=" + encodeURIComponent(json) + "; max-age=31536000; path=/; SameSite=Lax"; } catch (e2) {}
    }
  }

  window.addEventListener("message", function (e) {
    var d = e.data || {}, t = tabOf(e.source);
    if (d.type === "sb-store" && t) rememberForGuide(d.key, d.value);
    if (d.type === "sb-open-guide" && d.id && t) {
      if (!TABS && t === act) openGuide(d.id);
      else if (guideById(d.id)) navigate(t, { guide: d.id, page: "", sec: "" }, true);
    }
    if (!t) return;
    if (d.type === "sb-guide-ready") {
      t.ready = true; t.season = d.season || "";
      if (t === act && $("vseason")) $("vseason").textContent = t.season;
      if (t.pending) { t.quietUntil = Date.now() + 1000; toFrame(t, { type: "sb-cmd", cmd: "goto", page: t.pending.page, sec: t.pending.sec }); t.pending = null; }
      if (t.restoreY) { toFrame(t, { type: "sb-tab", cmd: "scroll", y: t.restoreY }); t.restoreY = 0; }
    }
    /* the guide changed chapter: keep the URL and the tab title on it */
    if (d.type === "sb-page" && typeof d.page === "string" && t.loc.guide) {
      if (TABS && Date.now() > t.quietUntil && d.page !== t.loc.page) { t.back.push(t.loc); if (t.back.length > 50) t.back.shift(); t.fwd = []; }
      t.loc = { guide: t.loc.guide, page: d.page, sec: d.sec || "" };
      t.chapter = d.title || "";
      if (t === act) {
        setTitle(tabTitle(t).full);
        var h = guideHash(t.loc.guide, d.page, d.sec);
        if (location.hash !== h) try { history.replaceState(TABS ? null : { guide: t.loc.guide, page: d.page, sec: d.sec || "" }, "", h); } catch (e2) {}
        if (TABS) paint();
      } else renderTabs();
      saveTabs();
    }
    if (!TABS) return;
    if (d.type === "sb-tab-scroll") { t.scrollY = d.y | 0; saveTabs(); }
    if (d.type === "sb-tab-dismiss") hideMenu();
    if (d.type === "sb-tab-key") tabKey(d.key, d.ctrl, d.shift, d.alt);
    if ((d.type === "sb-tab-open" || d.type === "sb-tab-menu") && d.loc && guideById(d.loc.guide)) {
      var loc = { guide: d.loc.guide, page: String(d.loc.page || ""), sec: String(d.loc.sec || "") };
      if (d.type === "sb-tab-open") openTab(loc, d.how === "window" ? "window" : d.how === "tab-fg" ? "tab-fg" : "tab", t);
      else { var r = t.frame.getBoundingClientRect(); linkMenu(r.left + (+d.x || 0), r.top + (+d.y || 0), loc, t); }
    }
  });
  window.addEventListener("popstate", function (e) {
    if (TABS) return; /* tab mode keeps its own history per tab */
    var s = (e.state && e.state.guide) ? e.state : parseHash(location.hash);
    if (!s) { closeGuide(); return; }
    if (s.guide === act.loc.guide && !$("viewer").hidden) { if (s.page) toGuide({ type: "sb-cmd", cmd: "goto", page: s.page, sec: s.sec }); return; }
    openGuide(s.guide, false, s.page, s.sec);
  });

  /* tab strip and right-click menu wiring (tab mode only) */
  function wireTabs() {
    document.documentElement.classList.add("tabs");
    $("tabbar").hidden = false;
    var box = $("tabs");
    box.addEventListener("mousedown", function (e) {
      var el = e.target.closest(".tab"); if (!el) return;
      if (e.button === 1) e.preventDefault();
      if (e.button === 0 && !e.target.closest(".tx")) activate(tabById(el.getAttribute("data-tab")));
    });
    box.addEventListener("click", function (e) {
      var x = e.target.closest(".tx"); if (x) { e.stopPropagation(); closeTab(tabById(x.parentNode.getAttribute("data-tab"))); }
    });
    box.addEventListener("auxclick", function (e) {
      var el = e.target.closest(".tab"); if (el && e.button === 1) { e.preventDefault(); closeTab(tabById(el.getAttribute("data-tab"))); }
    });
    box.addEventListener("contextmenu", function (e) {
      var el = e.target.closest(".tab"); e.preventDefault();
      if (el) tabMenu(e.clientX, e.clientY, tabById(el.getAttribute("data-tab")));
    });
    $("tabbar").addEventListener("dblclick", function (e) { if (!e.target.closest(".tab, button")) openTab({ guide: null }, "tab-fg"); });
    $("newTabBtn").onclick = function () { openTab({ guide: null }, "tab-fg"); };
    /* drag to reorder */
    var drag = null;
    box.addEventListener("dragstart", function (e) {
      var el = e.target.closest(".tab"); if (!el) return;
      drag = tabById(el.getAttribute("data-tab")); el.classList.add("drag");
      try { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", shareUrl(drag.loc)); } catch (x) {}
    });
    box.addEventListener("dragover", function (e) {
      if (!drag) return; e.preventDefault();
      var el = e.target.closest(".tab"), o = el && tabById(el.getAttribute("data-tab"));
      if (!o || o === drag) return;
      var r = el.getBoundingClientRect(), after = e.clientX > r.left + r.width / 2;
      tabs.splice(tabs.indexOf(drag), 1);
      tabs.splice(tabs.indexOf(o) + (after ? 1 : 0), 0, drag);
      renderTabs();
      var d = document.querySelector('.tab[data-tab="' + drag.id + '"]'); if (d) d.classList.add("drag");
    });
    box.addEventListener("dragend", function () { drag = null; renderTabs(); saveTabs(); });
    box.addEventListener("drop", function (e) { if (drag) e.preventDefault(); });
    if ($("tNavBack")) { $("tNavBack").onclick = function () { goBack(); }; $("tNavFwd").onclick = function () { goFwd(); }; }

    /* build cards and their "open this version" tags: right-click, middle-click, Ctrl/Shift-click */
    function cardLoc(e) {
      var o = e.target.closest("[data-open]");
      if (o) return { guide: o.getAttribute("data-open"), page: o.getAttribute("data-page") || "", sec: "" };
      var c = e.target.closest(".card"); return c ? { guide: c.getAttribute("data-id"), page: "", sec: "" } : null;
    }
    $("grid").addEventListener("mousedown", function (e) { if (e.button === 1 && cardLoc(e)) e.preventDefault(); });
    $("grid").addEventListener("auxclick", function (e) {
      var l = e.button === 1 && cardLoc(e); if (!l) return;
      e.preventDefault(); openTab(l, e.shiftKey ? "tab-fg" : "tab");
    });
    $("grid").addEventListener("click", function (e) {
      if (!(e.ctrlKey || e.metaKey || e.shiftKey) || e.button) return;
      var l = cardLoc(e); if (!l) return;
      e.preventDefault(); e.stopImmediatePropagation();
      openTab(l, (e.ctrlKey || e.metaKey) ? (e.shiftKey ? "tab-fg" : "tab") : "window");
    }, true);
    $("grid").addEventListener("contextmenu", function (e) {
      var l = cardLoc(e); if (!l) return;
      e.preventDefault(); linkMenu(e.clientX, e.clientY, l);
    });

    var m = $("ctxmenu");
    m.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-i]"); if (!b || !m._items) return;
      var it = m._items[+b.getAttribute("data-i")]; hideMenu(); if (it && it[1]) it[1]();
    });
    m.addEventListener("keydown", function (e) {
      var bs = Array.prototype.slice.call(m.querySelectorAll("button:not([disabled])")), i = bs.indexOf(document.activeElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); var n = bs[(i + (e.key === "ArrowDown" ? 1 : -1) + bs.length) % bs.length]; if (n) n.focus(); }
    });
    document.addEventListener("mousedown", function (e) { if (!e.target.closest("#ctxmenu")) hideMenu(); }, true);
    window.addEventListener("blur", function () { setTimeout(function () { if (document.activeElement && document.activeElement.tagName === "IFRAME") hideMenu(); }, 0); });
    window.addEventListener("resize", hideMenu);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") hideMenu();
      var c = e.ctrlKey || e.metaKey;
      var mine = (c && /^(t|w|T|W|Tab|PageUp|PageDown|[1-9]|F4)$/.test(e.key)) || (e.altKey && !c && (e.key === "ArrowLeft" || e.key === "ArrowRight"));
      if (mine && tabKey(e.key, c, e.shiftKey, e.altKey)) e.preventDefault();
    });
    window.addEventListener("mouseup", function (e) { if (e.button === 3 || e.button === 4) { e.preventDefault(); if (e.button === 3) goBack(); else goFwd(); } });
    window.addEventListener("pagehide", function () { saveTabs(true); });
    window.addEventListener("beforeunload", function () { saveTabs(true); });
  }

  /* ---------------- wiring ---------------- */
  function applyTheme() { document.documentElement.setAttribute("data-theme", cfg.theme === "light" ? "light" : "dark"); }
  $("grid").addEventListener("click", function (e) {
    /* Ctrl/Cmd/Shift/middle-click on a card: the browser opens its link in a new tab */
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button) return;
    if (e.target.closest(".card")) e.preventDefault();
    var t = e.target.closest("[data-open]");
    if (t) { e.stopPropagation(); openGuide(t.getAttribute("data-open"), true, t.getAttribute("data-page")); return; }
    var c = e.target.closest(".card"); if (c) openGuide(c.getAttribute("data-id"));
  });
  /* Navigation bar: Home closes the guide, Back/Forward walk the browser history (which
     includes chapter changes inside the guide), Index and Theme are sent to the guide. */
  /* Guarded: a cached older page may lack these buttons, and a missing one must not stop the
     rest of the wiring (that left the builds list empty). */
  if ($("homeBtn")) {
  $("homeBtn").onclick = function () {
    if (TABS) { navigate(act, { guide: null }, true); return; }
    closeGuide();
    if (history.state && history.state.guide) history.pushState({}, "", location.pathname + location.search);
  };
  $("navBack").onclick = function () { if (TABS) goBack(); else history.back(); };
  $("navFwd").onclick = function () { if (TABS) goFwd(); else history.forward(); };
  $("indexBtn").onclick = function () { toGuide({ type: "sb-cmd", cmd: "index" }); };
  /* Esc closes the guide's Index dropdown even when the focus is still on the app's Index button */
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("viewer").hidden) toGuide({ type: "sb-cmd", cmd: "index", open: false }); });
  $("vthemeBtn").onclick = function () {
    cfg.theme = cfg.theme === "light" ? "dark" : "light";
    saveCfg(); applyTheme();
    tabs.forEach(function (t) { toFrame(t, { type: "sb-cmd", cmd: "theme", theme: cfg.theme }); });
  };
  }
  $("q").addEventListener("input", render);
  $("sort").value = cfg.sort || "best";
  if (!$("sort").value) $("sort").value = "best";
  $("sort").onchange = function () { cfg.sort = $("sort").value; saveCfg(); render(); };
  $("showOld").onchange = render;
  $("tierFor").onchange = render;
  $("curOnly").onchange = render;
  $("clearBtn").onclick = function () {
    state.f.cls.clear(); state.f.type.clear(); state.f.tier.clear(); state.f.origin.clear(); state.f.by.clear(); $("q").value = ""; $("curOnly").checked = false; $("showOld").checked = false;
    buildFilters(); render();
  };
  $("refreshBtn").onclick = refresh;
  $("aboutBtn").onclick = function () { $("about").showModal(); };
  $("about").addEventListener("click", function (e) {
    var t = e.target.closest("[data-atab]"); if (!t) return;
    var id = t.getAttribute("data-atab");
    Array.prototype.forEach.call(this.querySelectorAll("[data-atab]"), function (b) { b.setAttribute("aria-selected", b === t); });
    Array.prototype.forEach.call(this.querySelectorAll("[data-apane]"), function (p) { p.hidden = p.getAttribute("data-apane") !== id; });
  });
  $("settingsBtn").onclick = function () {
    $("sRepo").value = cfg.repo; $("sRef").value = cfg.ref === "HEAD" ? "" : cfg.ref; $("sToken").value = cfg.token; $("sTheme").value = cfg.theme;
    $("settings").showModal();
  };
  $("settings").addEventListener("close", function () {
    if ($("settings").returnValue !== "save") return;
    cfg.repo = ($("sRepo").value || DEFAULTS.repo).trim().replace(/^https?:\/\/github\.com\//, "").replace(/\/$/, "");
    cfg.ref = ($("sRef").value || "HEAD").trim();
    cfg.token = $("sToken").value.trim();
    cfg.theme = $("sTheme").value;
    saveCfg(); applyTheme(); refresh();
  });

  /* Install button (web app / PWA). Shown in any browser; hidden inside the Tauri apps and
     when already running as an installed app. Uses the browser's install prompt when it has
     one, otherwise shows step-by-step instructions for this browser. */
  var deferredInstall = null;
  var standalone = (window.matchMedia && matchMedia("(display-mode: standalone)").matches) || navigator.standalone === true;
  $("installBtn").hidden = isTauri || standalone;
  window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); deferredInstall = e; if (!isTauri) $("installBtn").hidden = false; });
  window.addEventListener("appinstalled", function () { $("installBtn").hidden = true; deferredInstall = null; });
  function installSteps() {
    var ua = navigator.userAgent;
    var ios = /iPhone|iPad|iPod/i.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    var android = /Android/i.test(ua), firefox = /Firefox|FxiOS/i.test(ua);
    var safari = /Safari/i.test(ua) && !/Chrome|Chromium|CriOS|Edg|OPR|Firefox|FxiOS/i.test(ua);
    if (ios) return ["On iPhone or iPad", safari ? [
      "Tap the <b>Share</b> button (square with an arrow) in Safari's toolbar.",
      "Scroll down and tap <b>Add to Home Screen</b>.",
      "Tap <b>Add</b>, then open Sanctuary Architect from your home screen."] : [
      "Open this page in <b>Safari</b> (other iOS browsers may not offer Add to Home Screen).",
      "Tap <b>Share</b>, then <b>Add to Home Screen</b>, then <b>Add</b>."]];
    if (safari) return ["In Safari on Mac", [
      "Choose <b>File → Add to Dock</b> (Safari 17 or newer).",
      "Click <b>Add</b>. Sanctuary Architect now opens from the Dock in its own window."]];
    if (firefox && android) return ["In Firefox for Android", [
      "Tap the <b>⋮</b> menu.", "Tap <b>Install</b> (or <b>Add to Home screen</b>), then confirm."]];
    if (firefox) return ["In Firefox", [
      "Firefox on desktop cannot install web apps. Bookmark this page, or open it in Chrome or Edge and press Install.",
      "Or download the native app for your system using the link below."]];
    if (android) return ["On Android", [
      "Tap the browser's <b>⋮</b> menu.", "Tap <b>Install app</b> or <b>Add to Home screen</b>, then <b>Install</b>.",
      "Open Sanctuary Architect from your home screen or app drawer."]];
    return ["In Chrome, Edge or Brave", [
      "Click the <b>install icon</b> at the right end of the address bar, or open the browser menu and choose <b>Install Sanctuary Architect</b> (Edge: <b>Apps → Install this site as an app</b>).",
      "Click <b>Install</b> to confirm. It opens in its own window and gets a Start menu / dock icon.",
      "If you see no install option, it is already installed: open it from your apps."]];
  }
  $("installBtn").onclick = function () {
    if (deferredInstall) {
      deferredInstall.prompt();
      deferredInstall.userChoice.then(function (r) { deferredInstall = null; if (r && r.outcome === "accepted") $("installBtn").hidden = true; });
      return;
    }
    var st = installSteps();
    $("iHere").textContent = st[0] + ":";
    $("iSteps").innerHTML = st[1].map(function (x) { return "<li>" + x + "</li>"; }).join("");
    var rel = "https://github.com/" + (cfg.repo || DEFAULTS.repo) + "/releases/latest";
    $("iNative").href = rel;
    $("installDlg").showModal();
  };
  try { if ("serviceWorker" in navigator && /^https?:$/.test(location.protocol)) navigator.serviceWorker.register("sw.js"); } catch (e) {}

  applyTheme();
  act = makeTab(); tabs.push(act);
  if (TABS) wireTabs();
  refresh().then(function () {
    var s = parseHash(window.SB_INIT || location.hash);
    if (TABS) { if (state.index) restoreTabs(s); return; }
    if (s && state.index) openGuide(s.guide, false, s.page, s.sec);
  });
})();
