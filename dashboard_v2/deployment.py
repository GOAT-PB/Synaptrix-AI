"""Bind a dashboard confirmation to an exact review and local source snapshot."""
import json, sys, hashlib
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))


def inspect_state(locked=False):
    import patch_agent as a
    a.safe(a.STORE)
    if not locked and (a.STORE/'.lock').exists():
        return dict(status='Locked',message='Another operation holds the deployment lock.')
    patch,content,info=a.approved()
    raw={n:a.read(n) for n in a.FILES}
    current={n:a.digest(b) for n,b in raw.items()}
    out=dict(patch=patch.name,report=info['report'],target=str(a.BASE),files=list(a.FILES),
             backup='',events=[],action=None)
    folders=sorted(d for d in a.STORE.glob('BUG-001-*') if (d/'manifest.json').is_file())
    backup=None
    if folders:
        folder=a.safe(folders[-1])
        backup=json.loads(a.safe(folder/'manifest.json').read_bytes())
        a.require(backup['backend']==str(a.BASE) and backup['files']==list(a.FILES),'Unexpected backup scope')
        out['backup']=folder.name
        audit=a.safe(folder/'audit.jsonl')
        if audit.is_file():
            out['events']=[json.loads(x) for x in audit.read_text(encoding='utf8').splitlines()[-5:]]
    if backup and current==backup['after']:
        a.require(backup['approval']==info,'Installed files belong to a different review.')
        for i,n in enumerate(a.FILES[:3]):
            a.require(a.digest(a.safe(folder/str(i)).read_bytes())==backup['before'][n],'Backup verification failed')
        a.require(backup['before'][a.FILES[-1]] is None,'Invalid regression backup')
        out.update(status='Applied',action='RESTORE',message='Installed files match the backup manifest. Rollback removes the fix and its regression test.')
    else:
        if backup:
            a.require(current==backup['before'],'Local changes detected. Inspect the backend and backup manually.')
        a.require(raw[a.FILES[-1]] is None,'Existing regression test detected. No overwrite.')
        original={n:raw[n].decode('utf8').replace('\r\n','\n') for n in a.FILES[:3]}
        matches=any(a.coder.make_patch(original,a.coder.candidate(original,k))==content.decode().replace('\r\n','\n') for k in ('lower','nocase'))
        a.require(matches,'Approved patch no longer matches source.')
        out.update(status='Restored' if backup else 'Ready',action='APPLY',
                   message='The approved patch matches the current source. Applying creates a backup and runs the tests.')
    out['token']=hashlib.sha256(json.dumps([info,current,backup,out],sort_keys=True).encode()).hexdigest()
    return out


def state():
    try:
        return inspect_state()
    except Exception as e:
        return dict(status='Hold',message=str(e) or 'Check the latest approval and project files.')


def execute(action,token):
    import patch_agent as a
    a.safe(a.STORE).mkdir(exist_ok=True)
    ignore=a.STORE/'.gitignore'
    if not ignore.exists():
        ignore.write_text('*\n')
    lock=a.STORE/'.lock'
    lock.mkdir()
    try:
        snap=inspect_state(True)
        a.require(snap.get('action')==action and snap.get('token')==token,'Stale confirmation. Refresh the dashboard.')
        if action=='RESTORE':
            folder=a.safe(a.STORE/snap['backup'])
            a.restore(folder)
        elif action=='APPLY':
            # This isolated worker has no interactive stdin. Validate the exact
            # confirmation again after the independent review, before writing.
            def confirm(prompt):
                check=inspect_state(True)
                a.require(prompt.startswith('Type APPLY ') and check.get('token')==token,'Review or files changed.')
                return 'APPLY'
            a.input=confirm
            a.run(SimpleNamespace(rollback=False,apply=True))
        else:
            raise ValueError('Unknown action')
    finally:
        lock.rmdir()

if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except Exception as e:
        sys.exit(f'HOLD | {e}')
