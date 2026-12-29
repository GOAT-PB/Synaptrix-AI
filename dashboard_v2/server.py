"""Run with python frontend/server.py from Synaptrix-AI."""
import os, sys, threading, subprocess, json, re, hashlib, getpass
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
import deployment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0,str(ROOT))
app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
lock = threading.Lock()
job = dict(status='Idle', lines=[], task='', refs=[])
origin='http://127.0.0.1:8765'

@app.middleware('http')
async def local(request:Request, call_next):
    h=request.headers
    if h.get('host')!='127.0.0.1:8765' or h.get('origin',origin)!=origin or (
            request.method=='POST' and (h.get('origin')!=origin or h.get('x-synaptrix')!='local')):
        return PlainTextResponse('Local dashboard only',403)
    res=await call_next(request)
    res.headers.update({'Cache-Control':'no-store','X-Frame-Options':'DENY',
                        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'"})
    return res

def sha(b):
    return hashlib.sha256(b).hexdigest()

def read(p):
    if p.resolve()!=p or p.stat().st_size>2000000:
        raise ValueError('Unexpected path or size')
    return p.read_bytes()

def summary(p,detail=False):
    row=dict(id=p.name,status='Hold',base=None,passed=None)
    try:
        raw=read(p)
        r=json.loads(raw)
        name=r['patch']
        if not re.fullmatch(r'BUG-001-[\w.-]+\.patch',name):
            raise ValueError()
        content=read(ROOT/'patches'/name)
        if sha(content)!=r['sha256']:
            raise ValueError()
        row.update(patch=name,hash=sha(content),reportHash=sha(raw),mode=str(r.get('mode','Unknown')),
                   base=r.get('baseline_passed'),passed=r.get('passed'),matches=r.get('matches'))
        if detail:
            row.update(diff=content.decode(),report=r)
        if r['status']=='READY FOR HUMAN REVIEW' and row['base']==42 and row['passed']==51 and r.get('failed_tests')==[]:
            a=ROOT/'approvals'/p.name
            if a.exists():
                d=json.loads(read(a))
                if (d['report_sha256']!=sha(raw) or d['sha256']!=sha(content) or
                    d['report']!=p.name or d['patch']!=name or d['decision'] not in ('APPROVED','REJECTED')):
                    raise ValueError()
                row.update(status=d['decision'].title(),decision=d)
            else:
                row['status']='Pending'
    except (ValueError,KeyError,TypeError,AttributeError,OSError):
        row['error']='Missing, incomplete or mismatched review data.'
    return row

def reports():
    return sorted((ROOT/'reviews').glob('BUG-001-*.json'),key=lambda p:(p.stat().st_mtime_ns,p.name),reverse=True)

@app.get('/api/state')
def state():
    with lock:
        current={**job,'lines':job['lines'][:],'refs':job['refs'][:]}
    files=reports()
    return dict(job=current,deployment=deployment.state(),rows=[summary(p,i==0) for i,p in enumerate(files)],
                installed=[p for p in ['orchestrator','approval_agent','synaptrix_mcp','llm','planner_agent','explorer_agent','testing_agent','coding_agent','debugging_agent','review_agent'] if (ROOT/(p+'.py')).is_file()])

@app.get('/api/report/{name}')
def detail(name:str):
    for p in reports():
        if p.name==name:
            return summary(p,True)
    raise HTTPException(404,'Report unavailable')

def worker(task,offline,operation=None):
    try:
        args=[sys.executable,'-u','orchestrator.py']+(['--offline'] if offline else [])+['--',task]
        if operation:
            args=[sys.executable,"-u",str(HERE/"deployment.py"),*operation]
        with subprocess.Popen(args,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,env={**os.environ,'PYTHONIOENCODING':'utf-8'},
                text=True,encoding='utf-8',errors='replace') as proc:
            for line in proc.stdout:
                with lock:
                    job['lines'].append(line.rstrip()[:2000])
                    del job['lines'][:-500]
                    if re.match(r'^\[\d+\].*\.pdf\s*\|',line,re.I):
                        job['refs'].append(line.strip())
        status='Finished' if proc.returncode==0 else 'Hold'
    except OSError as exc:
        with lock:
            job['lines'].append(str(exc))
        status='Hold'
    with lock:
        job['status']=status

@app.post('/api/run')
def run(payload:dict):
    task=str(payload.get('task','')).strip()
    if not task or len(task)>500 or not re.search(r'\bBUG-001\b',task,re.I) or '\x00' in task:
        raise HTTPException(400,'Include BUG-001 in the task (500 characters max).')
    if not (ROOT/'orchestrator.py').is_file():
        raise HTTPException(409,'Place frontend beside orchestrator.py')
    with lock:
        if job['status']=='Running':
            raise HTTPException(409,'Workflow already running')
        job.update(status='Running',lines=[],refs=[],task=task)
        threading.Thread(target=worker,args=(task,payload.get('offline') is True),daemon=True).start()
    return {'started':True}

@app.post('/api/decision')
def decide(payload:dict):
    action=payload.get('action')
    if action not in ('APPROVED','REJECTED') or payload.get('viewed') is not True:
        raise HTTPException(400,'Review the patch first')
    with lock:
        if job['status']=='Running':
            raise HTTPException(409,'Wait for the current run')
        try:
            import approval_agent as a
            snap=a.load_review()
            report,patch,raw,content,digest=snap
            if (report.name,sha(raw),digest)!=(payload.get('id'),payload.get('reportHash'),payload.get('hash')):
                raise ValueError('Review changed')
            log=ROOT/'approvals'
            log.mkdir(exist_ok=True)
            if log.resolve()!=log or a.load_review()!=snap:
                raise ValueError('Review changed')
            record=dict(issue='BUG-001',decision=action,reviewer=getpass.getuser(),note=str(payload.get('note',''))[:1000],
                        patch=patch.name,sha256=digest,report=report.name,report_sha256=sha(raw),
                        timestamp_utc=datetime.now(timezone.utc).isoformat(),applied=False)
            with (log/report.name).open('x',encoding='utf8') as f:
                json.dump(record,f,indent=2)
        except (ImportError,AttributeError,OSError,ValueError) as e:
            raise HTTPException(409,'Decision blocked. Check approval_agent.py and latest review. '+str(e))
    return {'saved':True}

@app.post('/api/deploy')
def deploy(payload:dict):
    action=payload.get('action')
    if action not in ('APPLY','RESTORE') or payload.get('confirmation')!=action:
        raise HTTPException(400,'Exact confirmation required')
    with lock:
        if job['status']=='Running':
            raise HTTPException(409,'Another task is running')
        d=deployment.state()
        if d.get('action')!=action or not d.get('token') or d['token']!=payload.get('token'):
            raise HTTPException(409,'Review, source or backup changed. Check current status.')
        job.update(status='Running',lines=[],refs=[],task=action+' | '+d['patch'])
        threading.Thread(target=worker,args=('',False,(action,d['token'])),daemon=True).start()
    return {'started':True}

app.mount('/',StaticFiles(directory=HERE/'dist',html=True))
if __name__=='__main__':
    print('Open '+origin)
    uvicorn.run(app,host='127.0.0.1',port=8765,access_log=False)
