/* Caches the app shell so the web app opens offline. Guides are cached by app.js (IndexedDB). */
var V = "sa-shell-19";
var SHELL = ["./", "index.html", "app.js?v=16", "styles.css?v=13", "d4-logo.png", "icons/barbarian.webp", "icons/druid.webp", "icons/necromancer.webp", "icons/paladin.webp", "icons/rogue.webp", "icons/sorcerer.webp", "icons/spiritborn.webp", "icons/warlock.webp", "manifest.webmanifest", "icon-192.png?v=4", "icon-512.png?v=4"];
self.addEventListener("install", function (e) { e.waitUntil(caches.open(V).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); })); });
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) { return Promise.all(ks.filter(function (k) { return k !== V; }).map(function (k) { return caches.delete(k); })); }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (e) {
  var u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  /* network first so updates show up, cache as fallback */
  /* "no-cache" revalidates with the server, so the page and its script never mix versions */
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then(function (r) {
    var copy = r.clone(); caches.open(V).then(function (c) { c.put(e.request, copy); }); return r;
  }).catch(function () { return caches.match(e.request); }));
});
