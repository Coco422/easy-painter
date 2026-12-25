import assert from 'node:assert/strict'
import { test } from 'node:test'
import * as vue from 'vue'
import * as references from '../src/lib/reference-inputs.ts'
import { compileComponent, node, renderer, teleportTarget, textOf } from './helpers/vue-renderer.mjs'

test('workspace receives external files once, ignores text and cleans up after leaving the page', async () => {
  const events = new Map(), received = [], warnings = []
  let modal = false, idle
  const Drop = compileComponent(new URL('../src/components/ui/ImageDropZone.vue', import.meta.url), {
    vue, 'lucide-vue-next': { ImagePlus: () => vue.h('svg') },
    '@/lib/reference-inputs': references,
    '@/composables/useToast': { toast: { warning: text => warnings.push(text) } },
  }, {
    document: { querySelector: () => modal },
    window: {
      setTimeout(fn) { idle = fn; return 1 },
      clearTimeout() { idle = undefined },
      addEventListener(type, fn) { events.set(type, fn) },
      removeEventListener(type, fn) { assert.equal(events.get(type), fn); events.delete(type) },
    },
  })
  const busy = vue.ref(false)
  const app = renderer.createApp({ setup: () => () => vue.h(Drop, {
    label: '松开添加', busy: busy.value, onFiles: files => received.push(files),
  }) })
  app.mount(node('root'))
  async function send(type, dataTransfer = {}) {
    dataTransfer.files ??= []
    dataTransfer.types ??= ['Files']
    let prevented = false
    events.get(type)({ type, dataTransfer, preventDefault: () => { prevented = true } })
    await vue.nextTick()
    return prevented
  }
  const a = new File([], 'photo.HEIC'), b = new File([], 'photo.png', { type: 'image/png' })
  const text = new File([], 'notes.txt', { type: 'text/plain' })
  try {
    assert.equal(await send('dragover', { types: ['text/plain'] }), false)
    assert.equal(await send('drop', { types: ['text/plain'] }), false)
    for (const [effectAllowed, dropEffect, expected] of [
      ['link', 'link', 'link'], ['move', 'move', 'move'], ['linkMove', 'move', 'move'],
      ['copyMove', 'move', 'copy'], ['all', 'copy', 'copy'],
    ]) {
      const transfer = { effectAllowed, dropEffect }
      await send('dragover', transfer)
      assert.equal(transfer.dropEffect, expected, effectAllowed)
    }
    await send('dragend')
    assert.equal(await send('dragenter'), true)
    await send('dragenter')
    await send('dragleave')
    assert.match(textOf(teleportTarget), /松开添加/)
    await send('dragleave')
    assert.equal(textOf(teleportTarget), '')
    assert.equal(await send('dragover'), true)
    idle()
    await vue.nextTick()
    assert.equal(textOf(teleportTarget), '', 'a cancelled OS drag may have no dragleave event')
    await send('dragover')
    const files = [a, text, b]
    assert.equal(await send('drop', { files }), true)
    files.length = 0
    assert.deepEqual(received, [[a, b]])
    assert.equal(textOf(teleportTarget), '')
    assert.equal(await send('drop', { files: [text] }), true)
    assert.match(warnings.at(-1), /图片/)
    modal = true
    assert.equal(await send('dragover'), true)
    assert.equal(textOf(teleportTarget), '')
    assert.equal(await send('drop', { files: [a] }), true)
    modal = false
    busy.value = true
    await vue.nextTick()
    await send('drop', { files: [a] })
    assert.match(warnings.at(-1), /稍后/)
    assert.equal(received.length, 1)
    busy.value = false
    await vue.nextTick()
    const itemsOnly = { files: [], types: [], items: [{ kind: 'file', getAsFile: () => a }] }
    assert.equal(await send('dragover', itemsOnly), true)
    assert.match(textOf(teleportTarget), /松开添加/)
    assert.equal(await send('drop', itemsOnly), true)
    assert.deepEqual(received[1], [a])
    await send('dragenter')
    await send('blur')
    assert.equal(textOf(teleportTarget), '')
  } finally { app.unmount() }
  assert.equal(events.size, 0)
})
