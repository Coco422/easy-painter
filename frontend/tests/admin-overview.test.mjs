import { test } from 'node:test'
import assert from 'node:assert/strict'
import * as vue from 'vue'
import { compileComponent, renderer, node, all, textOf } from './helpers/vue-renderer.mjs'

const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); await vue.nextTick() }
const container = { setup: (_, { slots }) => () => vue.h('div', null, [slots.header?.(), slots.default?.()]) }
function mount(data) {
  const statistic = { props: ['label', 'value'], setup: (props, { slots }) => () => vue.h('div', { 'data-label': props.label }, [props.label, String(props.value), slots.suffix?.()]) }
  const messages = [], timers = []
  const Page = compileComponent(new URL('../src/pages/admin/sections/AdminOverview.vue', import.meta.url), {
    vue,
    'naive-ui': { NCard: container, NSpin: container, NButton: container, NRadioGroup: container, NRadioButton: container, NStatistic: statistic,
      NTag: container, NEmpty: container, NDataTable: container, useMessage: () => ({ error: value => messages.push(value) }) },
    'lucide-vue-next': { Activity: () => vue.h('svg'), RefreshCw: () => vue.h('svg') },
    '@/lib/api': { ApiError: class extends Error {}, adminFetchOverview: async () => data, adminFetchHealth: async () => ({ status: 'ok', components: {} }) },
  }, { window: { setInterval: (_, delay) => { timers.push(delay); return 1 }, clearInterval() {} } })
  const app = renderer.createApp({ setup: () => () => vue.h(vue.KeepAlive, null, { default: () => vue.h(Page) }) })
  const root = node('root')
  app.mount(root)
  return { app, root, messages, timers, statistic: label => all(root).find(item => item.props['data-label'] === label) }
}
const base = { window: '24h', total_jobs: 10, succeeded_jobs: 8, failed_jobs: 2, queued_jobs: 0, processing_jobs: 0,
  success_rate: 80, p50_seconds: 90, p95_seconds: 200, refunded_credits: 10, refund_count: 2, active_users: 1,
  top_errors: [], models: [], providers: [] }

test('overview distinguishes successful drawing time from total time including queue and displays sample counts', async () => {
  const view = mount({ ...base, avg_generation_seconds: 90, avg_total_seconds: 110, generation_duration_samples: 2, total_duration_samples: 3 })
  try {
    await flush()
    assert.match(textOf(view.statistic('平均绘图耗时')), /1m 30s.*2 个成功样本/)
    assert.match(textOf(view.statistic('平均总耗时（含排队）')), /1m 50s.*3 个成功样本/)
    assert.match(textOf(view.root), /开始执行 → 完成/)
    assert.match(textOf(view.root), /提交任务 → 完成/)
    assert.ok(view.statistic('执行 P50 / P95（含失败）'))
    assert.deepEqual(view.messages, [])
    assert.deepEqual(view.timers, [30_000])
  } finally { view.app.unmount() }
})

test('overview displays unavailable averages as dashes instead of a misleading zero', async () => {
  const view = mount({ ...base, avg_generation_seconds: null, avg_total_seconds: null, generation_duration_samples: 0, total_duration_samples: 0 })
  try {
    await flush()
    assert.match(textOf(view.statistic('平均绘图耗时')), /-0 个成功样本/)
    assert.match(textOf(view.statistic('平均总耗时（含排队）')), /-0 个成功样本/)
  } finally { view.app.unmount() }
})
