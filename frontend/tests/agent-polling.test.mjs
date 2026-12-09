import { test } from 'node:test'
import assert from 'node:assert/strict'
import * as vue from 'vue'
import { compileComponent, renderer, node, all, textOf } from './helpers/vue-renderer.mjs'

const flush = async () => { for (let i = 0; i < 30; i++) await Promise.resolve(); await vue.nextTick() }
class AgentToolError extends Error {}

function mount({ results = [], firstInterval = 10 } = {}) {
  const authState = vue.reactive({ sessionId: 'original' })
  const timers = new Map(), calls = [], redirects = []
  let identifier = 0
  const window = { setTimeout: (fn, delay) => { const id = ++identifier; timers.set(id, { fn, delay }); return id }, clearTimeout: id => timers.delete(id) }
  const Page = compileComponent(new URL('../src/pages/AgentTestPage.vue', import.meta.url), {
    vue, './agent.css': {},
    'vue-router': { useRoute: () => ({ query: { state: 'state', code: 'test-code', iss: 'https://paint.test' } }), useRouter: () => ({ replace: async path => redirects.push(path) }) },
    '@/lib/auth': { authState, fetchCurrentUser: async () => {} },
    '@/lib/browser-crypto': { randomId: () => 'stable-request-id' },
    '@/lib/agent': { AgentToolError, mcpRpc: async () => {}, callTool: async (_, __, tool, args) => {
      calls.push({ tool, args })
      if (tool === 'list_models') return { models: [{ id: 'model', label: 'Model', credit_cost: 5 }] }
      if (tool === 'get_balance') return { credits: 100, max_per_job: 10 }
      if (tool === 'estimate_cost') return { credit_cost: 5 }
      if (tool === 'generate_image') return { job_id: 'job', status: 'queued', poll_after_seconds: firstInterval }
      if (tool === 'get_job') {
        const result = results.shift()
        if (result instanceof Error) throw result
        return typeof result === 'function' ? result() : result
      }
      assert.fail(tool)
    } },
  }, {
    window, URLSearchParams, location: { origin: 'https://paint.test' },
    sessionStorage: { getItem: () => JSON.stringify({ state: 'state', clientId: 'client', verifier: 'verifier', redirect: 'https://paint.test/mcp/callback', endpoint: 'https://paint.test/api/mcp' }), removeItem() {} },
    fetch: async () => ({ ok: true, json: async () => ({ access_token: 'test-only-token' }) }),
  })
  const app = renderer.createApp(Page)
  app.component('router-link', { setup: (_, { slots }) => () => vue.h('a', null, slots.default?.()) })
  const root = node('root')
  app.mount(root)
  const submit = async () => {
    all(root).find(item => item.tag === 'form').props.onSubmit({ preventDefault() {} })
    await flush()
  }
  const tick = async () => {
    assert.equal(timers.size, 1)
    const [id, timer] = [...timers][0]
    timers.delete(id)
    await timer.fn()
    await flush()
  }
  return { app, root, calls, timers, submit, tick, authState, redirects }
}

test('web MCP testing waits before the first query, follows server backoff and stops after completion', async () => {
  const view = mount({ results: [
    { job_id: 'job', status: 'processing', poll_after_seconds: 15 },
    { job_id: 'job', status: 'processing', poll_after_seconds: 30 },
    { job_id: 'job', status: 'succeeded', poll_after_seconds: null, billing_status: 'settled' },
  ] })
  try {
    await flush(); await view.submit()
    assert.equal(view.calls.filter(call => call.tool === 'get_job').length, 0)
    for (const delay of [10_000, 15_000, 30_000]) {
      assert.equal([...view.timers.values()][0].delay, delay)
      await view.tick()
    }
    assert.equal(view.timers.size, 0)
    assert.equal(view.calls.filter(call => call.tool === 'generate_image').length, 1)
    assert.match(textOf(view.root), /succeeded/)
  } finally { view.app.unmount() }
})

test('invalid poll hints use a slow fallback and an account change cancels waiting queries', async () => {
  for (const firstInterval of [null, 0, -1, NaN]) {
    const view = mount({ firstInterval })
    try {
      await flush(); await view.submit()
      assert.equal([...view.timers.values()][0].delay, 30_000)
      view.authState.sessionId = 'different-account'
      await flush()
      assert.equal(view.timers.size, 0)
      assert.equal(view.calls.filter(call => call.tool === 'get_job').length, 0)
      assert.equal(view.redirects.at(-1), '/mcp')
    } finally { view.app.unmount() }
  }
})

test('manual retry after a polling error coalesces repeated clicks and resumes at the returned interval', async () => {
  let finish
  const view = mount({ results: [new Error('network error'), () => new Promise(resolve => { finish = resolve })] })
  try {
    await flush(); await view.submit(); await view.tick()
    assert.equal(view.timers.size, 0)
    const retry = all(view.root).find(item => item.tag === 'button' && textOf(item) === '重新查询任务')
    retry.props.onClick(); retry.props.onClick()
    await flush()
    assert.equal(view.calls.filter(call => call.tool === 'get_job').length, 2)
    finish({ job_id: 'job', status: 'processing', poll_after_seconds: 15 })
    await flush()
    assert.equal(view.timers.size, 1)
    assert.equal([...view.timers.values()][0].delay, 15_000)
    assert.doesNotMatch(textOf(view.root), /network error/)
  } finally { view.app.unmount() }
})
