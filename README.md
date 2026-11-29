# Sanctuary Architect

Searchable Diablo 4 seasonal build guides, for Windows, Android and Debian/Ubuntu Linux.
Unofficial fan project. Diablo IV and its art are trademarks and copyright of Blizzard
Entertainment; no Blizzard assets are stored in this repository.

## Install

Landing page with download buttons: see the repo's GitHub Pages site (deployed by `.github/workflows/pages.yml`).
Releases are published when you push a version tag: `git tag v0.1.0 && git push origin v0.1.0`.

| Platform | File (from [Releases](../../releases/latest)) | How |
|---|---|---|
| Web (any device) | the Pages site | Press **Install** in the top bar, or Add to Home Screen |
| Windows | `Sanctuary-Architect-windows-setup.exe` / `.msi` | Run it; choose *More info → Run anyway* on the SmartScreen prompt (unsigned) |
| Debian / Ubuntu | `Sanctuary-Architect-linux.deb` | `sudo apt install ./Sanctuary-Architect-linux.deb` |
| Android | `Sanctuary-Architect-android.apk` | Allow installs from unknown sources, open the file, Install |

## How it fits together

| Path | What |
|---|---|
| `skill/` | The SanctuaryArchitect Claude skill: intake questions, research protocol, JSON schema, renderer, themed template, class banner colours, crests and tooltip glossary. |
| `guides/<class>/<slug>.html` | Generated guides (self-contained HTML). `<slug>.json` is the source. |
| `guides/index.json` | Search/filter index the app reads. Rebuilt by the renderer. |
| `data/season.json` | The live season/patch; guides older than this are flagged in the app. |
| `app/` | Tauri 2 app (one web UI, three targets). `app/src` is the UI. |
| `site/` | GitHub Pages landing page with install buttons; `app/src` is published beside it as an installable web app (PWA). |
| `tools/bundle.py` | Copies guides into the app so it works offline on first launch. |
| `examples/` | Demo build JSON used to preview the layout. |

The app loads `guides/index.json` and each guide live from this repo, caches them on the
device, and falls back to the copy bundled at build time. Adding a guide is a commit; no
app release is needed. For a **private** repo, enter a read-only GitHub token under
Settings in the app (or make the repo public).

## Generating a guide

Use the skill: name a class, answer the stage / endgame-content questions, and it
researches the live season (cross-checked on maxroll.gg/d4 and mobalytics.gg/diablo-4),
then runs:

```bash
python skill/scripts/render_build.py build.json --repo .
```

Leveling guides must include a `transition` block (hand-off into a recommended endgame
build). After editing the template or glossary, re-render everything with
`python skill/scripts/render_build.py --all .`.

## Building the apps

CI (`.github/workflows/build-apps.yml`, run manually or on a `v*` tag) produces:
Windows `.msi` and `.exe`, Debian `.deb`, and an Android `.apk` (debug-signed so it
sideloads; Play Store release signing is not set up).

Local desktop build: install [Tauri 2 prerequisites](https://v2.tauri.app/start/prerequisites/), then

```bash
cd app && npm install && npm run icons && npm run build
```

Preview the UI without Tauri: `python3 tools/bundle.py && python3 -m http.server -d app/src`.

## Tooltips and art

Highlighted names in guides (skills, aspects, uniques, glyphs) and glossary terms
(Greater Affix, Tempering, Lucky Hit, ...) show a tooltip on hover or tap. Class banners
use original colours and crest art. To show an official class portrait, set `portrait_url`
for a class in `skill/assets/classes.json` to an officially hosted image; it is loaded by
link at runtime and never copied into the repo.
