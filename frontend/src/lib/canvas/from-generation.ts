import { clone, newNode, MAX_NODES, uid } from './model.ts'
import { referenceLabel } from '../reference-inputs.ts'
import type { CanvasProject, CanvasNode } from './model.ts'

export function appendGenerationImage(project: CanvasProject, source: {
  jobId: string; assetId: string; label: string; prompt: string; model: string; size: string; width: number; height: number
}): CanvasProject {
  if (project.nodes.length + 3 > MAX_NODES) throw new Error('画布节点已达上限，请新建画布。')
  if (!(source.width > 0 && source.height > 0)) throw new Error('无法读取图片尺寸。')
  const next = clone(project)
  const x = next.nodes.length ? Math.max(...next.nodes.map(node => node.x + node.width)) + 80 : 0
  const image = newNode('image', { x, y: 0 })
  image.title = source.label
  image.assetId = source.assetId
  image.width = 520
  image.height = Math.max(100, Math.min(700, 520 * source.height / source.width + 40))
  const generation = newNode('generation', { x: x + 600, y: 0 })
  generation.title = '继续创作'
  generation.model = source.model
  generation.size = source.size
  const note = newNode('text', { x, y: image.height + 40 })
  note.title = '原始提示词与来源'
  note.width = 520
  note.text = `${source.prompt}\n\n模型：${source.model} · 尺寸：${source.size}\n来源任务：${source.jobId}`
  next.nodes.push(image, generation, note)
  next.edges.push({ id: uid(), from: image.id, to: generation.id })
  next.viewport = { x: 90 - x * .7, y: 50, scale: .7 }
  next.updatedAt = new Date().toISOString()
  // An imported result is an image asset. It must never submit or replay a paid run.
  return next
}

export interface CanvasVersion {
  jobId: string
  label: string
  prompt: string
  model: string
  size: string
  assetId?: string
  // Ordered extra inputs only. A revision always gets its parent as the first input.
  extras: (string | undefined)[]
  referencesKnown: boolean
}

export function appendVersionPath(project: CanvasProject, versions: CanvasVersion[], viewportWidth = 1200): CanvasProject {
  const latest = versions.at(-1)
  if (!latest?.assetId) throw new Error('无法读取当前版本原图。')
  const next = clone(project)
  const link = (from: string, to: string) => next.edges.push({ id: uid(), from, to })
  let previous: CanvasNode | undefined
  for (const [index, version] of versions.entries()) {
    const x = index * 840
    const note = newNode('text', { x, y: 0 })
    note.width = 320
    note.height = 300
    note.title = version.label + (previous ? ' · 修改记录' : ' · 生成记录')
    const inputs = previous ? [`图一：${previous.title}`] : []
    for (const [offset, assetId] of version.extras.entries()) {
      const label = referenceLabel(offset + (previous ? 1 : 0))
      const ref = newNode(assetId ? 'image' : 'text', { x: x - 400, y: (previous ? 500 : 0) + offset * 270 })
      ref.title = `${version.label} · ${label}`
      ref.height = 210
      if (assetId) ref.assetId = assetId
      else ref.text = '历史参考图已过期或不可访问。'
      next.nodes.push(ref)
      link(ref.id, note.id)
      inputs.push(label + (assetId ? '：参考图' : '：不可用'))
    }
    if (!version.referencesKnown) inputs.push('本地未记录完整参考图清单')
    note.text = `${inputs.join(' · ') || '文字生成'}\n\n${version.prompt}\n\n模型：${version.model} · 尺寸：${version.size}\n来源任务：${version.jobId}`
    const image = newNode(version.assetId ? 'image' : 'text', { x: x + 400, y: 0 })
    image.title = version.label + (version.assetId ? ' · 生成结果' : ' · 结果不可用')
    image.width = 360
    image.height = 400
    if (version.assetId) image.assetId = version.assetId
    else image.text = '历史原图已过期或不可访问，仅保留版本关系。'
    next.nodes.push(note, image)
    if (previous) link(previous.id, note.id)
    link(note.id, image.id)
    previous = image
  }
  // Historical notes are provenance only. Never traverse them to populate the live generator.
  const generation = newNode('generation', { x: versions.length * 840, y: 0 })
  generation.title = '继续创作'
  generation.model = latest.model
  generation.size = latest.size
  next.nodes.push(generation)
  link(previous!.id, generation.id)
  if (next.nodes.length > MAX_NODES) throw new Error('版本链超过画布的 300 个节点上限，请将当前结果加入已有画布。')
  const span = viewportWidth >= 1080 ? 1200 : viewportWidth >= 600 ? 800 : 360
  const scale = Math.min(.95, Math.max(.55, (viewportWidth - (span === 360 ? 96 : 140)) / span))
  const right = Math.max(360 * scale + 72, (viewportWidth + span * scale) / 2 + 25)
  next.viewport = { x: right - (generation.x + generation.width) * scale, y: 55, scale }
  next.updatedAt = new Date().toISOString()
  return next
}
