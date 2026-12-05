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
        known ? '<i style="--ico:url(\'icons/' + esc(String(g["class"]).toLowerCase()) + '.png\')"></i>' : crestSvg(c.crest)) + "</div>";
    return '<a class="card' + (g.superseded_by ? " archived" : "") + '" href="' + esc(guideHash(g.id)) + '" data-id="' + esc(g.id) + '" style="--c:' + esc(c.color) + ";--c2:" + esc(c.color2 || "#222") + '">' +
      '<div class="banner">' + emblem + '<div class="bt"><div class="cls">' + esc(g["class"]) + (g.archetype ? " · " + esc(g.archetype) : "") + "</div><h3>" + esc(g.build_name) + "</h3></div>" +
      '<div class="tierbadge" style="--tc:var(--tier-' + tierLetter(gr) + ')" title="Tier for the selected content"><small>Tier</small><span>' + esc(gr) + "</span></div></div>" +
      '<div class="body"><div class="tags">' + tags + "</div>" +
      (g.tagline ? '<div class="tagline">' + esc(g.tagline.replace(/\*\*/g, "")) + "</div>" : "") +
      bylineHtml(g) +
      '<div class="meta">' + esc(g.season) + (g.patch ? " · " + esc(g.patch) : "") + " · updated " + esc(g.updated) + "</div>" +
      '<div class="grades">' + grades + "</div></div></a>";
  }

  /* ---------------- viewer ---------------- */
  /* Every guide chapter has its own URL: #guide=<id>&page=<chapter>[&sec=<section>].
     Opening that URL (new tab, bookmark, reload) lands on that chapter, and the browser tab
     title names the chapter and the build. */
  var APP_NAME = "Sanctuary Architect";
  var pendingPage = null, openId = null;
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
  function appBase() { return location.href.split("#")[0]; }
  function setTitle(t) {
    document.title = t;
    /* desktop app: the window title follows too (no-op in a browser) */
    try { var T = window.__TAURI_INTERNALS__; if (T && T.invoke) T.invoke("plugin:window|set_title", { label: "main", value: t }).catch(function () {}); } catch (e) {}
  }
  function openGuide(id, push, pageId, sec) {
    var g = byId(id);
    pendingPage = pageId ? { page: pageId, sec: sec || "" } : null;
    if (!g) { status("That guide is not in the index yet."); return; }
    openId = id;
    setTitle(g.build_name + " · " + APP_NAME);
    $("vtitle").textContent = g.build_name + " · " + g["class"];
    $("openWeb").href = "https://github.com/" + cfg.repo + "/blob/" + (cfg.ref === "HEAD" ? "HEAD" : cfg.ref) + "/" + g.path;
    $("frame").srcdoc = '<p style="font-family:serif;color:#9b8a74;padding:20px">Loading…</p>';
    $("viewer").hidden = false; document.documentElement.classList.add("viewing");
    if (push !== false) history.pushState({ guide: id }, "", guideHash(id, pageId, sec));
    load(g.path, "guide:" + g.id + "@" + g.updated).then(function (r) {
      var html = r.text;
      /* carry the app theme into the guide */
      var theme = cfg.theme === "light" ? "light" : "dark";
      html = html.replace('<html lang="en" data-theme="dark">', '<html lang="en" data-theme="' + theme + '">');
      /* The guide frame is sandboxed (no storage of its own), so the app remembers the guide's
         choices (skill tree level, Paragon points, gear tab) and hands them back on open. */
      html = html.replace("<head>", "<head><script>window.SB_STORE=" + JSON.stringify(guideStore()).replace(/</g, "\\u003c") +
        ";window.SB_APP=" + JSON.stringify({ base: appBase(), id: g.id }).replace(/</g, "\\u003c") + ";</script>");
      $("frame").srcdoc = html;
    }).catch(function (e) {
      $("frame").srcdoc = '<p style="font-family:serif;color:#c9302a;padding:20px">Could not load this guide (' + esc(e.message) + ").</p>";
    });
  }
  function closeGuide() { openId = null; setTitle(APP_NAME); $("viewer").hidden = true; document.documentElement.classList.remove("viewing"); $("frame").srcdoc = ""; }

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
    var d = e.data || {};
    if (d.type === "sb-store" && $("frame") && e.source === $("frame").contentWindow) rememberForGuide(d.key, d.value);
    if (d.type === "sb-open-guide" && d.id) openGuide(d.id);
    if (d.type === "sb-guide-ready") {
      if ($("vseason")) $("vseason").textContent = d.season || "";
      if (pendingPage) { toGuide({ type: "sb-cmd", cmd: "goto", page: pendingPage.page, sec: pendingPage.sec }); pendingPage = null; }
    }
    /* the guide changed chapter: keep the URL and the tab title on it */
    if (d.type === "sb-page" && openId && $("frame") && e.source === $("frame").contentWindow && typeof d.page === "string") {
      var g = byId(openId);
      setTitle((d.title ? d.title + " · " : "") + (g ? g.build_name : d.build || "") + " · " + APP_NAME);
      var h = guideHash(openId, d.page, d.sec);
      if (location.hash !== h) try { history.replaceState({ guide: openId, page: d.page, sec: d.sec || "" }, "", h); } catch (e2) {}
    }
  });
  window.addEventListener("popstate", function (e) {
    var s = (e.state && e.state.guide) ? e.state : parseHash(location.hash);
    if (!s) { closeGuide(); return; }
    if (s.guide === openId && !$("viewer").hidden) { if (s.page) toGuide({ type: "sb-cmd", cmd: "goto", page: s.page, sec: s.sec }); return; }
    openGuide(s.guide, false, s.page, s.sec);
  });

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
  function toGuide(msg) { try { $("frame").contentWindow.postMessage(msg, "*"); } catch (e) {} }
  /* Guarded: a cached older page may lack these buttons, and a missing one must not stop the
     rest of the wiring (that left the builds list empty). */
  if ($("homeBtn")) {
  $("homeBtn").onclick = function () {
    closeGuide();
    if (history.state && history.state.guide) history.pushState({}, "", location.pathname + location.search);
  };
  $("navBack").onclick = function () { history.back(); };
  $("navFwd").onclick = function () { history.forward(); };
  $("indexBtn").onclick = function () { toGuide({ type: "sb-cmd", cmd: "index" }); };
  /* Esc closes the guide's Index dropdown even when the focus is still on the app's Index button */
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("viewer").hidden) toGuide({ type: "sb-cmd", cmd: "index", open: false }); });
  $("vthemeBtn").onclick = function () {
    cfg.theme = cfg.theme === "light" ? "dark" : "light";
    saveCfg(); applyTheme();
    toGuide({ type: "sb-cmd", cmd: "theme", theme: cfg.theme });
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
  var isTauri = !!(window.__TAURI_INTERNALS__ || window.__TAURI__);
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
  refresh().then(function () {
    var s = parseHash(location.hash);
    if (s && state.index) openGuide(s.guide, false, s.page, s.sec);
  });
})();
