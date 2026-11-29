# Sanctuary Architect

Searchable Diablo 4 seasonal build guides, for Windows, Android and Debian/Ubuntu Linux.
Unofficial fan project. Diablo IV and its art are trademarks and copyright of Blizzard
Entertainment; no Blizzard assets are stored in this repository.

## Install

**[⬇ Install page with one-click downloads](https://caustisyn.github.io/Sanctuary-Architect/#install)** (GitHub Pages; it detects your system and picks the right file).

| Platform | Download |
|---|---|
| Windows 10/11 | [Sanctuary-Architect-windows-setup.exe](https://github.com/CaustiSyn/Sanctuary-Architect/releases/latest/download/Sanctuary-Architect-windows-setup.exe) · [.msi](https://github.com/CaustiSyn/Sanctuary-Architect/releases/latest/download/Sanctuary-Architect-windows.msi) |
| Debian / Ubuntu | [Sanctuary-Architect-linux.deb](https://github.com/CaustiSyn/Sanctuary-Architect/releases/latest/download/Sanctuary-Architect-linux.deb) |
| Android 7+ | [Sanctuary-Architect-android.apk](https://github.com/CaustiSyn/Sanctuary-Architect/releases/latest/download/Sanctuary-Architect-android.apk) |
| Web (any device, incl. iPhone/Mac) | [Open the web app](https://caustisyn.github.io/Sanctuary-Architect/app/) |

Downloads work once the first release is published (see [Publishing a release](#publishing-a-release)).

<details open><summary><b>Windows</b></summary>

1. Download `Sanctuary-Architect-windows-setup.exe` (or the `.msi` for managed/silent installs).
2. Double-click it. If **"Windows protected your PC"** (SmartScreen) appears, click **More info → Run anyway**. The build is not code-signed, so this is expected.
3. Click **Next → Install → Finish**. If asked for Microsoft Edge WebView2, allow it; the installer downloads it.
4. Launch **Sanctuary Architect** from the Start menu.

Update: run the newer installer over the old one (settings are kept). Uninstall: **Settings → Apps → Installed apps → Sanctuary Architect → Uninstall**.
</details>

<details open><summary><b>Debian / Ubuntu</b></summary>

1. Download `Sanctuary-Architect-linux.deb`.
2. In a terminal:
   ```bash
   cd ~/Downloads
   sudo apt install ./Sanctuary-Architect-linux.deb
   ```
   (The `./` makes apt install the local file and pull in WebKitGTK.) Or double-click the file and press **Install** in Software Center.
3. Launch **Sanctuary Architect** from the applications menu.

Update: install the newer `.deb` the same way. Uninstall: `sudo apt remove sanctuary-architect`.
</details>

<details open><summary><b>Android</b></summary>

1. On the phone, download `Sanctuary-Architect-android.apk`.
2. Tap the finished download (or **Files → Downloads → the .apk**).
3. If Android blocks installs from this source, tap **Settings → Allow from this source**, then go back.
4. Tap **Install**. If Play Protect warns, tap **More details → Install anyway** (normal for apps outside the Play Store).
5. Tap **Open**. You can turn "Allow from this source" off again afterwards.

Update: install a newer `.apk` over the old one. Uninstall: long-press the icon → **Uninstall**.
</details>

<details open><summary><b>Web app (Chrome, Edge, Safari, iPhone, iPad, Mac)</b></summary>

1. Open the [web app](https://caustisyn.github.io/Sanctuary-Architect/app/).
2. Press **Install** in its top bar. Chrome/Edge show their install prompt; on other browsers the button shows the exact steps:
   - **iPhone/iPad (Safari):** Share → **Add to Home Screen** → Add.
   - **Mac (Safari 17+):** File → **Add to Dock**.
   - **Firefox desktop:** cannot install web apps; bookmark it or use Chrome/Edge.
3. It opens in its own window and works offline after the first visit.
</details>

> The Pages site and token-free downloads need the repository to be **public**. While it is private, download from [Releases](../../releases/latest) while signed in, and enter a read-only GitHub token under **Settings** in the app.

### Publishing a release

Push a version tag; `.github/workflows/build-apps.yml` builds every platform and attaches the files above to a GitHub Release:

```bash
git tag v0.1.0 && git push origin v0.1.0
```

The landing page is deployed by `.github/workflows/pages.yml` (enable **Settings → Pages → Source: GitHub Actions** once).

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
