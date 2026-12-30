"""Monster Hunter: World mod profiles: which files each installs, and the switch between them."""
import argparse
import ctypes
import re
import time
from ctypes import wintypes
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import shutil
import stat
import uuid

HOME = Path(__file__).resolve().parent

class Conflict(ValueError):
    """Files in the game folder that a switch would replace but did not put there."""
    def __init__(self, files):
        self.files = files
        super().__init__('These files were changed, or come from another mod: ' + ', '.join(files[:5]) + (f' and {len(files) - 5} more' if len(files) > 5 else ''))

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def replace(source, target, patience=15):
    """Move source over target. Windows refuses while another program holds either
    one open (an antivirus reads each new file) or when target is read-only."""
    source, target = Path(source), Path(target)
    end = time.monotonic() + patience
    while True:
        try:
            return source.replace(target)
        except PermissionError as error:
            if time.monotonic() > end:
                raise RuntimeError(f'Another program, often the antivirus, is blocking this file: {target}. '
                    'Close Monster Hunter Profiles if it is open, wait a minute and try again') from error
            if target.is_file() and not target.stat().st_mode & stat.S_IWRITE:
                target.chmod(stat.S_IWRITE)
            else:
                time.sleep(0.2)

def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    replace(temporary, path)

def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def relative(name):
    name = name.replace('\\', '/')
    if ':' in name or '\x00' in name or PurePosixPath(name).is_absolute() or any(x in ('', '.', '..') for x in name.split('/')):
        raise ValueError('Invalid relative mod path')
    return name

def running(game):
    # This check runs before every file mutation. Enumerate in-process instead
    # of launching a PowerShell terminal for each file (hundreds per switch).
    class ProcessEntry(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),
                  ('heap',ctypes.c_size_t),('module',wintypes.DWORD),('threads',wintypes.DWORD),
                  ('parent',wintypes.DWORD),('priority',wintypes.LONG),('flags',wintypes.DWORD),
                  ('exe',wintypes.WCHAR*260)]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes=[wintypes.DWORD,wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
    for name in ('Process32FirstW','Process32NextW'):
        function=getattr(kernel,name)
        function.argtypes=[wintypes.HANDLE,ctypes.POINTER(ProcessEntry)]
        function.restype=wintypes.BOOL
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if snapshot==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry=ProcessEntry();entry.size=ctypes.sizeof(entry)
        present=kernel.Process32FirstW(snapshot,ctypes.byref(entry))
        while present:
            # Conservatively refuse if any instance exists, including another
            # installation: no process opening rights or readable module needed.
            if entry.exe.lower()=='monsterhunterworld.exe': return True
            present=kernel.Process32NextW(snapshot,ctypes.byref(entry))
        if ctypes.get_last_error()!=18: # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
        return False
    finally:
        kernel.CloseHandle(snapshot)

@contextmanager
def locked(path):
    import msvcrt
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        stream.seek(0); stream.write(b'0'); stream.flush(); stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError('Another profile switch is running') from error
        try:
            yield
        finally:
            stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)

