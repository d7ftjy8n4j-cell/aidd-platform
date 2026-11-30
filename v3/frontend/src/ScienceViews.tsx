import {useEffect,useRef,useState} from 'react'
import cytoscape from 'cytoscape'

export type GraphData={nodes:{gene:string,degree:string}[],edges:{source:string,target:string,score:string}[]}
export type DockingData={receptor:string,reference:string,poses:string[]}

export function GraphView({graph}:{graph:GraphData}){
  const host=useRef<HTMLDivElement>(null), instance=useRef<cytoscape.Core|null>(null)
  const [selected,setSelected]=useState('')
  useEffect(()=>{
    if(!host.current)return
    const cy=cytoscape({container:host.current,
      elements:[...graph.nodes.map(n=>({data:{id:n.gene}})),...graph.edges.map(e=>({data:{source:e.source,target:e.target,score:Number(e.score)}}))],
      layout:{name:'circle',padding:24},style:[
        {selector:'node',style:{'background-color':'#2b7972',label:'data(id)','font-size':9,'text-background-color':'white','text-background-opacity':0.9,width:12,height:12}},
        {selector:'edge',style:{width:1,'line-color':'#92adb4',opacity:.52}},
        {selector:'.muted',style:{opacity:.12}},{selector:'.focus',style:{'background-color':'#bc6416',width:19,height:19}}
      ]})
    cy.on('tap','node',e=>setSelected(e.target.id()));instance.current=cy
    const resize=new ResizeObserver(()=>cy.resize());resize.observe(host.current)
    return ()=>{resize.disconnect();cy.destroy();instance.current=null}
  },[graph])
  useEffect(()=>{const cy=instance.current;if(!cy)return
    cy.elements().removeClass('muted focus')
    if(selected){const node=cy.getElementById(selected);cy.elements().difference(node.closedNeighborhood()).addClass('muted');node.addClass('focus')}
  },[selected,graph])
  return <section><h3>STRING 功能关联网络</h3><label>查看基因邻居<select aria-label="查看基因邻居" value={selected} onChange={e=>setSelected(e.target.value)}>
    <option value="">全部节点</option>{graph.nodes.map(n=><option key={n.gene}>{n.gene}</option>)}</select></label>
    {selected&&<p>{selected} 的相邻节点数　{graph.nodes.find(n=>n.gene===selected)?.degree}</p>}
    <div className="scienceview graph" ref={host} aria-label="功能关联网络图"/></section>
}

export function DockingView({structures}:{structures:DockingData}){
  const host=useRef<HTMLDivElement>(null)
  const [mode,setMode]=useState(0),[error,setError]=useState('')
  const live=useRef<import('3dmol').GLViewer|null>(null), active=useRef(0)
  useEffect(()=>{
    const div=host.current;if(!div)return
    let alive=true
    let viewer:import('3dmol').GLViewer|undefined
    let resize:ResizeObserver|undefined
    setError('')
    import('3dmol').then(lib=>{
      if(!alive)return
      viewer=lib.createViewer(div,{backgroundColor:'#f4f7f7'})
      const receptor=structures.receptor.split('\n').filter(l=>l.startsWith('ATOM  ')&&l[21]==='A'&&[' ','A'].includes(l[16])).join('\n')
      viewer.addModel(receptor,'pdb').setStyle({},{cartoon:{color:'#95aeb6',opacity:.55}})
      viewer.addModel(structures.reference,'sdf').setStyle({},{stick:{color:'#e58021',radius:.12}})
      // PDBQT columns 77+ hold AutoDock atom types. Supply PDB element columns for rendering.
      structures.poses.forEach((raw,i)=>{
      const pose=raw.split('\n').filter(l=>/^(ATOM  |HETATM)/.test(l)).map(l=>{
        const t=l.trim().split(/\s+/).at(-1) as string
        const elem=({A:'C',C:'C',OA:'O',O:'O',HD:'H',H:'H'} as Record<string,string>)[t]
        return l.slice(0,66).padEnd(76)+elem.padStart(2)
      }).join('\n')
      const model=viewer!.addModel(pose,'pdb');model.setStyle({},{stick:{color:'#007f80',radius:.17}});if(i!==active.current)model.hide()
      })
      live.current=viewer
      viewer.zoomTo({model:1});viewer.render()
      resize=new ResizeObserver(()=>viewer?.resize());resize.observe(div)
    }).catch(()=>{if(alive)setError('三维视图初始化失败。姿势数值及结构文件仍可在科研包中核查。')})
    return ()=>{alive=false;resize?.disconnect();live.current=null;viewer?.clear();div.replaceChildren()}
  },[structures])
  useEffect(()=>{active.current=mode;const v=live.current;if(!v)return;structures.poses.forEach((_,i)=>{const m=v.getModel(i+2);if(i===mode)m.show();else m.hide()});v.render()},[mode,structures])
  return <section><h3>受体口袋与晶体构象叠合</h3><label>对接姿势<select aria-label="对接姿势" value={mode} onChange={e=>setMode(Number(e.target.value))}>
    {structures.poses.map((_,i)=><option key={i} value={i}>模式 {i+1}</option>)}</select></label>
    <p>橙色为共晶槲皮素，青色为所选 Vina 姿势。拖动旋转，滚动缩放。</p>{error&&<p role="alert">{error}</p>}
    <div className="scienceview" ref={host} aria-label="共晶与计算姿势的三维视图"/></section>
}
