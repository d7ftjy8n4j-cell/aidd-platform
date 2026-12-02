import React from 'react'
export type Structure = {snapshot:string,hashes:Record<string,string>,pdb:string,chain:string,uniprot:string,cid:number,reference:string,center:number[],size:number[],seed:number}
export type Settings = {ppi_min?:number,background?:string,structure_snapshot?:string,max_screen?:number,top_k?:number,ro5_only?:boolean,ranking?:string,search_term?:string,page_size?:number,ps?:number,seed?:number,engine?:string,plip?:boolean}
export type MDSummary = {openmm_version?:string,platform?:string,rdkit_version?:string,n_particles?:number,n_residues?:number,steps?:number,backbone_rmsd_nm?:number,radius_of_gyration_nm?:number,sasa_upper_bound_nm2?:number,energy_kj_per_mol?:number,ligand_included?:boolean,ligand_note?:string,trajectory?:{sha256:string,bytes:number},reproducibility?:{class:string,note:string,relative_tolerance:number,compared_member:string}}

export function NetworkSettings({score,background,onScore,onBackground}:{score:number,background:string,onScore:(v:number)=>void,onBackground:(v:string)=>void}){
  return <fieldset><legend>网络与富集参数</legend>
    <label>STRING 最低分（150–1000）<input type="number" min={150} max={1000} step={1} value={score} onChange={e=>onScore(Number(e.target.value))}/></label>
    <label>富集背景<select aria-label="富集背景" value={background} onChange={e=>onBackground(e.target.value)}><option value="library">每库已注释基因</option><option value="drug">甘草可映射靶点与每库注释的交集</option></select></label>
  </fieldset>
}
export function StructureReview({info,confirmed,onConfirm,load,busy}:{info:Structure|null,confirmed:boolean,onConfirm:(v:boolean)=>void,load:()=>void,busy:boolean}){
  return <fieldset><legend>结构与口袋审核</legend><button disabled={busy} onClick={load}>{info?'重新获取并核对结构':'获取 RCSB 与 PubChem 结构'}</button>
    {info&&<><p>人类 DAPK1 · {info.uniprot} · {info.pdb} 链 {info.chain}<br/>配体 CID {info.cid} · 共晶口袋 {info.reference}<br/>盒中心（Å） {info.center.join(', ')} · 边长（Å） {info.size.join(' × ')} · 种子 {info.seed}</p>
    <details><summary>本次结构文件摘要</summary>{Object.entries(info.hashes).map(([k,v])=><p key={k}><b>{k}</b><br/><code>{v}</code></p>)}</details>
    <label><input type="checkbox" checked={confirmed} onChange={e=>onConfirm(e.target.checked)}/> 我已核对受体、配体、参考口袋与搜索盒</label></>}
  </fieldset>
}
export function ScreenSettings({maxScreen,topK,ro5Only,ranking,onMaxScreen,onTopK,onRo5Only,onRanking}:{maxScreen:number,topK:number,ro5Only:boolean,ranking:string,onMaxScreen:(v:number)=>void,onTopK:(v:number)=>void,onRo5Only:(v:boolean)=>void,onRanking:(v:string)=>void}){
  return <fieldset><legend>筛选参数</legend>
    <label>最大筛选数（100–10000）<input type="number" min={100} max={10000} step={100} value={maxScreen} onChange={e=>onMaxScreen(Number(e.target.value))}/></label>
    <label>候选清单条数（10–200）<input type="number" min={10} max={200} step={1} value={topK} onChange={e=>onTopK(Number(e.target.value))}/></label>
    <label>仅保留 Lipinski 通过<input type="checkbox" checked={ro5Only} onChange={e=>onRo5Only(e.target.checked)}/></label>
    <label>排序方式<select aria-label="排序方式" value={ranking} onChange={e=>onRanking(e.target.value)}>
      <option value="score">按分数降序</option>
      <option value="scaffold">按骨架配额（多样性优先）</option>
    </select></label>
    <p><small>骨架配额模式下每个骨架先保底 1 个名额，其余按 n^0.5 加权；报告会给出相对纯分数排序的平均分代价。</small></p>
  </fieldset>
}
export function MDSettings({ps,seed,receptor,ligand,onPs,onSeed,onUpload,busy}:{ps:number,seed:number,receptor:string|null,ligand:string|null,onPs:(v:number)=>void,onSeed:(v:number)=>void,onUpload:(kind:'receptor'|'ligand',file:File)=>void,busy:boolean}){
  return <fieldset><legend>分子动力学输入</legend>
    <label>受体结构（PDB，≤5 MiB）<input type="file" accept=".pdb,.ent" disabled={busy} onChange={e=>{const f=e.target.files&&e.target.files[0];if(f)onUpload('receptor',f)}}/></label>
    <p><small>已上传受体：{receptor?receptor.slice(0,12)+'…':"未上传"}</small></p>
    <label>配体结构（SDF，须含三维坐标）<input type="file" accept=".sdf,.mol" disabled={busy} onChange={e=>{const f=e.target.files&&e.target.files[0];if(f)onUpload('ligand',f)}}/></label>
    <p><small>已上传配体：{ligand?ligand.slice(0,12)+'…':"未上传"}</small></p>
    <label>模拟时长（ps，0–100）<input type="number" min={0.01} max={100} step={0.01} value={ps} onChange={e=>onPs(Number(e.target.value))}/></label>
    <label>随机种子（整数）<input type="number" min={0} step={1} value={seed} onChange={e=>onSeed(Number(e.target.value))}/></label>
    <p><small>Amber14 没有小分子模板：配体若无法参数化，轨迹只描述游离蛋白，结果会明确标注。短时轨迹不证明复合物稳定，也不给出结合自由能；表面可及面积给出的是上界。</small></p>
  </fieldset>
}
export function MDResults({summary}:{summary:MDSummary}){
  const rows:[string,string][] = [
    ["模拟时长", summary.steps!==undefined?`${summary.steps} 步`:''],
    ["体系粒子 / 残基", summary.n_particles!==undefined?`${summary.n_particles} / ${summary.n_residues}`:''],
    ["骨架 RMSD（nm）", summary.backbone_rmsd_nm!==undefined?summary.backbone_rmsd_nm.toFixed(4):''],
    ["回转半径（nm）", summary.radius_of_gyration_nm!==undefined?summary.radius_of_gyration_nm.toFixed(4):''],
    ["表面可及面积上界（nm²）", summary.sasa_upper_bound_nm2!==undefined?summary.sasa_upper_bound_nm2.toFixed(1):''],
    ["引擎", [summary.openmm_version,summary.platform].filter(Boolean).join(' · ')],
  ]
  return <div className="mdview"><h3>分子动力学观测量</h3>
    <div className="metrics">{rows.filter(r=>r[1]).map(([k,v])=><div key={k}><small>{k}</small><b>{v}</b></div>)}</div>
    <p><b>配体状态</b>　{summary.ligand_included?'配体已并入体系':'未含配体'}　<small>{summary.ligand_note}</small></p>
    <p><b>复现类别</b>　{summary.reproducibility&&summary.reproducibility.class}　<small>{summary.reproducibility&&summary.reproducibility.note}</small></p>
    {summary.trajectory&&<p><small>轨迹 trajectory.dcd · {summary.trajectory.bytes} 字节 · <code>{summary.trajectory.sha256}</code></small></p>}
  </div>
}
export function DataTable({title,rows,columns}:{title:string,rows:Record<string,unknown>[],columns:[string,string][]}){
  if(!rows.length)return null
  return <div className="tablewrap"><h3>{title}</h3><table><thead><tr>{columns.map(([k,v])=><th key={k}>{v}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i}>{columns.map(([k])=><td key={k}>{String(row[k]??'')}</td>)}</tr>)}</tbody></table></div>
}
