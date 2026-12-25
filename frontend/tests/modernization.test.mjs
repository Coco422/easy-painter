import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import * as vue from 'vue'
import * as referenceInputs from '../src/lib/reference-inputs.ts'
import * as canvas from '../src/lib/canvas/model.ts'
import { compileComponent, compileModule, renderer, node, all, textOf } from './helpers/vue-renderer.mjs'

const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); await vue.nextTick() }
const component = value => ({ __esModule: true, default: value })
const icon = () => vue.h('svg')

function mountFeed() {
  const route = vue.reactive({ query: {} })
  const authState = vue.reactive({ token: 'token' })
  const requests = [], observations = []
  const modules = {
    vue: { ...vue, vModelText: {} }, 'lucide-vue-next': new Proxy({}, { get: () => icon }),
    'vue-router': { useRoute: () => route, useRouter: () => ({ replace() {} }) },
    '@/lib/auth': { authState },
    '@/lib/api': {
      fetchInspirations: params => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
      fetchInspirationCategories: async () => [],
    },
    '@/components/GenerationStatsTicker.vue': component(() => vue.h('span')),
    '@/components/InspirationDetailModal.vue': component(() => vue.h('span')),
    '@/components/InspirationGrid.vue': component({ props: ['items'], setup: props => () => vue.h('div', null, props.items.map(item => vue.h('span', { 'data-item': item.id }))) }),
  }
  const Page = compileComponent(new URL('../src/pages/InspirationPage.vue', import.meta.url), modules, {
    Error,
    window: { addEventListener() {}, removeEventListener() {} },
    IntersectionObserver: class { observe(element) { observations.push(element) } unobserve() {} disconnect() {} },
  })
  const app = renderer.createApp(Page)
  app.component('router-link', { setup: (_, { slots }) => () => vue.h('a', null, slots.default?.()) })
  const root = node('root')
  app.mount(root)
  const click = async label => { all(root).find(n => n.tag === 'button' && textOf(n).trim() === label).props.onClick(); await flush() }
  return { app, route, authState, requests, observations, root, click, ids: () => all(root).filter(n => n.props['data-item']).map(n => n.props['data-item']) }
}

const feed = ids => ({ items: ids.map(id => ({ id })), total: ids.length })

test('rapid feed filters discard stale success and failure responses without blocking the new request', async () => {
  const view = mountFeed()
  try {
    await view.click('社区作品')
    assert.equal(view.requests.length, 2)
    assert.equal(view.requests[1].params.source, 'community-curated')
    view.requests[1].resolve(feed(['new']))
    await flush()
    view.requests[0].resolve(feed(['old']))
    await flush()
    assert.deepEqual(view.ids(), ['new'])
    await view.click('灵感收录')
    await view.click('全部')
    view.requests[2].reject(new Error('stale error'))
    view.requests[3].resolve(feed(['all']))
    await flush()
    assert.deepEqual(view.ids(), ['all'])
    assert.doesNotMatch(textOf(view.root), /stale error/)
  } finally { view.app.unmount() }
})

test('feed restores URL filters, reports loading errors and retries without declaring an empty gallery', async () => {
  const view = mountFeed()
  try {
    view.route.query = { q: '山水', source: 'admin-imported', category: '山', sort: 'featured' }
    await flush()
    const request = view.requests.at(-1)
    assert.equal(request.params.q, '山水')
    assert.equal(request.params.category, '山')
    assert.equal(request.params.sort, 'featured')
    request.reject(new Error('offline'))
    await flush()
    assert.match(textOf(view.root), /offline/)
    assert.doesNotMatch(textOf(view.root), /灵感画廊正在建设中/)
    await view.click('重试加载')
    view.requests.at(-1).resolve(feed(['recovered']))
    await flush()
    assert.deepEqual(view.ids(), ['recovered'])
    view.authState.token = ''
    await flush()
    assert.equal(view.requests.at(-1).params.offset, 0)
  } finally { view.app.unmount() }
})

