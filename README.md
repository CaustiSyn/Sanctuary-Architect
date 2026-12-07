# Sanctuary Architect

Searchable Diablo 4 seasonal build guides, for Windows, Android and Debian/Ubuntu Linux.
Created by **Kevin Webb** ([kevinpwebb@gmail.com](mailto:kevinpwebb@gmail.com)) and
**Sylvain Duval** ([syncrosys@gmail.com](mailto:syncrosys@gmail.com)).

Unofficial fan project. Diablo IV and its art are trademarks and copyright of Blizzard
Entertainment. Paragon board layouts in `skill/assets/paragon/`, skill tree layouts in
`skill/assets/skilltree/` and loot filter IDs in `skill/assets/lootfilter/` are Diablo IV game data
© Blizzard Entertainment, read via [DiabloTools/d4data](https://github.com/DiabloTools/d4data)
and not covered by our licence. The Diablo IV logo and the aspect-type, socket and War Plans icons in
`skill/assets/icons/` are © Blizzard Entertainment and are likewise not covered by our licence.
The class, skill, gear-slot and rune icons are original Sanctuary Architect art.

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

## Install the Claude skill or plugin

**Step by step for Windows, Mac and Linux (Debian/Ubuntu): [INSTALL.md](INSTALL.md)** (also inside each zip as `HOWTO.txt`).

Every change to `skill/` (or the app version) on the default branch is packaged by the
**Package skill** workflow and committed to `dist/`, with a version that goes up on every
skill change (`dist/latest.json`).

- **Claude Code plugin** (updates through Claude Code):
  ```
  /plugin marketplace add CaustiSyn/Sanctuary-Architect
  /plugin install sanctuary-architect@sanctuary-architect
  ```
  Turn on auto-update for the marketplace under `/plugin` → Marketplaces to get new versions at startup.
- **Claude Code skill**: unzip [`dist/sanctuary-architect-skill.zip`](dist/sanctuary-architect-skill.zip) into `~/.claude/skills/`.
- **claude.ai**: upload `dist/sanctuary-architect-skill.zip` under Settings → Capabilities → Skills.

Then type `/sanctuary-architect` (or just a class name). On every run the skill first runs
`scripts/check_update.py`, which compares its own `version.json` with `dist/latest.json`:

| Installed as | When a newer version exists |
|---|---|
| Claude Code skill folder | Updates itself in place, re-reads the new instructions, then runs. |
| Claude Code plugin | Uses a fresh copy for this run and runs `claude plugin update`; the new version loads after `/reload-plugins` or a restart. |
| claude.ai upload | Uses a fresh copy for this run if the sandbox can reach GitHub; uploaded skills are read-only, so re-upload the zip to keep it. |
| No network | Runs with the installed copy. |

Desktop and Android app builds stay as release assets (see Install above), not in `dist/`.

## Backups and undoing a change

Git keeps every version of every file, so nothing committed is ever lost. On top of that,
`.github/workflows/backup.yml` runs on every commit or merged PR to `Sanctuary-Architect`
(and weekly):

- It tags the commit `snapshot/<date-time>-<sha>` (see [Tags](../../tags)). Tags are permanent restore points.
- It uploads a **backup** artifact (a full `git bundle` of the repo plus a zip of `guides/` and `data/`), kept 90 days, under [Actions → Backup snapshot](../../actions/workflows/backup.yml).

**Undo a merged PR:** open the PR on GitHub and press **Revert**. That makes a new PR that
undoes it; merge that one. History stays intact.

**Roll a file or the whole repo back to a snapshot:**

```bash
git fetch --tags
git checkout snapshot/2026-12-01-1830-abc1234 -- guides/   # just the guides
git commit -m "Restore guides from snapshot" && git push
```

**Restore from a downloaded bundle** (if the repo itself were lost): `git clone backup.bundle Sanctuary-Architect`.

Recommended once, in **Settings → Branches → Add rule** for `Sanctuary-Architect`: require a
pull request before merging and block force pushes. Then nothing can overwrite history.

## How it fits together

| Path | What |
|---|---|
| `skill/` | The SanctuaryArchitect Claude skill: intake questions, research protocol, JSON schema, renderer, themed template, class banner colours, crests and tooltip glossary. |
| `guides/<class>/<slug>.html` | Generated guides (self-contained HTML). `<slug>.json` is the source. |
| `skill/assets/paragon/<class>.json` | Paragon board layouts per class (entered once per season from a planner); guides mark which nodes are taken. |
| `skill/assets/skilltree/<class>.json` | The in-game skill tree per class (layout, level gates, modifiers, from game data via `tools/skilltree_from_d4data.py`). Every guide gets a level-by-level tree from its skill allocation (`skill/scripts/skilltree_plan.py`). |
| `skill/assets/lootfilter/ids.json` | Affix and item type IDs for in-game loot filter import codes (game data via `tools/lootfilter_from_d4data.py`). Every guide gets a Leveling and an Endgame filter (`skill/scripts/lootfilter.py`). |
| `guides/index.json` | Search/filter index the app reads. Rebuilt by the renderer. |
| `data/season.json` | The live season/patch; guides older than this are flagged in the app. |
| `data/gamedata/<class>.json` | Skills, aspects, uniques, tempers and glyphs from the game data (via DiabloTools/d4data), for the theorycraft engine. |
| `tools/theorycraft/` | Theorycraft engine: damage model, build search, leveling planner, guide export (`python -m tools.theorycraft`). Assumptions in `data/theorycraft/assumptions.json`; tests in `tests/`. |
| `app/` | Tauri 2 app (one web UI, three targets). `app/src` is the UI. |
| `site/` | GitHub Pages landing page with install buttons; `app/src` is published beside it as an installable web app (PWA). |
| `tools/bundle.py` | Copies guides into the app so it works offline on first launch. |
| `examples/` | Demo build JSON used to preview the layout. |

The app loads `guides/index.json` and each guide live from this repo, caches them on the
device, and falls back to the copy bundled at build time. Adding a guide is a commit; no
app release is needed. For a **private** repo, enter a read-only GitHub token under
Settings in the app (or make the repo public).

## Creating a build (step by step)

Full illustrated guide: [How to create a build](https://caustisyn.github.io/Sanctuary-Architect/create-a-build.html) (also under **About → Create a build** in the app).

**With Claude (recommended)**

1. Open Claude in the *Diablo 4 Seasonal Builder* project (the `sanctuary-architect` skill, with access to this repo).
2. Type a class, e.g. `Necromancer`, or describe the build.
3. Answer three questions: **Leveling or Endgame**; **Overall, Pit Push, Speedfarming or Bossing** (for Leveling: which endgame build it hands off to); **meta pick, off-meta, AI theorycraft, or a skill you have in mind**.
4. Claude confirms the live season and patch on maxroll.gg/d4 and mobalytics.gg/diablo-4 (updating `data/season.json` if needed).
5. It researches skills, rotation, Paragon (glyphs, legendary nodes, and the boards read from a d4builds/Maxroll/Mobalytics planner), gear and stat priorities, seasonal powers and systems, cross-checking each claim. Anything unconfirmed goes in the guide's Verification Notes.
6. It renders the guide into `guides/<class>/<slug>.html` + `.json`, rebuilds `guides/index.json`, and opens a PR on a `claude/<class>-<slug>` branch with a preview.
7. Review the preview and ask for changes in plain words; Claude updates the same PR.
8. Merge. **Check guides** confirms everything renders, and the guide shows up in the app on the next ⟳. No app release needed.

**By hand**

1. Copy `examples/demo-endgame.json`, remove `"demo": true`, and fill every section (field reference: `skill/references/build-schema.md`).
2. Render into the repo and fix every ERROR (treat WARN lines as a checklist):
   ```bash
   python skill/scripts/render_build.py my-build.json --repo .
   ```
3. Preview with `python3 -m http.server` → `http://localhost:8000/guides/<class>/<slug>.html`.
4. Commit `guides/`, `data/` and any new `skill/assets/paragon/<class>.json` on a branch, open a PR, and merge once Check guides passes.

**AI-crafted (off-meta) builds**

Pick **AI theorycraft (off-meta)** at step 3 (or ask for an off-meta / AI-made build). Claude
then derives the build from game data with the theorycraft engine instead of meta guides: it
tries every damaging skill as the main skill, searches modifiers, aspects, uniques, Paragon
legendary nodes, glyphs and tempers, scores Speedfarming, Bossing, Pit push and Overall, and
can plan the leveling path band by band. You can run it yourself:

```bash
python -m tools.theorycraft search  --class Sorcerer --for pushing --off-meta   # ranked builds
python -m tools.theorycraft explain --class Sorcerer --main Incinerate         # why each pick scores
python -m tools.theorycraft level   --class Barbarian                          # leveling path
python -m tools.theorycraft guide   --class Sorcerer --for pushing --off-meta --out build.json
```

These guides carry an **AI-crafted · Off-meta** badge, and the app's **Source** filter shows or
hides them. Grades are relative to the builds the engine searched and the class's meta guides
in the app; the guide's Sources & Notes page lists the model's assumptions and blind spots.
How it works: `skill/references/theorycraft-mode.md`.

**New season, same build: versions and change log**

When a build is updated for a new season or patch, keep one card for it. Render the new
version, then:

```bash
python skill/scripts/lineage.py candidates                       # near-duplicates of older versions
python skill/scripts/lineage.py merge OLD_ID NEW_ID --note "why"  # fold the old one in
```

The old guide is kept (marked as an older version and hidden from the main list), and the
current guide gains a **Change Log** page: skills, uniques, aspects, glyphs, grades and stat
priority that changed, your notes, and a link to open each older version. In the app the
card shows **📜 N older versions** (opens the Change Log), **Show older versions** brings them
back into the list, and an unmerged near-duplicate gets a **Newer version** tag.
`lineage.py unmerge OLD_ID` undoes a merge. Sorting: **Recommended** (default) puts current,
real builds first, then tier for the chosen content, then how well the build does on the
other three vectors, then the newest research; **Season** and **Class** group the list under
headings.

**Who submitted each build**

Every card shows who submitted it (**Submitted by Syncrosys**, **Real-Caustic**, or
**Claude** when no person asked), from `meta.submitted_by` (a GitHub login). Merged versions
show **Latest update by …** with the first submitter beside it, the **By** filter row and
**Sort: Submitted by** list builds per person, and the guide shows it in its header and on
each Change Log entry. A build whose submitter wrote down `meta.nuances` (their preferences
for it) stays a separate card from someone else's near-identical build. Display names live
in `skill/assets/submitters.json`; `python tools/backfill_submitters.py` fills older guides
from git history.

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

## Creators, copyright and licence

Copyright © 2026 Kevin Webb and Sylvain Duval. **All rights reserved.** This is not open
source: the app, source code, guide templates, original guide content, and the Sanctuary
Architect name and crest are the creators' exclusive property and may not be copied,
republished or reused without written permission from both. Full terms in [LICENSE](LICENSE).

Diablo® and Diablo IV are trademarks of Blizzard Entertainment, Inc. Sanctuary Architect is
not affiliated with or endorsed by Blizzard Entertainment; game names referenced in guides
belong to Blizzard and are used for identification and commentary only. The Paragon
board data under `skill/assets/paragon/`, the skill trees under `skill/assets/skilltree/`, the loot filter IDs under `skill/assets/lootfilter/` and the game data under `data/gamedata/` are Blizzard's (via DiabloTools/d4data)
and is excluded from the creators' copyright claim, as are the Diablo IV logo and the
aspect-type, socket and War Plans icons (© Blizzard Entertainment).

