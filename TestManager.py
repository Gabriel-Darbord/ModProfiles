"""Personal manager integration checks; fixtures only, no mod imports or real game writes."""
from pathlib import Path
import os
import shutil
import tempfile
import uuid
from manager import Manager,save,load,digest,copy_new

# Fixtures live in a throwaway folder that is deleted when every check passes.
ROOT=Path(tempfile.mkdtemp(prefix='mhw-profiles-test-'))
game=ROOT/'game';userdata=ROOT/'userdata';payload=ROOT/'payload'
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
write(game/'MonsterHunterWorld.exe',b'fixture executable')
save_file=userdata/'123/582010/remote/SAVEDATA1000';write(save_file,b'current progress')
write(game/'nativePC/unrelated.txt',b'preserve')
def entry(name,data,shared=False):
    path=payload/(uuid.uuid4().hex+Path(name).suffix);write(path,data)
    return {'relative':name,'source':str(path),'hash':digest(path),'shared':shared}
loader=entry('winmm.dll',b'loader',True)
common='nativePC/quest/enemy/zako/zako_st101_00.sobjl'
a=entry(common,b'profile A');b=entry(common,b'profile B')
extra=entry('nativePC/quest/enemy/boss/msp_test.sobj',b'extra')
third=entry('nativePC/plugins/CSharp/Fixture/Deep/third.json',b'third package')
versioned=entry('nativePC/versioned.txt',b'versioned package')
def definition(files,depends=()):
    return {'sourceRoot':str(payload),'files':files,'dependsOn':list(depends),'allowedPrefixes':['nativePC/','winmm.dll']}
manifest=payload/'versioned-manifest.json';save(manifest,{'schema':1,'version':'9.9.1','runtimeValidated':False,'files':[versioned]})
pointer=payload/'versioned-package.json';save(pointer,{'manifest':str(manifest)})
registry={'schema':1,'gameRoot':str(game),'saveRoot':str(userdata),'exeSha256':digest(game/'MonsterHunterWorld.exe'),
    'packages':{'Loader':definition([loader]),'A':definition([a],['Loader']),
        'B':definition([b,extra],['Loader']),'Third':definition([third]),
        'Versioned':{'sourceRoot':str(payload),'packagePointer':str(pointer),'allowedPrefixes':['nativePC/versioned']}},
    'profiles':{'Play':[],'A':['A'],'B':['B'],'Conflict':['A','B'],'Custom':['B','Third'],'Versioned':['Versioned']}}
registry_path=ROOT/'registry.json';save(registry_path,registry)
manager=Manager(registry_path,ROOT/'state',process_check=lambda p:False)
def snapshot():return {p.relative_to(game).as_posix():p.read_bytes() for p in game.rglob('*') if p.is_file()}
def refuses(action,text):
    try:action()
    except (ValueError,RuntimeError) as error:assert text in str(error),str(error)
    else:raise AssertionError('Expected refusal: '+text)
manager.switch('A');assert manager.status()['ownedFiles']==2
before=snapshot();refuses(lambda:manager.switch('Conflict'),'Conflicting mod files');assert snapshot()==before
manager.switch('Custom');assert (game/extra['relative']).exists() and (game/third['relative']).exists()
state=load(manager.state_path);assert Path(state['saves'][0]['backup']).read_bytes()==save_file.read_bytes()
assert len(list(manager.save_store.iterdir()))==1,'unchanged save must be stored once'
manager.switch('B');assert not (game/third['relative']).exists()
assert not (game/'nativePC/plugins/CSharp/Fixture').exists() and (game/'nativePC').is_dir(),'emptied mod folders pruned, nativePC kept'
before=snapshot();state_before=manager.state_path.read_bytes()
original=manager.copy
def fail(source,target,created=None):
    original(source,target,created)
    if created and target.suffix=='.sobjl':raise RuntimeError('injected install failure')
manager.copy=fail
refuses(lambda:manager.switch('A'),'restored before-images')
assert snapshot()==before and manager.state_path.read_bytes()==state_before
manager.copy=original
path=game/common;original_bytes=path.read_bytes();path.write_bytes(b'unknown edit')
refuses(lambda:manager.switch('Play'),'Changed managed');assert path.read_bytes()==b'unknown edit'
path.write_bytes(original_bytes)
write(game/'nativePC/plugins/Other.dll',b'other plugin')
manager.switch('Play');assert (game/'winmm.dll').exists() and not (game/common).exists()
(game/'nativePC/plugins/Other.dll').unlink()
manager.switch('Play');assert not (game/'winmm.dll').exists()
write(game/common,b'unknown other spawn mod')
refuses(lambda:manager.switch('B'),'Unowned destination');assert (game/common).read_bytes()==b'unknown other spawn mod'
(game/common).unlink()
manager.process_check=lambda p:True
refuses(lambda:manager.switch('B'),'Close Monster Hunter')
manager.process_check=lambda p:False
write(save_file,b'newer progress');manager.switch('B');assert save_file.read_bytes()==b'newer progress'
stored=sorted(p.read_bytes() for p in manager.save_store.iterdir())
assert stored==[b'current progress',b'newer progress'],'each distinct save stored exactly once'
assert (game/'nativePC/unrelated.txt').read_bytes()==b'preserve'
assert (game/'MonsterHunterWorld.exe').read_bytes()==b'fixture executable'
assert not manager.status()['integrityIssues']
assert manager.profile_info('Versioned')==[{'version':'9.9.1','runtimeValidated':False,'package':'Versioned'}]
assert [x['package'] for x in manager.profile_info('B')]==['Loader','B']
manager.switch('Versioned');assert manager.status()['versions']=={'Versioned':'9.9.1'}
# Older sessions kept a full save copy each; deduplication hard-links them to the store.
old=manager.root/'sessions'/'legacy-fixture'/'saves'/'123'/'SAVEDATA1000';write(old,b'newer progress')
fresh=manager.root/'sessions'/'legacy-fixture'/'saves'/'123'/'PhotoData00.dat';write(fresh,b'photo only here')
result=manager.dedupe_saves();assert result['linked']==2,result
assert old.read_bytes()==b'newer progress' and os.path.samefile(old,manager.save_store/digest(old))
assert fresh.read_bytes()==b'photo only here' and (manager.save_store/digest(fresh)).exists()
assert manager.dedupe_saves()['linked']==0,'deduplication is idempotent'
for invalid in ('../escape.dll','nativePC/../escape.dll','C:/escape.dll','MonsterHunterWorld.exe'):
    refuses(lambda:manager.destination(invalid),'path' if invalid!='MonsterHunterWorld.exe' else 'registered')
