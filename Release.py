"""Zip the staged mods so they install on another PC by extracting into the game folder.

python Release.py [profile] [--without Mod ...]   (default: Everything)

Writes releases/mhw-mods-<date>.zip: the profile's files, loader included, laid
out as in the game folder. Reads the staged packages only; never touches the
game. The zips hold data derived from the game: keep them in private repositories.
"""
import argparse
import json
from pathlib import Path
import time
import zipfile

from manager import HOME, Manager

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

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', nargs='?', default='Everything')
    parser.add_argument('--without', nargs='*', default=[])
    args = parser.parse_args()
    manager = Manager()
    chosen = [x for x in manager.registry['profiles'][args.profile] if x not in args.without]
    packages, files = manager.resolve(chosen)
    target = HOME / 'releases' / f'mhw-mods-{time.strftime("%Y%m%d")}.zip'
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for record in files.values():
            archive.writestr(record['relative'], content(record))
        if 'PickupAll' in packages:
            archive.write(HOME.parent / 'PickupAll' / 'LICENSE', 'nativePC/plugins/CSharp/PickupAll/LICENSE.txt')
    for name in packages:
        print(name, manager.package_info(name).get('version', ''))
    print(target, len(files), 'files')

if __name__ == '__main__':
    main()
