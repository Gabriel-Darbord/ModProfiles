"""Publish the staged mods, and this manager, for other PCs.

python Release.py             build releases/<tag>/ and show what changed
python Release.py --publish   also make the GitHub release
Add --app-only to release only this manager, with the mods exactly as published.

Other PCs' profile windows then offer the update. Reads the staged packages
only; never touches the game. Releases are public: files that belong to the
game are left out, and recipe.json (see MakeRecipe.py) tells the other PC how to
make them. A game file without a recipe stops the release.
"""
import argparse
import hashlib
import json
import re
import subprocess
import time
import zipfile
from pathlib import Path

from manager import HOME, Manager, load, save
from updates import REPOSITORY, SCHEMA, STARTER, GitHub, build_id

LEFT_OUT = {'DevGuide'}    # only useful next to Claude on the development PC
LOADER = {'SharpPluginLoader': '2.0.0'}
APP = ['manager.py', 'Profiles.py', 'updates.py', 'mods.json', 'Setup.cmd', 'Setup.ps1', 'Uninstall.ps1', 'README.md', 'zip-20261228.json',
    'third-party-SharpPluginLoader.txt', 'third-party-MHWNoChunk.txt',
    'ui/index.html', 'ui/icon.png', 'ui/icon.ico']
# Settings that hold a folder of this PC. ProgramData exists and is writable
# on every PC, and BeTheMonster only accepts an absolute folder.
TRACES = 'C:\\ProgramData\\MHW-Mods\\{}\\traces'


def content(record):
    data = Path(record['source']).read_bytes()
    if record['relative'].endswith('.settings.json'):
        settings = json.loads(data.decode('utf-8-sig'))
        if 'traceDirectory' in settings:
            settings['traceDirectory'] = TRACES.format(record['packages'][0])
        data = json.dumps(settings, indent=2).encode()
        if b'Users' in data:
            raise ValueError('Path of this PC left in ' + record['relative'])
    if record['relative'].endswith('.dll'):
        # The compiler writes the full path of the .pdb: keep its name, padded to the same length.
        data = re.sub(re.escape(str(Path.home()).encode()) + rb'\\[^\0]*\\([^\\\0]+\.pdb)(?=\0)',
            lambda m: m[1].ljust(len(m[0]), b'\0'), data)
    if str(Path.home()).encode() in data:
        raise ValueError('Path of this PC left in ' + record['relative'])
    return data


def pack(folder, asset, files, recipes=()):
    """Write a zip of {name: bytes}, without the files that have a recipe; returns its index entry."""
    with zipfile.ZipFile(folder / asset, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            if name in recipes:
                continue
            if name.startswith('nativePC/') and (not name.startswith('nativePC/plugins/') or name.endswith('.png')):
                raise SystemExit('Game file without a recipe, run MakeRecipe.py: ' + name)
            archive.writestr(name, data)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    made = {name: {k: v for k, v in recipes[name].items() if k != 'sha256'} for name in files if name in recipes}
    if any(recipes[name]['sha256'] != hashes[name] for name in made):
        raise SystemExit('recipe.json is out of date: run MakeRecipe.py')
    return {'asset': asset, 'sha256': hashlib.sha256((folder / asset).read_bytes()).hexdigest(),
        'build': build_id(hashes), 'files': hashes, 'made': made}


def pack_app(folder):
    return pack(folder, 'MonsterHunterProfiles-Setup.zip', {name: (HOME / name).read_bytes() for name in APP})


def build_app_only(github, folder, tag):
    index = json.loads(github.index())
    for package in index['packages'].values():
        data = github.fetch(index['release'], package['asset'])
        if hashlib.sha256(data).hexdigest() != package['sha256']:
            raise SystemExit('Damaged download: ' + package['asset'])
        (folder / package['asset']).write_bytes(data)
    index.update(release=tag, app=pack_app(folder), profiles={STARTER: []})
    save(folder / 'index.json', index)
    return index


def build(manager, folder, tag):
    recipe = load(HOME / 'recipe.json')
    recipes = recipe['game'] | recipe['web']
    chosen = [name for name in manager.registry['packages'] if name not in LEFT_OUT]
    _, files = manager.resolve(chosen)
    packages = {}
    for name in chosen:
        definition = manager.registry['packages'][name]
        own = {r['relative']: content(r) for r in files.values() if r['packages'][0] == name}
        if name == 'PickupAll':
            own['nativePC/plugins/CSharp/PickupAll/LICENSE.txt'] = (HOME.parent / 'PickupAll/LICENSE').read_bytes()
        if name == 'SharpPluginLoader':
            own['nativePC/plugins/CSharp/Loader/LICENSE.txt'] = (HOME / 'third-party-SharpPluginLoader.txt').read_bytes()
        packages[name] = dict(pack(folder, name + '.zip', own, recipes),
            version=LOADER.get(name) or manager.package_info(name)['version'],
            dependsOn=definition.get('dependsOn', []), allowedPrefixes=definition['allowedPrefixes'],
            shared=name in LOADER)
    app = pack_app(folder)
    index = {'schema': SCHEMA, 'release': tag, 'exeSha256': manager.registry['exeSha256'], 'app': app, 'packages': packages,
        'profiles': {STARTER: []}}    # read by copies older than 2026-12-30 only
    save(folder / 'index.json', index)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--app-only', action='store_true')
    args = parser.parse_args()
    tag = time.strftime('v%Y.%m.%d-%H%M%S')
    folder = HOME / 'releases' / tag
    folder.mkdir(parents=True)
    github = GitHub(REPOSITORY)
    index = build_app_only(github, folder, tag) if args.app_only else build(Manager(), folder, tag)
    try:
        previous = json.loads(github.index())
    except RuntimeError as error:
        if '(404)' not in str(error):
            raise
        previous = {'packages': {}, 'app': {}}
    notes = []
    for name, package in index['packages'].items():
        old = previous['packages'].get(name, {})
        if old.get('build') == package['build']:
            continue
        if old.get('version') == package['version']:
            raise SystemExit(f"{name} changed but is still {package['version']}: raise its version first")
        notes.append(f"{name} {old.get('version', 'new')} -> {package['version']}")
    if previous['app'].get('build') != index['app']['build']:
        notes.append('Profile manager changed')
    print('\n'.join(notes) or 'Nothing changed.')
    print(folder)
    if args.publish and notes:
        subprocess.run(['gh', 'release', 'create', tag, *map(str, sorted(folder.iterdir())), '-R', REPOSITORY,
            '--title', 'Mods ' + tag[1:], '--notes', '\n'.join('- ' + x for x in notes)], check=True)


if __name__ == '__main__':
    main()