function mountDialog() {
  const open = vue.ref(false), suspend = vue.ref(false), escape = vue.ref(true)
  const closes = []
  const Dialog = compileComponent(new URL('../src/components/ui/BaseDialog.vue', import.meta.url), { vue }, {
    HTMLDialogElement: class {},
  })
  const root = node('root')
  const app = renderer.createApp({ setup: () => () => vue.h(Dialog, {
    open: open.value, suspendModal: suspend.value, closeOnEscape: escape.value,
    'onUpdate:open': value => { open.value = value; closes.push(value) },
  }, () => vue.h('button', null, 'inside')) })
  app.mount(root)
  const dialog = all(root).find(n => n.tag === 'dialog')
  let modal = false
  const events = []
  Object.assign(dialog, {
    open: false,
    matches: () => modal,
    showModal() { this.open = true; modal = true },
    show() { this.open = true; modal = false },
    close() { this.open = false; modal = false; events.push(() => this.props.onClose()) },
  })
  return { app, open, suspend, escape, dialog, closes, events }
}

test('native details dialog can suspend for image preview and restore modality without closing its owner', async () => {
  const view = mountDialog()
  try {
    view.open.value = true
    await flush()
    assert.equal(view.dialog.matches(':modal'), true)
    view.suspend.value = true
    await flush()
    assert.equal(view.dialog.open, true)
    assert.equal(view.dialog.matches(':modal'), false)
    view.events.shift()()
    assert.deepEqual(view.closes, [])
    view.suspend.value = false
    await flush()
    assert.equal(view.dialog.matches(':modal'), true)
    view.events.shift()()
    assert.deepEqual(view.closes, [])
    view.dialog.close()
    view.events.shift()()
    assert.deepEqual(view.closes, [false])
  } finally { view.app.unmount() }
})

test('busy native details dialog prevents Escape from desynchronizing the DOM and open state', async () => {
  const view = mountDialog()
  try {
    view.open.value = true
    view.escape.value = false
    await flush()
    let prevented = false
    view.dialog.props.onCancel({ preventDefault() { prevented = true } })
    assert.equal(prevented, true)
    assert.equal(view.dialog.open, true)
  } finally { view.app.unmount() }
})

