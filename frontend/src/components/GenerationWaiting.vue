<script setup lang="ts">
import { Sparkles } from 'lucide-vue-next'
import type { GenerationQuip } from '@/lib/generation-quips'

defineProps<{
  status: 'queued' | 'processing'
  quip: GenerationQuip
  compact?: boolean
  hint?: string | null
}>()
</script>

<template>
  <div class="generation-waiting" :class="{ 'generation-waiting--compact': compact }">
    <span class="waiting-mark" aria-hidden="true"><Sparkles :size="compact ? 18 : 24" /></span>
    <span class="waiting-status" role="status">
      {{ status === 'queued' ? '排队中' : '生成中' }}
      <span class="waiting-dots" aria-hidden="true"><i /><i /><i /></span>
    </span>
    <span class="waiting-quip-slot" aria-live="off">
      <span :key="quip.sequence" class="waiting-quip">{{ quip.text }}</span>
    </span>
    <template v-if="!compact">
      <span v-if="hint" class="waiting-hint">{{ hint }}</span>
      <span class="waiting-note">结果会自动显示在这里，无需重复提交。</span>
    </template>
  </div>
</template>

<style scoped>
.generation-waiting {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  height: 100%;
  padding: 28px;
  text-align: center;
  overflow: hidden;
  background: var(--bg-surface);
}
.generation-waiting::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent 25%, var(--accent-soft) 50%, transparent 75%);
  background-size: 220% 100%;
  animation: waiting-shimmer 2.1s linear infinite;
  pointer-events: none;
}
.waiting-mark,
.waiting-status,
.waiting-quip-slot,
.waiting-hint,
.waiting-note {
  position: relative;
  z-index: 1;
}
.waiting-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 999px;
  border: 1px solid var(--border-accent);
  background: var(--accent-glow);
  color: var(--accent-strong);
  animation: waiting-breathe 3.2s ease-in-out infinite;
}
.waiting-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 11px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 12px;
  font-weight: 600;
}
.waiting-dots { display: inline-flex; gap: 3px; }
.waiting-dots i { width: 3.5px; height: 3.5px; border-radius: 50%; background: currentColor; animation: waiting-dot 1.5s ease-in-out infinite; }
.waiting-dots i:nth-child(2) { animation-delay: 180ms; }
.waiting-dots i:nth-child(3) { animation-delay: 360ms; }
.waiting-quip-slot {
  display: grid;
  align-items: center;
  width: 100%;
  max-width: 440px;
  min-height: 3.2em;
  margin: 4px 0 6px;
  color: var(--text-primary);
  font-family: var(--font-display);
  font-size: clamp(16px, 1.55vw, 20px);
  font-weight: 600;
  line-height: 1.55;
}
.waiting-quip { display: block; overflow-wrap: anywhere; text-wrap: balance; animation: waiting-reveal 250ms var(--ease-out) both; }
.waiting-hint,
.waiting-note { max-width: 440px; color: var(--text-muted); font-size: 12px; line-height: 1.7; }
.waiting-hint { color: var(--text-secondary); }
.generation-waiting--compact { gap: 6px; padding: 12px; }
.generation-waiting--compact .waiting-mark { width: 28px; height: 28px; }
.generation-waiting--compact .waiting-status { padding: 2px 7px; font-size: 10.5px; }
.generation-waiting--compact .waiting-quip-slot { max-width: 240px; margin: 2px 0 0; font-family: var(--font-body); font-size: 12px; font-weight: 500; }
@media (max-width: 450px) {
  .generation-waiting { padding: 16px; gap: 8px; }
  .waiting-mark { width: 38px; height: 38px; }
  .generation-waiting--compact { padding: 8px; gap: 4px; }
  .generation-waiting--compact .waiting-mark { display: none; }
  .generation-waiting--compact .waiting-quip-slot { font-size: 11.5px; }
}
@keyframes waiting-shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }
@keyframes waiting-reveal { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }
@keyframes waiting-breathe { 0%, 100% { opacity: 0.72; transform: scale(0.96); } 50% { opacity: 1; transform: scale(1.04); } }
@keyframes waiting-dot { 0%, 80%, 100% { opacity: 0.3; transform: translateY(0); } 40% { opacity: 1; transform: translateY(-2px); } }
@media (prefers-reduced-motion: reduce) {
  .generation-waiting::before,
  .waiting-mark,
  .waiting-quip,
  .waiting-dots i { animation: none; }
}
</style>
