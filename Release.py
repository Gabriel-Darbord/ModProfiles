"""Publish the staged mods, and this manager, for other PCs.

python Release.py             build releases/<tag>/ and show what changed
python Release.py --publish   also make the GitHub release

Other PCs' profile windows then offer the update. Reads the staged packages
only; never touches the game. The zips hold data derived from the game: the
repository must stay private, which is checked before publishing.
"""
import argparse
import hashlib
import json
import subprocess
import time
import zipfile
from pathlib import Path

from manager import HOME, Manager, save
from updates import REPOSITORY, SCHEMA, GitHub, build_id

LEFT_OUT = {'DevGuide'}    # only useful next to Claude on the development PC
LOADER = {'SharpPluginLoader': '2.0.0'}
APP = ['manager.py', 'Profiles.py', 'updates.py', 'Setup.cmd', 'Setup.ps1', 'README.md', 'zip-20261228.json',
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
    return data


def pack(folder, asset, files):
    """Write a zip of {name: bytes}; returns its index entry."""
    with zipfile.ZipFile(folder / asset, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return {'asset': asset, 'sha256': hashlib.sha256((folder / asset).read_bytes()).hexdigest(),
        'build': build_id(hashes), 'files': hashes}


def build(manager, folder):
    chosen = [name for name in manager.registry['packages'] if name not in LEFT_OUT]
    _, files = manager.resolve(chosen)
    packages = {}
    for name in chosen:
        definition = manager.registry['packages'][name]
        own = {r['relative']: content(r) for r in files.values() if r['packages'][0] == name}
        if name == 'PickupAll':
            own['nativePC/plugins/CSharp/PickupAll/LICENSE.txt'] = (HOME.parent / 'PickupAll/LICENSE').read_bytes()
        packages[name] = dict(pack(folder, name + '.zip', own),
            version=LOADER.get(name) or manager.package_info(name)['version'],
            dependsOn=definition.get('dependsOn', []), allowedPrefixes=definition['allowedPrefixes'],
            shared=name in LOADER)
    app = pack(folder, 'MonsterHunterProfiles-Setup.zip', {name: (HOME / name).read_bytes() for name in APP})
    index = {'schema': SCHEMA, 'exeSha256': manager.registry['exeSha256'], 'app': app, 'packages': packages,
        'profiles': {name: [m for m in mods if m not in LEFT_OUT] for name, mods in manager.registry['profiles'].items()}}
    save(folder / 'index.json', index)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    tag = time.strftime('v%Y.%m.%d-%H%M')
    folder = HOME / 'releases' / tag
    folder.mkdir(parents=True)
    index = build(Manager(), folder)
    github = GitHub(REPOSITORY)
    try:
        previous = json.loads(github.fetch(github.latest(), 'index.json'))
    except RuntimeError as error:
        if 'no assets match' not in str(error):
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
        if github.run('api', 'repos/' + REPOSITORY, '--jq', '.private').strip() != b'true':
            raise SystemExit('The repository is not private: the zips hold game data')
        subprocess.run(['gh', 'release', 'create', tag, *map(str, sorted(folder.iterdir())), '-R', REPOSITORY,
            '--title', 'Mods ' + tag[1:], '--notes', '\n'.join('- ' + x for x in notes)], check=True)


if __name__ == '__main__':
    main()
