# Personal Monster Hunter mod profiles

This folder is personal tooling for this PC. It is not a mod, repository or dependency of any mod. Registry paths, shared-loader copies, installed-file ownership, save backups and transaction history live here.

Open the desktop shortcut "Monster Hunter Profiles" (or Profiles.cmd). The window lists the profiles on the left; the selected profile's mods are checkboxes on the right, with each mod's staged version and what is installed. New, Duplicate, Rename and Delete manage profiles; Save changes / Revert keep or drop ticked changes; Apply profile installs the selected one (saving it first if needed); Launch game starts it through Steam. The installed profile is marked INSTALLED, and APPLY AGAIN when its mods or their builds changed since it was applied. SharpPluginLoader is not a checkbox: it is added whenever a ticked mod needs it.

Rules: Play is the unmodded game (no mods, cannot be renamed or deleted); the installed profile cannot be deleted (apply another first) but can be renamed; names use letters, digits, spaces and _ . ( ) + -, and cannot be Status, List or DedupeSaves. A profile whose mods would write different bytes to the same file is refused when saved. Every edit first copies registry.json to data/config-backups.

The window is a local page (`ui/index.html`) served by Profiles.py on 127.0.0.1 and shown as an Edge app window with its own Edge profile (`data/edge-window`). Only requests carrying that run's random token, sent in a header, with the expected Host are answered, and one operation runs at a time. The server runs as long as that Edge profile is open (Edge's `lockfile` in it, held while it runs), so a minimized window still refreshes; before 2026-12-20 it relied on the page's calls every 5 s, which Edge slows to about one a minute in a hidden window, and Refresh then said "Failed to fetch". It stops about 10 seconds after the window closes, after any switch in progress has finished; opening the shortcut again while it runs brings up the same session.

From a terminal:

```powershell
.\Switch-Profile.ps1 -Profile MonsterSpawner
.\Switch-Profile.ps1 -Profile BeTheMonster
.\Switch-Profile.ps1 -Profile Play
.\Switch-Profile.ps1 -Profile Status
```

Build/configure a mod inside its own repository first, then apply a profile here with the game closed. The manager reads package manifests or explicitly registered files; it never imports or calls mod code/build scripts. Both repositories remain usable without this folder. The mods have no launchers, imports or machine configuration pointing here or to each other.

registry.json contains this PC's absolute source/game/save paths. Packages declare sourceRoot, allowedPrefixes and either files or packagePointer; dependencies are expanded automatically. Profiles list package IDs. Additional development mods/custom sets can be registered here without changing a mod's code. Differing bytes at the same destination produce a conflict before any game changes. Play removes only owned files and preserves unrelated mods or shared loader files that may still be needed.

The window shows each profile's mods and staged versions, the installed profile with its versions, and has a Launch game button (through Steam). From a terminal, `python manager.py List` prints every profile's staged versions.

data/state.json is the authoritative installed inventory, including the versions installed. data/sessions contains verified payloads, before-images and journals. Every nonempty profile requires a fresh backup of the whole Steam save folder; since 2026-12-05 it goes to data/save-store, one file per distinct content named by its SHA-256, and the journal records which stored file matches. Older sessions' own save copies were hard-linked to the store (`python manager.py DedupeSaves`, idempotent), so their journal paths still read the same bytes. Saves are never restored automatically. After removing files, a switch deletes folders it left empty below nativePC. Running game, changed/unowned destinations, executable mismatch and unsafe/reparse paths block mutations. An interrupted transaction with an unfinished journal blocks the next switch until reviewed; caught failures attempt exact rollback, preserving external collisions.

Legacy scripts/history were moved from the mod folders into legacy. Those files are archival, not executable entry points. legacy/relocations.json maps their old paths; historical JSON may retain original path strings. The current engine does not depend on legacy code or mod-owned installation state. The migrated inventory was verified against the installed hashes before switching with this manager.

Run python TestManager.py for independent fixture checks (profile editing and the window server included): dependency expansion, a third registered mod/custom profile, conflicts, install/shrink/Play, current-save backup, exact failure rollback, changed/unowned files, game-open refusal, shared-loader retention, path/EXE guards, save-store deduplication, empty-folder pruning and version reporting. Fixtures go to a temporary folder deleted when the checks pass. python Profiles.py --check starts the window server on the real registry read-only (no window) and checks its token and Host guards. These checks never launch the game.

## On another PC

Download `MonsterHunterProfiles-Setup.zip` from this repository's latest GitHub release, extract it and run `Setup.cmd` with the game closed. It installs what is missing (Python, the .NET 8 Desktop Runtime, the GitHub CLI), asks for the GitHub sign-in (the repository is private), finds the game through Steam, puts this manager in `%LOCALAPPDATA%\MonsterHunterProfiles`, downloads the mods and makes the desktop shortcut. It is safe to run again. Files from the hand-extracted zip of 2026-12-28 are recognised by their exact bytes (`zip-20261228.json`) and become managed.

There the window looks for updates when it opens and on Refresh, and offers them in a bar at the top. Update downloads what changed (mods and the manager itself), checks it against the release's `index.json`, and applies the installed profile again when it uses any of it. With the game running it only downloads; apply the profile afterwards. `updates.py` does this through `gh`, and only when `registry.json` has a `channel`: this PC's has none, since the mods are staged by their own builds here.

## Publishing (this PC)

`python Release.py` packs every staged mod and this manager and lists what changed since the last release; `--publish` makes the GitHub release that the other PCs then offer. A mod that changed without a new version number is refused. DevGuide is left out, and trace folders become `C:\ProgramData\MHW-Mods`. This repository must stay private: the zips hold data derived from the game.

`python TestUpdates.py` checks setup and updates with fixtures.
