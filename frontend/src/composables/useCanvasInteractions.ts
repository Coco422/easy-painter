import { computed, onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

import { clipboardImages } from '@/lib/reference-inputs'
import {
  clone,
  connect,
  removeNodes,
  worldPoint,
  zoomAt,
  type CanvasNode,
  type CanvasProject,
  type Point,
} from '@/lib/canvas/model'

export interface CanvasInteractionSession {
  project: Ref<CanvasProject>
  selected: Ref<string[]>
  checkpoint: () => void
  changed: () => void
  historyMove: (direction: 'undo' | 'redo') => void
}

export interface CanvasInteractionOptions {
  session: CanvasInteractionSession
  viewport: Ref<HTMLElement | undefined>
  onPreview: (node: CanvasNode) => void
  previewOpen: Ref<boolean>
  onImportImages: (files: FileList | File[], position?: Point) => Promise<void>
}

export function useCanvasInteractions(options: CanvasInteractionOptions) {
  const { session, viewport, onImportImages } = options
  const { project, selected } = session

  const panMode = ref(true)
  const panning = ref(false)
  const space = ref(false)
  const connecting = ref<string | null>(null)
  const connectionPoint = ref<Point | null>(null)
  const connectionTarget = ref<string | null>(null)
  const connectionDragging = ref(false)
  const size = ref({ width: 1000, height: 700 })
  const box = ref<{ start: Point; end: Point } | null>(null)

  let observer: ResizeObserver | undefined
  let cancelGesture: (() => void) | undefined
  let cancelConnectionDrag: (() => void) | undefined

  const selectedSet = computed(() => new Set(selected.value))

  const orderedNodes = computed(() =>
    project.value.nodes.toSorted(
      (a, b) => Number(b.type === 'group') - Number(a.type === 'group'),
    ),
  )

  const visibleNodes = computed(() => {
    const v = project.value.viewport
    return orderedNodes.value.filter(
      (n) =>
        selectedSet.value.has(n.id) ||
        n.id === connecting.value ||
        ((n.x + n.width) * v.scale + v.x > -300 &&
          n.x * v.scale + v.x < size.value.width + 300 &&
          (n.y + n.height) * v.scale + v.y > -300 &&
          n.y * v.scale + v.y < size.value.height + 300),
    )
  })

  const nodeMap = computed(
    () => new Map(project.value.nodes.map((n) => [n.id, n])),
  )

  const boxStyle = computed(() =>
    box.value
      ? {
          left: `${Math.min(box.value.start.x, box.value.end.x)}px`,
          top: `${Math.min(box.value.start.y, box.value.end.y)}px`,
          width: `${Math.abs(box.value.end.x - box.value.start.x)}px`,
          height: `${Math.abs(box.value.end.y - box.value.start.y)}px`,
        }
      : {},
  )

  function point(event: { clientX: number; clientY: number }) {
    const rect = viewport.value!.getBoundingClientRect()
    return { x: event.clientX - rect.left, y: event.clientY - rect.top }
  }

  function center(): Point {
    const middle = worldPoint({ x: size.value.width / 2, y: size.value.height / 2 }, project.value.viewport)
    return { x: middle.x - 140, y: middle.y - 130 }
  }

  function gesture(
    event: PointerEvent,
    move: (e: PointerEvent) => void,
    finish: (released: boolean) => void = () => {},
  ) {
    cancelConnection()
    cancelGesture?.()
    const controller = new AbortController()
    const target = event.currentTarget as HTMLElement
    target.setPointerCapture?.(event.pointerId)
    const stop = (released = false) => {
      controller.abort()
      cancelGesture = undefined
      finish(released)
    }
    cancelGesture = stop
    window.addEventListener(
      'pointermove',
      (e) => {
        if (e.pointerId === event.pointerId) move(e)
      },
      { signal: controller.signal },
    )
    window.addEventListener('pointerup', (e) => { if (e.pointerId === event.pointerId) stop(true) }, { signal: controller.signal })
    window.addEventListener('pointercancel', (e) => { if (e.pointerId === event.pointerId) stop() }, { signal: controller.signal })
  }

  function cancelConnection() {
    cancelConnectionDrag?.()
    connecting.value = null
    connectionPoint.value = null
    connectionTarget.value = null
    connectionDragging.value = false
  }

  function updateConnection(e: PointerEvent) {
    if (!connecting.value || !e.isPrimary) return
    connectionPoint.value = worldPoint(point(e), project.value.viewport)
    // Pointer capture keeps e.target on the source port; hit-test the drop position.
    const element = document.elementFromPoint(e.clientX, e.clientY)
    const id = element?.closest<HTMLElement>('[data-node-id]')?.dataset.nodeId
    const target =
      id && viewport.value?.contains(element) ? nodeMap.value.get(id) : undefined
    connectionTarget.value = target?.type === 'generation' ? target.id : null
  }

  function completeConnection(node: CanvasNode) {
    const source = connecting.value && nodeMap.value.get(connecting.value)
    if (!source || source.type === 'generation' || node.type !== 'generation')
      return
    if (
      !project.value.edges.some(
        (edge) => edge.from === source.id && edge.to === node.id,
      )
    ) {
      session.checkpoint()
      connect(project.value, source.id, node.id)
      session.changed()
    }
    cancelConnection()
  }

  function startConnection(node: CanvasNode, e: PointerEvent | MouseEvent) {
    if (e.button !== 0 || (e.type === 'pointerdown' && !(e as PointerEvent).isPrimary))
      return
    e.preventDefault()
    cancelConnection()
    cancelGesture?.()
    connecting.value = node.id
    // Keyboard activation keeps click-to-connect available without pointer capture.
    if (e.type === 'click') return
    if (!(e instanceof PointerEvent)) return

    const port = e.currentTarget as HTMLElement
    const controller = new AbortController()
    const listenerOptions = { signal: controller.signal }
    port.setPointerCapture(e.pointerId)
    const detach = () => {
      controller.abort()
      cancelConnectionDrag = undefined
      if (port.hasPointerCapture(e.pointerId))
        port.releasePointerCapture(e.pointerId)
    }
    cancelConnectionDrag = detach
    window.addEventListener(
      'pointermove',
      (event) => {
        if (event.pointerId !== e.pointerId) return
        if (Math.hypot(event.clientX - e.clientX, event.clientY - e.clientY) >= 4)
          connectionDragging.value = true
        if (connectionDragging.value) updateConnection(event)
      },
      listenerOptions,
    )
    window.addEventListener(
      'pointerup',
      (event) => {
        if (event.pointerId !== e.pointerId) return
        detach()
        if (!connectionDragging.value) return
        updateConnection(event)
        const target =
          connectionTarget.value && nodeMap.value.get(connectionTarget.value)
        if (target) completeConnection(target)
        else cancelConnection()
      },
      listenerOptions,
    )
    const cancel = (event: PointerEvent) => {
      if (event.pointerId === e.pointerId) cancelConnection()
    }
    window.addEventListener('pointercancel', cancel, listenerOptions)
    port.addEventListener('lostpointercapture', cancel, listenerOptions)
  }

  function selectNode(node: CanvasNode, e: PointerEvent) {
    if (connecting.value) {
      completeConnection(node)
      return
    }
    if (e.shiftKey || e.metaKey || e.ctrlKey)
      selected.value = selectedSet.value.has(node.id)
        ? selected.value.filter((id) => id !== node.id)
        : [...selected.value, node.id]
    else if (!selectedSet.value.has(node.id)) selected.value = [node.id]
  }

  function pan(e: PointerEvent) {
    e.preventDefault()
    const old = clone(project.value.viewport)
    let moved = false
    gesture(
      e,
      (event) => {
        const dx = event.clientX - e.clientX, dy = event.clientY - e.clientY
        if (!moved && Math.hypot(dx, dy) < 3) return
        moved = true
        project.value.viewport = {
          ...old,
          x: old.x + dx,
          y: old.y + dy,
        }
      },
      (released) => {
        panning.value = false
        if (moved) session.changed()
        else if (released && !space.value && !e.button) selected.value = []
      },
    )
    panning.value = true
  }

  function dragNode(node: CanvasNode, e: PointerEvent, preview = false) {
    if (e.button !== 0 && e.button !== 1) return
    if (space.value || e.button === 1) {
      pan(e)
      return
    }
    if (connecting.value) {
      selectNode(node, e)
      return
    }
    e.preventDefault()
    viewport.value?.focus({ preventScroll: true })
    selectNode(node, e)
    if (!selectedSet.value.has(node.id)) return
    const ids = new Set(selected.value)
    for (const n of project.value.nodes)
      if (n.groupId && ids.has(n.groupId)) ids.add(n.id)
    const originals = project.value.nodes
      .filter((n) => ids.has(n.id))
      .map((n) => ({ id: n.id, x: n.x, y: n.y }))
    let started = false
    gesture(
      e,
      (event) => {
        const dx = (event.clientX - e.clientX) / project.value.viewport.scale
        const dy = (event.clientY - e.clientY) / project.value.viewport.scale
        if (!started && Math.hypot(event.clientX - e.clientX, event.clientY - e.clientY) < 4) return
        if (!started) {
          session.checkpoint()
          started = true
        }
        for (const o of originals) {
          const n = nodeMap.value.get(o.id)
          if (n) {
            n.x = o.x + dx
            n.y = o.y + dy
          }
        }
      },
      (released) => {
        if (started) session.changed()
        else if (released && preview && !e.shiftKey && !e.metaKey && !e.ctrlKey) options.onPreview(node)
      },
    )
  }

  function resizeNode(node: CanvasNode, e: PointerEvent) {
    e.preventDefault()
    session.checkpoint()
    const w = node.width
    const h = node.height
    gesture(
      e,
      (event) => {
        node.width = Math.min(
          2400,
          Math.max(
            node.type === 'generation' ? 280 : 150,
            w + (event.clientX - e.clientX) / project.value.viewport.scale,
          ),
        )
        node.height = Math.min(
          2400,
          Math.max(
            node.type === 'generation' ? 416 : 100,
            h + (event.clientY - e.clientY) / project.value.viewport.scale,
          ),
        )
      },
      session.changed,
    )
  }

  function background(e: PointerEvent) {
    if (e.button !== 0 && e.button !== 1) return
    if (
      (e.target as Element).closest('[data-node-id],button,input,textarea,select')
    )
      return
    e.preventDefault()
    viewport.value?.focus({ preventScroll: true })
    const start = point(e)
    const old = clone(project.value.viewport)
    const previous = e.shiftKey ? [...selected.value] : []
    if ((panMode.value && !e.shiftKey) || space.value || e.button === 1) {
      pan(e)
    } else {
      selected.value = previous
      box.value = { start, end: start }
      cancelConnection()
      gesture(
        e,
        (event) => {
          const end = point(event)
          box.value = { start, end }
          const a = worldPoint(start, old)
          const b = worldPoint(end, old)
          selected.value = [
            ...new Set([
              ...previous,
              ...project.value.nodes
                .filter(
                  (n) =>
                    n.x + n.width >= Math.min(a.x, b.x) &&
                    n.x <= Math.max(a.x, b.x) &&
                    n.y + n.height >= Math.min(a.y, b.y) &&
                    n.y <= Math.max(a.y, b.y),
                )
                .map((n) => n.id),
            ]),
          ]
        },
        () => {
          box.value = null
        },
      )
    }
  }

  function zoom(
    factor: number,
    at = { x: size.value.width / 2, y: size.value.height / 2 },
  ) {
    project.value.viewport = zoomAt(
      project.value.viewport,
      at,
      project.value.viewport.scale * factor,
    )
    session.changed()
  }

  function wheel(e: WheelEvent) {
    if ((e.target as Element).closest('textarea,select,input')) return
    e.preventDefault()
    zoom(Math.exp(-e.deltaY * 0.0015), point(e))
  }

  function reveal(node: CanvasNode) {
    const v = project.value.viewport
    const right = (node.x + node.width) * v.scale + v.x
    const bottom = (node.y + node.height) * v.scale + v.y
    v.x -= Math.max(0, right - size.value.width + 32)
    v.y -= Math.max(0, bottom - size.value.height + 70)
    v.x += Math.max(0, 72 - node.x * v.scale - v.x)
    v.y += Math.max(0, 24 - node.y * v.scale - v.y)
  }

  function fit() {
    if (!project.value.nodes.length) {
      project.value.viewport = { x: 80, y: 70, scale: 1 }
      session.changed()
      return
    }
    const ns = project.value.nodes
    const minX = Math.min(...ns.map((n) => n.x))
    const minY = Math.min(...ns.map((n) => n.y))
    const maxX = Math.max(...ns.map((n) => n.x + n.width))
    const maxY = Math.max(...ns.map((n) => n.y + n.height))
    const scale = Math.max(
      0.1,
      Math.min(
        1.4,
        (size.value.width - 120) / Math.max(1, maxX - minX),
        (size.value.height - 120) / Math.max(1, maxY - minY),
      ),
    )
    project.value.viewport = {
      x: (size.value.width - (maxX - minX) * scale) / 2 - minX * scale,
      y: (size.value.height - (maxY - minY) * scale) / 2 - minY * scale,
      scale,
    }
    session.changed()
  }

  function remove(ids: string[]) {
    if (!ids.length) return
    cancelConnection()
    session.checkpoint()
    removeNodes(project.value, ids)
    selected.value = selected.value.filter(id => !ids.includes(id))
    session.changed()
  }

  function removeEdge(id: string) {
    session.checkpoint()
    project.value.edges = project.value.edges.filter((e) => e.id !== id)
    session.changed()
  }

  function connectionPath(source: CanvasNode, target: Point) {
    const x = source.x + source.width
    const y = source.y + source.height / 2
    const d = Math.max(60, Math.abs(target.x - x) / 2)
    return `M ${x} ${y} C ${x + d} ${y}, ${target.x - d} ${target.y}, ${target.x} ${target.y}`
  }

  function edgePath(from: string, to: string) {
    const a = nodeMap.value.get(from)
    const b = nodeMap.value.get(to)
    if (!a || !b) return ''
    return connectionPath(a, { x: b.x, y: b.y + b.height / 2 })
  }

  const previewPath = computed(() => {
    const source = connecting.value && nodeMap.value.get(connecting.value)
    const target = connectionTarget.value && nodeMap.value.get(connectionTarget.value)
    const end = target
      ? { x: target.x, y: target.y + target.height / 2 }
      : connectionPoint.value
    return source && end ? connectionPath(source, end) : ''
  })

  function drop(files: File[], event: DragEvent) {
    const rect = viewport.value?.getBoundingClientRect()
    if (!rect || event.clientX < rect.left || event.clientX >= rect.right ||
        event.clientY < rect.top || event.clientY >= rect.bottom) {
      void onImportImages(files, center())
      return
    }
    // Keep the first card visible even when the file lands on the far edge.
    const view = project.value.viewport
    const position = worldPoint({
      x: Math.min(event.clientX - rect.left, Math.max(0, rect.width - 280 * view.scale)),
      y: Math.min(event.clientY - rect.top, Math.max(0, rect.height - 260 * view.scale)),
    }, view)
    void onImportImages(files, position)
  }

  function keydown(e: KeyboardEvent) {
    if (options.previewOpen.value || e.defaultPrevented || document.querySelector('dialog[open]')) return
    if (e.target instanceof Element && e.target.closest('.atelier-header')) return
    if (e.key === 'Escape' && connecting.value) {
      e.preventDefault()
      cancelConnection()
      return
    }
    if ((e.target as Element).closest('input,textarea,select,[contenteditable]'))
      return
    if (!e.ctrlKey && !e.metaKey && !e.altKey && !e.isComposing) {
      if (e.code === 'KeyV') panMode.value = false
      if (e.code === 'KeyH') panMode.value = true
    }
    if (e.code === 'Space' && !(e.target as Element).closest('button')) {
      space.value = true
      e.preventDefault()
    }
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
      e.preventDefault()
      session.historyMove(e.shiftKey ? 'redo' : 'undo')
    }
    if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault()
      remove(selected.value)
    }
    if (e.key === 'Escape') {
      selected.value = []
    }
  }

  function keyup(e: KeyboardEvent) {
    if (e.code === 'Space') space.value = false
  }

  function blur() {
    space.value = false
    cancelConnection()
    cancelGesture?.()
  }

  function paste(e: ClipboardEvent) {
    if (options.previewOpen.value || e.defaultPrevented || document.querySelector('dialog[open]')) return
    if (e.target instanceof Element && e.target.closest('input,textarea,[contenteditable]') &&
        !e.target.closest('.node-generator')) return
    const files = clipboardImages(e.clipboardData)
    if (files.length) {
      e.preventDefault()
      void onImportImages(files)
    }
  }

  onMounted(() => {
    observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect
      if (rect) size.value = { width: rect.width, height: rect.height }
    })
    if (viewport.value) observer.observe(viewport.value)
    window.addEventListener('keydown', keydown)
    window.addEventListener('keyup', keyup)
    window.addEventListener('blur', blur)
    window.addEventListener('paste', paste)
  })

  onBeforeUnmount(() => {
    observer?.disconnect()
    cancelConnection()
    cancelGesture?.()
    window.removeEventListener('keydown', keydown)
    window.removeEventListener('keyup', keyup)
    window.removeEventListener('blur', blur)
    window.removeEventListener('paste', paste)
  })

  return {
    panMode,
    panning,
    space,
    connecting,
    connectionTarget,
    connectionDragging,
    box,
    boxStyle,
    selectedSet,
    visibleNodes,
    nodeMap,
    previewPath,
    point,
    center,
    cancelConnection,
    updateConnection,
    completeConnection,
    startConnection,
    selectNode,
    dragNode,
    resizeNode,
    background,
    zoom,
    wheel,
    fit,
    reveal,
    removeSelected: () => remove(selected.value),
    removeNode: (id: string) => remove([id]),
    removeEdge,
    edgePath,
    drop,
  }
}
