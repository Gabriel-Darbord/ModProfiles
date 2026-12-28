"""Checks of the GitHub updates and first setup; fixtures only, no network, no real game."""
import hashlib
import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from manager import digest, load, save
from updates import Updates, build_id, setup

ROOT = Path(tempfile.mkdtemp(prefix='mhw-updates-test-'))
game, home = ROOT / 'game', ROOT / 'home'
MOD = 'nativePC/plugins/CSharp/Mod/Mod.dll'


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class Source:
    def __init__(self): self.assets = {}
    def latest(self): return 'v1'
    def fetch(self, tag, asset): return self.assets[asset]

    def publish(self, mod, version, app=b'app 1'):
        def pack(asset, files, **more):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                for name, data in files.items(): archive.writestr(name, data)
            self.assets[asset] = stream.getvalue()
            hashes = {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}
            return dict(more, asset=asset, sha256=hashlib.sha256(stream.getvalue()).hexdigest(), files=hashes, build=build_id(hashes))
        self.assets['index.json'] = json.dumps({'schema': 1, 'exeSha256': digest(game / 'MonsterHunterWorld.exe'),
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
assert view['state']['profile'] == 'Everything' and view['state']['ownedFiles'] == 2 and not view['state']['integrityIssues']
assert [p.get('outdated') for p in view['profiles'] if p['installed']] == [False]
assert (home / 'manager.py').read_bytes() == b'app 1'
assert updates.check() == {'enabled': True, 'release': 'v1', 'mods': [], 'app': False}

# A new version: seen, changes nothing until asked, then installed; the config stays.
source.publish({MOD: b'mod 2'}, '2', b'app 2')
found = updates.check()
assert found['mods'] == [{'package': 'Mod', 'from': '1', 'to': '2'}] and found['app']
assert (game / MOD).read_bytes() == b'mod 1'
result = updates.update()
assert result['applied'] == 'Everything' and (game / MOD).read_bytes() == b'mod 2' and config.read_bytes() == b'mine'
assert manager.status()['versions']['Mod'] == '2' and (home / 'manager.py').read_bytes() == b'app 2'
assert len([p for p in (home / 'packages/Mod').iterdir() if p.is_dir()]) == 1, 'old builds are cleaned'

# While the game runs: staged only, and the profile says it needs applying.
source.publish({MOD: b'mod 3'}, '3', b'app 2')
manager.process_check = lambda p: True
result = updates.update()
assert result['waiting'] == 'Everything' and (game / MOD).read_bytes() == b'mod 2'
assert [p['outdated'] for p in manager.overview()['profiles'] if p['installed']] == [True]
manager.process_check = lambda p: False
manager.switch('Everything'); assert (game / MOD).read_bytes() == b'mod 3'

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

# Setup again keeps the registry; Play removes the adopted files; no channel, no updates.
source.publish({MOD: b'mod 5'}, '5'); manager = setup(home, source, lambda: 1 / 0)
manager.process_check = lambda p: False
manager.switch('Play'); assert not (game / MOD).exists() and not (game / 'winmm.dll').exists() and config.exists()
registry = load(home / 'registry.json'); del registry['channel']; manager.registry = registry
assert Updates(manager, source, home).check() == {'enabled': False}
shutil.rmtree(ROOT)
print('Update checks passed: setup, adoption of the hand-extracted zip, check, update, game running, damaged downloads, rerun, no channel.')
