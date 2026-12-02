import React, {useEffect, useState} from 'react'

interface Meta {
  source: string; unit: string; endpoint: string; reference: string; comparison: string
  purpose: 'method_reference'|'project_experiment'; layout: 'paired_csv'|'r_sleep'|'long_csv'
  assay: 'cell_viability'|'enzyme_activity'|'qpcr'|'western_blot'|'elisa'|'binding'|'other'
}
interface Row {id: string; metadata: Meta; reviewed: boolean}
interface Result {mean_difference: number; ci95: number[]|null; n_pairs: number; rows: number; unit: string}
interface DoseFit {ec50:number; top:number; bottom:number; hill:number; r_squared:number}
interface Flagged {line:number; sample_id:string; condition:string; value:number; robust_z:number}
interface Comparison {a:string; b:string; difference:number; difference_ci95:number[]|null;
  p_value:number; q_value:number; hedges_g:number; hedges_g_ci95:number[]|null; significant_after_bh:boolean}
interface LongResult {n_rows:number; n_conditions:number; unit:string; comparisons:Comparison[];
  dose_response:Record<string,DoseFit>; outliers_flagged:Flagged[]; outliers_removed:number}
interface Evidence {metadata: Meta; preview: Result|LongResult|null; result: Result|LongResult|null;
  csv_sha256: string; review: {reviewer: string; interpretation: string}|null}
interface Props {path: string; api: <T>(path: string, data?: unknown)=>Promise<T>}
const empty: Meta = {source:'',endpoint:'',unit:'',reference:'',comparison:'',purpose:'project_experiment',layout:'paired_csv',assay:'other'}
const reference: Meta = {source:'R datasets::sleep · Cushny & Peebles (1905)', endpoint:'相对对照的睡眠时间增量',unit:'h',reference:'1',comparison:'2',purpose:'method_reference',layout:'r_sleep',assay:'other'}