test('canvas respects modals and maps page drops to the zoomed viewport', () => {
  const handlers = new Map()
  let modalOpen = true, history = 0, interactions
  const imports = []
  const viewport = vue.ref({ getBoundingClientRect: () => ({
    left: 20, top: 100, right: 1020, bottom: 800, width: 1000, height: 700,
  }) })
  const previewOpen = vue.ref(false)
  class Element { closest() { return false } }
  const api = compileModule(fs.readFileSync(new URL('../src/composables/useCanvasInteractions.ts', import.meta.url), 'utf8'), {
    vue, '@/lib/canvas/model': canvas, '@/lib/reference-inputs': referenceInputs,
  }, {
    Element,
    document: { querySelector: () => modalOpen ? {} : null },
    window: { addEventListener: (event, handler) => handlers.set(event, handler), removeEventListener() {} },
    ResizeObserver: class { observe() {} disconnect() {} },
  })
  const project = vue.ref(canvas.newProject('owner'))
  const item = canvas.newNode('text', { x: 0, y: 0 })
  project.value.nodes.push(item)
  const app = renderer.createApp({ setup() {
    interactions = api.useCanvasInteractions({
      previewOpen, onPreview() {},
      session: { project, selected: vue.ref([item.id]), checkpoint() {}, changed() {}, historyMove() { history++ } },
      viewport, onImportImages: async (files, position) => { imports.push({ files, position }) },
    })
    return () => vue.h('div')
  } })
  app.mount(node('root'))
  const event = { target: new Element(), key: 'Delete', preventDefault() {} }
  try {
    handlers.get('keydown')(event)
    handlers.get('keydown')({ ...event, key: 'z', ctrlKey: true })
    handlers.get('paste')({ ...event, clipboardData: { files: [{ type: 'image/png' }] } })
    assert.equal(project.value.nodes.length, 1)
    assert.equal(history, 0)
    assert.equal(imports.length, 0)
    modalOpen = false
    previewOpen.value = true
    handlers.get('keydown')(event)
    assert.equal(project.value.nodes.length, 1)
    previewOpen.value = false
    assert.equal(interactions.panMode.value, true)
    handlers.get('keydown')({ ...event, code: 'KeyV', key: 'v' })
    assert.equal(interactions.panMode.value, false)
    handlers.get('keydown')({ ...event, code: 'KeyH', key: 'h' })
    assert.equal(interactions.panMode.value, true)
    handlers.get('paste')({ ...event, clipboardData: { items: [{ type: 'image/png', getAsFile: () => ({ type: 'image/png' }) }] } })
    handlers.get('paste')({ ...event, clipboardData: { files: [{ type: 'text/plain' }] } })
    assert.equal(imports.length, 1)
    project.value.viewport = { x: 80, y: 50, scale: 2 }
    const files = [new File([], 'drop.heic')]
    interactions.drop(files, { clientX: 300, clientY: 250 })
    assert.deepEqual(imports[1], { files, position: { x: 100, y: 50 } })
    interactions.drop(files, { clientX: 1019, clientY: 799 })
    assert.deepEqual(imports[2].position, { x: 180, y: 65 })
    interactions.drop(files, { clientX: 300, clientY: 20 })
    assert.deepEqual(imports[3].position, interactions.center())
    handlers.get('keydown')(event)
    assert.equal(project.value.nodes.length, 0)
  } finally { app.unmount() }
})


test('global confirmations queue requests and cancel all pending work when the host unmounts', async () => {
  const api = compileModule(fs.readFileSync(new URL('../src/composables/useConfirm.ts', import.meta.url), 'utf8'), { vue })
  api.registerConfirmHost(true)
  const first = api.confirmAction({ title: 'first', description: 'first action' })
  const second = api.confirmAction({ title: 'second', description: 'second action' })
  assert.equal(api.useConfirmState().active.title, 'first')
  api.resolveConfirm(true)
  assert.equal(await first, true)
  assert.equal(api.useConfirmState().active.title, 'second')
  const third = api.confirmAction({ title: 'third', description: 'third action' })
  api.registerConfirmHost(false)
  assert.equal(await second, false)
  assert.equal(await third, false)
  assert.equal(api.useConfirmState().active, null)
})

test('a delayed favorite cannot replace the next inspiration or leak its error into the new detail', async () => {
  const item = vue.ref({ id: 'a', title: 'A', prompt: 'A', image_url: '/a' })
  const pending = []
  const authState = vue.reactive({ token: 'token', sessionId: 'session' })
  const modules = {
    vue, 'lucide-vue-next': new Proxy({}, { get: () => icon }),
    'vue-router': { useRouter: () => ({ push() {} }) },
    '@/lib/auth': { authState, fetchImageFile() {} },
    '@/lib/artworks': {
      fetchArtwork: async (_, id) => ({ id, is_favorite: false }),
      setFavorite: () => new Promise((resolve, reject) => pending.push({ resolve, reject })),
    },
    '@/lib/artwork-share': { artworkShare: () => null },
    '@/lib/image-download': { imageDownloadFilename: id => id },
    '@/composables/useToast': { toast: { success() {} } },
    '@/components/ui/BaseDialog.vue': component({ props: ['open'], setup: (props, { slots }) => () => props.open ? vue.h('dialog', null, slots.default?.()) : null }),
    '@/components/ProtectedImage.vue': component(() => vue.h('span')),
    '@/components/MediaExpiry.vue': component(() => vue.h('span')),
  }
  const Detail = compileComponent(new URL('../src/components/InspirationDetailModal.vue', import.meta.url), modules, {
    window: { location: { origin: 'https://example.test' }, clearTimeout() {}, addEventListener() {}, removeEventListener() {} },
  })
  const root = node('root')
  const app = renderer.createApp({ setup: () => () => vue.h(Detail, { item: item.value }) })
  app.mount(root)
  const favorite = () => all(root).find(n => n.tag === 'button' && textOf(n).trim() === '收藏')
  try {
    await flush()
    favorite().props.onClick()
    item.value = { ...item.value, id: 'b', title: 'B' }
    await flush()
    pending[0].resolve({ id: 'a', is_favorite: true })
    await flush()
    assert.equal(favorite().props.disabled, false)
    assert.equal(all(root).some(n => n.tag === 'button' && textOf(n).trim() === '已收藏'), false)
    favorite().props.onClick()
    item.value = { ...item.value, id: 'c', title: 'C' }
    await flush()
    pending[1].reject(new Error('previous favorite failed'))
    await flush()
    assert.doesNotMatch(textOf(root), /previous favorite failed|收藏失败/)
    assert.equal(favorite().props.disabled, false)
  } finally { app.unmount() }
})

