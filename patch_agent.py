"""Local BUG-001 only. Default = verify. Stop editors and servers before --apply.
--rollback restores the newest backup if the files have not been edited since.
A crash may leave deployments/.lock. Only after confirming no process is active,
remove that lock and run --rollback. Keep deployments/ private and out of Git.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
import sys
import approval_agent as approval
import review_agent as review
import coding_agent as coder
import testing_agent as tester

BASE = tester.BACKEND
STORE = Path(__file__).resolve().parent / 'deployments'
FILES = (coder.REPO, coder.SERVICE, coder.SCHEMA, coder.REGRESSION)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def safe(p):
    require(not p.is_symlink() and p.resolve() == p, f'Unexpected linked path: {p}')
    return p


def read(name):
    p = safe(BASE / name)
    return p.read_bytes() if p.exists() else None


def approved():
    report, patch, raw, content, sha = approval.load_review()
    decision = safe(approval.ROOT / 'approvals' / report.name)
    record = json.loads(decision.read_bytes())
    expected = dict(issue='BUG-001', decision='APPROVED', report=report.name,
                    patch=patch.name, sha256=sha, report_sha256=digest(raw))
    require(all(record.get(k) == v for k,v in expected.items()), 'Missing or mismatched approval.')
    return patch, content, expected


def write(name, data, expected):
    p = safe(BASE / name)
    require(digest(read(name)) == expected, f'Concurrent edit: {name}')
    if data is None:
        p.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if expected is not None:
            shutil.copymode(p, tmp)
        require(digest(read(name)) == expected, f'Concurrent edit: {name}')
        if expected is None:
            os.link(tmp, p)
        else:
            os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def audit(folder, event):
    with (folder/'audit.jsonl').open('a',encoding='utf8') as f:
        print(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),event=event)),file=f)
        f.flush()
        os.fsync(f.fileno())
    print(event, flush=True)


def restore(folder):
    safe(folder)
    m = json.loads(safe(folder/'manifest.json').read_bytes())
    require(m['backend']==str(BASE), 'Backup belongs to a different backend.')
    original = {}
    for i,name in enumerate(FILES):
        original[name] = safe(folder/str(i)).read_bytes() if i<3 else None
        require(digest(original[name])==m['before'][name], 'Invalid backup.')
    conflicts = []
    for name in reversed(FILES):
        try:
            now = digest(read(name))
            if now != m['before'][name]:
                require(now == m['after'][name], 'File edited since application')
                write(name, original[name], now)
            require(read(name)==original[name], 'Restore verification failed')
        except Exception as exc:
            conflicts.append(f'{name}: {exc}')
    if conflicts:
        audit(folder, 'RESTORE INCOMPLETE: ' + ' | '.join(conflicts))
        raise RuntimeError(f'Resolve conflicts manually using {folder}')
    audit(folder,'RESTORED | Original file bytes verified')


def post_test():
    # Use the newly installed sources with an isolated in-memory test database.
    python = BASE/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    with tempfile.TemporaryDirectory(prefix='synaptrix_post_') as tmp:
        work=Path(tmp)
        for part in ('app','tests'):
            for p in (BASE/part).rglob('*.py'):
                target=work/p.relative_to(BASE)
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(safe(p),target)
        shutil.copyfile(safe(BASE/'pytest.ini'),work/'pytest.ini')
        rows=tester.run_suite(python,work,'tests','Installed')
        require(len(rows)==51 and not review.failures(rows), 'Post-application tests failed.')


def run(args):
    if args.rollback:
        choices=sorted(p for p in STORE.glob('BUG-001-*') if (p/'manifest.json').is_file())
        require(choices,'No backup available.')
        folder=choices[-1]
        print('Restore from',folder)
        if input('Type RESTORE to continue: ').strip()=='RESTORE':
            restore(folder)
        return
    patch, content, info=approved()
    print('Approved:',patch.name,'\nSHA-256:',info['sha256'])
    before={n:read(n) for n in FILES}
    require(before[coder.REGRESSION] is None, 'Regression file exists. Already applied?')
    original={n:before[n].decode('utf8').replace('\r\n','\n') for n in FILES[:3]}
    result={}
    review.review(BASE,patch,result)
    require(result.get('passed')==51 and result['sha256']==info['sha256'],'Fresh review failed')
    fixed=coder.candidate(original,result['strategy'])
    require(set(fixed)==set(FILES) and coder.make_patch(original,fixed)==content.decode().replace('\r\n','\n'),
            'Template mismatch.')
    after={n:(s.replace('\n','\r\n') if b'\r\n' in (before[n] or b'') else s).encode()
           for n,s in fixed.items()}
    print('Target:',BASE)
    print(*FILES,sep='\n')
    if not args.apply:
        print('CHECK PASSED | No BugLab files changed.')
        return
    if input('Type APPLY to install these changes: ').strip()!='APPLY':
        return
    require(approved()==(patch,content,info),'Approval changed.')
    require(all(read(n)==before[n] for n in FILES),'Source changed.')
    folder=STORE/datetime.now(timezone.utc).strftime('BUG-001-%Y%m%d-%H%M%S-%f')
    folder.mkdir()
    print('Backup:',folder)
    for i,n in enumerate(FILES[:3]):
        (folder/str(i)).write_bytes(before[n])
        require((folder/str(i)).read_bytes()==before[n],'Backup failed.')
    m=dict(backend=str(BASE),approval=info,files=list(FILES),
           before={n:digest(before[n]) for n in FILES},after={n:digest(after[n]) for n in FILES})
    (folder/'manifest.tmp').write_text(json.dumps(m,indent=2),encoding='utf8')
    (folder/'manifest.tmp').rename(folder/'manifest.json')
    audit(folder,'BACKUP VERIFIED')
    try:
        for n in FILES:
            write(n,after[n],m['before'][n])
        post_test()
        require(all(read(n)==after[n] for n in FILES),'Files changed during testing.')
        audit(folder,'APPLIED | 51/51 passed')
    except BaseException:
        try:
            audit(folder,'APPLICATION INTERRUPTED OR FAILED')
        finally:
            restore(folder)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--rollback',action='store_true')
    args=parser.parse_args()
    safe(STORE).mkdir(exist_ok=True)
    if not (STORE/'.gitignore').exists():
        (STORE/'.gitignore').open('x').write('*\n')
    lock=STORE/'.lock'
    lock.mkdir()
    try:
        run(args)
    finally:
        lock.rmdir()


if __name__=='__main__':
    try:
        main()
    except (Exception,KeyboardInterrupt) as exc:
        sys.exit(f'HOLD | {type(exc).__name__}: {exc}')
