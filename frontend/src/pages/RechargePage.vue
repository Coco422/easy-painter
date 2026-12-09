<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AlertCircle, ChevronLeft, ChevronRight, RefreshCw, Wallet } from 'lucide-vue-next'

import { authState, fetchCurrentUser } from '@/lib/auth'
import { rechargeApi, type RechargeOrder } from '@/lib/recharge'
import { money, rechargeStatus } from '@/lib/recharge-format'

// Keep payment returns and reconciliation available for historical orders.
// New credit is obtained through the redemption form in the profile.
const route = useRoute()
const router = useRouter()
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const returnedOrder = ref<RechargeOrder | null>(null)
const orders = ref<RechargeOrder[]>([])
const total = ref(0)
const page = ref(1)
let mounted = true
let timer: ReturnType<typeof setInterval> | undefined
const currentSession = (session: string | null) => mounted && session === authState.sessionId
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })

async function loadOrders(next = page.value) {
  const session = authState.sessionId
  try {
    const data = await rechargeApi.orders(next)
    if (!currentSession(session)) return
    orders.value = data.items
    total.value = data.total
    page.value = next
  } catch (e) {
    if (currentSession(session)) error.value = e instanceof Error ? e.message : '订单记录加载失败。'
  }
}

async function refreshOrder(id: string, remote = true) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  const session = authState.sessionId
  try {
    const order = await (remote ? rechargeApi.refresh(id) : rechargeApi.order(id))
    if (!currentSession(session)) return
    if (returnedOrder.value?.id === id) returnedOrder.value = order
    await loadOrders()
    if (order.status === 'paid' && currentSession(session)) await fetchCurrentUser()
  } catch (e) {
    if (currentSession(session)) error.value = e instanceof Error ? e.message : '暂时无法确认，请勿重复付款。'
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  const session = authState.sessionId
  try {
    await fetchCurrentUser()
    if (!currentSession(session)) return
    await loadOrders(1)
    if (!currentSession(session)) return
    const id = route.query.out_trade_no
    if (typeof id === 'string' && /^\d{30}$/.test(id)) {
      const order = await rechargeApi.order(id)
      if (!currentSession(session)) return
      returnedOrder.value = order
      if (order.status !== 'paid') await refreshOrder(id)
    }
    if (!currentSession(session)) return
    timer = setInterval(() => {
      if (!document.hidden && returnedOrder.value?.status === 'pending') void refreshOrder(returnedOrder.value.id, false)
    }, 5000)
  } catch (e) {
    if (currentSession(session)) error.value = e instanceof Error ? e.message : '订单信息加载失败。'
  } finally {
    loading.value = false
  }
})

watch(() => authState.sessionId, () => {
  returnedOrder.value = null
  orders.value = []
  if (timer) clearInterval(timer)
  void router.replace({ path: '/login', query: { redirect: route.fullPath } })
})

onBeforeUnmount(() => {
  mounted = false
  if (timer) clearInterval(timer)
})
</script>

