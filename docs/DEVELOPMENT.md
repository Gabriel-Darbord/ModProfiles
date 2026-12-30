# How it works

This page is for developing the app and its mods. On the development PC the app runs from this repository and takes the mods from their own builds. No mod depends on it.

Open the desktop shortcut "Monster Hunter Profiles" (or Profiles.cmd). The window lists the profiles on the left; the selected profile's mods are checkboxes on the right, with each mod's staged version and what is installed. New, Duplicate, Rename and Delete manage profiles; Save changes / Revert keep or drop ticked changes; Apply profile installs the selected one (saving it first if needed); Launch game starts it through Steam. The installed profile is marked INSTALLED, and NOT UP TO DATE when its mods or their builds changed since it was applied. SharpPluginLoader is not a checkbox: it is added whenever a ticked mod needs it.

Rules: no profile is special. One without mods is allowed, and Turn mods off installs none. The installed profile can be renamed but not deleted while its mods are in the game, and the last profile cannot be deleted. Names use letters, digits, spaces and _ . , ! & ' ( ) + -, and cannot be Off, Status, List or DedupeSaves. `mods.json` holds the names and descriptions the window shows. A profile whose mods would write different bytes to the same file is refused when saved. Every edit first copies registry.json to data/config-backups.

The window is a local page (`ui/index.html`) served by Profiles.py on 127.0.0.1 and shown as an Edge app window with its own Edge profile (`data/edge-window`). Only requests carrying that run's random token, sent in a header, with the expected Host are answered, and one operation runs at a time. The server runs as long as that Edge profile is open (Edge's `lockfile` in it, held while it runs), so a minimized window still refreshes; before 2026-12-20 it relied on the page's calls every 5 s, which Edge slows to about one a minute in a hidden window, and Refresh then said "Failed to fetch". It stops about 10 seconds after the window closes, after any switch in progress has finished; opening the shortcut again while it runs brings up the same session.

From a terminal:

```powershell
.\Switch-Profile.ps1 -Profile MonsterSpawner
.\Switch-Profile.ps1 -Profile BeTheMonster
.\Switch-Profile.ps1 -Profile Off
.\Switch-Profile.ps1 -Profile Status
```

Build/configure a mod inside its own repository first, then apply a profile here with the game closed. The manager reads package manifests or explicitly registered files; it never imports or calls mod code/build scripts. Both repositories remain usable without this folder. The mods have no launchers, imports or machine configuration pointing here or to each other.

registry.json contains this PC's absolute source/game/save paths, so it is not in git: Setup writes one for an installed copy, and the development PC keeps its own. Packages declare sourceRoot, allowedPrefixes and either files or packagePointer; dependencies are expanded automatically. Profiles list package IDs. Additional development mods/custom sets can be registered here without changing a mod's code. Differing bytes at the same destination produce a conflict before any game changes. Turning mods off removes only owned files and preserves unrelated mods or shared loader files that may still be needed.

The window shows each profile's mods and staged versions, the installed profile with its versions, and has a Launch game button (through Steam). From a terminal, `python manager.py List` prints every profile's staged versions.

data/state.json is the authoritative installed inventory, including the versions installed. data/sessions contains verified payloads, before-images and journals. Every nonempty profile requires a fresh backup of the whole Steam save folder; since 2026-12-05 it goes to data/save-store, one file per distinct content named by its SHA-256, and the journal records which stored file matches. Older sessions' own save copies were hard-linked to the store (`python manager.py DedupeSaves`, idempotent), so their journal paths still read the same bytes. Saves are never restored automatically. After removing files, a switch deletes folders it left empty below nativePC. A running game, an executable mismatch and unsafe or reparse paths block a switch. So do changed or unowned files, until the user agrees in the window to replace them: a copy of each goes to the session's `before` folder. A caught failure rolls back exactly. A switch cut short (power cut) is undone by the next one, and anything unexpected found in the way is kept in the session's `interrupted` folder.

Legacy scripts/history were moved from the mod folders into legacy. Those files are archival, not executable entry points. legacy/relocations.json maps their old paths; historical JSON may retain original path strings. The current engine does not depend on legacy code or mod-owned installation state. The migrated inventory was verified against the installed hashes before switching with this manager.

Run python TestManager.py for independent fixture checks (profile editing and the window server included): dependency expansion, a third registered mod/custom profile, conflicts, install, shrink and mods off, a switch cut short at every step, current-save backup, exact failure rollback, changed/unowned files, game-open refusal, shared-loader retention, path/EXE guards, save-store deduplication, empty-folder pruning and version reporting. Fixtures go to a temporary folder deleted when the checks pass. python Profiles.py --check starts the window server on the real registry read-only (no window) and checks its token and Host guards. These checks never launch the game.

## Updates and publishing

`updates.py` fetches releases without any sign-in, only when `registry.json` has a `channel`: Setup writes one, this PC's registry has none, since its mods are staged by their own builds. It checks each file against the release's `index.json`. With the game running an update only downloads; apply the profile afterwards. Files from the hand-extracted zip of 2026-12-28 are recognised by their exact bytes (`zip-20261228.json`) and become managed.

Setup starts with one empty profile, `My mods`; copies made before 2026-12-30 lose their untouched ready-made profiles once (`drop_starter_groups`). `Setup.ps1` also adds the Start menu entry and the entry in Windows' installed apps, which runs `Uninstall.ps1`.

`python Release.py` packs every staged mod and this manager and lists what changed since the last release; `--publish` makes the GitHub release that other PCs then offer. `--app-only` releases just this app, with the mods exactly as last published. A mod that changed without a new version number is refused, and so is a game file without a recipe. `python MakeRecipe.py` rewrites `recipe.json`, needed when the game or MonsterSpawner's templates change. DevGuide is left out, and trace folders become `C:\ProgramData\MHW-Mods`.

`python TestUpdates.py` checks setup and updates with fixtures.
