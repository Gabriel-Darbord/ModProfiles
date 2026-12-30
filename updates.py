"""Mods from GitHub: find, download and stage the published builds.

Only for copies made by Setup.cmd, whose registry.json names a channel (a
public GitHub repository; nobody signs in). On the development PC the mods are
staged by their own build scripts, there is no channel, and nothing here runs.

A release made by Release.py holds index.json, one zip per mod and the manager
itself. Files that belong to the game are not in it: the index says how to copy
them out of this PC's own game archives. Every file is checked against the
index before it is staged. Staging never touches the game: Manager.switch does.

Archive block layout and keys: JodoZT/MHWNoChunk (MIT, third-party-MHWNoChunk.txt).
"""
import hashlib
import io
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from manager import HOME, Manager, digest, load, locked, relative, replace, save

REPOSITORY = 'Gabriel-Darbord/MonsterHunterWorld-ModProfiles'
SCHEMA = 1
STARTER = 'My mods'     # the one profile a new copy begins with, empty
# Until 2026-12-30 every copy began with the development PC's own profiles.
OLD_STARTERS = {'Play': [], 'MonsterSpawner': ['MonsterSpawner', 'HunterTools'], 'BeTheMonster': ['BeTheMonster', 'HunterTools'],
    'Everything': ['MonsterSpawner', 'BeTheMonster', 'HunterTools', 'PickupAll', 'CampTools']}


def build_id(files):
    """Identity of a set of files: {relative path: SHA-256}."""
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()


class GitHub:
    """The latest release of a public repository, through its plain download links
    (no API, so no sign-in and no hourly limit)."""
    def __init__(self, repository):
        self.base = f'https://github.com/{repository}/releases/'

    def get(self, url):
        if not url.startswith('https://'):
            raise ValueError('Refused address: ' + url)
        for attempt in (1, 2, 3):
            if attempt > 1:
                time.sleep(3)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'mod-profiles'}), timeout=60) as reply:
                    return reply.read()
            except urllib.error.HTTPError as error:
                # A file just published answers 404 for a moment, so that is tried again too.
                if attempt == 3 or error.code < 500 and error.code != 404:
                    raise RuntimeError(f'Download failed ({error.code}): {url}') from error
            except OSError as error:
                if attempt == 3:
                    raise RuntimeError('GitHub could not be reached: check the Internet connection') from error

    def index(self):
        return self.get(self.base + 'latest/download/index.json')

    def fetch(self, tag, asset):
        return self.get(f'{self.base}download/{tag}/{asset}')


