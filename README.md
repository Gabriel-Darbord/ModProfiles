# Monster Hunter: World mod profiles

A Windows app that installs, switches, updates and removes mods for Monster Hunter: World (Steam, with Iceborne). Tick the mods you want, click Apply, play.

![The window: profiles on the left, mods to tick on the right](docs/window.png)

| Mod | What it does |
| --- | --- |
| Monster Spawner | Spawn any monster in the area where you are |
| Be The Monster | Take control of a monster: move, fly and attack as it |
| Hunter Tools | Cheats for your hunter and the monsters: no damage, flight, free camera, teleport, speed |
| Camp Tools | Faster menus and conversations between quests |
| Pickup All | Picks up drops, tracks and gathering points as you walk by |

These are experimental cheats and tools: use them alone, or with people who agree. Not affiliated with Capcom.

## Install

1. Close the game. Download [MonsterHunterProfiles-Setup.zip](https://github.com/Gabriel-Darbord/MonsterHunterWorld-ModProfiles/releases/latest/download/MonsterHunterProfiles-Setup.zip) and extract it.
2. Run `Setup.cmd`. If Windows warns about an unknown publisher: More info, Run anyway.
3. The app opens. Tick mods and click **Save and apply**. In the game, F9 opens their settings.

No account is needed. The game must be up to date (build 421810), and started at least once so that there is a save to back up.

## Use

- A **profile** is a list of mods. Make as many as you like, and name them as you like.
- **Turn mods off** gives you the plain game back. Your profiles stay.
- **Updates** show in a bar at the top of the window.
- Your save is backed up before mods are installed. The app never writes to it.
- If a file in the game folder was changed or comes from another mod, the app asks before replacing it and keeps a copy.
- To **uninstall**, use Windows Settings, Apps, Installed apps. It removes the mods and the app, and keeps the save backups.

Everything is in `%LOCALAPPDATA%\MonsterHunterProfiles`, with its own copy of Python. The one thing Setup adds to the PC is Microsoft's .NET 8 Desktop Runtime, if missing. Running Setup again repairs the app.

## Credits

[SharpPluginLoader](https://github.com/Fexty12573/SharpPluginLoader) (MIT), [PickupAll](https://github.com/LoneWolfYamamoto/PickupAll) by LoneWolfYamamoto (MIT, with one change), [MHWNoChunk](https://github.com/JodoZT/MHWNoChunk) (MIT), [pyooz](https://pypi.org/project/pyooz/). No game file is published here: Setup makes the ones Monster Spawner needs from your own game, and fetches monster icons from [MHW-Randomizer](https://github.com/ElusiveFluffy/MHW-Randomizer).

How it works, and how releases are made: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
