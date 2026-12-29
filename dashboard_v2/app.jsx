import React,{useState as state,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {Network,LayoutDashboard,Terminal,Workflow,BookOpen,ListChecks,Files,ShieldCheck,History,Settings,Play,Sparkles,FolderGit2,Search,ArrowRight} from 'lucide-react'
const tabs=['Overview','AI Workspace','Agent Monitor','Knowledge Base','Test Results','Code Review','Approvals','Execution History','Settings']
const icons=[LayoutDashboard,Terminal,Workflow,BookOpen,ListChecks,Files,ShieldCheck,History,Settings]
const agents=['Planner','Explorer','Testing','Coding','Debugging','Review']
const go=i=>location.hash=encodeURIComponent(tabs[i])
const page=()=>Math.max(0,tabs.indexOf(decodeURIComponent(location.hash.slice(1))))
async function api(path,data){
 const r=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json','X-Synaptrix':'local'},body:JSON.stringify(data)}:{})
 if(!r.ok)throw Error((await r.json()).detail||'Request failed')
 return r.json()
}
function Deployment({d,busy,online,refresh,job}){
 const [confirm,C]=state(''),[word,W]=state(''),[error,E]=state(''),[pending,B]=state(false)
 const active=confirm&&confirm===d.token
 const restore=d.action==='RESTORE'
 async function submit(){
   B(true)
   try{
     await api('deploy',{token:confirm,action:d.action,confirmation:word})
     C('');W('');E('');await refresh()
   }catch(e){E(e.message)}finally{B(false)}
 }
 return <section className="deploy">
 <h3>Patch deployment <em className={d.status==='Applied'?'Approved':'Pending'}>{d.status}</em></h3>
 <p>{d.message}</p>
 {d.patch&&<><code>{d.patch}</code><p>Target · {d.target}</p></>}
 {d.backup&&<p>Latest backup · deployments/{d.backup}</p>}
 <div className="actions">{['APPLY','RESTORE'].map(a=><button key={a} className={a==='APPLY'?'primary':'del'} disabled={pending||busy||!online||d.action!==a||!!active} onClick={()=>{C(d.token);W('');E('')}}>{a==='APPLY'?'Apply Patch':'Rollback'}</button>)}</div>
 {active&&<div className="confirm"><h3>{restore?'Restore original files?':'Update BugLab source?'}</h3>
 <p>Stop the BugLab server and save your edits first. Keep Synaptrix running.</p>
 {d.files.map(n=><div key={n}><code>{n}</code></div>)}
 <label>Type {d.action} to confirm <input aria-label="Confirmation" value={word} onChange={e=>W(e.target.value)}/></label>
 <div className="actions"><button onClick={()=>C('')}>Cancel</button><button className={restore?'del':'primary'} disabled={word!==d.action||pending||busy||!online} onClick={submit}>Confirm {restore?'rollback':'application'}</button></div></div>}
 {error&&<p className="del">{error}</p>}
 {job.task?.match(/^(APPLY|RESTORE) \|/)&&<><h4>{job.task} · {job.status}</h4><pre>{job.lines.join('\n')||'Starting…'}</pre></>}
 {d.events?.length>0&&<details><summary>Backup audit trail</summary>{d.events.map((e,i)=><div className="line" key={i}>{e.event}<small>{new Date(e.time).toLocaleString()}</small></div>)}</details>}
 </section>
}

function App(){
 const [p,P]=state(page),[s,S]=state({rows:[],job:{lines:[],refs:[]},installed:[]}),[err,E]=state(''),[online,O]=state(false)
 const [task,T]=state('BUG-001: Fix email capitalization at login per REQ-AUTH-004'),[offline,F]=state(false),[q,Q]=state(''),[old,H]=state(null),[view,V]=state(''),[note,N]=state('')
 async function refresh(){try{S(await api('state'));O(true)}catch{O(false)}}
 useEffect(()=>{refresh();let id=setInterval(refresh,1800);onhashchange=()=>{P(page());E('')};return()=>clearInterval(id)},[])
 const j=s.job,r=s.rows[0]||{},busy=j.status==='Running',key=r.id+r.reportHash+r.hash
 async function start(){try{await api('run',{task,offline});E('');go(2);refresh()}catch(e){E(e.message)}}
 async function decide(action){
 if(!confirm('Record '+action+' for '+r.patch+'? No changes will be applied.'))return
 try{await api('decision',{action,id:r.id,reportHash:r.reportHash,hash:r.hash,note,viewed:view===key});N('');V('');E('');refresh()}catch(e){E(e.message)}}
 const run=<section className="run"><Sparkles/><input aria-label="Task" maxLength={500} value={task} onChange={e=>T(e.target.value)}/><select aria-label="Mode" value={+offline} onChange={e=>F(e.target.value==='1')}><option value="0">Qwen3</option><option value="1">Offline</option></select><button className="primary" disabled={!online||busy||s.deployment?.status==='Applied'} onClick={start}><Play/>{busy?'Running':'Run Workflow'}</button></section>
 const logs=<section><h3>Workflow log <em>{j.status}</em></h3><p>{j.task||'Only BUG-001 is supported. Runs use temporary copies.'}</p><pre className="logs">{j.lines.join('\n')||'Waiting for a dashboard run.'}</pre></section>
 const history=<section><h3>Review history <small>{s.rows.length} reports</small></h3>{s.rows.filter(x=>JSON.stringify([x.id,x.status,x.mode,x.patch]).toLowerCase().includes(q.toLowerCase())).slice(0,p===0?5:undefined).map(x=><button key={x.id} className="line" onClick={async()=>{try{H(await api('report/'+x.id));go(5)}catch(e){E(e.message)}}}><span>{x.id.replace('.json','')}<small>{x.mode}</small></span><span>{x.passed??'–'}/51</span><em className={x.status}>{x.status}</em><ArrowRight/></button>)}{!s.rows.length&&<p>Run BUG-001 to create a review, or check the reviews folder.</p>}</section>
 const activity=<section><h3>Agent modules <small>Local files</small></h3>{agents.map(a=><div key={a} className="line">{a} Agent <small>{s.installed.includes(a.toLowerCase()+'_agent')?'Installed':'Missing'}</small></div>)}</section>
 const before=j.lines.find(l=>l.startsWith('Before:'))
 const tests=<section><h3>Test analytics</h3>{[['Baseline',r.base,42],['Patched',r.passed,51]].map(([a,b,c])=><div key={a}><div className="line">{a}<em>{b??'–'}/{c}</em></div><progress value={b||0} max={c}/></div>)}<p>{before?'Dashboard run · '+before:'Initial regression counts appear during a dashboard run.'}</p></section>
 const health=<section><h3>System health</h3>{[['Local API',online?'Connected':'Unavailable'],['Orchestrator',s.installed.includes('orchestrator')?'Installed':'Missing'],['Review storage',s.rows.length+' reports'],['MCP module',s.installed.includes('synaptrix_mcp')?'Installed':'Missing']].map(([a,b])=><div key={a} className="line">{a}<small>{b}</small></div>)}</section>
 function review(x){return <section><h3>{x.patch||'No verified patch'} <em className={x.status}>{x.status}</em></h3><p>{x.error||x.id}</p><code>{x.hash}</code>{x.diff&&<pre>{x.diff.split('\n').map((l,i)=><div key={i} className={l.startsWith('+')?'add':l.startsWith('-')?'del':''}>{l||' '}</div>)}</pre>}{x.report&&<details><summary>Review report</summary><pre>{JSON.stringify(x.report,null,2)}</pre></details>}{x.decision&&<p>{x.decision.reviewer} · {x.decision.timestamp_utc} · {x.decision.note}</p>}</section>}
 const cards=[['AI Agents',agents.filter(a=>s.installed.includes(a.toLowerCase()+'_agent')).length,'Installed modules'],['Baseline Tests',(r.base??'–')+'/42','Saved review'],['Patched Tests',(r.passed??'–')+'/51','Temporary copy'],['Latest Patch',s.deployment?.status==='Applied'?'Applied':r.status||'None','See Approvals for details']]
 return <><aside><h2><Network/>Synaptrix AI</h2>{tabs.map((t,i)=>{const I=icons[i];return <button key={i} className={i===p?'active':''} onClick={()=>{H(null);Q('');go(i)}}><I/>{t}</button>})}<footer><em>{online?'● Local API connected':'○ Connecting'}</em><p>BUG-001 · Local workspace</p></footer></aside>
 <main><header><FolderGit2/>BugLab AI<label><Search/><input placeholder="Search reviews" value={q} onChange={e=>{Q(e.target.value);go(7)}}/></label><b>PB</b>Praveen Balaji K</header>
 <article><h1>{p===0?'Engineering Overview':tabs[p]}</h1><p>BugLab AI &nbsp; / &nbsp; BUG-001 &nbsp; · &nbsp; Email capitalization &nbsp; · &nbsp; REQ-AUTH-004</p>
 {err&&<p className="del">{err}</p>}{!online&&<p>Waiting for local API. Displayed results may be stale.</p>}
 {p<2&&s.deployment?.status==='Applied'&&<p>BUG-001 is installed. Open Approvals to inspect deployment details.</p>}
 {p===0&&<>{run}<div className="cards">{cards.map(([title,value,sub],i)=><section key={title}><small>{title}</small><strong className={i===3?value:''}>{value}</strong><small>{sub}</small></section>)}</div><div className="grid">{history}{activity}{tests}{health}</div></>}
 {p===1&&<>{run}{logs}</>}
 {p===2&&<><div className="cards">{['Inspect','Test & repair','Review','MCP'].map((a,i)=><section key={a}><small>Stage 0{i+1}</small><h3>{a}</h3><em>{j.lines.some(l=>l.startsWith('['+(i+1)+'/4]'))?'Reached':'Waiting'}</em></section>)}</div>{logs}</>}
 {p===3&&<section><h3>Retrieved documents</h3><p>PDF citations from the most recent dashboard run. Offline runs skip retrieval.</p>{j.refs.length?j.refs.map((x,i)=><div className="line" key={i}>{x}</div>):'No citations captured yet.'}</section>}
 {p===4&&<>{tests}<section><h3>Latest saved report</h3><pre>{JSON.stringify(r.report||{},null,2)}</pre></section></>}
 {p===5&&<>{review(old||r)}<button onClick={()=>go(6)}>Review latest decision <ArrowRight/></button></>}
 {p===6&&<><Deployment d={s.deployment||{}} busy={busy} online={online} refresh={refresh} job={j}/>{review(r)}{r.status==='Pending'&&<section key={key}><p>Records a decision only. No patch is applied.</p><label><input type="checkbox" checked={view===key} onChange={e=>V(e.target.checked?key:'')}/> I reviewed this patch</label><textarea placeholder="Optional review note" maxLength={1000} value={note} onChange={e=>N(e.target.value)}/><div className="actions">{['APPROVED','REJECTED'].map((a,i)=><button key={a} className={i?'del':'primary'} disabled={!online||busy||view!==key} onClick={()=>decide(a)}>{i?'Reject':'Approve'}</button>)}</div></section>}</>}
 {p===7&&history}
 {p===8&&<>{health}<section><h3>Workflow preferences</h3><label><input type="checkbox" checked={offline} onChange={e=>F(e.target.checked)}/> Offline mode for this session</label><p>Qwen3 and embedding configuration remain in your Python project.</p></section></>}
 </article></main></>}
createRoot(document.getElementById('root')).render(<App/>)