def copy_new(source, target, created=None):
    source, target = Path(source), Path(target)
    before = digest(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as input_stream:
        with target.open('xb') as output_stream:
            try:
                shutil.copyfileobj(input_stream, output_stream)
            finally:
                output_stream.flush()
                if created:
                    created(target)
    if digest(target) != before or digest(source) != before:
        raise ValueError('File changed during verified copy')

class Manager:
    def __init__(self, registry=None, state_root=None, process_check=running):
        self.registry_path = Path(registry or HOME / 'registry.json').resolve()
        self.registry = load(self.registry_path)
        if self.registry.get('schema') != 1:
            raise ValueError('Unsupported registry schema')
        self.game = Path(self.registry['gameRoot']).resolve()
        self.saves = Path(self.registry['saveRoot']).resolve()
        self.root = Path(state_root or HOME / 'data').resolve()
        self.state_path = self.root / 'state.json'
        # Save backups are stored once per distinct content (named by SHA-256);
        # each switch journal records which stored copy matches the save it saw.
        self.save_store = self.root / 'save-store'
        self.process_check = process_check
        self.copy = copy_new

    def closed(self):
        if self.process_check(self.game):
            raise RuntimeError('Close Monster Hunter: World before switching profiles')

    def destination(self, name):
        name = relative(name)
        if not (name.startswith('nativePC/') or name == 'winmm.dll'):
            raise ValueError('Only registered nativePC files and winmm.dll may be managed')
        target = self.game / name
        target.resolve().relative_to(self.game)
        for path in (target, *target.parents):
            if path.exists() and getattr(path.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                raise ValueError('Reparse point in game destination')
        return target

    def read_state(self):
        result = load(self.state_path) if self.state_path.exists() else {'schema':1, 'gameRoot':str(self.game), 'profile':None, 'packages':[], 'records':[]}
        if result.get('schema') != 1 or Path(result['gameRoot']).resolve() != self.game:
            raise ValueError('Profile inventory belongs to another game/schema')
        seen = set()
        for record in result['records']:
            key = relative(record['relative']).lower()
            if key in seen:
                raise ValueError('Duplicate inventory path')
            seen.add(key); self.destination(record['relative'])
        return result

    def package_info(self, name):
        """Version details a package's staged manifest declares, if any."""
        definition = self.registry['packages'][name]
        if 'packagePointer' not in definition:
            return {}
        try:
            manifest = load(load(definition['packagePointer'])['manifest'])
        except (OSError, ValueError, KeyError):
            return {'error': 'manifest unreadable'}
        return {k: manifest[k] for k in ('version', 'runtimeValidated', 'mode') if k in manifest}

    def profile_info(self, profile):
        """Packages a profile installs (dependencies first) with their staged versions."""
        profile = self.registry.get('aliases', {}).get(profile, profile)
        packages = []
        def visit(name):
            if name in packages:
                return
            for dependency in self.registry['packages'][name].get('dependsOn', []):
                visit(dependency)
            packages.append(name)
        for name in self.registry['profiles'][profile]:
            visit(name)
        return [dict(self.package_info(name), package=name) for name in packages]

    def backup_save(self, source):
        """Copy a save file into the content-addressed store, once per distinct content."""
        self.save_store.mkdir(parents=True, exist_ok=True)
        temporary = self.save_store / (uuid.uuid4().hex + '.tmp')
        self.copy(source, temporary)
        stored = self.save_store / digest(temporary)
        if stored.exists() and digest(stored) == stored.name:
            temporary.unlink()
        else:
            replace(temporary, stored)
        return stored

    def dedupe_saves(self):
        """Replace duplicate save copies in older sessions with hard links into the store.
        Journal paths stay valid and every byte stays readable; only duplicate storage goes."""
        linked = freed = 0
        for session in sorted((self.root / 'sessions').glob('*/saves')):
            for path in sorted(p for p in session.rglob('*') if p.is_file()):
                hash_ = digest(path)
                stored = self.save_store / hash_
                if not stored.exists():
                    self.save_store.mkdir(parents=True, exist_ok=True)
                    copy_new(path, stored)
                if os.path.samefile(path, stored):
                    continue
                if digest(stored) != hash_:
                    raise ValueError('Save store entry corrupted: ' + str(stored))
                temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.link')
                os.link(stored, temporary)
                size = path.stat().st_size
                temporary.replace(path)
                linked += 1; freed += size
        return {'linked': linked, 'freedBytes': freed}

    def prune_empty(self, names):
        """Remove folders our removals left empty, below nativePC only."""
        floor = self.game / 'nativePC'
        for name in names:
            parent = self.destination(name).parent
            while parent != floor and floor in parent.parents:
                try:
                    if any(parent.iterdir()):
                        break
                    if getattr(parent.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                        break
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent

    def desired(self, profile):
        if profile is None:     # mods off
            return None, [], {}
        profile = self.registry.get('aliases', {}).get(profile, profile)
        if profile not in self.registry['profiles']:
            raise ValueError('Unknown profile: ' + profile)
        packages, files = self.resolve(self.registry['profiles'][profile])
        return profile, packages, files

    def resolve(self, selection):
        """Packages (dependencies first) and destination files for a list of
        package IDs; refuses unknown packages, cycles and conflicting files."""
        packages = []
        def visit(name, chain):
            if name in chain:
                raise ValueError('Cyclic package dependency')
            if name in packages:
                return
            if name not in self.registry['packages']:
                raise ValueError('Unknown package: ' + name)
            definition = self.registry['packages'][name]
            for dependency in definition.get('dependsOn', []):
                visit(dependency, chain + [name])
            packages.append(name)
        for name in selection:
            visit(name, [])
        files = {}
        for name in packages:
            definition = self.registry['packages'][name]
            entries = definition.get('files', [])
            if 'packagePointer' in definition:
                pointer = load(definition['packagePointer'])
                manifest = load(pointer['manifest'])
                if manifest.get('schema') != 1:
                    raise ValueError('Unsupported package manifest')
                entries = manifest['files']
            source_root = Path(definition['sourceRoot']).resolve()
            for entry in entries:
                path = relative(entry['relative'])
                self.destination(path)
                if not any(path.lower().startswith(x.lower()) for x in definition['allowedPrefixes']):
                    raise ValueError(f'Unregistered destination in {name}: {path}')
                source = Path(entry['source']).resolve()
                source.relative_to(source_root)
                actual = digest(source)
                expected = entry.get('hash')
                if expected and expected.lower() != actual:
                    raise ValueError(f'Staged package hash changed: {name}/{path}')
                key = path.lower()
                if key in files:
                    if files[key]['hash'] != actual:
                        raise ValueError(f'Conflicting mod files: {files[key]["packages"]} and {name}: {path}')
                    files[key]['packages'].append(name)
                    files[key]['shared'] &= bool(entry.get('shared', False))
                else:
                    files[key] = {'relative':path, 'source':str(source), 'hash':actual,
                        'shared':bool(entry.get('shared', False)), 'packages':[name]}
        return packages, files

    # ---- profile editing ---------------------------------------------------
    # Profiles are lists of package IDs in registry.json. Edits are checked
    # (names, known packages, no conflicting files), the previous registry is
    # copied to data/config-backups first, and the file is replaced
    # atomically under the same lock as a switch. No profile is special: one
    # without mods is allowed, and switch(None) turns all mods off.

    RESERVED = ('status', 'list', 'dedupesaves', 'off')
    NAME = re.compile(r"^\w[\w _.,!&'()+-]{0,39}$")

    def dependencies(self):
        """Packages that are only there because others need them (the loader)."""
        needed = {d for x in self.registry['packages'].values() for d in x.get('dependsOn', [])}
        chosen = {p for profile in self.registry['profiles'].values() for p in profile}
        return sorted(needed - chosen)

    def mods(self):
        """Packages a profile can tick, with their staged versions and dependencies."""
        hidden = set(self.dependencies())
        try:
            texts = load(HOME / 'mods.json')
        except (OSError, ValueError):
            texts = {}
        return [dict(self.package_info(name), package=name, title=texts.get(name, {}).get('title', name),
                description=texts.get(name, {}).get('description', ''), dependsOn=definition.get('dependsOn', []))
            for name, definition in self.registry['packages'].items() if name not in hidden]

    def check_name(self, name, keep=None):
        name = (name or '').strip()
        if not self.NAME.match(name):
            raise ValueError("Profile names use letters, digits, spaces and _ . , ! & ' ( ) + -, up to 40 characters")
        if name.lower() in self.RESERVED:
            raise ValueError(f'"{name}" is a command name')
        taken = {x.lower() for x in self.registry['profiles']} | {x.lower() for x in self.registry.get('aliases', {})}
        if keep is not None:
            taken.discard(keep.lower())
        if name.lower() in taken:
            raise ValueError(f'A profile named "{name}" already exists')
        return name

    def save_profile(self, name, packages, original=None):
        """Create a profile, or change one (original = its current name, to rename)."""
        with locked(self.root / 'switch.lock'):
            registry = load(self.registry_path)
            profiles = registry['profiles']
            if original is not None and original not in profiles:
                raise ValueError('Unknown profile: ' + original)
            self.registry = registry
            name = self.check_name(name, keep=original)
            selection = list(dict.fromkeys(packages))
            hidden = set(self.dependencies())
            if any(p in hidden for p in selection):
                raise ValueError('Dependencies are added automatically; tick only mods')
            self.resolve(selection)  # unknown packages, cycles, conflicting files
            installed = self.read_state()['profile']
            if original is None:
                profiles[name] = selection
            else:
                registry['profiles'] = {(name if key == original else key): (selection if key == original else value)
                    for key, value in profiles.items()}
                if name != original:
                    registry['aliases'] = {k: (name if v == original else v) for k, v in registry.get('aliases', {}).items()}
            self.write_registry(registry)
            if original is not None and name != original and installed == original:
                state = self.read_state(); state['profile'] = name; save(self.state_path, state)
            return name

    def delete_profile(self, name):
        with locked(self.root / 'switch.lock'):
            registry = load(self.registry_path)
            self.registry = registry
            if name not in registry['profiles']:
                raise ValueError('Unknown profile: ' + name)
            if len(registry['profiles']) == 1:
                raise ValueError('This is the only profile: rename it, or create another first')
            state = self.read_state()
            if state['profile'] == name:
                if state['packages']:
                    raise ValueError(f'{name} is installed: apply another profile or turn mods off first')
                if self.state_path.exists():
                    state['profile'] = None; save(self.state_path, state)
            del registry['profiles'][name]
            registry['aliases'] = {k: v for k, v in registry.get('aliases', {}).items() if v != name}
            self.write_registry(registry)

    def write_registry(self, registry):
        backups = self.root / 'config-backups'
        backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%dT%H%M%S')
        shutil.copy2(self.registry_path, backups / f'registry-{stamp}-{uuid.uuid4().hex[:8]}.json')
        save(self.registry_path, registry)
        self.registry = registry

    def overview(self):
        """Everything the profile window shows, in one read."""
        state = self.status()
        installed_packages = state['packages']
        profiles = []
        for name, selection in self.registry['profiles'].items():
            entry = {'name': name, 'mods': selection, 'installed': name == state['profile']}
            try:
                entry['packages'] = [x['package'] for x in self.profile_info(name)]
                staged = {x['package']: x.get('version') for x in self.profile_info(name) if x.get('version')}
                if entry['installed']:
                    entry['outdated'] = (entry['packages'] != installed_packages or
                        any(state['versions'].get(k) != v for k, v in staged.items()))
            except (KeyError, ValueError, OSError) as error:
                entry['error'] = str(error)
            profiles.append(entry)
        return {'state': state, 'profiles': profiles, 'mods': self.mods(), 'dependencies': self.dependencies()}

    def status(self):
        state = self.read_state()
        integrity = []
        for record in state['records']:
            target = self.destination(record['relative'])
            if not target.exists() or digest(target) != record['hash']:
                integrity.append(record['relative'])
        return {'profile':state['profile'], 'packages':state['packages'], 'versions':state.get('versions', {}),
            'gameRunning':self.process_check(self.game),
            'filesTracked':len(state['records']), 'ownedFiles':sum(bool(x['owned']) for x in state['records']),
            'integrityIssues':integrity, 'session':state.get('session')}

    def recover(self, journal_path, journal):
        """Put the game folder back as it was before a switch that was cut short
        (power cut, crash). Anything else found in the way is kept in the session."""
        session = journal_path.parent
        for operation in journal['operations']:
            if not (operation['remove'] or operation['create']):
                continue
            name = operation['relative']
            target = self.destination(name)
            before = operation['oldHash'] if operation['remove'] else None
            found = digest(target) if target.exists() else None
            if found == before:
                continue
            self.closed()
            if found:
                aside = session / 'interrupted' / uuid.uuid4().hex / name
                self.copy(target, aside)
                target.unlink()
            if before:
                self.copy(session / 'before' / name, target)
        previous = session / 'state.before.json'
        if previous.exists():
            save(self.state_path, load(previous))
        else:
            self.state_path.unlink(missing_ok=True)
        journal.update(state='recovered', recoveryErrors=[]); save(journal_path, journal)
        self.prune_empty([x['relative'] for x in journal['operations'] if x['create']])

    def switch(self, profile, replace_files=False):
        """Install a profile, or with None turn all mods off. Files this tool did not
        put there, or that changed since, stop it with Conflict; replace_files takes
        their place, keeping a copy of each in the session's before folder."""
        self.closed()
        # Removing mods must work whatever the game version is.
        adds = self.desired(profile)[1]
        if adds and digest(self.game / 'MonsterHunterWorld.exe') != self.registry['exeSha256'].lower():
            raise ValueError('This game version is not the one these mods were made for, so nothing was changed')
        with locked(self.root / 'switch.lock'):
            for path in (self.root / 'sessions').glob('*/journal.json'):
                previous = load(path)
                if previous['state'] in ('prepared','switching') or previous.get('recoveryErrors'):
                    self.recover(path, previous)
            old = self.read_state()
            profile, packages, desired = self.desired(profile)
            current = {x['relative'].lower():x for x in old['records']}
            conflicts = {}
            for key, record in current.items():
                target = self.destination(record['relative'])
                if target.exists() and digest(target) != record['hash']:
                    conflicts[key] = record['relative']
            for key, record in desired.items():
                target = self.destination(record['relative'])
                if target.exists() and (key not in current or not current[key]['owned']):
                    if not record['shared'] or digest(target) != record['hash']:
                        conflicts[key] = record['relative']
            if conflicts and not replace_files:
                raise Conflict(sorted(conflicts.values()))
            plugins = self.game / 'nativePC/plugins'
            other_dlls = any(p.relative_to(self.game).as_posix().lower() not in current for p in plugins.rglob('*.dll')) if plugins.exists() else False
            operations = []
            for key in sorted(set(current) | set(desired)):
                previous, want = current.get(key), desired.get(key)
                name = (want or previous)['relative']
                target = self.destination(name)
                exists = target.exists()
                actual = digest(target) if exists else None
                leave = bool(previous and previous['shared'] and other_dlls and not want)
                retain = leave and key not in conflicts
                ours = key in conflicts or bool(previous and previous['owned'])
                remove = bool(exists and ours and not leave and (not want or actual != want['hash']))
                create = bool(want and (not exists or remove))
                operations.append({'relative':name,'remove':remove,'create':create,'retain':retain,
                    'existed':exists, 'oldHash':actual, 'newHash':want['hash'] if want else None})
            session = self.root / 'sessions' / uuid.uuid4().hex
            session.mkdir(parents=True)
            saves = []
            if packages:
                for account in sorted(self.saves.iterdir()):
                    remote = account / '582010/remote'
                    if not remote.is_dir():
                        continue
                    for source in sorted(remote.rglob('*')):
                        if source.is_file():
                            target = self.backup_save(source)
                            saves.append({'source':str(source),'backup':str(target),'hash':target.name})
                if not any(Path(x['source']).name == 'SAVEDATA1000' for x in saves):
                    raise ValueError('No Monster Hunter: World save was found to back up. Start the game once, then try again')
            for operation in operations:
                name = operation['relative']
                key = name.lower()
                if operation['remove']:
                    self.copy(self.destination(name),session/'before'/name)
                if operation['create']:
                    self.copy(Path(desired[key]['source']),session/'payload'/name)
                    if digest(session/'payload'/name) != operation['newHash']:
                        raise ValueError('Package source changed during preparation')
            before_state = self.state_path.read_bytes() if self.state_path.exists() else None
            if before_state is not None:
                self.copy(self.state_path,session/'state.before.json')
            journal = {'schema':1,'state':'prepared','profile':profile,'gameRoot':str(self.game),
                'operations':operations,'written':{},'removed':[],'saves':saves}
            journal_path = session / 'journal.json'
            save(journal_path,journal)
            try:
                journal['state']='switching'; save(journal_path,journal)
                for operation in operations:
                    name = operation['relative']
                    target = self.destination(name)
                    if operation['remove']:
                        self.closed()
                        if digest(target) != operation['oldHash']:
                            raise ValueError('File changed during switch: ' + name)
                        target.unlink(); journal['removed'].append(name); save(journal_path,journal)
                    if operation['create']:
                        self.closed()
                        def created(path):
                            journal['written'][name]=digest(path)
                        self.copy(session/'payload'/name,target,created)
                        save(journal_path,journal)
                        if digest(target) != operation['newHash']:
                            raise ValueError('Installed hash mismatch: ' + name)
                records = []
                for operation in operations:
                    name = operation['relative']; key = name.lower(); want = desired.get(key); previous=current.get(key)
                    target = self.destination(name)
                    if not target.exists():
                        continue
                    if want:
                        records.append(dict(want,owned=bool(operation['create'] or key in conflicts or previous and previous['owned'])))
                    elif previous and (operation['retain'] or not previous['owned']):
                        records.append(previous)
                versions = {name: info['version'] for name in packages if 'version' in (info := self.package_info(name))}
                save(self.state_path,{'schema':1,'gameRoot':str(self.game),'profile':profile,'packages':packages,
                    'versions':versions,'records':records,'session':str(session),'saves':saves})
                journal['state']='complete'; save(journal_path,journal)
                self.prune_empty(journal['removed'])
            except BaseException as error:
                failures=[]
                for operation in operations:
                    name=operation['relative']; target=self.destination(name)
                    try:
                        self.closed()
                        if name in journal['written'] and target.exists():
                            if digest(target) != journal['written'][name]:
                                raise ValueError('External collision preserved: '+name)
                            target.unlink()
                        if name in journal['removed'] and not target.exists():
                            self.copy(session/'before'/name,target)
                    except BaseException as recovery:
                        failures.append(str(recovery))
                if not failures:
                    if before_state is None:
                        if self.state_path.exists(): self.state_path.unlink()
                    else:
                        temporary=self.state_path.with_suffix('.restore.tmp')
                        temporary.write_bytes(before_state); replace(temporary, self.state_path)
                journal.update(state='failed',error=str(error),recoveryErrors=failures); save(journal_path,journal)
                raise RuntimeError(f'Profile failed: {error}; recovery: {failures or "restored before-images"}; {journal_path}') from error
            return self.status()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',nargs='?',default='Status',
        help="a profile name, Off (no mods), Status, List (profiles and staged versions) or DedupeSaves")
    args=parser.parse_args()
    try:
        manager=Manager()
        if args.profile=='Status': result=manager.status()
        elif args.profile=='List': result={name: manager.profile_info(name) for name in manager.registry['profiles']}
        elif args.profile=='DedupeSaves': result=manager.dedupe_saves()
        else: result=manager.switch(None if args.profile=='Off' else args.profile)
        print(json.dumps(result,indent=2))
    except (ValueError,RuntimeError,OSError,KeyError) as error:
        raise SystemExit(str(error))

if __name__=='__main__': main()