def from_game(game, recipe):
    """One file, copied out of this PC's own game archives."""
    data = bytearray()
    with (game / 'chunk' / relative(recipe['archive'])).open('rb') as archive:
        for start, stored, size, key in recipe['blocks']:
            archive.seek(start)
            block = archive.read(stored or size)
            if stored:
                try:
                    import ooz
                except ImportError as error:
                    raise RuntimeError('A part of this program is missing: run Setup.cmd again') from error
                try:
                    block = ooz.decompress(block, size)
                except Exception as error:
                    raise RuntimeError('This game is not the version the mods were made for') from error
            mask = (bytes.fromhex(key) * (size // 16 + 1))[:len(block)]
            data += (int.from_bytes(block, 'little') ^ int.from_bytes(mask, 'little')).to_bytes(len(block), 'little')
    return bytes(data[recipe['skip']:recipe['skip'] + recipe['size']])


class Updates:
    def __init__(self, manager, source=None, home=HOME):
        self.manager = manager
        self.home = Path(home)
        channel = manager.registry.get('channel')
        self.enabled = bool(channel) and not (self.home / '.git').exists()
        self.source = source or (GitHub(channel) if channel else None)

    def staged(self, name):
        try:
            return load(self.home / 'packages' / name / 'package.json')
        except (OSError, ValueError):
            return {}

    def index(self):
        index = json.loads(self.source.index())
        if index.get('schema') != SCHEMA:
            raise RuntimeError('This profile manager is too old for the latest release: download Setup again from GitHub')
        return index['release'], index

    def compare(self, index):
        changes = []
        for name, package in index['packages'].items():
            staged = self.staged(name)
            if staged.get('build') != package['build']:
                changes.append({'package': name, 'from': staged.get('version'), 'to': package['version']})
        app = self.home / 'app.json'
        current = load(app).get('build') if app.exists() else None
        return changes, current != index['app']['build']

    def check(self):
        """What the latest release has that this PC does not. Changes nothing."""
        if not self.enabled:
            return {'enabled': False}
        tag, index = self.index()
        changes, app = self.compare(index)
        return {'enabled': True, 'release': tag, 'mods': changes, 'app': app}

    def download(self, tag, entry, target, previous=None):
        """Fetch a zip, add the files made on this PC, and unpack exactly what the
        index lists into a new folder."""
        data = self.source.fetch(tag, entry['asset'])
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise RuntimeError('Download damaged: ' + entry['asset'])
        files, made = entry['files'], entry.get('made', {})

        def write(name, content):
            if hashlib.sha256(content).hexdigest() != files[name]:
                raise RuntimeError('This game is not the version the mods were made for: ' + name
                    if 'archive' in made.get(name, {}) else 'Damaged file in ' + entry['asset'] + ': ' + name)
            path = target / relative(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        def make(name):
            old = previous / name if previous else None
            if old and old.is_file() and digest(old) == files[name]:
                write(name, old.read_bytes())       # unchanged since the last build
            elif 'archive' in made[name]:
                write(name, from_game(self.manager.game, made[name]))
            else:
                write(name, self.source.get(made[name]['url']))

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sorted(archive.namelist() + list(made)) != sorted(files):
                raise RuntimeError('Unexpected files in ' + entry['asset'])
            for name in archive.namelist():
                write(name, archive.read(name))
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(make, made))

    def stage(self, tag, name, package):
        folder = self.home / 'packages' / relative(name)
        target = folder / package['build'][:16]
        if target.exists():     # left by an interrupted download
            shutil.rmtree(target)
        staged = self.staged(name).get('manifest')
        self.download(tag, package, target, Path(staged).parent if staged else None)
        save(target / 'manifest.json', {'schema': 1, 'version': package['version'], 'files': [
            {'relative': path, 'source': str(target / path), 'hash': hash_, 'shared': bool(package.get('shared'))}
            for path, hash_ in package['files'].items()]})
        save(folder / 'package.json', {'manifest': str(target / 'manifest.json'),
            'version': package['version'], 'build': package['build']})
        for old in folder.iterdir():
            if old.is_dir() and old != target:
                shutil.rmtree(old, ignore_errors=True)

    def install(self):
        """Download and stage everything new. The game folder is left alone."""
        if not self.enabled:
            raise RuntimeError('This copy builds its own mods: there is nothing to download')
        tag, index = self.index()
        changes, app = self.compare(index)
        with locked(self.manager.root / 'switch.lock'):
            for change in changes:
                self.stage(tag, change['package'], index['packages'][change['package']])
            registry = load(self.manager.registry_path)
            before = json.dumps(registry)
            for name, package in index['packages'].items():
                folder = self.home / 'packages' / name
                registry['packages'][name] = {'sourceRoot': str(folder), 'packagePointer': str(folder / 'package.json'),
                    'dependsOn': package['dependsOn'], 'allowedPrefixes': package['allowedPrefixes']}
            registry['exeSha256'] = index['exeSha256']
            if registry.get('profiles') is None:   # first setup
                registry['profiles'] = {STARTER: []}
            if json.dumps(registry) != before:
                self.manager.write_registry(registry)
            if app:
                fresh = self.home / 'data' / 'app-update'
                shutil.rmtree(fresh, ignore_errors=True)
                self.download(tag, index['app'], fresh)
                for name, hash_ in index['app']['files'].items():
                    target = self.home / name
                    if target.is_file() and digest(target) == hash_:
                        continue    # Setup has just copied it: leave it alone
                    target.parent.mkdir(parents=True, exist_ok=True)
                    replace(fresh / name, target)
                shutil.rmtree(fresh, ignore_errors=True)
                save(self.home / 'app.json', {'build': index['app']['build'], 'release': tag})
        return {'release': tag, 'mods': changes, 'app': app}

    def update(self):
        """The window's Update button: stage what is new, then bring the installed
        profile up to date if it uses any of it and the game is closed."""
        result = self.install()
        manager = self.manager
        profile = next((p for p in manager.overview()['profiles'] if p['installed']), None)
        result['applied'] = result['waiting'] = None
        if profile and profile.get('outdated'):
            if manager.process_check(manager.game):
                result['waiting'] = profile['name']
            else:
                manager.switch(profile['name'])
                result['applied'] = profile['name']
        return result


def drop_starter_groups(manager):
    """Once, on copies made by Setup: remove the old ready-made profiles that were
    neither changed nor installed. The registry is backed up first."""
    registry = load(manager.registry_path)
    if not registry.get('channel') or registry.get('profiles') is None or registry.get('ownProfiles'):
        return
    with locked(manager.root / 'switch.lock'):
        state = manager.read_state()
        installed = state['profile'] if state['packages'] else None
        registry['profiles'] = {name: mods for name, mods in registry['profiles'].items()
            if name == installed or OLD_STARTERS.get(name) != mods} or {STARTER: []}
        registry['ownProfiles'] = True
        manager.write_registry(registry)
        if state['profile'] not in registry['profiles'] and manager.state_path.exists():
            state['profile'] = None
            save(manager.state_path, state)


def adopt(manager, bundle):
    """Take over the files of the hand-extracted zip of 2026-12-28, so that a
    switch may replace and remove them. Only files with exactly the zip's bytes."""
    if manager.state_path.exists():
        return None
    records, whole, changed = [], [], []
    for name, package in bundle['packages'].items():
        found = {path: manager.destination(path) for path in package['files']}
        found = {path: digest(target) for path, target in found.items() if target.is_file()}
        records += [{'relative': path, 'source': '', 'hash': hash_, 'shared': bool(package.get('shared')),
            'packages': [name], 'owned': True} for path, hash_ in found.items() if hash_ == package['files'][path]]
        changed += [path for path, hash_ in found.items() if hash_ != package['files'][path]]
        if found:
            whole.append(name)
    if not records:
        return None
    registry = load(manager.registry_path)
    dependencies = {d for p in registry['packages'].values() for d in p.get('dependsOn', [])}
    name = STARTER if not registry['profiles'].get(STARTER) else 'Extracted by hand'
    registry['profiles'][name] = [x for x in whole if x not in dependencies]
    manager.write_registry(registry)
    save(manager.state_path, {'schema': 1, 'gameRoot': str(manager.game), 'profile': name, 'packages': whole,
        'versions': {name: bundle['packages'][name]['version'] for name in whole}, 'records': records})
    return {'files': len(records), 'mods': whole, 'changed': changed}


def find_game():
    import winreg
    steams = []
    for root, key, value in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')):
        try:
            with winreg.OpenKey(root, key) as handle:
                steams.append(Path(winreg.QueryValueEx(handle, value)[0]).resolve())
        except OSError:
            pass
    for steam in steams:
        libraries = [steam]
        listing = steam / 'steamapps/libraryfolders.vdf'
        if listing.exists():
            libraries += [Path(x.replace('\\\\', '\\')) for x in
                re.findall(r'"path"\s+"([^"]+)"', listing.read_text(encoding='utf-8', errors='replace'))]
        for library in libraries:
            game = library / 'steamapps/common/Monster Hunter World'
            if (game / 'MonsterHunterWorld.exe').is_file():
                return game.resolve(), steam / 'userdata'
    raise RuntimeError('Monster Hunter: World was not found in any Steam library on this PC')


def setup(home=HOME, source=None, places=find_game):
    """First run on another PC, and safe to run again."""
    home = Path(home)
    registry_path = home / 'registry.json'
    if not registry_path.exists():
        game, saves = places()
        save(registry_path, {'schema': 1, 'channel': REPOSITORY, 'gameRoot': str(game), 'saveRoot': str(saves),
            'exeSha256': '', 'aliases': {}, 'packages': {}, 'profiles': None})
    manager = Manager(registry_path, home / 'data')
    print('Game:', manager.game)
    updates = Updates(manager, source, home)
    if digest(manager.game / 'MonsterHunterWorld.exe') != updates.index()[1]['exeSha256']:
        raise RuntimeError('this game is not the version the mods were made for. Let Steam update it, then run Setup again')
    print('Downloading the mods from GitHub...')
    result = updates.install()
    for change in result['mods']:
        print(f"  {change['package']} {change['to']}")
    drop_starter_groups(manager)
    adopted = adopt(manager, load(home / 'zip-20261228.json'))
    if adopted:
        print(f"Recognised the mods you extracted by hand: {', '.join(adopted['mods'])} ({adopted['files']} files).")
        if adopted['changed']:
            print('These differ from the zip; the window will ask before replacing them:')
            print('  ' + '\n  '.join(adopted['changed'][:20]))
    return manager


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['setup']:
            setup()
        else:
            print(json.dumps(Updates(Manager()).check(), indent=2))
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit('Stopped: ' + str(error))
