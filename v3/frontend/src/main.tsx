import React, {lazy, Suspense, useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'
import {ValidationResults,type Validation} from './Validation'
import {Feedback} from './Feedback'
import {NetworkSettings,StructureReview,ScreenSettings,DataTable,MDSettings,MDResults,BatchDockSettings,BatchDockResults,type Structure,type Settings,type MDSummary,type BatchDockSummary} from './PhaseTwo'
import {LiteratureCentre,EvidenceCentre,SystemCentre} from './Centers'
import {OutputsCentre} from './OutputsCentre'
import {WorkflowCanvas} from './Workflow'

import type {DockingData,GraphData} from './ScienceViews'
const GraphView=lazy(()=>import('./ScienceViews').then(m=>({default:m.GraphView})))
const DockingView=lazy(()=>import('./ScienceViews').then(m=>({default:m.DockingView})))
type Hypothesis = {statement:string, supporting:string[], contradicting:string[], status:string}
type Plan = {route:string, rationale:string, hypotheses?:Hypothesis[], discrimination?:string}
type Task = {id:string,status:string,message:string,review:{reviewer:string}}
type Item = {id:string,question:string,created:string}
type Project = Item & {proposal:{plan:Plan,model:string|null,review_issue?:string},tasks:Task[]}
type Result = {graph:GraphData|null,docking:DockingData|null,ranking:Record<string,unknown>[],terms:Record<string,unknown>[],literature:Record<string,unknown>[]|null,screen:{flow:Record<string,unknown>[],shortlist:Record<string,unknown>[],predictions:Record<string,unknown>[]}|null,summary:{poses?:Record<string,unknown>[];route?:string;shortlist_diversity?:Record<string,unknown>} & Partial<Validation>,report:string,reference:{descriptors:Record<string,number>}|null,
  sources:Record<string,{url:string,sha256:string}>,handoff:{question:string,review_items:string[]}|null}
const names:Record<string,string>={herb_disease:'甘草 · 2 型糖尿病',target:'人类 EGFR · 参考分子',egfr_rf:'EGFR · 骨架留出建模',egfr_external:'EGFR · 独立测定核验',network:'甘草 · PPI 与富集',redock:'DAPK1 · 参考重对接',screen:'EGFR · 候选分子批量筛选',literature:'文献检索 · Europe PMC',omics:'组学 · 表达矩阵分析',md:'分子动力学 · 短轨迹',docking_batch:'批量对接 · 自定义受体与配体库',gnn:'EGFR · 图神经网络建模',generate:'分子生成 · SMILES 语言模型',unsupported:'超出当前路线'}
const statuses:Record<string,string>={queued:'排队中',running:'运行中',cancelled:'已取消',failed:'失败',complete:'已完成'}
const examples=['甘草与 2 型糖尿病的关联靶点是否包含 EGFR？请核查参考分子的记录。','核查人类 EGFR 靶点的 CHEMBL50 参考结构和 IC50 记录。','研究甘草与 2 型糖尿病交集基因的 STRING 网络和 GO、KEGG 富集。','核查人类 DAPK1 的 5AUW 槲皮素共晶口袋并执行参考重对接。','用独立 EGFR 测定核验冻结模型的分类、校准和适用域。','用仓库内真实 ChEMBL 候选库批量筛选 EGFR 候选分子，并按骨架配额排序。','检索 EGFR 抑制剂耐药机制的已发表文献，并核对每条引用的 PMID。','分析上传的表达矩阵，找出差异表达基因并与靶点集合交叉。','对上传的受体与配体跑一段可复现的短程分子动力学并报告可观测量。']
async function api<T>(path:string, data?:unknown):Promise<T>{
  const r=await fetch('/api'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-YCG-Action':'local'},body:JSON.stringify(data)})
  const body=await r.json()
  if(!r.ok) throw new Error(typeof body.detail==='string'?body.detail:JSON.stringify(body.detail))
  return body as T
}
function App(){
  const [items,itemsSet]=useState<Item[]>([]),[project,setProject]=useState<Project|null>(null)
  const [question,setQuestion]=useState(''),[manual,setManual]=useState(false)
  const [plan,setPlan]=useState<Plan>({route:'herb_disease',rationale:'',hypotheses:[],discrimination:''}),[reviewer,setReviewer]=useState('')
  const [routes,setRoutes]=useState<Record<string,string[]>>({}),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [result,setResult]=useState<Result|null>(null),[selected,setSelected]=useState<string|null>(null)
  const [score,setScore]=useState(700),[background,setBackground]=useState('library')
  const [structure,setStructure]=useState<Structure|null>(null),[confirmed,setConfirmed]=useState(false)
  const [maxScreen,setMaxScreen]=useState(2000),[topK,setTopK]=useState(50),[ro5Only,setRo5Only]=useState(true),[ranking,setRanking]=useState('score'),[searchTerm,setSearchTerm]=useState(''),[pageSize,setPageSize]=useState(25)
  function resetSettings(){setScore(700);setBackground('library');setStructure(null);setConfirmed(false);
    setMaxScreen(2000);setTopK(50);setRo5Only(true);setRanking('score');setSearchTerm('');setPageSize(25);
    mdPsSet(0.1);mdSeedSet(20260414);mdReceptorSet(null);mdLigandSet(null);setEngine('vina');setPlip(false);
    setDockReceptor(null);setDockLigands(null);setDockCenter([0,0,0]);setDockSize([20,20,20]);setDockSeed(42);setDockChain('')}
  const [mdPs,mdPsSet]=useState(0.1),[mdSeed,mdSeedSet]=useState(20260414),[mdReceptor,mdReceptorSet]=useState<string|null>(null),[mdLigand,mdLigandSet]=useState<string|null>(null)
  const [engine,setEngine]=useState('vina'),[plip,setPlip]=useState(false)
  const [dockReceptor,setDockReceptor]=useState<string|null>(null),[dockLigands,setDockLigands]=useState<string|null>(null)
  const [dockCenter,setDockCenter]=useState<number[]>([0,0,0]),[dockSize,setDockSize]=useState<number[]>([20,20,20]),[dockSeed,setDockSeed]=useState(42),[dockChain,setDockChain]=useState('')
  const [dark,setDark]=useState(false)
  const [center,setCenter]=useState<'study'|'workflow'|'literature'|'outputs'|'evidence'|'system'>('study')
  async function guarded(action:()=>Promise<void>){setBusy(true);setError('');try{await action()}catch(e){setError(String((e as Error).message))}finally{setBusy(false)}}
  function toBase64(bytes:Uint8Array):string{let out='';const chunk=0x8000;for(let i=0;i<bytes.length;i+=chunk){out+=String.fromCharCode(...bytes.subarray(i,i+chunk))}return btoa(out)}
  function uploadMd(kind:'receptor'|'ligand',file:File){return guarded(async()=>{
    const b64=toBase64(new Uint8Array(await file.arrayBuffer()))
    const body=await api<{sha256:string,kind:string}>(path+'/md-files',{kind,source:file.name,content_base64:b64})
    if(kind==='receptor')mdReceptorSet(body.sha256);else mdLigandSet(body.sha256)
  })}
  function uploadDock(kind:'receptor'|'ligands',file:File){return guarded(async()=>{
    const b64=toBase64(new Uint8Array(await file.arrayBuffer()))
    const fmt=/\.sdf$/i.test(file.name)?'sdf':'smiles'
    const body=await api<{sha256:string,kind:string}>(path+'/docking-files',{kind,format:fmt,source:file.name,content_base64:b64})
    if(kind==='receptor')setDockReceptor(body.sha256);else setDockLigands(body.sha256)
  })}
  function open(p:Project){resetSettings();setProject(p);setPlan(p.proposal.plan);setResult(null);setSelected(null);setReviewer('')}
  function fresh(){resetSettings();setProject(null);setResult(null);setQuestion('');setPlan({route:'herb_disease',rationale:'',hypotheses:[],discrimination:''});setError('')}
  useEffect(()=>{void guarded(async()=>{const [p,r]=await Promise.all([api<Item[]>('/projects'),api<Record<string,string[]>>('/routes')]);itemsSet(p);setRoutes(r)})},[])
  const id=project?.id, active=project?.tasks.some(t=>['queued','running'].includes(t.status))
  useEffect(()=>{if(!id||!active)return
    let alive=true;const h=setInterval(async()=>{try{const p=await api<Project>('/projects/'+id);if(alive)setProject(p)}catch(e){if(alive)setError(String(e))}},1600)
    return ()=>{alive=false;clearInterval(h)}
  },[id,active])
  const path='/projects/'+id
  const routeSelect=<select aria-label="研究路线" value={plan.route} onChange={e=>{resetSettings();setPlan({...plan,route:e.target.value})}}>{Object.entries(names).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select>
  return <div className={dark?'studio dark':'studio'}><aside><div className="brand"><span>药尘光</span><small>YCG Research Studio</small></div>
    <button onClick={fresh} disabled={busy}>＋ 新建研究</button><h3>科研项目</h3><nav>{items.map(p=><button disabled={busy} key={p.id} aria-current={id===p.id} onClick={()=>guarded(async()=>open(await api<Project>('/projects/'+p.id)))}>{p.question}</button>)}</nav>
    <h3>功能中心</h3>
    <nav>{([['study','科研工作台'],['workflow','科研编排'],['literature','文献中心'],['outputs','论文与成果'],['evidence','证据中心'],['system','系统管理']] as const).map(([key,label])=>
      <button key={key} aria-current={center===key} onClick={()=>setCenter(key)}>{label}</button>)}</nav>
    <button className="theme" onClick={()=>setDark(!dark)}>{dark?'浅色界面':'深色界面'}</button></aside><main>
    <header><div><small>药尘光 V3.0</small><h1>{project?'项目工作台':'新建研究'}</h1></div><span className="tag">本地工作区</span></header>
    {error&&<p role="alert" className="error">{error}</p>}
    {center==='literature'?<LiteratureCentre api={api}/>:center==='outputs'?<OutputsCentre api={api}/>:center==='evidence'?<EvidenceCentre api={api}/>:center==='system'?<SystemCentre api={api}/>:center==='workflow'?<WorkflowCanvas routes={routes} route={plan.route} names={names} status={project?.tasks[0]?.status||''} statusLabel={statuses[project?.tasks[0]?.status||'']||'未执行'} hasTask={Boolean(project?.tasks.length)}/>: <>
    {!project?<section><h2>科学问题</h2><textarea aria-label="科学问题" maxLength={1000} rows={3} value={question} onChange={e=>setQuestion(e.target.value)} placeholder="输入研究问题，或选择下方已有真实数据的案例"/>
    <div className="actions">{examples.map((s,i)=><button key={s} onClick={()=>{setQuestion(s);setPlan({route:['herb_disease','target','network','redock','egfr_external','screen','literature','omics','md'][i],rationale:s})}}>{['甘草与糖尿病案例','EGFR 参考物案例','PPI 与富集案例','DAPK1 重对接案例','EGFR 独立核验案例','EGFR 批量筛选案例','文献检索案例','组学分析案例','分子动力学案例'][i]}</button>)}</div>
    <label>计划来源<select value={manual?'manual':'llm'} onChange={e=>setManual(e.target.value==='manual')}><option value="llm">科研助手 · 工具调用</option><option value="manual">研究者手动拟定</option></select></label>
    {manual&&<><label>研究路线{routeSelect}</label><label>选择理由<input value={plan.rationale} onChange={e=>setPlan({...plan,rationale:e.target.value})}/></label></>}
    <button className="primary" disabled={busy||question.trim().length<4||(manual&&!plan.rationale.trim())} onClick={()=>guarded(async()=>{
      const p=await api<Project>('/projects',{question,method:manual?'manual':'llm',manual_plan:manual?plan:null});itemsSet(await api<Item[]>('/projects'));open(p)
    })}>{busy?'正在处理…':'创建待审核计划'}</button></section>:<>
    <section><small>研究问题</small><h2>{project.question}</h2><p className="muted">计划来源　{project.proposal.model||'研究者手动拟定'}</p>
      {project.proposal.review_issue&&<p className="error">初始计划审核提示　{project.proposal.review_issue}</p>}
      <label>审核研究路线{routeSelect}</label><ol>{(routes[plan.route]||[]).map(s=><li key={s}>{s}</li>)}</ol>
      <label>路线理由与审核意见<textarea rows={2} value={plan.rationale} maxLength={600} onChange={e=>setPlan({...plan,rationale:e.target.value})}/></label>
      {plan.hypotheses&&plan.hypotheses.length>0&&<><h3>竞争假设</h3><ol>{plan.hypotheses.map((h,i)=><li key={i}><b>{h.statement}</b><small>状态 {h.status}　支持 {h.supporting.join("、")||"无"}　反对 {h.contradicting.join("、")||"无"}</small></li>)}</ol></>}
      <label>本路线如何区分这些假设<textarea rows={2} value={plan.discrimination||''} maxLength={600} onChange={e=>setPlan({...plan,discrimination:e.target.value})}/></label>
      {plan.route==='network'&&<NetworkSettings score={score} background={background} onScore={setScore} onBackground={setBackground}/>}
      {plan.route==='redock'&&<StructureReview info={structure} confirmed={confirmed} onConfirm={setConfirmed} busy={busy} load={()=>guarded(async()=>{setConfirmed(false);setStructure(null);setStructure(await api<Structure>(path+'/structures',{}))})}/>}
      {plan.route==='redock'&&<fieldset><legend>对接引擎与相互作用</legend>
        <label>引擎<select aria-label="对接引擎" value={engine} onChange={e=>setEngine(e.target.value)}>
          <option value="vina">AutoDock Vina</option>
          <option value="smina">Smina（自定义打分项，数值尺度不同）</option>
        </select></label>
        <label><input type="checkbox" checked={plip} onChange={e=>setPlip(e.target.checked)}/> 用 PLIP 分析共晶配体的相互作用（作对照）</label>
        <p><small>服务器未安装所选引擎时任务会明确失败，不会换用其他引擎冒充；PLIP 缺失时记录「未做」并保留姿势与分数。</small></p>
      </fieldset>}
      {plan.route==='literature'&&<fieldset><legend>文献检索参数</legend>
        <label>检索词（留空则用科学问题）<input value={searchTerm} maxLength={500} onChange={e=>setSearchTerm(e.target.value)}/></label>
        <label>检索条数（1–50）<input type="number" min={1} max={50} value={pageSize} onChange={e=>setPageSize(Number(e.target.value))}/></label>
        <p><small>只取 Europe PMC 题录与摘要；平台不获取全文，也不判断研究空白。</small></p>
      </fieldset>}
      {plan.route==='screen'&&<ScreenSettings maxScreen={maxScreen} topK={topK} ro5Only={ro5Only} ranking={ranking} onMaxScreen={setMaxScreen} onTopK={setTopK} onRo5Only={setRo5Only} onRanking={setRanking}/>}
      {plan.route==='docking_batch'&&<BatchDockSettings center={dockCenter} size={dockSize} seed={dockSeed} chain={dockChain} engine={engine} receptor={dockReceptor} ligands={dockLigands} onCenter={setDockCenter} onSize={setDockSize} onSeed={setDockSeed} onChain={setDockChain} onEngine={setEngine} onUpload={(k,f)=>void uploadDock(k,f)} busy={busy}/>}
      {plan.route==='md'&&<MDSettings ps={mdPs} seed={mdSeed} receptor={mdReceptor} ligand={mdLigand} onPs={mdPsSet} onSeed={mdSeedSet} onUpload={(k,f)=>void uploadMd(k,f)} busy={busy}/>}
      <label>审核人<input value={reviewer} onChange={e=>setReviewer(e.target.value)} maxLength={100}/></label>
      <button className="primary" disabled={busy||active||!reviewer.trim()||!plan.rationale.trim()||plan.route==='unsupported'||(plan.route==='redock'&&(!confirmed||!structure))||(plan.route==='network'&&(!Number.isInteger(score)||score<150||score>1000)||(plan.route==='literature'&&(!Number.isInteger(pageSize)||pageSize<1||pageSize>50))||(plan.route==='screen'&&(!Number.isInteger(maxScreen)||maxScreen<100||maxScreen>10000||!Number.isInteger(topK)||topK<10||topK>200))||(plan.route==='md'&&(!mdReceptor||!mdLigand||!Number.isFinite(mdPs)||mdPs<=0||mdPs>100||!Number.isInteger(mdSeed)||mdSeed<0))||(plan.route==='docking_batch'&&(!dockReceptor||!dockLigands||dockCenter.some(v=>!Number.isFinite(v))||dockSize.some(v=>!Number.isFinite(v)||v<=0||v>40)||!Number.isInteger(dockSeed)||dockSeed<0)))} onClick={()=>guarded(async()=>{
        const options:Settings=plan.route==='network'?{ppi_min:score,background}:plan.route==='redock'?{structure_snapshot:structure!.snapshot,engine,plip}:plan.route==='screen'?{max_screen:maxScreen,top_k:topK,ro5_only:ro5Only,ranking}:plan.route==='literature'?(searchTerm.trim()?{search_term:searchTerm.trim(),page_size:pageSize}:{page_size:pageSize}):plan.route==='md'?{ps:mdPs,seed:mdSeed}:plan.route==='docking_batch'?{center:dockCenter,size:dockSize,seed:dockSeed,engine,...(dockChain.trim()?{chain:dockChain.trim()}:{})}:{};
        await api(path+'/approve',{plan,reviewer,options});setProject(await api<Project>(path))
      })}>审核通过并运行</button></section>
    {project.tasks.length>0&&<section><h2>计算任务</h2>{project.tasks.map(t=><div className="task" key={t.id}><div><strong>{statuses[t.status]}</strong>　{t.message}<small>{t.id} · {t.review.reviewer}</small></div>
      {['running','queued'].includes(t.status)&&<button disabled={busy} onClick={()=>guarded(async()=>{await api(path+'/tasks/'+t.id+'/cancel',{});setProject(await api<Project>(path))})}>取消</button>}
      {t.status==='complete'&&<div className="actions"><button disabled={busy} onClick={()=>guarded(async()=>{setResult(await api<Result>(path+'/tasks/'+t.id+'/result'));setSelected(t.id)})}>查看结果</button><a href={'/api'+path+'/tasks/'+t.id+'/archive'}>下载科研包</a></div>}</div>)}</section>}
    {result&&<section><small>实验结果 · {selected?.slice(0,8)}</small><h2>证据与复算</h2><p className="report">{result.report.split('\n').slice(2).join('\n')}</p>
      {result.summary.route==='egfr_external'&&<ValidationResults summary={result.summary as Validation}/>}
      {result.summary.route==='md'&&<MDResults summary={result.summary as MDSummary}/>}
      {result.summary.route==='docking_batch'&&<BatchDockResults summary={result.summary as BatchDockSummary}/>}
      <Suspense fallback={<p>正在载入科研视图…</p>}>{result.graph&&<GraphView graph={result.graph}/>}
      {result.docking&&<DockingView structures={result.docking}/>}</Suspense>
      <DataTable title="节点中心性 · 前 10 项" rows={result.ranking} columns={[['gene','基因'],['degree','度'],['mean_rank','平均名次']]}/>
      <DataTable title="GO / KEGG · 每库前 10 项" rows={result.terms} columns={[['collection','数据库'],['label','条目'],['k','命中基因数'],['q_value','BH q']]}/>
      <DataTable title="重对接姿势" rows={result.summary.poses||[]} columns={[['mode','模式'],['vina_kcal_mol','Vina（kcal/mol）'],['crystal_rmsd_A','晶体 RMSD（Å）']]}/>
      {result.reference&&<><h3>参考分子描述符</h3><div className="metrics">{Object.entries(result.reference.descriptors).map(([k,v])=><div key={k}><small>{k}</small><b>{Number(v.toPrecision(6))}</b></div>)}</div></>}
      {result.literature&&<DataTable title="检索到的文献（前 20）" rows={result.literature.slice(0,20)} columns={[["index","#"],["claim_type","声明类型"],["title","标题"],["pmid","PMID"],["doi","DOI"],["year","年份"]]}/>}
      {result.screen&&<><h3>筛选流程</h3><DataTable title="筛选漏斗" rows={result.screen.flow} columns={[["stage","阶段"],["n","数量"]]}/>
      {result.summary.shortlist_diversity&&<p><small>候选清单多样性：唯一骨架 {String(result.summary.shortlist_diversity.unique_murcko_scaffold)} 个 · 单骨架最大占比 {String(result.summary.shortlist_diversity.max_single_scaffold_share)} · 排序 {String(result.summary.shortlist_diversity.ranking)}</small></p>}
      <DataTable title="候选清单（前 20）" rows={result.screen.shortlist.slice(0,20)} columns={[["rank","名次"],["smiles","结构"],["score","分数"],["in_domain","适用域"],["ro5_pass","Lipinski"],["alerts","结构警报"]]}/></>}
      {(result.summary as Record<string,any>).model_explanations&&((result.summary as Record<string,any>).model_explanations.molecules||[]).length>0&&<><h3>模型归因（SHAP）</h3>
        <p><small>{String((result.summary as Record<string,any>).model_explanations.method)}　背景 {String((result.summary as Record<string,any>).model_explanations.library?.background_n)} 个训练分子　加性残差 {String((result.summary as Record<string,any>).model_explanations.max_additivity_residual)}</small></p>
        {((result.summary as Record<string,any>).model_explanations.molecules||[]).map((m:Record<string,any>)=><div key={m.id}><b>{m.id}</b>　分数 {Number(m.score).toFixed(3)}　基线 {Number(m.base_value).toFixed(3)}
          <DataTable title={String(m.id)} rows={(m.top||[]) as Record<string,unknown>[]} columns={[["feature","特征"],["value","取值"],["shap","SHAP"]]}/>
        </div>)}
        <p><small>{String((result.summary as Record<string,any>).model_explanations.note)}</small></p></>}
      {(result.summary as Record<string,any>).model_uncertainty&&((result.summary as Record<string,any>).model_uncertainty.available!==false)&&<><h3>森林内分歧</h3>
        <p><small>{String((result.summary as Record<string,any>).model_uncertainty.n_trees)} 棵树　实测 {String((result.summary as Record<string,any>).model_uncertainty.n_measured)} 个候选　最大分歧 {String((result.summary as Record<string,any>).model_uncertainty.highest_spread_std)}（阈值 {String((result.summary as Record<string,any>).model_uncertainty.flag_threshold_std)}，超出 {String((result.summary as Record<string,any>).model_uncertainty.n_flagged)} 个）</small></p>
        <p><small>{String((result.summary as Record<string,any>).model_uncertainty.note)}</small></p></>}
      {result.handoff&&<><h3>待审核的实验问题</h3><p>{result.handoff.question}</p><ul>{result.handoff.review_items.map(s=><li key={s}>{s}</li>)}</ul></>}
      <details><summary>来源与 SHA-256（{Object.keys(result.sources).length}）</summary>{Object.entries(result.sources).map(([n,s])=><p key={n}><b>{n}</b><small>{s.url}</small><code>{s.sha256}</code></p>)}</details></section>}
    {result&&selected&&<Feedback key={project.id+'/'+selected} path={path+'/tasks/'+selected+'/feedback'} api={api}/>}
    </>}</>}</main></div>
}
createRoot(document.getElementById('root')!).render(<App/>)
