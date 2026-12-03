import {ReactFlow, Background, Controls, MarkerType, type Edge, type Node, Position} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

/**
 * The route as a canvas.
 *
 * Nodes are exactly the steps the backend registers for the selected route
 * (`GET /api/routes`), so the picture cannot drift from what a task will do.
 *
 * What this deliberately does **not** do is invent per-step progress. The
 * platform reports task-level status and a progress message stream; it does not
 * report "step 2 finished, step 3 running". Colouring individual nodes green by
 * index would therefore be a guess dressed as data, so the canvas shows the
 * plan, states the task status, and points at the archive for what each step
 * actually produced.
 */
type Props = {
  routes: Record<string, string[]>
  route: string
  names: Record<string, string>
  status: string
  statusLabel: string
  hasTask: boolean
}

export function WorkflowCanvas({routes, route, names, status, statusLabel, hasTask}: Props) {
  const steps = routes[route] || []
  const title = names[route] || route

  if (!hasTask && !steps.length) {
    return <section>
      <h2>科研编排</h2>
      <p className="muted">尚未选择研究路线，也没有可展示的任务。</p>
    </section>
  }

  if (!steps.length) {
    return <section>
      <h2>科研编排 · {title}</h2>
      <p className="muted">该路线没有登记步骤（或路线清单尚未加载），因此不绘制节点。</p>
    </section>
  }

  const nodes: Node[] = steps.map((text, index) => ({
    id: `step-${index}`,
    position: {x: 0, y: index * 112},
    data: {label: `${index + 1}. ${text}`},
    sourcePosition: Position.Bottom,
    targetPosition: Position.Top,
    style: {
      width: 380,
      fontSize: 11,
      lineHeight: 1.5,
      padding: 8,
      borderRadius: 6,
      border: '1px solid var(--line)',
      background: 'var(--panel)',
      color: 'var(--text)',
    },
  }))

  const edges: Edge[] = steps.slice(1).map((_, index) => ({
    id: `edge-${index}`,
    source: `step-${index}`,
    target: `step-${index + 1}`,
    markerEnd: {type: MarkerType.ArrowClosed},
    style: {stroke: 'var(--muted)'},
  }))

  return <section>
    <h2>科研编排 · {title}</h2>
    <p className="muted">
      节点是该路线登记的 {steps.length} 个步骤，顺序即执行顺序。
      状态来自任务记录：<b>{hasTask ? statusLabel : '尚无任务（未执行）'}</b>。
      平台只上报任务级状态与进度消息，<b>不做步骤级进度推断</b>——每一步实际产出了什么，
      以归档里的文件为准。
    </p>
    <div style={{height: Math.min(560, steps.length * 118 + 60), border: '1px solid var(--line)', borderRadius: 8, background: 'var(--bg)'}}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        proOptions={{hideAttribution: true}}
        nodesConnectable={false}
        elementsSelectable
        minZoom={0.4}
        maxZoom={1.6}
        aria-label={`科研编排：${title}`}
      >
        <Background gap={16}/>
        <Controls showInteractive={false}/>
      </ReactFlow>
    </div>
    {hasTask && <p className="muted">任务状态：{status}（{statusLabel}）</p>}
  </section>
}
