import {useEffect, useState} from 'react'

type Api = <T>(path: string, data?: unknown) => Promise<T>
type Project = {id: string, question: string, created: string}
type Task = {id: string, status: string, message: string}
type Detail = Project & {tasks: Task[]}

type Figure = {stem: string, formats: Record<string, number>, preferred: string | null}
type Member = {path: string, bytes: number, name?: string, kind?: string}
type Table = {name: string, path: string, bytes: number, rows: number | null}
type Index = {
  schema: string, total_members: number, total_bytes: number,
  figures: Figure[], tables: Table[], documents: Member[],
  cards: Member[], knime: Member[], docking: Member[],
  sources: Member[], other: Member[], note: string,
}

type Row = {project: string, task: string, question: string, created: string}

/** Outputs centre: pick a finished archive and read what it actually contains.
 *
 * Every byte on this page comes from the archive of a completed task. The index
 * is a listing, not a rendering: a figure that was never drawn is not shown, and
 * a table's row count is the count in the file (null when it could not be read).
 * Downloads point at the same member the preview shows, so what a reader sees and
 * what a reviewer checks are the same file.
 */
export function OutputsCentre({api}: {api: Api}) {
  const [rows, setRows] = useState<Row[]>([])
  const [chosen, setChosen] = useState<Row | null>(null)
  const [index, setIndex] = useState<Index | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function load() {
    setBusy(true); setError('')
    try {
      const projects = await api<Project[]>('/projects')
      const collected: Row[] = []
      for (const project of projects.slice(0, 12)) {
        const detail = await api<Detail>(`/projects/${project.id}`)
        for (const task of detail.tasks) {
          if (task.status !== 'complete') continue
          collected.push({
            project: project.id, task: task.id,
            question: project.question, created: project.created,
          })
        }
      }
      setRows(collected)
      if (collected.length && !chosen) void open(collected[0])
    } catch (e) {
      setError(String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }

  async function open(row: Row) {
    setChosen(row); setIndex(null); setError('')
    try {
      setIndex(await api<Index>(`/projects/${row.project}/tasks/${row.task}/artifacts`))
    } catch (e) {
      setError(String((e as Error).message))
    }
  }

  useEffect(() => { void load() }, [])

  const memberUrl = (row: Row, path: string, download = false) =>
    `/api/projects/${row.project}/tasks/${row.task}/artifact` +
    `?path=${encodeURIComponent(path)}${download ? '&download=true' : ''}`

  const kb = (bytes: number) => `${(bytes / 1024).toFixed(1)} KB`

  return <section>
    <h2>论文与成果中心</h2>
    <p><small>只列出已完成的任务。图表、表格、报告与科研包全部来自该任务的归档，
      页面不重新计算任何数值；行数取自 CSV 本身，无法解析时显示「未读出」。</small></p>
    <button disabled={busy} onClick={() => void load()}>{busy ? '载入中…' : '刷新归档列表'}</button>
    {error && <p role="alert" className="error">{error}</p>}

    {rows.length === 0 && !busy && <p><small>还没有已完成的任务：先在工作台跑通一条路线。</small></p>}

    {rows.length > 0 && <div className="tablewrap"><h3>已完成归档（{rows.length}）</h3>
      <table><thead><tr><th>项目</th><th>问题</th><th>任务</th><th>归档</th><th></th></tr></thead>
        <tbody>{rows.map((row, i) => <tr key={i}>
          <td><code>{row.project.slice(0, 8)}</code></td>
          <td>{row.question.slice(0, 40)}</td>
          <td><code>{row.task.slice(0, 8)}</code></td>
          <td><a href={`/api/projects/${row.project}/tasks/${row.task}/archive`}>下载 ZIP</a></td>
          <td><button onClick={() => void open(row)}>{chosen?.task === row.task ? '已打开' : '查看成果'}</button></td>
        </tr>)}</tbody>
      </table></div>}

    {chosen && index && <>
      <h3>归档内容 · 共 {index.total_members} 个成员 / {kb(index.total_bytes)}</h3>
      <p><small>{index.note}</small></p>

      <h4>图表（{index.figures.length}）</h4>
      {index.figures.length === 0
        ? <p><small>该归档没有图表：路线没有出图，或本次运行未到出图环节。</small></p>
        : <div className="metrics">{index.figures.map(figure => <div key={figure.stem}>
            {figure.preferred === 'png' || figure.preferred === 'svg'
              ? <a href={memberUrl(chosen, `figures/${figure.stem}.${figure.preferred}`)} target="_blank" rel="noreferrer">
                  <img alt={figure.stem} style={{maxWidth: 320, width: '100%', background: '#fff'}}
                    src={memberUrl(chosen, `figures/${figure.stem}.${figure.preferred}`)}/>
                </a>
              : <b>{figure.stem}</b>}
            <small>{figure.stem}</small>
            <div>{Object.entries(figure.formats).map(([fmt, size]) =>
              <a key={fmt} href={memberUrl(chosen, `figures/${figure.stem}.${fmt}`)} download
                style={{marginRight: 6}}>{fmt.toUpperCase()} <small>{kb(size)}</small></a>)}
            </div>
          </div>)}</div>}

      <h4>数据表（{index.tables.length}）</h4>
      {index.tables.length === 0
        ? <p><small>该归档没有数据表。</small></p>
        : <div className="tablewrap"><table><thead><tr><th>表</th><th>数据行</th><th>大小</th><th></th></tr></thead>
            <tbody>{index.tables.map(table => <tr key={table.path}>
              <td><code>{table.name}</code></td>
              <td>{table.rows === null ? '未读出' : table.rows}</td>
              <td>{kb(table.bytes)}</td>
              <td><a href={memberUrl(chosen, table.path, true)}>下载 CSV</a></td>
            </tr>)}</tbody>
          </table></div>}

      <h4>报告与记录（{index.documents.length}）</h4>
      <div className="tablewrap"><table><thead><tr><th>文件</th><th>类型</th><th>大小</th><th></th></tr></thead>
        <tbody>{index.documents.map(doc => <tr key={doc.path}>
          <td><code>{doc.name}</code></td>
          <td>{doc.kind ?? ''}</td>
          <td>{kb(doc.bytes)}</td>
          <td><a href={memberUrl(chosen, doc.path, true)}>下载</a></td>
        </tr>)}</tbody>
      </table></div>

      {[['数据卡 / 模型卡', index.cards], ['KNIME 导出', index.knime],
        ['对接结构', index.docking], ['输入来源', index.sources]].map(([label, list]) => {
        const items = list as Member[]
        if (!items.length) return null
        return <details key={label as string}><summary>{label as string}（{items.length}）</summary>
          {items.map(item => <p key={item.path}>
            <code>{item.path}</code>　<small>{kb(item.bytes)}</small>　
            <a href={memberUrl(chosen, item.path, true)}>下载</a></p>)}
        </details>
      })}

      {index.other.length > 0 && <details><summary>未归类成员（{index.other.length}）</summary>
        <p><small>索引没有为这些成员定义用途；它们仍然属于该归档，可原样下载。</small></p>
        {index.other.map(item => <p key={item.path}>
          <code>{item.path}</code>　<small>{kb(item.bytes)}</small>　
          <a href={memberUrl(chosen, item.path, true)}>下载</a></p>)}
      </details>}
    </>}
  </section>
}
