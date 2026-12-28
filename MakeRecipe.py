"""Write recipe.json: how to rebuild MonsterSpawner's game-derived files on any PC.

Those files are not published. Spawn templates are exact copies of files inside
the player's own game archives: the recipe says where (archive, blocks, keys).
Icons come from the public MHW-Randomizer repository. Every result is checked by
SHA-256. Run on the development PC when the game or MonsterSpawner's templates
change (reads the game, about a minute); Release.py refuses a stale recipe.
"""
import hashlib
import json
import sys
import urllib.parse
from pathlib import Path

from manager import HOME, Manager, load

SPAWNER = HOME.parent / 'MonsterSpawner'
sys.path.insert(0, str(SPAWNER / 'scripts'))
RAW = 'https://raw.githubusercontent.com/ElusiveFluffy/MHW-Randomizer/{}/{}'


def main():
    from Archive import BLOCK, Archive
    from PrepareAssets import GAME
    manager = Manager()
    files = {r['relative']: r for r in manager.resolve(['MonsterSpawner'])[1].values()}
    catalog = load(files['nativePC/plugins/CSharp/MonsterSpawner/SpawnCatalog.json']['source'])
    wanted = {x['native']: 'nativePC/' + x['resource'] + '.sobj' for x in catalog if x['objects']}
    game = {}
    # The decompressor's output is a whole block, or shorter for an archive's last one.
    for path in sorted((GAME / 'chunk').glob('chunkG*.bin'), key=lambda p: int(p.stem[6:])):
        archive = Archive(path, decoder())
        for name, offset, size in archive.index():
            target = wanted.get(name.replace('\\', '/').lower().lstrip('/'))
            if target:
                blocks = []
                for index in range(offset // BLOCK, (offset + size - 1) // BLOCK + 1):
                    start, stored = archive.blocks[index]
                    key = archive.keys.get(archive.key_pattern[index], archive.keys[0]).hex()
                    blocks.append([start, stored, len(archive.block(index)), key])
                game[target] = {'archive': path.name, 'blocks': blocks, 'skip': offset % BLOCK, 'size': size,
                    'sha256': files[target]['hash']}
                data = archive.read(offset, size)
                game[target]['ok'] = hashlib.sha256(data).hexdigest() == files[target]['hash']
        archive.stream.close(); Archive.block.cache_clear()
    bad = [n for n, x in game.items() if not x.pop('ok')]
    missing = set(wanted.values()) - set(game)
    if bad or missing:
        raise SystemExit(f'Not reproducible: {len(bad)} differ, {len(missing)} missing: {(bad + sorted(missing))[:5]}')
    icons = load(SPAWNER / 'artifacts/verification/icon-provenance.json')
    web = {f"nativePC/plugins/CSharp/MonsterSpawner/Icons/{x['monster']}.png": {
        'url': RAW.format(icons['commit'], urllib.parse.quote(x['source'])), 'sha256': x['sha256']} for x in icons['icons']}
    text = json.dumps({'game': dict(sorted(game.items())), 'web': web}, separators=(',', ':')).replace('},"', '},\n"')
    (HOME / 'recipe.json').write_text(text + '\n', encoding='utf-8', newline='\n')
    print(len(game), 'game files,', len(web), 'icons')


def decoder():
    """MonsterSpawner's local decompressor, with the signature Archive expects."""
    import ctypes
    call = ctypes.CDLL(str(SPAWNER / '.tools/oodle/oo2core_9_win64.dll')).OodleLZ_Decompress
    call.restype = ctypes.c_ssize_t
    call.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_ssize_t, ctypes.c_int]
    return call


if __name__ == '__main__':
    main()