test('public ProtectedImage renders native img with loading/fetchpriority and defers ImageViewer until preview click', async () => {
  let fetched = 0
  let viewerLoaded = 0
  const authState = vue.reactive({ sessionId: 's1', adminToken: null })
  const modules = {
    vue,
    '@/lib/auth': {
      authState,
      fetchImageFile: () => { fetched++; throw new Error('public media must not use authenticated fetch') },
      getAdminAuthHeader: () => ({}),
      getAuthHeader: () => ({}),
    },
    '@/lib/media-state': { mediaAvailable: () => true, retryableMediaStatus: () => false, sameOriginMedia: () => true },
    '@/composables/useMediaClock': { useMediaClock: () => vue.ref(Date.now()) },
    '@/lib/image-download': { downloadObjectUrl() {} },
    '@/components/ImageViewer.vue': component({
      props: ['src', 'show'],
      setup(props) {
        viewerLoaded++
        return () => vue.h('div', { 'data-viewer': props.src, 'data-show': String(props.show) })
      },
    }),
  }
  const ProtectedImage = compileComponent(new URL('../src/components/ProtectedImage.vue', import.meta.url), modules, {
    window: { location: { origin: 'https://example.test' } },
    URL: { revokeObjectURL() {}, createObjectURL() { return 'blob:never' } },
    fetch: () => { fetched++; throw new Error('public media must not fetch on render') },
    setTimeout,
    clearTimeout,
  })
  const root = node('root')
  const app = renderer.createApp({
    setup: () => () => vue.h(ProtectedImage, {
      src: '/api/v1/artworks/inspiration/1/file?variant=thumbnail&v=abc',
      alt: '山水',
      publicMedia: true,
      eager: true,
      priority: 'high',
      preview: true,
    }),
  })
  app.mount(root)
  try {
    await flush()
    const img = all(root).find(n => n.tag === 'img')
    assert.ok(img)
    assert.equal(img.props.src, '/api/v1/artworks/inspiration/1/file?variant=thumbnail&v=abc')
    assert.equal(img.props.loading, 'eager')
    assert.equal(img.props.fetchpriority, 'high')
    assert.equal(fetched, 0)
    assert.equal(viewerLoaded, 0)
    img.props.onLoad({ target: img })
    authState.sessionId = 's2'
    await flush()
    img.props.onClick({ stopPropagation() {} })
    await flush()
    assert.equal(viewerLoaded, 1)
    assert.ok(all(root).find(n => n.props['data-viewer'] === '/api/v1/artworks/inspiration/1/file?variant=thumbnail&v=abc' && n.props['data-show'] === 'true'))
  } finally { app.unmount() }
})
