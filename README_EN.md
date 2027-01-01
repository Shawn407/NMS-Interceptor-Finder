[简体中文](README.md) | English

# NMS Interceptor Finder 0.3.0

Design a Sentinel Interceptor or Living Ship on Windows, then look up portal glyphs, crash-site coordinates and S-class supercharged slots offline.

**[Download the latest Windows desktop build](https://github.com/Shawn407/NMS-Interceptor-Finder/releases/latest)** · Python included · Extract the entire ZIP before opening the app

The desktop interface is in Simplified Chinese. This guide includes the Chinese labels to look for.

## Free for players

**This tool will always be free. Please don’t pay for a copy.** [Shawn407/NMS-Interceptor-Finder](https://github.com/Shawn407/NMS-Interceptor-Finder) is the official source for desktop releases and updates.

The desktop app is free of charge. Its source is available for noncommercial use under [PolyForm Noncommercial 1.0.0](LICENSE). Commercial use and resale are prohibited. This includes selling the app or download links, charging for ship searches or coordinates, and repackaging the app as an ad-supported or subscription service. If a download page asks you to pay or watch an ad, use the project link above.

The app reads your local *No Man’s Sky* installation. It never starts the game or Steam, accesses player saves, modifies game files or injects code into the game. This is an unofficial fan project. I cannot guarantee how a platform or publisher will apply its account policies.

## From a ship you like to a place you can visit

Finding a planet with the right ship can still leave hours of flying. A player looking for a high starting class and four connected supercharged slots might spend dozens of locator items checking tens or even hundreds of crash sites.

My main contribution is an offline way to compare those sites before you set out. The companion engine reconstructs the surface grids used for Sentinel crash sites and ordinary distress beacons. It derives each candidate’s latitude, longitude and individual site seed, then calculates the supercharged slots in the 10-column, 3-row technology grid. For Interceptors you can compare the initial class and slots with the ones added on the way to S class. Living Ships use ordinary distress sites. Different sites on the same planet can yield different designs, all shown at their natural S class.

**Already have glyphs?** In the slot locator (增压定位), choose a ship type, galaxy and planet. On a typical scan you can filter for a square, T, L, Z or straight line of four connected slots in seconds, then copy coordinates to visit in game. **Still looking for a design?** Start in the workshop and open the locator from a search result. For Living Ships, you can also search across planets for a combination of looks and slot layout.

One player verified a Living Ship on body 4 at `402FC6BB4403` in Euclid. At `+23.546, -91.260` its four supercharged slots formed a square in rows 1–2 and columns 5–6, exactly as predicted. Coordinates are listed as **latitude, longitude**.

## Getting started

You’ll need 64-bit Windows and a licensed PC installation of *No Man’s Sky*. The desktop app includes Python. You can complete setup without opening a terminal.

### 1. Download and extract

On [Releases](https://github.com/Shawn407/NMS-Interceptor-Finder/releases/latest), expand **Assets** and choose `NMS-Interceptor-Finder-v0.3.0.zip`. The green **Code** menu’s Download ZIP and the **Source code** links are for developers.

Right-click the downloaded file and choose **Extract All**. Open the folder named `无人深空拦截机寻找器 0.3.0`. Keep its contents together. Running from inside the ZIP or moving the EXE on its own can prevent startup.

### 2. Launch the app

Double-click **`无人深空拦截机寻找器.exe`**. If Windows shows “Windows protected your PC”, verify the source first. Choose **More info → Run anyway** only if you trust the file. Stop if Windows detects malware or if you are unsure of the source. Leave your security software enabled.

The app checks for Steam and GOG installations. If needed, click **手动选择游戏文件夹** (choose game folder) and select the directory containing both `Binaries` and `GAMEDATA`. Holding Shift during startup also opens the folder picker.

### 3. Set up the engine when you first search or locate a ship

With a compatible game installation, the workshop, model viewer, blueprint editor and favorites work without the engine. When you open **星系搜索** (search) or **增压定位** (slot locator), choose a setup method.

- **Online** — Click **一键配置寻船引擎**. The app downloads the matching runtime from the [engine’s v0.3.0 release](https://github.com/Shawn407/NMS-Engine-CLI/releases/tag/v0.3.0).
- **Offline** — Download [NMS-Engine-CLI-win64.zip](https://github.com/Shawn407/NMS-Engine-CLI/releases/download/v0.3.0/NMS-Engine-CLI-win64.zip). Keep the original filename and leave this ZIP intact. Place it beside the desktop EXE or in the `offline_engine` subfolder and reopen the app. You can also choose **导入离线组件包** and select the ZIP yourself.
- **Slow GitHub connection** — Click **来Q群1136223291一起玩！** beside the free-use notice to copy the QQ group number. The group files offer the engine ZIP (about 0.89 MiB). If you use the community all-in-one edition, extract the outer ZIP and leave the engine ZIP beside the EXE for automatic offline setup.

NMS-Engine-CLI is a separate open-source program licensed under GNU GPLv2. It communicates with the app over a public JSON/NDJSON protocol. The desktop app’s noncommercial terms do not apply to the engine.

The app checks the ZIP’s SHA-256 digest, protocol version, manifest and file hashes. Preview builds with the same 0.3.0 version number may still need the updated engine. You can keep your existing blueprints and search progress. After setup, design, search and location features work offline.

## Finding a Sentinel Interceptor

- **Workshop (设计工坊)** — The seven steps cover cockpit and eyes, upper wings, lower wings and landing gear, skirts and nose, spine, paint, and a final review. Choose multiple acceptable colors with **多选几个**. To turn the preview into search criteria, click **按当前造型一键生成寻船条件**. Check the difficulty in step 7, adjust the criteria, then choose **保存并去抽卡** to save and search.
- **Search (星系搜索)** — Start a job from a blueprint. Run a single batch, ten batches or a continuous search. Pause and resume as needed. Matching every preference earns a rainbow card. **极速出货** skips the reveal animation. For a random candidate, choose **随便来一台**.
- **Slot locator (增压定位)** — Choose **定位增压槽** in a ship’s profile, or select a galaxy from 1 to 256 and enter a 12-digit portal address. Suitable planets in black hole (`079`) and Atlas (`07A`) systems are supported. Click **开始定位** and compare the S-class layouts.
- **Reading the grid** — A square, T, L, Z or straight line has four slots linked by shared edges. A “3+1” layout has one disconnected slot and is listed separately. Solid cells mark initial slots. Outlined cells show what upgrading to S adds.

**The same glyphs point to different places in different galaxies.** The locator defaults to Euclid (1). For a location in Eissentam, choose galaxy 10 and use a portal in Eissentam in game. Interceptor batch searches, single-address checks and random draws use Euclid.

## Finding a Living Ship

Choose **生物飞船** at the top. You can design ships and save blueprints using local game assets. Install the engine for location scans, combined searches and random draws.

- **Scan a planet** — In **增压定位**, choose a galaxy and enter the portal address. Change the body number to scan another planet in the system. Open a card to see the ship in flight or parked. The four solid cells are its natural S-class slots.
- **Search for looks and slots together** — Choose parts and colors for the body, underbelly and cockpit. Mark each as required (必须有) or preferred (最好有). Under **星系搜索**, select a blueprint, galaxy and layout. The search checks slots first, then parts and colors. A cockpit color hidden by the texture cannot satisfy a color match.
- **Keep searching** — Choose **自动连抽**, then **开始自动连抽**. By default the search continues until you stop it. You can set it to stop on any match, gold or better, or a full preference match. Results are counted after each planet, with speed measured in sites per second. Pause (暂停) or close the window to save progress. Resume (恢复) continues the task. Stop (停止) ends it. Choose **指定星系数** to set a fixed system count.
- **Random draws** — Both ship types support **只要四联增压**. All five connected layouts start selected. Keep any combination or choose just the square (田字). Interceptors use their upgraded S-class slots and Living Ships use their natural S-class slots. You can cancel while searching.
- **Saved progress** — Living Ship blueprints, favorites and jobs live in `living.sqlite`. The app saves after each planet and keeps up to 100 results, favoring higher preference scores and newer ships on a tie. One Living Ship search can run at a time. Pause to switch jobs. Single-planet scans and unsaved draws last only for the current session.

The locator discards unstable candidates at grid corners where repeated checks cycle between faces. If a planet has no ordinary distress sites, combined searches and random draws move on. A single-planet scan explains why it found no sites.

### Claiming a ship with a Void Egg

Complete **Starbirth** once, then bring an unactivated Void Egg and 10,000 Nanites. Each candidate card has a guide under **虚空蛋提船指南**.

1. Turn off multiplayer in the game’s network settings.
2. Pulse at least 4,000 light-years from the destination or in another galaxy. Activate the egg, accept the host mission and leave the original waypoint alone.
3. Travel to the correct galaxy, take a portal to the planet and fly to the coordinates. Seeing a regular mechanical ship at this stage is normal. Get out of your ship to create a restore point.
4. In the mission log, select Starbirth and restart the mission using nearby structures. If the ship does not change immediately, reload the restore point. If you decide against the ship, you can reject it and recover the egg.

## Making an Interceptor search less restrictive

Open **选材指引** in the workshop. The preview shows your design. The conditions you set on the right determine the search.

1. Start with **three to five** essentials, such as folding upper wings, tank legs and primary paint. Make small details like the nose and fins preferences so closer matches rank higher.
2. For a minimalist “flea”, leave unwanted parts such as upper wings and the spine empty (留空), then require an empty slot (必须留空).
3. Choose the overlay before paint in step 6. Pick a color family (选某类) or several colors (多选几个). Requiring exact primary paint, secondary paint and overlay at once can make matches very rare.
4. Click the difficulty rating to open step 7. **一键放宽为推荐策略** keeps key wing, landing gear and primary paint requirements while making fine details preferences. It preserves the preview. **撤销** undoes the change.

Difficulty estimates use the part tree, available colors and material settings. Time ranges draw on local benchmarks. Actual wait times depend on your hardware and luck. Resolve any conflicts shown in red before starting.

### Why did my white ship turn orange?

The overlay determines how much paint shows through. Step 6 dims hidden channels and remembers your choices when you switch styles.

| Overlay | Appearance |
| --- | --- |
| 1 · Fixed Sentinel orange | Orange-brown hides both paint channels |
| 2 · Primary and silver gray | Shows the most primary paint, a good starting point for white with silver accents |
| 3 · Dark armor | Mostly black and gray, with primary paint on details |
| 4 · Two-tone | Primary and secondary paint show on separate areas |

When primary paint is required, overlay 1 cannot satisfy that condition. Choose **自动排除固定橙（覆盖层 1）** in step 6 or 7 to exclude it explicitly. You can undo this. For broad coverage, try overlay 2. The secondary paint filter follows the preview’s visibility rules. In one in-game check, overlay 2 showed a secondary color missing from the preview.

Filters, swatches and previews use the same native palette. Swatches show unlit colors. Texture, metal reflections and lighting also affect the model. The current Interceptor palette contains no pure black paint. Try overlay 3 for a dark hull. Fixed dark frame parts do not count as paint. The **黑翼猎手** preset favors overlay 3 without guaranteeing an all-black ship.

## Purple systems

If you have [unlocked purple systems](https://www.nomanssky.com/worlds-part-ii-update/), choose the right galaxy in the locator and enter the glyphs. In Euclid, **核验这艘船** under **星系搜索** also checks individual addresses. The app checks the local star map, portal accessibility and planet eligibility. It never reads saves to check your unlocks. On giant rocky planets, choose **查看更多坐标** for more results. Automatic searches and random draws stay within the ordinary system range.

## Performance and load settings

Choose low (省资源), balanced (均衡, the default), or maximum (全速). The panel shows the last five seconds, the average for the run and the active thread count. The engine limits concurrency when memory is tight. Interceptor jobs checkpoint before a load change. Other queries use the new setting on the next calculation. Paused time is excluded.

A continuous Interceptor job prepares the next batch in advance. Results appear during a scan. You can open a ship’s 3D profile immediately. Pending thumbnails fill in after a pause or when the search ends.

| v0.3.0 on one Windows PC with 20 logical processors | Result |
| --- | --- |
| Interceptors, 25-second desktop run at maximum load, fresh random project | About 2,122 addresses/s on average |
| Interceptors, seed `20270101`, `compact-basic`, 10,000 addresses end to end | 5.82 s with a cold engine, 3.85 s repeating the same batch with a warm engine |
| Living Ships, appearance plus four connected slots, 22.05 seconds at maximum load | 441,188 candidate distress sites, about 20,007 sites/s |

The v0.2.4 fixed 10,000-address benchmark took 54.60 seconds, about 183 addresses/s. The desktop run above averaged **11.6×** that rate with a different project and run length. The fixed cold-engine comparison was about **9.4×**. Interceptor speed includes rejected addresses. Living Ship speed counts individual distress sites. These units are different. Hardware, caching and search criteria all affect throughput.

## Common questions and limits

**Why is there no ship at the coordinates?**

The app filters out unreachable systems and unsuitable planets such as exotic and dead worlds. For speed it skips live terrain checks for elevation, oceans and steep slopes. The game may remove a candidate. Check the galaxy, first glyph and coordinate signs, then try another site. Interceptor cards let you mark the spot as empty (现场无船).

**Why do colors or glowing markings look different in game?**

The workshop uses local textures under preview lighting. Planetary atmosphere, time of day and reflections affect the in-game result. If you verify a new location, consider sharing the game version, galaxy, glyphs, coordinates and slot positions with the group. There is no need to share a save file.

**What if a game update breaks compatibility?**

Check the installation folder, then use the GitHub button at the top right to look for a compatible release. You can still use the offline workshop while you wait.

**What if the download fails?**

Retry (重试) or import the offline ZIP. Expand the details and choose **复制报错信息** to see the attempts and any direct connection retry. For file locks or access errors, close duplicate windows, check antivirus quarantine and check folder permissions. If verification fails, download the original matching package again.

**Where are my blueprints and favorites?**

Open `%LOCALAPPDATA%\NMS-Interceptor-Finder-Public` in File Explorer. It stores blueprints, progress, favorites and the selected game folder. Close the app before backing up. The engine lives separately at `%LOCALAPPDATA%\NMS-Engine-CLI\0.3.0`. If an earlier preview shares that version number, a sibling folder with a checksum suffix keeps it separate. Both locations are outside the game folder. Locator results and visited-site marks are session-only.

## Release history

### v0.3.0

- Both ship types now use offline crash-site location. Random draws support multiple connected layouts. Fixed an issue where a single unstable grid corner could interrupt a planetary scan.
- Added a Living Ship 3D workshop, whole-planet scans, continuous searches combining appearance with slot layout, separate favorites and a Void Egg guide.
- Moved system generation and location calculations to a separate multicore C++20 engine. Added three load presets and live speed and thread counts. The app checks parts before paint. Existing blueprints still open. Interceptor thruster counts are now visual details in flight preview and no longer affect matching or preference scores. Start a new task from your blueprint to search again under the new rules.
- The engine comes in a separately verified ZIP. Added a shortcut to the free QQ group.

### Earlier releases

v0.2.4 introduced offline component imports and download diagnostics. v0.2.3 added galaxy selection from 1 to 256, manual checks for black hole and Atlas systems, and Z and straight-line layouts.

## For developers

The desktop app handles design, parts, palettes, 3D previews, appearance filters, ranking and local SQLite storage. [NMS-Engine-CLI](https://github.com/Shawn407/NMS-Engine-CLI) also runs on its own. The app sends tasks and receives progress and results over standard input and output using the [public JSON/NDJSON protocol](https://github.com/Shawn407/NMS-Engine-CLI/blob/main/PROTOCOL.md). The app does not load Unicorn.

Run the commands below in PowerShell at the repository root on Windows x64 with 64-bit Python 3.12. The service listens only on the local loopback interface. Install the [workshop dependencies](requirements.txt) first.

```powershell
py -3.12 -m pip install --require-hashes -r requirements.txt
py -3.12 -B -m src.main
```

Use `--choose-game` or `--game-dir` on startup, or set `NMS_GAME_DIR` to the game root. Hold Shift during desktop startup to select a folder. To install the companion engine, run `py -3.12 -B -m scripts.setup_engine --pack NMS-Engine-CLI-win64.zip`. Use `NMS_ENGINE_DIR` for a separate installation directory.

### Automated tests

```powershell
py -3.12 -B -X utf8 -m unittest discover -s tests
py -3.12 -B -X utf8 -m tests.finder_plan_check
py -3.12 -B -X utf8 -m tests.finder_scope_check
```

These additional checks need a compatible game and engine. The test tools report skipped checks when prerequisites are missing.

```powershell
py -3.12 -B -X utf8 -m scripts.verify_local eight
py -3.12 -B -X utf8 -m tests.test_cli_integration
py -3.12 -B -X utf8 -m tests.test_sc_scan
py -3.12 -B -X utf8 -m tests.test_purple
```

### Building locally

Use .NET Framework 4.6.2 or later and the x64 C# compiler on Windows. The desktop shell uses WebView2 Runtime and falls back to the default browser if it is unavailable.

```powershell
py -3.12 -B -m scripts.package
```

The builder checks the embedded Python distribution, WebView2 SDK and workshop dependencies, then writes the app to `dist/`. Build the engine separately. Publish its GPLv2 runtime and matching `NMS-Engine-CLI-source.zip` together on the engine release page. Keep both out of the standalone desktop ZIP.

For isolated desktop tests, install [requirements-dev.txt](requirements-dev.txt) and point `NMS_ENGINE_PACK` at the engine runtime ZIP. Run `python -B -X utf8 -m tests.test_offline_exe` to test workshop-only startup, automatic discovery, manual import and offline recovery. With the engine installed, run `tests.test_exe` and `tests.test_sc_exe` for search and locator checks.

**Release maintainers only** — To ship a locally built engine, confirm this repository’s Git `origin` points to the intended GitHub project. Build the engine and verify the runtime archive yourself. In the app repository, run `python -B -m scripts.pin_engine <path-to-your-verified-runtime-zip>`, replacing the entire bracketed placeholder with the actual path. This updates the download URL and pins the archive and manifest digests. Rerun the tests and rebuild. Players can skip this step.

## Acknowledgments, licensing and source availability

Thank you to Shikhar Tiwari for [NMS Shipwright](https://github.com/S-T-0-7/NMS-Shipwright), to the maintainers of [Unicorn](https://www.unicorn-engine.org/) and the other upstream projects, and to players who have flown out to verify glyphs, ship designs, coordinates and slots. This project began in its own repository and does not inherit the NMS Shipwright Git history. Adapted parsing, generation and model-processing code retains its [original MIT license](third_party/NMS-Shipwright/LICENSE). Other component licenses and earlier MIT grants remain unchanged. See [third-party notices](THIRD_PARTY_NOTICES.md).

Starting from v0.3.0, the main desktop application is licensed under the PolyForm Noncommercial License 1.0.0 (replacing CC BY-NC-SA 4.0 used in earlier legacy builds); prior legacy releases are archived.

- **Desktop app (Source-Available)** — [PolyForm Noncommercial 1.0.0](LICENSE) (SPDX identifier `PolyForm-Noncommercial-1.0.0`) covers the original UI, 3D workshop, filters, interactions, documentation and the portions of the distribution the project has the right to license. Commercial use and resale are prohibited. If you share any part of the software, including modified versions, give recipients the license text or its [official URL](https://polyformproject.org/licenses/noncommercial/1.0.0) and pass along all plain-text lines beginning with `Required Notice:` supplied by the licensor.
- **Standalone engine** — `NMS-Engine-CLI` is open-source software under [GNU GPLv2 (GPL-2.0-only)](https://github.com/Shawn407/NMS-Engine-CLI/blob/main/LICENSE). It runs in a separate process and communicates with the app through a [public JSON/NDJSON protocol](https://github.com/Shawn407/NMS-Engine-CLI/blob/main/PROTOCOL.md). The desktop app’s noncommercial terms do not apply to the engine. The community bundle keeps the engine ZIP intact and offers `NMS-Engine-CLI-source.zip` alongside the bundle.

**Separate permission for video creators** — Players and creators may share free video reviews, guides and tutorials on Bilibili, Douyin and similar platforms, including videos that earn normal platform revenue sharing. This permission applies only to those videos.

### A message from the developer

The following note explains my distribution practice.

> **Notice to Developers:** `NMS-Engine-CLI` is licensed under **GNU GPLv2**. If you plan to integrate my original implementations—such as offline crash-site ship coordinate (latitude/longitude) locating—into your own project, please read the license terms carefully: even if your frontend invokes this engine as a separate process via the public JSON/NDJSON protocol, as long as your distribution package bundles the engine binaries, you must retain the complete `LICENSE`, `THIRD_PARTY_NOTICES.md`, and original attribution, and provide the complete corresponding source code (including the upstream Unicorn archive and patches) through the same distribution channel. Open source exists to provide players with transparent, trustworthy tools and to move the community forward. Please respect these terms so everyone can use the tools with peace of mind and enjoy the game. If you are building out of love for the game, go all the way—let's discover the beauty of *No Man's Sky* together.

This independent fan project has no affiliation with or endorsement from Hello Games. It distributes no game assets. The project license grants no rights to game content. Please review the [game’s end-user license agreement](https://www.nomanssky.com/end-user-licence-agreement/) and applicable law before use or redistribution.
