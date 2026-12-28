"""Mods from GitHub: find, download and stage the published builds.

Only for copies made by Setup.cmd, whose registry.json names a channel (a
private GitHub repository). On the development PC the mods are staged by their
own build scripts, there is no channel, and nothing here does anything.

A release made by Release.py holds index.json, one zip per mod and the manager
itself. Downloads go through the GitHub CLI, which holds the sign-in; this tool
never sees a token. Every zip and every file in it is checked against the
index before it is staged. Staging never touches the game: Manager.switch does.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from manager import HOME, Manager, digest, load, locked, relative, save

REPOSITORY = 'Gabriel-Darbord/ModProfiles'
SCHEMA = 1


def build_id(files):
    """Identity of a set of files: {relative path: SHA-256}."""
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()


class GitHub:
    """The latest release of a repository, read through the GitHub CLI."""
    def __init__(self, repository):
        self.repository = repository

    def run(self, *arguments):
        places = [Path(os.environ.get(v, '')) / p for v, p in
            (('ProgramFiles', 'GitHub CLI/gh.exe'), ('LOCALAPPDATA', 'Programs/GitHub CLI/gh.exe'))]
        gh = shutil.which('gh') or next((str(p) for p in places if p.is_file()), None)
        if gh is None:
            raise RuntimeError('GitHub CLI is missing: run Setup.cmd again')
        try:
            result = subprocess.run([gh, *arguments], capture_output=True, timeout=300, stdin=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW, env=dict(os.environ, GH_PROMPT_DISABLED='1'))
        except subprocess.TimeoutExpired as error:
            raise RuntimeError('GitHub did not answer in time') from error
        if result.returncode:
            text = result.stderr.decode('utf-8', 'replace').strip()
            if 'auth login' in text:
                text = 'not signed in to GitHub: run Setup.cmd again'
            raise RuntimeError(text or 'GitHub CLI failed')
        return result.stdout

    def latest(self):
        return self.run('api', f'repos/{self.repository}/releases/latest', '--jq', '.tag_name').decode().strip()

    def fetch(self, tag, asset):
        return self.run('release', 'download', tag, '-R', self.repository, '-p', asset, '-O', '-')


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
        tag = self.source.latest()
        index = json.loads(self.source.fetch(tag, 'index.json'))
        if index.get('schema') != SCHEMA:
            raise RuntimeError('This profile manager is too old for the latest release: download Setup again from GitHub')
        return tag, index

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

    def download(self, tag, entry, target):
        """Fetch a zip and unpack exactly the files the index lists into a new folder."""
        data = self.source.fetch(tag, entry['asset'])
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise RuntimeError('Download damaged: ' + entry['asset'])
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sorted(archive.namelist()) != sorted(entry['files']):
                raise RuntimeError('Unexpected files in ' + entry['asset'])
            for name, expected in entry['files'].items():
                content = archive.read(name)
                if hashlib.sha256(content).hexdigest() != expected:
                    raise RuntimeError('Damaged file in ' + entry['asset'] + ': ' + name)
                path = target / relative(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

    def stage(self, tag, name, package):
        folder = self.home / 'packages' / relative(name)
        target = folder / package['build'][:16]
        if target.exists():     # left by an interrupted download
            shutil.rmtree(target)
        self.download(tag, package, target)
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
                registry['profiles'] = index['profiles']
            if json.dumps(registry) != before:
                self.manager.write_registry(registry)
            if app:
                fresh = self.home / 'data' / 'app-update'
                shutil.rmtree(fresh, ignore_errors=True)
                self.download(tag, index['app'], fresh)
                for name in index['app']['files']:
                    target = self.home / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(fresh / name, target)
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
    save(manager.state_path, {'schema': 1, 'gameRoot': str(manager.game), 'profile': 'Everything', 'packages': whole,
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
    print('Downloading the mods from GitHub...')
    result = Updates(manager, source, home).install()
    for change in result['mods']:
        print(f"  {change['package']} {change['to']}")
    adopted = adopt(manager, load(home / 'zip-20261228.json'))
    if adopted:
        print(f"Recognised the mods you extracted by hand: {', '.join(adopted['mods'])} ({adopted['files']} files).")
        if adopted['changed']:
            print('These differ from the zip and must be deleted by hand before applying a profile:')
            print('  ' + '\n  '.join(adopted['changed'][:20]))
    if digest(manager.game / 'MonsterHunterWorld.exe') != manager.registry['exeSha256']:
        print('WARNING: this game is not the build the mods were made for, so no profile can be applied.')
        print('Let Steam update the game, then try again.')
    return manager


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['setup']:
            setup()
        else:
            print(json.dumps(Updates(Manager()).check(), indent=2))
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit('Stopped: ' + str(error))
