# Personal Monster Hunter mod profiles

This folder is personal tooling for this PC. It is not a mod, repository or dependency of any mod. Registry paths, shared-loader copies, installed-file ownership, save backups and transaction history live here.

Open Profiles.cmd to choose Play, BeTheMonster or MonsterSpawner, or run:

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

Run python TestManager.py for independent fixture checks: dependency expansion, a third registered mod/custom profile, conflicts, install/shrink/Play, current-save backup, exact failure rollback, changed/unowned files, game-open refusal, shared-loader retention, path/EXE guards, save-store deduplication, empty-folder pruning and version reporting. Fixtures go to a temporary folder deleted when the checks pass. python Profiles.py --check verifies the selector hidden. These checks never launch the game.
