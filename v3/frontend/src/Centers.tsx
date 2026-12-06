import {useEffect, useState} from 'react'

type Api = <T>(path: string, data?: unknown) => Promise<T>
type Project = {id: string, question: string, created: string}
type Task = {id: string, status: string, message: string}
type Detail = Project & {tasks: Task[]}

const statuses: Record<string, string> = {
  queued: '排队中', running: '运行中', cancelled: '已取消', failed: '失败', complete: '已完成',
}

/** Literature centre: run a Europe PMC search and read the citations it returned.
 *
 * It creates a literature project through the same public API the workbench uses,
 * so nothing here is a shortcut around the review gate: the search still needs a
 * reviewer name and still lands in the archive.
 */
export function LiteratureCentre({api}: {api: Api}) {
  const [query, setQuery] = useState('EGFR inhibitor resistance')
  const [reviewer, setReviewer] = useState('')
  const [projects, setProjects] = useState<Project[]>([])
  const [papers, setPapers] = useState<Record<string, unknown>[] | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function refresh() {
    const list = await api<Project[]>('/projects')
    setProjects(list.filter(p => p.question.length > 0).slice(0, 20))
  }
  useEffect(() => { refresh().catch(e => setError(String(e))) }, [])

  async function run() {
    setBusy(true); setError(''); setNote(''); setPapers(null)
    try {
      const plan = {route: 'literature', rationale: `检索「${query}」题录并核对 PMID`, hypotheses: [], discrimination: ''}
      const project = await api<{id: string}>('/projects', {
        question: `检索 ${query} 的已发表文献并核对每条引用的 PMID`,
        method: 'manual', manual_plan: plan,
      })
      const approved = await api<{task_id: string}>(`/projects/${project.id}/approve`, {
        plan, reviewer: reviewer || '未署名研究者',
        options: {search_term: query, page_size: 10},
      })
      for (let i = 0; i < 120; i++) {
        const detail = await api<Detail>(`/projects/${project.id}`)
        const task = detail.tasks.find(t => t.id === approved.task_id)
        if (task && task.status === 'complete') {
          const result = await api<{literature: Record<string, unknown>[] | null, report: string}>(`/projects/${project.id}/tasks/${approved.task_id}/result`)
          setPapers(result.literature || [])
          setNote('题录来自 Europe PMC；平台不获取全文，也不判断研究空白。')
          await refresh()
          return
        }
        if (task && (task.status === 'failed' || task.status === 'cancelled')) {
          throw new Error(task.message)
        }
        await new Promise(r => setTimeout(r, 1500))
      }
      throw new Error('任务仍未完成，请到工作台查看')
    } catch (e) {
      setError(String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }

  return <section>
    <h2>文献与知识中心</h2>
    <label>检索词<input value={query} maxLength={200} onChange={e => setQuery(e.target.value)}/></label>
    <label>审核人（写入证据链）<input value={reviewer} maxLength={100} onChange={e => setReviewer(e.target.value)}/></label>
    <button className="primary" disabled={busy || query.trim().length < 2} onClick={() => void run()}>
      {busy ? '检索中…' : '检索并核对 PMID'}
    </button>
    {error && <p role="alert" className="error">{error}</p>}
    {note && <p><small>{note}</small></p>}
    {papers && <div className="tablewrap"><h3>题录（前 20）</h3>
      <table><thead><tr><th>#</th><th>声明类型</th><th>标题</th><th>PMID</th><th>DOI</th><th>年份</th></tr></thead>
        <tbody>{papers.slice(0, 20).map((paper, index) => <tr key={index}>
          <td>{String(paper.index ?? index + 1)}</td>
          <td>{String(paper.claim_type ?? '')}</td>
          <td>{String(paper.title ?? '')}</td>
          <td>{String(paper.pmid ?? '')}</td>
          <td>{String(paper.doi ?? '')}</td>
          <td>{String(paper.year ?? '')}</td>
        </tr>)}</tbody>
      </table></div>}
    <details><summary>已有项目（{projects.length}）</summary>
      {projects.map(p => <p key={p.id}><small>{p.created}</small>　{p.question}</p>)}
    </details>
  </section>
}

/** Evidence centre: every task with the digests that make it auditable. */
export function EvidenceCentre({api}: {api: Api}) {
  const [rows, setRows] = useState<Record<string, unknown>[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function load() {
    setBusy(true); setError('')
    try {
      const projects = await api<Project[]>('/projects')
      const collected: Record<string, unknown>[] = []
      for (const project of projects.slice(0, 12)) {
        const detail = await api<Detail>(`/projects/${project.id}`)
        for (const task of detail.tasks) {
          const row: Record<string, unknown> = {
            project: project.id.slice(0, 8), question: project.question.slice(0, 40),
            task: task.id.slice(0, 8), status: statuses[task.status] || task.status,
          }
          if (task.status === 'complete') {
            const result = await api<{summary: Record<string, unknown>}>(`/projects/${project.id}/tasks/${task.id}/result`)
            const summary = result.summary || {}
            row.model_id = typeof summary.model_id === 'string' ? summary.model_id.slice(0, 12) : ''
            row.dataset_card = typeof summary.dataset_card_sha256 === 'string' ? summary.dataset_card_sha256.slice(0, 12) : ''
            row.model_card = typeof summary.model_card_sha256 === 'string' ? summary.model_card_sha256.slice(0, 12) : ''
            row.additivity = typeof summary.max_additivity_residual === 'number' ? summary.max_additivity_residual : ''
            row.archive = `/api/projects/${project.id}/tasks/${task.id}/archive`
          }
          collected.push(row)
        }
      }
      setRows(collected)
    } catch (e) {
      setError(String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => { void load() }, [])

  return <section>
    <h2>证据与复现中心</h2>
    <p><small>每行是一个计算任务；卡片摘要与模型 ID 来自该任务的归档，可直接对照下载的科研包核验。</small></p>
    <button disabled={busy} onClick={() => void load()}>{busy ? '载入中…' : '刷新'}</button>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="tablewrap"><h3>任务与证据摘要（{rows.length}）</h3>
      <table><thead><tr><th>项目</th><th>问题</th><th>任务</th><th>状态</th><th>模型</th><th>数据卡</th><th>模型卡</th><th>加性残差</th><th>科研包</th></tr></thead>
        <tbody>{rows.map((row, index) => <tr key={index}>
          <td>{String(row.project)}</td><td>{String(row.question)}</td><td>{String(row.task)}</td>
          <td>{String(row.status)}</td><td>{String(row.model_id ?? '')}</td>
          <td>{String(row.dataset_card ?? '')}</td><td>{String(row.model_card ?? '')}</td>
          <td>{String(row.additivity ?? '')}</td>
          <td>{row.archive ? <a href={String(row.archive)}>下载</a> : ''}</td>
        </tr>)}</tbody>
      </table></div>
  </section>
}

/** System centre: what is installed and what is missing, straight from the server. */
export function SystemCentre({api}: {api: Api}) {
  const [info, setInfo] = useState<Record<string, any> | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api<Record<string, any>>('/system').then(setInfo).catch(e => setError(String(e)))
  }, [])
  if (error) return <section><h2>系统与模型管理</h2><p role="alert" className="error">{error}</p></section>
  if (!info) return <section><h2>系统与模型管理</h2><p>载入中…</p></section>
  const versions = info.versions || {}
  const packages = versions.packages || {}
  const engines = info.engines || {}
  const optional = info.optional || {}
  const policy = info.data_policy || {}
  const missing = Object.entries(optional).filter(([, value]) => !value).map(([name]) => name)
  return <section>
    <h2>系统与模型管理</h2>
    <h3>运行环境</h3>
    <div className="metrics">
      <div><small>Python</small><b>{String(versions.python ?? '')}</b></div>
      {Object.entries(packages).map(([name, value]) => <div key={name}><small>{name}</small><b>{String(value)}</b></div>)}
    </div>
    <h3>对接与模拟</h3>
    <div className="metrics">
      <div><small>已安装引擎</small><b>{(engines.installed || []).join(', ') || '无'}</b></div>
      <div><small>支持的引擎</small><b>{(engines.supported || []).join(', ')}</b></div>
      <div><small>Open Babel</small><b>{engines.open_babel || '未找到'}</b></div>
      <div><small>PLIP</small><b>{engines.plip || '未安装'}</b></div>
    </div>
    <h3>可选组件</h3>
    <p>{Object.entries(optional).map(([name, value]) =>
      <span key={name} className="tag" style={{marginRight: 6}}>{name}: {value ? '已安装' : '缺失'}</span>)}
    </p>
    {missing.length > 0 && <p><small>缺失的组件会让对应路线明确失败或降级并在结果里写明原因，不会静默替换。</small></p>}
    <h3>取数策略</h3>
    <p><small>离线 {String(policy.offline)}　缓存 {String(policy.cache)}　超时 {String(policy.http_timeout_s ?? '默认')}　重试 {String(policy.http_retries ?? '默认')}</small></p>
    <details><summary>实现文件摘要（{Object.keys(versions.implementations || {}).length}）</summary>
      {Object.entries(versions.implementations || {}).map(([name, value]) =>
        <p key={name}><b>{name}</b><code>{String(value).slice(0, 16)}…</code></p>)}
    </details>
  </section>
}