# Profile editing: create, refuse bad edits without touching the registry, rename (installed too), delete.
assert manager.status()['profile']=='Versioned'
assert manager.dependencies()==['Loader'] and 'Loader' not in [m['package'] for m in manager.mods()]
manager.save_profile('New one',['A','Third'])
assert load(registry_path)['profiles']['New one']==['A','Third'] and list((manager.root/'config-backups').iterdir())
registry_before=registry_path.read_bytes()
refuses(lambda:manager.save_profile('Bad',['A','B']),'Conflicting mod files')
refuses(lambda:manager.save_profile('new ONE',[]),'already exists')
refuses(lambda:manager.save_profile('Status',[]),'command name')
refuses(lambda:manager.save_profile('../x',[]),'Profile names')
refuses(lambda:manager.save_profile('Odd',['Missing']),'Unknown package')
refuses(lambda:manager.save_profile('Odd',['Loader']),'added automatically')
refuses(lambda:manager.save_profile('Vanilla',[],'Play'),'unmodded')
refuses(lambda:manager.save_profile('Play',['A'],'Play'),'unmodded')
refuses(lambda:manager.delete_profile('Play'),'unmodded')
refuses(lambda:manager.delete_profile('Versioned'),'installed')
assert registry_path.read_bytes()==registry_before,'refused edits leave the registry alone'
manager.save_profile('Versioned 2',['Versioned'],'Versioned')
assert manager.status()['profile']=='Versioned 2' and list(load(registry_path)['profiles']).index('Versioned 2')==5,'rename keeps place and installed label'
view=manager.overview();installed=[p for p in view['profiles'] if p['installed']]
assert [p['name'] for p in installed]==['Versioned 2'] and installed[0]['outdated'] is False
manager.save_profile('Versioned 2',['Versioned','Third'],'Versioned 2')
assert [p for p in manager.overview()['profiles'] if p['installed']][0]['outdated'] is True,'edited installed profile needs applying'
manager.switch('Versioned 2');assert (game/third['relative']).exists()
manager.delete_profile('New one');assert 'New one' not in load(registry_path)['profiles']
# The window's local server: guards and an edit through the API.
import http.client, json, threading
from Profiles import App, make_server
app=App(manager);server=make_server(app);threading.Thread(target=server.serve_forever,daemon=True).start()
def post(path,body,token=app.token,host=None):
    connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=30)
    headers={'X-Token':token,'Content-Type':'application/json'}
    if host: headers['Host']=host
    connection.request('POST',path,json.dumps(body),headers);response=connection.getresponse()
    result=(response.status,json.loads(response.read()));connection.close();return result
assert post('/api/profile',{'name':'Api','mods':['A']},token='nope')[0]==403
assert post('/api/profile',{'name':'Api','mods':['A']},host='evil.example')[0]==403
status,result=post('/api/profile',{'name':'Api','mods':['A']});assert status==200 and result['selected']=='Api'
status,result=post('/api/profile',{'name':'Api2','mods':['A','B']});assert status==400 and 'Conflicting' in result['error']
status,result=post('/api/delete',{'name':'Api'});assert status==200 and all(p['name']!='Api' for p in result['profiles'])
server.shutdown()
checks=['Dependency inclusion','Third registered package/custom profile',
    'Conflict refusal before writes','Install/shrink/Play','Current-save backup and no progress restoration',
    'Exact injected-failure rollback','Changed/unowned file preservation','Running-game refusal',
    'Shared loader retention for other plugins','Traversal/EXE write refusal','Unrelated file preservation',
    'One stored copy per distinct save','Emptied mod folders pruned','Staged versions listed and recorded',
    'Old save copies hard-linked without data loss','Profile create/rename/delete with refusals','Installed profile rename and apply-again flag',
    'Window server token, Host guard and API edits']
shutil.rmtree(ROOT)
print(f'Personal generic manager fixture checks passed ({len(checks)}): '+'; '.join(checks))
