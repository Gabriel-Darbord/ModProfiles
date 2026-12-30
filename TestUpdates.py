"""Checks of the GitHub updates and first setup; fixtures only, no network, no real game."""
import hashlib
import io
import json
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path

from manager import digest, load, replace, save
from updates import OLD_STARTERS, Updates, build_id, drop_starter_groups, setup

ROOT = Path(tempfile.mkdtemp(prefix='mhw-updates-test-'))
game, home = ROOT / 'game', ROOT / 'home'
MOD = 'nativePC/plugins/CSharp/Mod/Mod.dll'


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class Source:
    def __init__(self): self.assets = {}
    def index(self): return self.assets['index.json']
    def get(self, url): return self.assets[url]
    def fetch(self, tag, asset): return self.assets[asset]

    def publish(self, mod, version, app=b'app 1'):
        def pack(asset, files, **more):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                for name, data in files.items(): archive.writestr(name, data)
            self.assets[asset] = stream.getvalue()
            hashes = {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}
            return dict(more, asset=asset, sha256=hashlib.sha256(stream.getvalue()).hexdigest(), files=hashes, build=build_id(hashes))
        self.assets['index.json'] = json.dumps({'schema': 1, 'release': 'v1', 'exeSha256': digest(game / 'MonsterHunterWorld.exe'),
            'app': pack('app.zip', {'manager.py': app}),
            'packages': {
                'Loader': pack('Loader.zip', {'winmm.dll': b'loader'}, version='2', dependsOn=[], allowedPrefixes=['winmm.dll'], shared=True),
                'Mod': pack('Mod.zip', mod, version=version, dependsOn=['Loader'], allowedPrefixes=['nativePC/plugins/CSharp/Mod/'])},
            'profiles': {'Play': [], 'Everything': ['Mod']}}).encode()


def refuses(action, text):
    try: action()
    except (ValueError, RuntimeError) as error: assert text in str(error), str(error)
    else: raise AssertionError('Expected refusal: ' + text)


write(game / 'MonsterHunterWorld.exe', b'exe')
write(ROOT / 'userdata/1/582010/remote/SAVEDATA1000', b'save')
# The mods as extracted by hand from the first zip, plus a config the mod made.
old = {'winmm.dll': b'loader', MOD: b'mod 1'}
for name, data in old.items(): write(game / name, data)
config = game / 'nativePC/plugins/CSharp/Mod/Mod.json'; write(config, b'mine')
hashes = {n: hashlib.sha256(d).hexdigest() for n, d in old.items()}
save(home / 'zip-20261228.json', {'packages': {
    'Loader': {'version': '2', 'shared': True, 'files': {'winmm.dll': hashes['winmm.dll']}},
    'Mod': {'version': '1', 'files': {MOD: hashes[MOD]}}}})

source = Source(); source.publish({MOD: b'mod 1'}, '1')
manager = setup(home, source, lambda: (game, ROOT / 'userdata'))
manager.process_check = lambda p: False
updates = Updates(manager, source, home)
view = manager.overview()
assert view['state']['profile'] == 'My mods' and [p['name'] for p in view['profiles']] == ['My mods'] and view['state']['ownedFiles'] == 2 and not view['state']['integrityIssues']
assert [p.get('outdated') for p in view['profiles'] if p['installed']] == [False]
assert (home / 'manager.py').read_bytes() == b'app 1'
assert updates.check() == {'enabled': True, 'release': 'v1', 'mods': [], 'app': False}

# A new version: seen, changes nothing until asked, then installed; the config stays.
source.publish({MOD: b'mod 2'}, '2', b'app 2')
found = updates.check()
assert found['mods'] == [{'package': 'Mod', 'from': '1', 'to': '2'}] and found['app']
assert (game / MOD).read_bytes() == b'mod 1'
result = updates.update()
assert result['applied'] == 'My mods' and (game / MOD).read_bytes() == b'mod 2' and config.read_bytes() == b'mine'
assert manager.status()['versions']['Mod'] == '2' and (home / 'manager.py').read_bytes() == b'app 2'
assert len([p for p in (home / 'packages/Mod').iterdir() if p.is_dir()]) == 1, 'old builds are cleaned'

# While the game runs: staged only, and the profile says it needs applying.
source.publish({MOD: b'mod 3'}, '3', b'app 2')
manager.process_check = lambda p: True
result = updates.update()
assert result['waiting'] == 'My mods' and (game / MOD).read_bytes() == b'mod 2'
assert [p['outdated'] for p in manager.overview()['profiles'] if p['installed']] == [True]
manager.process_check = lambda p: False
manager.switch('My mods'); assert (game / MOD).read_bytes() == b'mod 3'