export function Feedback({path,api}: Props) {
  const [rows,setRows]=useState<Row[]>([]), [meta,setMeta]=useState<Meta>(empty)
  const [file,setFile]=useState<File|null>(null), [id,setId]=useState(''), [doc,setDoc]=useState<Evidence|null>(null)
  const [reviewer,setReviewer]=useState(''), [note,setNote]=useState(''), [busy,setBusy]=useState(false), [error,setError]=useState('')
  useEffect(()=>{let alive=true; api<Row[]>(path).then(x=>{if(alive)setRows(x)}).catch(e=>{if(alive)setError(e.message)});return ()=>{alive=false}},[path,api])
  async function act(f:()=>Promise<void>){setBusy(true);setError('');try{await f()}catch(e){setError(String((e as Error).message))}finally{setBusy(false)}}
  async function open(token:string){const d=await api<Evidence>(path+'/'+token+'/evidence');setId(token);setDoc(d);setReviewer('');setNote('')}
  async function upload(blob:Blob,fields:Meta){
    if(blob.size>256*1024)throw Error('CSV 上限为 256 KiB')
    const bytes=new Uint8Array(await blob.arrayBuffer())
    const csv_base64=btoa(Array.from(bytes,x=>String.fromCharCode(x)).join(''))
    const saved=await api<{id:string}>(path,{...fields,csv_base64})
    setRows(await api<Row[]>(path));await open(saved.id)
  }
  const stats=doc?.result||doc?.preview
  const long=doc&&doc.metadata.layout==='long_csv'?(stats as LongResult|null):null
  const paired=doc&&doc.metadata.layout!=='long_csv'?(stats as Result|null):null
  return <section><h2>实验数据回流</h2><p>配对模式：每个独立样本均须有两个条件，系统先合并样本在同一条件下的技术重复，再计算条件间的均值差。长表模式：支持多组比较、剂量响应（4PL）、效应量与 BH 校正。</p>
    <details><summary>导入实验 CSV</summary>
      <p>配对模式表头 <code>sample_id,condition,replicate_id,value,unit</code>；长表模式表头 <code>sample_id,condition,dose,value,unit,replicate,batch</code></p>
      <form onSubmit={e=>{e.preventDefault();if(file)void act(()=>upload(file,meta))}}>
        {([['source','数据来源或实验记录号'],['endpoint','测量终点'],['unit','计量单位'],['reference','参照条件'],['comparison','比较条件']] as const).map(([k,label])=><label key={k}>{label}<input required maxLength={300} value={meta[k]} onChange={e=>setMeta({...meta,[k]:e.target.value})}/></label>)}
        <label>数据用途<select value={meta.purpose} onChange={e=>setMeta({...meta,purpose:e.target.value as Meta['purpose']})}><option value="project_experiment">与本项目关联的实验</option><option value="method_reference">独立方法核验</option></select></label>
        <label>文件格式<select value={meta.layout} onChange={e=>setMeta({...meta,layout:e.target.value as Meta['layout']})}><option value="paired_csv">配对两条件</option><option value="long_csv">长表多组（含剂量响应）</option><option value="r_sleep">R sleep 参考数据</option></select></label>
        <label>实验类型<select value={meta.assay} onChange={e=>setMeta({...meta,assay:e.target.value as Meta['assay']})}><option value="cell_viability">细胞活性</option><option value="enzyme_activity">酶活性</option><option value="qpcr">qPCR</option><option value="western_blot">Western Blot 定量</option><option value="elisa">ELISA</option><option value="binding">蛋白-配体结合</option><option value="other">其他</option></select></label>
        <label>测量文件<input required type="file" accept=".csv,text/csv" onChange={e=>setFile(e.target.files?.[0]||null)}/></label>
        <button disabled={busy||!file}>保存并预览</button>
      </form></details>
    <button disabled={busy} onClick={()=>act(async()=>{const r=await fetch('/api/feedback-examples/sleep.csv');if(!r.ok)throw Error('参考数据读取失败');await upload(await r.blob(),reference)})}>载入公开配对参考案例</button>
    {error&&<p role="alert">{error}</p>}
    {rows.map(r=><p key={r.id}><button disabled={busy} onClick={()=>act(()=>open(r.id))}>{r.metadata.endpoint} · {r.reviewed?'已审核':'待审核'} · {r.id.slice(0,8)}</button></p>)}
    {doc&&paired&&<div><h3>{doc.metadata.endpoint}</h3><p>{doc.metadata.source} · {doc.metadata.purpose==='method_reference'?'方法核验':'项目关联实验'} · {paired.rows} 行，{paired.n_pairs} 个独立配对</p>
      <p>{doc.metadata.comparison} 减 {doc.metadata.reference} 的均值差为 {Number(paired.mean_difference.toPrecision(5))} {paired.unit}。{paired.ci95?'95% 置信区间 '+paired.ci95.map(x=>Number(x.toPrecision(5))).join(' 至 ')+' '+paired.unit:'配对差值无变异，区间未估计'}。</p>
      <details><summary>查看原始 CSV 摘要</summary><code>{doc.csv_sha256}</code></details>
      {doc.review?<><p>审核人　{doc.review.reviewer}</p><p>{doc.review.interpretation}</p>
        <a download={'feedback-'+id+'.json'} href={'/api'+path+'/'+id+'/evidence'}>下载复算记录</a></>:<><label>审核人<input maxLength={300} value={reviewer} onChange={e=>setReviewer(e.target.value)}/></label>
        <label>审核意见与适用范围<textarea maxLength={300} value={note} onChange={e=>setNote(e.target.value)}/></label>
        <button disabled={busy||!reviewer.trim()||!note.trim()} onClick={()=>act(async()=>{await api(path+'/'+id+'/review',{reviewer,interpretation:note});await open(id);setRows(await api<Row[]>(path))})}>确认并保存审核意见</button></>}
    </div>}
    {doc&&long&&<div><h3>{doc.metadata.endpoint}</h3><p>{doc.metadata.source} · {doc.metadata.assay} · {long.n_rows} 行，{long.n_conditions} 个条件，{long.comparisons.length} 组比较</p>
      {long.comparisons.map((c,i)=><div key={i}><b>{c.b} 减 {c.a}</b>：差值 {Number(c.difference.toPrecision(5))} {long.unit}；{c.difference_ci95?'95% 区间 '+c.difference_ci95.map(x=>Number(x.toPrecision(5))).join(' 至 '):'区间未估计'}；p={Number(c.p_value.toPrecision(4))}，BH q={Number(c.q_value.toPrecision(4))}{c.significant_after_bh?'（经 BH 校正后显著）':''}；Hedges g={Number(c.hedges_g.toPrecision(4))}{c.hedges_g_ci95?'，95% 区间 '+c.hedges_g_ci95.map(x=>Number(x.toPrecision(4))).join(' 至 '):''}</div>)}
      {Object.keys(long.dose_response).length>0&&<><h4>剂量响应（4PL）</h4>{Object.entries(long.dose_response).map(([k,v])=><p key={k}>{k}：EC50 {Number(v.ec50.toPrecision(5))}，上平台 {Number(v.top.toPrecision(4))}，下平台 {Number(v.bottom.toPrecision(4))}，Hill {Number(v.hill.toPrecision(4))}，R² {Number(v.r_squared.toPrecision(5))}</p>)}</>}
      <p>异常值只标记不删除：被标记 {long.outliers_flagged.length} 行，删除 {long.outliers_removed} 行。{long.outliers_flagged.length>0&&<ul>{long.outliers_flagged.map((f,i)=><li key={i}>第 {f.line} 行 · {f.condition} · {f.sample_id} · 值 {f.value}</li>)}</ul>}</p>
      <details><summary>查看原始 CSV 摘要</summary><code>{doc.csv_sha256}</code></details>
      {doc.review?<><p>审核人　{doc.review.reviewer}</p><p>{doc.review.interpretation}</p>
        <a download={'feedback-'+id+'.json'} href={'/api'+path+'/'+id+'/evidence'}>下载复算记录</a></>:<><label>审核人<input maxLength={300} value={reviewer} onChange={e=>setReviewer(e.target.value)}/></label>
        <label>审核意见与适用范围<textarea maxLength={300} value={note} onChange={e=>setNote(e.target.value)}/></label>
        <button disabled={busy||!reviewer.trim()||!note.trim()} onClick={()=>act(async()=>{await api(path+'/'+id+'/review',{reviewer,interpretation:note});await open(id);setRows(await api<Row[]>(path))})}>确认并保存审核意见</button></>}
    </div>}
  </section>
}