<template>
  <section class="mx-auto grid w-full max-w-[1040px] gap-5 pb-12">
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.12em] text-accent-strong uppercase">
          ORDERS ARCHIVE
        </p>
        <h1 class="mt-1 mb-0 font-display text-[28px] font-semibold text-primary sm:text-[32px]">历史订单</h1>
        <p class="mt-1.5 mb-0 text-[13.5px] text-secondary">查看既有订单的到账与对账状态。</p>
      </div>
      <router-link
        to="/profile#redeem"
        class="inline-flex items-center gap-3 rounded-xl border border-border-accent/60 bg-surface px-4 py-2.5 shadow-sm transition-colors hover:border-border-accent hover:bg-hover"
      >
        <span class="grid h-9 w-9 place-items-center rounded-full bg-accent-soft text-accent-strong">
          <Wallet :size="17" aria-hidden="true" />
        </span>
        <span class="grid">
          <small class="text-[11.5px] text-muted">兑换卡入账 · 当前余额</small>
          <strong class="font-mono text-[18px] font-bold text-accent-strong tabular-nums">
            {{ authState.user?.credits ?? 0 }} <small class="font-sans text-[12px] font-medium text-secondary">丝</small>
          </strong>
        </span>
      </router-link>
    </header>

    <div
      v-if="error"
      role="alert"
      class="flex items-center gap-2 rounded-md border border-error/30 bg-error-soft px-4 py-3 text-[13px] text-error"
    >
      <AlertCircle :size="15" class="shrink-0" aria-hidden="true" />
      <span>{{ error }}</span>
    </div>

    <section
      v-if="returnedOrder"
      class="rounded-xl border border-border-accent bg-surface p-6 shadow-sm"
      aria-label="当前回跳订单"
    >
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="m-0 font-mono text-[11px] font-semibold tracking-[0.1em] text-accent-strong uppercase">ORDER STATUS</p>
          <h2 class="mt-1 mb-0 font-display text-[22px] font-semibold text-primary">{{ rechargeStatus(returnedOrder) }}</h2>
          <p class="mt-1.5 mb-0 text-[13.5px] text-secondary">{{ returnedOrder.package_name }}</p>
        </div>
        <strong class="font-mono text-[22px] font-bold text-primary tabular-nums">
          {{ money(returnedOrder.amount_fen) }}
        </strong>
      </div>
      <p class="mt-3 mb-0 break-all font-mono text-[12px] text-muted">订单号：{{ returnedOrder.id }}</p>
      <div v-if="returnedOrder.status === 'pending'" class="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          class="recharge-cta inline-flex h-10 items-center gap-1.5 rounded-sm px-4 text-[13.5px] font-semibold disabled:opacity-50"
          :disabled="busy"
          @click="refreshOrder(returnedOrder.id)"
        >
          <RefreshCw :size="14" :class="{ 'animate-spin': busy }" aria-hidden="true" />
          {{ busy ? '确认中…' : '我已支付，确认到账' }}
        </button>
        <span class="text-[12.5px] text-muted">支付结果未确认前，请勿重复付款。</span>
      </div>
    </section>

    <section class="rounded-xl border border-border bg-surface p-5 shadow-sm sm:p-6">
      <div class="mb-4 flex items-center justify-between gap-3">
        <h2 id="orders-table-title" class="m-0 font-display text-[19px] font-semibold text-primary">订单记录</h2>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-full border border-border bg-elevated px-3.5 text-[12.5px] font-medium text-secondary transition-colors hover:border-border-strong hover:text-primary disabled:opacity-50"
          :disabled="busy"
          @click="loadOrders()"
        >
          <RefreshCw :size="13" :class="{ 'animate-spin': busy }" aria-hidden="true" />
          刷新记录
        </button>
      </div>

      <div v-if="loading" class="grid gap-2.5 py-2" aria-label="正在加载订单记录">
        <div v-for="n in 4" :key="n" class="atelier-shimmer h-12 w-full rounded-sm" />
      </div>
      <p v-else-if="!orders.length" class="py-12 text-center text-[13.5px] text-muted">还没有订单记录。</p>
      <div v-else tabindex="0" role="region" aria-labelledby="orders-table-title" class="orders-table-wrap">
        <table class="orders-table">
          <thead>
            <tr>
              <th scope="col">订单 / 时间</th>
              <th scope="col">内容</th>
              <th scope="col">金额</th>
              <th scope="col">状态</th>
              <th scope="col" class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="order in orders" :key="order.id">
              <th scope="row" class="order-id-cell">
                <code class="block font-mono text-[11.5px] text-primary">{{ order.id }}</code>
                <small class="mt-0.5 block font-mono text-[11.5px] text-muted">{{ date(order.created_at) }}</small>
              </th>
              <td class="order-content">
                <span class="font-medium text-primary">{{ order.paid_credits }} 丝</span>
                <span v-if="order.gift_credits" class="ml-1 text-accent-strong">+ {{ order.gift_credits }} 赠送</span>
              </td>
              <td class="order-amount font-mono font-semibold text-primary tabular-nums">{{ money(order.amount_fen) }}</td>
              <td class="order-status">
                <span
                  class="inline-flex rounded-full border px-2.5 py-0.5 text-[11.5px] font-medium"
                  :class="order.status === 'paid'
                    ? 'border-success/30 bg-success-soft text-success'
                    : 'border-border bg-elevated text-secondary'"
                >
                  {{ rechargeStatus(order) }}
                </span>
              </td>
              <td class="order-action text-right">
                <button
                  v-if="order.status === 'pending'"
                  type="button"
                  class="inline-flex h-8 items-center rounded-sm border border-border-accent bg-accent-soft px-3 text-[12px] font-semibold text-accent-strong hover:bg-accent-glow disabled:opacity-50"
                  :disabled="busy"
                  @click="refreshOrder(order.id)"
                >
                  确认到账
                </button>
                <span v-else class="text-[12px] text-muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <nav v-if="total > 20" class="mt-5 flex items-center justify-center gap-3 text-[13px] text-secondary" aria-label="订单分页">
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1 rounded-full border border-border bg-surface px-3.5 font-medium hover:bg-hover disabled:opacity-45"
          :disabled="page <= 1"
          @click="loadOrders(page - 1)"
        >
          <ChevronLeft :size="14" aria-hidden="true" />
          上一页
        </button>
        <span class="font-mono text-[12.5px] tabular-nums">{{ page }} / {{ Math.ceil(total / 20) }}</span>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1 rounded-full border border-border bg-surface px-3.5 font-medium hover:bg-hover disabled:opacity-45"
          :disabled="page * 20 >= total"
          @click="loadOrders(page + 1)"
        >
          下一页
          <ChevronRight :size="14" aria-hidden="true" />
        </button>
      </nav>
    </section>
  </section>