# Files that belong to the game are made here from its own archive (or fetched
# from where they are public), checked, and reused when unchanged.
KEY = bytes(range(16)); plain = b'....template....' * 4
write(game / 'chunk/chunkG0.bin', b'head' + bytes(b ^ KEY[i % 16] for i, b in enumerate(plain)))
MADE, ICON = 'nativePC/plugins/CSharp/Mod/made.sobj', 'nativePC/plugins/CSharp/Mod/icon.png'
def with_made(version):
    source.publish({MOD: b'mod 3'}, version, b'app 2')
    index = json.loads(source.assets['index.json']); mod = index['packages']['Mod']
    mod['files'] |= {MADE: hashlib.sha256(b'template').hexdigest(), ICON: hashlib.sha256(b'icon').hexdigest()}
    mod['made'] = {MADE: {'archive': 'chunkG0.bin', 'blocks': [[4, 0, 64, KEY.hex()]], 'skip': 4, 'size': 8}, ICON: {'url': 'https://icon'}}
    mod['build'] = 'made ' + version; source.assets['index.json'] = json.dumps(index).encode()
with_made('3.1'); source.assets['https://icon'] = b'other'
refuses(updates.update, 'Damaged file'); source.assets['https://icon'] = b'icon'
updates.update(); assert (game / MADE).read_bytes() == b'template' and (game / ICON).read_bytes() == b'icon'
del source.assets['https://icon']; write(game / 'chunk/chunkG0.bin', bytes(68))
with_made('3.2'); updates.update(); assert manager.status()['versions']['Mod'] == '3.2'
shutil.rmtree(home / 'packages/Mod'); source.assets['https://icon'] = b'icon'
refuses(updates.update, 'not the version')
source.publish({MOD: b'mod 3'}, '3', b'app 2'); updates.update()
assert not (game / MADE).exists()

# Damaged or unexpected downloads change nothing.
source.publish({MOD: b'mod 4'}, '4', b'app 2'); good = source.assets['Mod.zip']
source.assets['Mod.zip'] = good[:-1] + b'x'
refuses(updates.update, 'Download damaged')
assert updates.staged('Mod')['version'] == '3' and (game / MOD).read_bytes() == b'mod 3'
source.assets['Mod.zip'] = good
source.publish({MOD: b'mod 4', '../evil.dll': b'x'}, '4', b'app 2')
refuses(updates.update, 'Invalid relative'); assert not list(ROOT.rglob('evil.dll'))
index = json.loads(source.assets['index.json']); index['schema'] = 2
source.assets['index.json'] = json.dumps(index).encode(); refuses(updates.check, 'too old')

# A program file held open (antivirus) or read-only: left alone when it is already
# right, waited for when it is not, and a clear message when it stays blocked.
source.publish({MOD: b'mod 3'}, '3', b'app 3')
program = home / 'manager.py'; program.write_bytes(b'app 3')
with program.open('rb'): updates.update()
assert load(home / 'app.json')['build'] == json.loads(source.assets['index.json'])['app']['build']
source.publish({MOD: b'mod 3'}, '3', b'app 4')
held = program.open('rb'); threading.Timer(1, held.close).start()
updates.update(); assert held.closed and program.read_bytes() == b'app 4'
source.publish({MOD: b'mod 3'}, '3', b'app 5'); program.chmod(0o444)
updates.update(); assert program.read_bytes() == b'app 5'
write(ROOT / 'new', b'new')
with program.open('rb'): refuses(lambda: replace(ROOT / 'new', program, 0.5), 'blocking this file')

# Setup again keeps the registry; turning mods off removes the adopted files; no channel, no updates.
source.publish({MOD: b'mod 5'}, '5'); manager = setup(home, source, lambda: 1 / 0)
manager.process_check = lambda p: False
manager.switch(None); assert not (game / MOD).exists() and not (game / 'winmm.dll').exists() and config.exists()
# Copies made before 2026-12-30: the ready-made groups go, once, unless installed or changed.
def groups(profiles, state=None):
    registry = load(home / 'registry.json'); registry.pop('ownProfiles', None); registry['profiles'] = profiles
    save(home / 'registry.json', registry); save(manager.state_path, dict(load(manager.state_path), **(state or {'profile': 'Play', 'packages': []})))
    drop_starter_groups(manager); return list(load(home / 'registry.json')['profiles'])
assert groups(dict(OLD_STARTERS)) == ['My mods'] and manager.status()['profile'] is None
assert groups(dict(OLD_STARTERS, Mine=['Mod'], BeTheMonster=['Mod'])) == ['BeTheMonster', 'Mine']
assert groups(dict(OLD_STARTERS), {'profile': 'Everything', 'packages': ['Mod']}) == ['Everything']
registry = load(home / 'registry.json'); registry['profiles'] = dict(OLD_STARTERS); save(home / 'registry.json', registry)
drop_starter_groups(manager); assert len(load(home / 'registry.json')['profiles']) == 4, 'only once'
registry = load(home / 'registry.json'); del registry['channel']; manager.registry = registry
assert Updates(manager, source, home).check() == {'enabled': False}
shutil.rmtree(ROOT)
print('Update checks passed: setup, adoption of the hand-extracted zip, check, update, game running, files made from the game, damaged downloads, blocked files, rerun, old groups, no channel.')