</template>

<style scoped>
.recharge-cta {
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}
.recharge-cta:hover:not(:disabled) {
  background: var(--cta-bg-hover);
}
.orders-table-wrap {
  overflow: auto;
  max-inline-size: 100%;
  container-type: inline-size;
}
.orders-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13px;
  --label-content: "内容";
  --label-amount: "金额";
  --label-status: "状态";
  --label-action: "操作";
}
.orders-table th,
.orders-table td {
  padding: 12px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
  font-weight: 400;
  vertical-align: middle;
}
.orders-table thead th {
  border-bottom-color: var(--border);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
}
.orders-table thead th.text-right,
.orders-table td.text-right {
  text-align: right;
}
@container (width < 600px) {
  .orders-table,
  .orders-table tbody,
  .orders-table tr,
  .orders-table th,
  .orders-table td {
    display: block;
  }
  .orders-table thead { display: none; }
  .orders-table tbody { display: grid; gap: 10px; }
  .orders-table tbody tr {
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    background: var(--bg-elevated);
    overflow: hidden;
  }
  .orders-table tbody th.order-id-cell {
    padding: 10px 14px;
    border-bottom: 1px solid var(--border);
    background: var(--bg-surface);
  }
  .orders-table tbody td {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 14px;
    text-align: right;
  }
  .orders-table tbody td:last-child { border-bottom: 0; }
  .orders-table tbody td::before {
    font-size: 12px;
    color: var(--text-muted);
  }
  .orders-table tbody td.order-content::before { content: var(--label-content); }
  .orders-table tbody td.order-amount::before { content: var(--label-amount); }
  .orders-table tbody td.order-status::before { content: var(--label-status); }
  .orders-table tbody td.order-action::before { content: var(--label-action); }
}
.atelier-shimmer {
  background: linear-gradient(110deg, var(--bg-elevated) 20%, var(--bg-hover) 50%, var(--bg-elevated) 80%);
  background-size: 220% 100%;
  animation: atelier-shimmer 1.7s linear infinite;
}
@keyframes atelier-shimmer {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .atelier-shimmer { animation: none; }
}
</style>
