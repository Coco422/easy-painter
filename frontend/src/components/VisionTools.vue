<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  AlertCircle,
  Bookmark,
  Check,
  Copy,
  Eye,
  Loader2,
  Palette,
  RefreshCw,
  Sparkles,
  Trash2,
  Undo2,
  X,
} from 'lucide-vue-next'

import BaseDialog from '@/components/ui/BaseDialog.vue'
import { authState } from '@/lib/auth'
import { randomId } from '@/lib/browser-crypto'
import { referenceLabel } from '@/lib/reference-inputs'
import {
  analyze,
  listStyles,
  removeStyle,
  saveStyle,
  type AppliedStyle,
  type StyleCard,
} from '@/lib/vision'

const colorRoles = ['主色', '辅色', '阴影', '高光', '暖调', '环境', '点缀']
const STYLES_EVENT = 'easy-painter:vision-styles-changed'


const props = defineProps<{
  prompt: string
  sources: string[]
  context: string
  maxLength: number
  limit: number
  applied: AppliedStyle | null
  disabled?: boolean
  inspectOnly?: boolean
  optimizeOnly?: boolean
  canvas?: boolean
  canvasAssets?: string[]
}>()

const emit = defineEmits<{
  'update:prompt': [value: string]
  'update:applied': [value: AppliedStyle | null]
}>()

type DialogMode = 'optimize' | 'inspect' | 'styles' | null
type InspectTab = 'reverse' | 'style'

type EnhanceCheck =
  | { allowed: true; mode: 'reuse'; slotLabel: string; badge: string }
  | { allowed: true; mode: 'append'; slotLabel: string; badge: string }
  | { allowed: false; reason: string; badge: string }

const uid = randomId().slice(0, 8)
const dialogTitleId = `vt-dialog-title-${uid}`
const optimizeInputId = `vt-opt-input-${uid}`
const reverseInputId = `vt-rev-input-${uid}`
const styleNameInputId = `vt-style-name-${uid}`
const styleDescInputId = `vt-style-desc-${uid}`

const dialogMode = ref<DialogMode>(null)
const dialogOpen = computed({
  get: () => dialogMode.value !== null,
  set: (value: boolean) => {
    if (!value) closeDialog()
  },
})

const loading = ref(false)
const dialogError = ref('')
const copiedKey = ref('')
let copyTimer: number | undefined
let requestSeq = 0

// Undo snapshot for prompt replacement (optimize / reverse)
const undoPreviousPrompt = ref<string | null>(null)
let lastApplied = ''

// Optimize state
const optimizeDraft = ref('')
const optimizeQuestion = ref('')
const optimizeReady = ref(false)

// Inspect state
const inspectTab = ref<InspectTab>('reverse')
const pickedSource = ref('')
const reverseDraft = ref('')
const reverseQuestion = ref('')
const reverseReadyKey = ref('')

const styleName = ref('')
const styleDesc = ref('')
const styleColors = ref<string[]>([])
const styleSource = ref('')
const styleReadyKey = ref('')
const savedStyleCard = ref<StyleCard | null>(null)

// Style library state
const styles = ref<StyleCard[]>([])
const selectedStyleId = ref<string>('')
const draftEnhanced = ref(false)

const showOptimizeEntry = computed(() => !props.inspectOnly)
const showInspectEntry = computed(() => !props.optimizeOnly && (!props.canvas || props.inspectOnly))
const showStylesEntry = computed(() => !props.inspectOnly && !props.optimizeOnly)
const showUndoEntry = computed(() => !props.inspectOnly && undoPreviousPrompt.value !== null)

const canOptimize = computed(() => !props.disabled && Boolean(props.prompt.trim()))
const canInspect = computed(() => !props.disabled && props.sources.length > 0)

const optimizeOverLimit = computed(() => optimizeDraft.value.length > props.maxLength)
const reverseOverLimit = computed(() => !props.inspectOnly && reverseDraft.value.length > props.maxLength)

const activeSingleSource = computed(() => {
  if (pickedSource.value && props.sources.includes(pickedSource.value)) {
    return pickedSource.value
  }
  return props.sources[0] ?? ''
})

const activeInspectSources = computed(() => activeSingleSource.value ? [activeSingleSource.value] : [])
const activeInspectKey = computed(() => `${inspectTab.value}:${activeInspectSources.value.join('|')}`)
const hasReverseResult = computed(() => reverseReadyKey.value !== '' && reverseReadyKey.value === activeInspectKey.value)
const hasStyleResult = computed(() => styleReadyKey.value !== '' && styleReadyKey.value === activeInspectKey.value)

const selectedStyleCard = computed(() => styles.value.find(item => item.id === selectedStyleId.value) ?? null)

const appliedSlotBadge = computed(() => {
  if (!props.applied?.enhanced) return ''
  const idx = props.sources.indexOf(props.applied.card.source)
  return idx >= 0 ? referenceLabel(idx) : '增强'
})

function safeListStyles(): StyleCard[] {
  try {
    return listStyles()
  } catch {
    return []
  }
}

function refreshStyles() {
  if (dialogMode.value !== 'styles') return
  styles.value = safeListStyles()
  if (selectedStyleId.value && !styles.value.some(item => item.id === selectedStyleId.value)) {
    selectedStyleId.value = styles.value[0]?.id ?? ''
    draftEnhanced.value = false
  }
}

function notifyStylesChanged() {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(STYLES_EVENT))
  }
}

function cleanColors(colors: string[] | undefined): string[] {
  if (!Array.isArray(colors)) return []
  return colors.map(item => String(item).trim()).filter(Boolean).slice(0, 7)
}

function checkEnhance(card: StyleCard): EnhanceCheck {
  if (props.limit <= 0) {
    return { allowed: false, reason: '当前模型不支持参考图', badge: '模型不支持' }
  }
  const src = props.applied?.card.id === card.id && props.applied.enhanced ? props.applied.card.source : card.source
  if (!src) {
    return { allowed: false, reason: '该风格未关联来源图，仅支持纯风格', badge: '无来源图' }
  }
  const existingIndex = props.sources.indexOf(src)
  if (existingIndex >= 0) {
    const slot = referenceLabel(existingIndex)
    return { allowed: true, mode: 'reuse', slotLabel: slot, badge: `复用${slot}` }
  }
  if (!props.canvas || props.canvasAssets?.includes(src)) {
    if (props.sources.length >= props.limit) {
      return {
        allowed: false,
        reason: `参考图已达 ${props.limit} 张上限，无法开启增强`,
        badge: '已达上限',
      }
    }
    const slot = referenceLabel(props.sources.length)
    return { allowed: true, mode: 'append', slotLabel: slot, badge: `占 1 张 · ${slot}` }
  }
  return {
    allowed: false,
    reason: '来源图不在当前参考图中，请先添加为参考图再开启增强',
    badge: '需先加参考图',
  }
}

const selectedEnhanceCheck = computed<EnhanceCheck | null>(() =>
  selectedStyleCard.value ? checkEnhance(selectedStyleCard.value) : null,
)

function closeDialog() {
  requestSeq += 1
  loading.value = false
  dialogError.value = ''
  dialogMode.value = null
}

function openOptimize() {
  if (!canOptimize.value) return
  dialogMode.value = 'optimize'
  dialogError.value = ''
  optimizeDraft.value = ''
  optimizeQuestion.value = ''
  optimizeReady.value = false
  void runOptimize()
}

async function runOptimize() {
  if (!props.prompt.trim()) {
    dialogError.value = '请先输入画面描述。'
    return
  }
  const seq = ++requestSeq
  const reqContext = props.context
  loading.value = true
  dialogError.value = ''
  try {
    const style = props.applied
    const extra = style ? [style.enhanced ? '增强风格 · ' + appliedSlotBadge.value : '纯风格', style.card.description, ...style.card.colors] : []
    const result = await analyze('optimize', props.prompt, [...props.sources], [reqContext, ...extra].join(' · '))
    if (seq !== requestSeq || props.context !== reqContext || dialogMode.value !== 'optimize') return
    const nextPrompt = (result.prompt || '').trim()
    if (!nextPrompt) {
      dialogError.value = '未获取到优化结果，请稍后重试。'
      return
    }
    optimizeDraft.value = nextPrompt
    optimizeQuestion.value = (result.question || '').trim()
    optimizeReady.value = true
  } catch (error) {
    if (seq !== requestSeq || props.context !== reqContext || dialogMode.value !== 'optimize') return
    dialogError.value = error instanceof Error ? error.message : '优化失败，请稍后重试。'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function openInspect() {
  if (!canInspect.value) return
  dialogMode.value = 'inspect'
  dialogError.value = ''
  if (!pickedSource.value || (!props.sources.includes(pickedSource.value))) {
    pickedSource.value = props.sources[0] ?? ''
  }
}

function selectInspectSource(src: string) {
  if (pickedSource.value === src) return
  requestSeq += 1
  loading.value = false
  dialogError.value = ''
  pickedSource.value = src

}

function triggerInspectTab(tab: InspectTab) {
  inspectTab.value = tab
  dialogError.value = ''

  const key = `${tab}:${activeInspectSources.value.join('|')}`
  const alreadyReady = tab === 'reverse' ? reverseReadyKey.value === key : styleReadyKey.value === key
  if (!alreadyReady) {
    void runInspect(tab)
  }
}

async function runInspect(tab: InspectTab = inspectTab.value) {
  const targets = tab === 'style'
    ? (activeSingleSource.value ? [activeSingleSource.value] : [])
    : activeInspectSources.value
  if (!targets.length) {
    dialogError.value = '请先选择要分析的图片。'
    return
  }
  const seq = ++requestSeq
  const reqContext = props.context
  const reqKey = `${tab}:${targets.join('|')}`
  loading.value = true
  dialogError.value = ''
  try {
    const result = await analyze(tab, '', targets, '')
    if (seq !== requestSeq || props.context !== reqContext || dialogMode.value !== 'inspect') return
    if (!targets.every(src => props.sources.includes(src))) return
    if (tab === 'reverse') {
      const nextPrompt = (result.prompt || '').trim()
      if (!nextPrompt) {
        dialogError.value = '未获取到反推结果，请稍后重试。'
        return
      }
      reverseDraft.value = nextPrompt
      reverseQuestion.value = (result.question || '').trim()
      reverseReadyKey.value = reqKey
    } else {
      const desc = (result.description || result.prompt || '').trim()
      const colors = cleanColors(result.colors)
      if (!desc && !colors.length) {
        dialogError.value = '未提取到风格或配色信息，请稍后重试。'
        return
      }
      styleName.value = (result.name || '').trim() || '自定义风格'
      styleDesc.value = desc
      styleColors.value = colors
      styleSource.value = targets[0] ?? ''
      savedStyleCard.value = null
      styleReadyKey.value = reqKey
    }
  } catch (error) {
    if (seq !== requestSeq || props.context !== reqContext || dialogMode.value !== 'inspect') return
    dialogError.value = error instanceof Error ? error.message : '识图失败，请稍后重试。'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function applyPromptDraft(draft: string) {
  const value = draft.trim()
  if (!value || value.length > props.maxLength) return
  lastApplied = value
  undoPreviousPrompt.value = props.prompt
  emit('update:prompt', value)
  closeDialog()
}

function undoAppliedPrompt() {
  if (undoPreviousPrompt.value === null || props.disabled) return
  const previous = undoPreviousPrompt.value
  undoPreviousPrompt.value = null
  emit('update:prompt', previous)
}

function buildExtractedStyleCard(): StyleCard {
  return {
    id: savedStyleCard.value?.id ?? randomId(),
    name: styleName.value.trim() || '自定义风格',
    description: styleDesc.value.trim(),
    colors: cleanColors(styleColors.value),
    source: styleSource.value || activeSingleSource.value,
  }
}

function handleSaveExtractedStyle(): StyleCard | null {
  const card = buildExtractedStyleCard()
  if (!card.description || card.colors.length !== 7) {
    dialogError.value = '请先填写风格特征或提取配色。'
    return null
  }
  try {
    saveStyle(card)
    savedStyleCard.value = card
    refreshStyles()
    notifyStylesChanged()
    return card
  } catch (error) {
    dialogError.value = error instanceof Error ? error.message : '保存风格失败，请检查浏览器存储空间。'
    return null
  }
}

function handleSaveAndApplyStyle() {
  const card = savedStyleCard.value ?? (props.canvas ? buildExtractedStyleCard() : handleSaveExtractedStyle())
  if (!card || !card.description.trim()) return
  emit('update:applied', { card, enhanced: false })
  closeDialog()
}

function extractedStyleCopyText(): string {
  const parts: string[] = []
  if (styleName.value.trim()) parts.push(`风格：${styleName.value.trim()}`)
  if (styleDesc.value.trim()) parts.push(styleDesc.value.trim())
  if (styleColors.value.length) parts.push(`配色：${styleColors.value.join(' ')}`)
  return parts.join('\n')
}

async function copyText(text: string, key: string) {
  if (!text.trim()) return
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = key
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedKey.value = '' }, 1600)
  } catch {
    dialogError.value = '复制失败，请手动选择文字复制。'
  }
}

function openStyles() {
  if (props.disabled) return
  dialogMode.value = 'styles'
  refreshStyles()
  dialogError.value = ''
  if (props.applied && styles.value.some(item => item.id === props.applied?.card.id)) {
    selectedStyleId.value = props.applied.card.id
    const check = checkEnhance(props.applied.card)
    draftEnhanced.value = props.applied.enhanced && check.allowed
  } else {
    selectedStyleId.value = styles.value[0]?.id ?? ''
    draftEnhanced.value = false
  }
  dialogMode.value = 'styles'
}

function selectStyleCard(card: StyleCard) {
  selectedStyleId.value = card.id
  if (props.applied?.card.id === card.id) {
    const check = checkEnhance(card)
    draftEnhanced.value = props.applied.enhanced && check.allowed
  } else {
    draftEnhanced.value = false
  }
}

function setDraftEnhanced(enabled: boolean) {
  if (!selectedStyleCard.value) return
  if (enabled && !checkEnhance(selectedStyleCard.value).allowed) return
  draftEnhanced.value = enabled
}

function applySelectedStyle() {
  const card = selectedStyleCard.value
  if (!card) return
  const check = checkEnhance(card)
  const reuse = draftEnhanced.value && props.applied?.card.id === card.id && props.applied.enhanced
  emit('update:applied', { card: reuse ? props.applied!.card : card, enhanced: draftEnhanced.value && check.allowed })
  closeDialog()
}

function clearAppliedStyle() {
  if (props.disabled) return
  emit('update:applied', null)
  if (dialogMode.value === 'styles') closeDialog()
}

function handleDeleteStyle(card: StyleCard) {
  try {
    removeStyle(card.id)
    if (props.applied?.card.id === card.id) {
      emit('update:applied', null)
    }
    refreshStyles()
    notifyStylesChanged()
  } catch (error) {
    dialogError.value = error instanceof Error ? error.message : '删除风格失败。'
  }
}

function switchToExtractFromStyles() {
  dialogError.value = ''
  pickedSource.value = props.sources[0] ?? ''
  inspectTab.value = 'style'
  dialogMode.value = 'inspect'
  if (pickedSource.value && props.sources.length === 1) {
    void runInspect('style')
  }
}

watch(() => props.prompt, value => {
  if (value !== lastApplied) undoPreviousPrompt.value = null
  if (dialogMode.value === 'optimize' || dialogMode.value === 'inspect') closeDialog()
})
watch([() => authState.sessionId, () => props.context, () => props.sources.join('|')], () => {
  requestSeq += 1
  loading.value = false
  dialogError.value = ''
  undoPreviousPrompt.value = null
  optimizeDraft.value = ''
  optimizeQuestion.value = ''
  optimizeReady.value = false
  reverseDraft.value = ''
  reverseQuestion.value = ''
  reverseReadyKey.value = ''
  styleName.value = ''
  styleDesc.value = ''
  styleColors.value = []
  styleSource.value = ''
  styleReadyKey.value = ''
  savedStyleCard.value = null
  styles.value = []
  if (dialogMode.value !== null) {
    dialogMode.value = null
  }
})

watch([() => props.sources, () => props.limit], ([next]) => {
  if (pickedSource.value && !next.includes(pickedSource.value)) {
    pickedSource.value = next[0] ?? ''
    if (dialogMode.value === 'inspect' && loading.value) {
      requestSeq += 1
      loading.value = false
    }
  }
  if (selectedStyleCard.value && draftEnhanced.value && !checkEnhance(selectedStyleCard.value).allowed) {
    draftEnhanced.value = false
  }
}, { deep: true })

watch([styleName, styleDesc], () => {
  if (savedStyleCard.value) savedStyleCard.value = null
})

onMounted(() => {
  window.addEventListener(STYLES_EVENT, refreshStyles)
  window.addEventListener('storage', refreshStyles)
})

onBeforeUnmount(() => {
  requestSeq += 1
  window.clearTimeout(copyTimer)
  window.removeEventListener(STYLES_EVENT, refreshStyles)
  window.removeEventListener('storage', refreshStyles)
})
</script>

<template>
  <span class="vt-bar" :class="{ 'vt-compact': canvas && inspectOnly }">
    <button
      v-if="showOptimizeEntry"
      type="button"
      class="vt-trigger"
      :title="canOptimize ? '优化提示词' : '先填写描述再优化'"
      :disabled="!canOptimize"
      @click="openOptimize"
    >
      <Sparkles :size="14" aria-hidden="true" />
      <span>优化</span>
    </button>

    <button
      v-if="showInspectEntry && sources.length"
      type="button"
      class="vt-trigger"
      :title="canInspect ? '识图反推或提取风格配色' : '添加图片后可识图'"
      :disabled="!canInspect"
      @click="openInspect"
    >
      <Eye :size="14" aria-hidden="true" />
      <span>识图</span>
    </button>

    <template v-if="showStylesEntry">
      <button
        v-if="!applied"
        type="button"
        class="vt-trigger"
        title="我的风格库"
        :disabled="disabled"
        @click="openStyles"
      >
        <Palette :size="14" aria-hidden="true" />
        <span>风格</span>
      </button>
      <span v-else class="vt-applied-group">
        <button
          type="button"
          class="vt-trigger vt-trigger--active"
          :title="`已应用风格：${applied.card.name}`"
          :disabled="disabled"
          @click="openStyles"
        >
          <span v-if="applied.card.colors.length" class="vt-mini-swatch" aria-hidden="true">
            <span
              v-for="(color, index) in applied.card.colors.slice(0, 4)"
              :key="`${color}-${index}`"
              :style="{ background: color }"
            />
          </span>
          <span class="vt-applied-name">{{ applied.card.name }}</span>
          <span v-if="applied.enhanced" class="vt-applied-badge">{{ appliedSlotBadge }}</span>
        </button>
        <button
          type="button"
          class="vt-applied-clear"
          aria-label="取消应用风格"
          title="取消应用风格"
          :disabled="disabled"
          @click="clearAppliedStyle"
        >
          <X :size="13" aria-hidden="true" />
        </button>
      </span>
    </template>

    <button
      v-if="showUndoEntry"
      type="button"
      class="vt-trigger vt-trigger--undo"
      title="撤销上次应用的提示词"
      :disabled="disabled"
      @click="undoAppliedPrompt"
    >
      <Undo2 :size="13.5" aria-hidden="true" />
      <span>撤销</span>
    </button>
  </span>

  <Teleport to="body"><BaseDialog v-model:open="dialogOpen" :aria-labelledby="dialogTitleId">
    <section v-if="dialogMode === 'optimize'" class="vt-dialog">
      <header class="vt-header">
        <h2 :id="dialogTitleId">优化提示词</h2>
        <button type="button" class="vt-close" aria-label="关闭" @click="closeDialog">
          <X :size="18" aria-hidden="true" />
        </button>
      </header>

      <div class="vt-body">
        <div v-if="loading" class="vt-loading" role="status">
          <Loader2 :size="20" class="vt-spin" aria-hidden="true" />
          <span>正在优化描述…</span>
        </div>

        <div v-else-if="dialogError" class="vt-error" role="alert">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>{{ dialogError }}</span>
          <button type="button" class="vt-btn vt-btn--ghost" @click="runOptimize">
            <RefreshCw :size="13.5" aria-hidden="true" />重试
          </button>
        </div>

        <template v-else-if="optimizeReady">
          <p v-if="optimizeQuestion" class="vt-question">{{ optimizeQuestion }}</p>
          <div class="vt-field">
            <div class="vt-field-head">
              <label :for="optimizeInputId">可编辑预览</label>
              <span class="vt-count" :class="{ over: optimizeOverLimit }">{{ optimizeDraft.length }} / {{ maxLength }}</span>
            </div>
            <textarea
              :id="optimizeInputId"
              v-model="optimizeDraft"
              rows="5"
              class="vt-textarea"
              placeholder="优化后的提示词"
            />
            <p v-if="optimizeOverLimit" class="vt-inline-error" role="alert">
              超过 {{ maxLength }} 字上限，请精简后再应用。
            </p>
          </div>
        </template>
      </div>

      <footer v-if="optimizeReady && !loading" class="vt-footer">
        <button type="button" class="vt-btn vt-btn--ghost" @click="copyText(optimizeDraft, 'opt')">
          <Check v-if="copiedKey === 'opt'" :size="14" aria-hidden="true" />
          <Copy v-else :size="14" aria-hidden="true" />
          {{ copiedKey === 'opt' ? '已复制' : '复制' }}
        </button>
        <button type="button" class="vt-btn vt-btn--ghost" @click="runOptimize">
          <RefreshCw :size="14" aria-hidden="true" />重试
        </button>
        <button
          type="button"
          class="vt-btn vt-btn--primary vt-footer-primary"
          :disabled="!optimizeDraft.trim() || optimizeOverLimit"
          @click="applyPromptDraft(optimizeDraft)"
        >
          应用到输入框
        </button>
      </footer>
    </section>

    <section v-else-if="dialogMode === 'inspect'" class="vt-dialog">
      <header class="vt-header">
        <h2 :id="dialogTitleId">识图</h2>
        <button type="button" class="vt-close" aria-label="关闭" @click="closeDialog">
          <X :size="18" aria-hidden="true" />
        </button>
      </header>

      <div class="vt-body">
        <div v-if="sources.length > 1" class="vt-source-row" role="group" aria-label="选择来源图">
          <span class="vt-row-label">来源图</span>
          <div class="vt-pill-group">
            <button
              v-for="(src, index) in sources"
              :key="src"
              type="button"
              class="vt-pill"
              :aria-pressed="pickedSource === src"
              :disabled="loading"
              @click="selectInspectSource(src)"
            >
              {{ referenceLabel(index) }}
            </button>
          </div>
        </div>

        <div class="vt-tabs" role="tablist" aria-label="识图功能">
          <button
            type="button"
            role="tab"
            class="vt-tab"
            :aria-selected="inspectTab === 'reverse'"
            :disabled="loading"
            @click="triggerInspectTab('reverse')"
          >
            反推提示词
          </button>
          <button
            type="button"
            role="tab"
            class="vt-tab"
            :aria-selected="inspectTab === 'style'"
            :disabled="loading"
            @click="triggerInspectTab('style')"
          >
            提取风格与配色
          </button>
        </div>

        <div v-if="loading" class="vt-loading" role="status">
          <Loader2 :size="20" class="vt-spin" aria-hidden="true" />
          <span>{{ inspectTab === 'reverse' ? '正在反推提示词…' : '正在提取风格与配色…' }}</span>
        </div>

        <div v-else-if="dialogError" class="vt-error" role="alert">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>{{ dialogError }}</span>
          <button type="button" class="vt-btn vt-btn--ghost" @click="runInspect(inspectTab)">
            <RefreshCw :size="13.5" aria-hidden="true" />重试
          </button>
        </div>

        <template v-else-if="inspectTab === 'reverse'">
          <div v-if="!hasReverseResult" class="vt-idle">
            <button type="button" class="vt-btn vt-btn--primary" @click="runInspect('reverse')">
              <Sparkles :size="14" aria-hidden="true" />开始反推
            </button>
          </div>
          <template v-else>
            <p v-if="reverseQuestion" class="vt-question">{{ reverseQuestion }}</p>
            <div class="vt-field">
              <div class="vt-field-head">
                <label :for="reverseInputId">反推结果</label>
                <span v-if="!inspectOnly" class="vt-count" :class="{ over: reverseOverLimit }">
                  {{ reverseDraft.length }} / {{ maxLength }}
                </span>
              </div>
              <textarea
                :id="reverseInputId"
                v-model="reverseDraft"
                rows="5"
                class="vt-textarea"
                placeholder="反推的画面描述"
              />
              <p v-if="reverseOverLimit" class="vt-inline-error" role="alert">
                超过 {{ maxLength }} 字上限，请精简后再应用。
              </p>
            </div>
          </template>
        </template>

        <template v-else>
          <div v-if="!hasStyleResult" class="vt-idle">
            <button type="button" class="vt-btn vt-btn--primary" @click="runInspect('style')">
              <Palette :size="14" aria-hidden="true" />提取风格与配色
            </button>
          </div>
          <template v-else>
            <div v-if="styleColors.length" class="vt-palette">
              <div class="vt-palette-chips">
                <button
                  v-for="(color, index) in styleColors"
                  :key="`chip-${color}-${index}`"
                  type="button"
                  class="vt-color-chip"
                  :title="`${colorRoles[index]} · 复制 ${color}`" :aria-label="`${colorRoles[index]} · 复制 ${color}`"
                  @click="copyText(color, `color-${index}`)"
                >
                  <span class="vt-color-dot" :style="{ background: color }" aria-hidden="true" />
                  <span>{{ copiedKey === `color-${index}` ? '已复制' : color }}</span>
                </button>
              </div>
            </div>

            <div class="vt-field">
              <label :for="styleNameInputId">风格短名</label>
              <input
                :id="styleNameInputId"
                v-model="styleName"
                type="text"
                maxlength="32"
                class="vt-input"
                placeholder="例如：胶片暖调"
              />
            </div>

            <div class="vt-field">
              <label :for="styleDescInputId">风格描述</label>
              <textarea
                :id="styleDescInputId"
                v-model="styleDesc" maxlength="800"
                rows="3"
                class="vt-textarea"
                placeholder="提取出的视觉风格特征"
              />
            </div>

            <p v-if="savedStyleCard" class="vt-saved-note" role="status">
              <Check :size="14" aria-hidden="true" />已保存风格
            </p>
          </template>
        </template>
      </div>

      <footer v-if="!loading && inspectTab === 'reverse' && hasReverseResult" class="vt-footer">
        <button type="button" class="vt-btn vt-btn--ghost" @click="copyText(reverseDraft, 'rev')">
          <Check v-if="copiedKey === 'rev'" :size="14" aria-hidden="true" />
          <Copy v-else :size="14" aria-hidden="true" />
          {{ copiedKey === 'rev' ? '已复制' : '复制文字' }}
        </button>
        <button type="button" class="vt-btn vt-btn--ghost" @click="runInspect('reverse')">
          <RefreshCw :size="14" aria-hidden="true" />重试
        </button>
        <button
          v-if="!inspectOnly"
          type="button"
          class="vt-btn vt-btn--primary vt-footer-primary"
          :disabled="!reverseDraft.trim() || reverseOverLimit"
          @click="applyPromptDraft(reverseDraft)"
        >
          应用到输入框
        </button>
      </footer>

      <footer v-else-if="!loading && inspectTab === 'style' && hasStyleResult" class="vt-footer">
        <button type="button" class="vt-btn vt-btn--ghost" @click="copyText(extractedStyleCopyText(), 'style')">
          <Check v-if="copiedKey === 'style'" :size="14" aria-hidden="true" />
          <Copy v-else :size="14" aria-hidden="true" />
          {{ copiedKey === 'style' ? '已复制' : '复制文字' }}
        </button>
        <button type="button" class="vt-btn vt-btn--ghost" @click="runInspect('style')">
          <RefreshCw :size="14" aria-hidden="true" />重试
        </button>
        <button
          type="button"
          class="vt-btn"
          :class="inspectOnly && !canvas ? 'vt-btn--primary vt-footer-primary' : 'vt-btn--ghost'"
          :disabled="Boolean(savedStyleCard)"
          @click="handleSaveExtractedStyle"
        >
          <Check v-if="savedStyleCard" :size="14" aria-hidden="true" />
          <Bookmark v-else :size="14" aria-hidden="true" />
          {{ savedStyleCard ? '已保存' : '保存风格' }}
        </button>
        <button
          v-if="!inspectOnly || canvas"
          type="button"
          class="vt-btn vt-btn--primary vt-footer-primary"
          :disabled="!styleDesc.trim()"
          @click="handleSaveAndApplyStyle"
        >
          {{ canvas ? '加入画布' : savedStyleCard ? '应用风格' : '保存并应用' }}
        </button>
      </footer>
    </section>

    <section v-else-if="dialogMode === 'styles'" class="vt-dialog">
      <header class="vt-header">
        <h2 :id="dialogTitleId">我的风格</h2>
        <button type="button" class="vt-close" aria-label="关闭" @click="closeDialog">
          <X :size="18" aria-hidden="true" />
        </button>
      </header>

      <div class="vt-body">
        <p v-if="dialogError" class="vt-error" role="alert">
          <AlertCircle :size="16" aria-hidden="true" />
          <span>{{ dialogError }}</span>
        </p>

        <div v-if="!styles.length" class="vt-empty">
          <p>暂无已保存的风格</p>
          <button
            v-if="sources.length > 0"
            type="button"
            class="vt-btn vt-btn--primary"
            @click="switchToExtractFromStyles"
          >
            <Palette :size="14" aria-hidden="true" />去识图提取
          </button>
        </div>

        <template v-else>
          <div class="vt-style-grid" role="listbox" aria-label="风格库">
            <div
              v-for="card in styles"
              :key="card.id"
              class="vt-style-card"
              :class="{
                selected: selectedStyleId === card.id,
                applied: applied?.card.id === card.id,
              }"
              role="option"
              tabindex="0"
              :aria-selected="selectedStyleId === card.id"
              @click="selectStyleCard(card)"
              @keydown.enter.prevent="selectStyleCard(card)"
              @keydown.space.prevent="selectStyleCard(card)"
            >
              <div class="vt-card-strip" aria-hidden="true">
                <span
                  v-for="(color, index) in card.colors.slice(0, 7)"
                  :key="`${card.id}-${index}`"
                  :style="{ background: color }"
                />
                <span v-if="!card.colors.length" class="vt-card-strip-fallback" />
              </div>
              <div class="vt-card-foot">
                <span class="vt-card-name" :title="card.name">{{ card.name }}</span>
                <button
                  type="button"
                  class="vt-card-del"
                  :aria-label="`删除风格 ${card.name}`"
                  title="删除风格"
                  @click.stop="handleDeleteStyle(card)"
                >
                  <Trash2 :size="12.5" aria-hidden="true" />
                </button>
              </div>
              <span v-if="applied?.card.id === card.id" class="vt-card-check" aria-hidden="true">
                <Check :size="11" :stroke-width="2.6" />
              </span>
            </div>
          </div>

          <div v-if="selectedStyleCard && selectedEnhanceCheck" class="vt-style-mode">
            <div class="vt-mode-row" role="group" aria-label="风格应用方式">
              <button
                type="button"
                class="vt-mode-option"
                :aria-pressed="!draftEnhanced"
                @click="setDraftEnhanced(false)"
              >
                <strong>纯风格</strong>
                <small>仅文本风格</small>
              </button>
              <button
                type="button"
                class="vt-mode-option"
                :aria-pressed="draftEnhanced"
                :disabled="!selectedEnhanceCheck.allowed"
                @click="setDraftEnhanced(true)"
              >
                <strong>图生增强</strong>
                <small>{{ selectedEnhanceCheck.badge }}</small>
              </button>
            </div>
            <p v-if="!selectedEnhanceCheck.allowed" class="vt-mode-hint">
              {{ selectedEnhanceCheck.reason }}
            </p>
          </div>
        </template>
      </div>

      <footer v-if="styles.length" class="vt-footer">
        <button
          v-if="applied"
          type="button"
          class="vt-btn vt-btn--ghost"
          @click="clearAppliedStyle"
        >
          取消风格
        </button>
        <button
          type="button"
          class="vt-btn vt-btn--primary vt-footer-primary"
          :disabled="!selectedStyleCard"
          @click="applySelectedStyle"
        >
          应用风格
        </button>
      </footer>
    </section>
  </BaseDialog></Teleport>
</template>

<style scoped>
.vt-bar {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
  max-width: 100%;
}

.vt-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 29px;
  padding: 0 9px;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--bg-surface);
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  flex: none;
  transition: background 140ms, border-color 140ms, color 140ms;
}

.vt-compact .vt-trigger { border-radius: 999px; box-shadow: var(--shadow-sm); }
.vt-trigger:hover:not(:disabled) {
  border-color: var(--border-accent);
  background: var(--bg-hover);
  color: var(--accent-strong);
}

.vt-trigger:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.vt-trigger--active {
  border-color: var(--border-accent);
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
  max-width: 180px;
}

.vt-trigger--undo {
  border-color: var(--border-accent);
  background: var(--accent-glow);
  color: var(--accent-strong);
}

.vt-applied-group {
  display: inline-flex;
  align-items: stretch;
  min-width: 0;
  max-width: 100%;
}

.vt-applied-clear {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 29px;
  padding: 0 6px;
  border: 1px solid var(--border-accent);
  border-left: 0;
  border-radius: 0 7px 7px 0;
  background: var(--accent-soft);
  color: var(--accent-strong);
  cursor: pointer;
  transition: background 140ms;
}

.vt-applied-clear:hover:not(:disabled) {
  background: var(--bg-hover);
}

.vt-applied-clear:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.vt-mini-swatch {
  display: inline-flex;
  width: 18px;
  height: 11px;
  border-radius: 3px;
  overflow: hidden;
  border: 1px solid var(--border-strong);
  flex: none;
}

.vt-mini-swatch > span {
  flex: 1;
}

.vt-applied-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.vt-applied-badge {
  flex: none;
  padding: 1px 5px;
  border-radius: 999px;
  background: var(--bg-surface);
  color: var(--accent-strong);
  font: 600 10px/1.3 var(--font-mono);
}

/* ---- Dialog ---- */
.vt-dialog {
  width: min(520px, calc(100vw - 28px));
  max-height: min(86dvh, 720px);
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
}

.vt-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}

.vt-header h2 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 600;
  color: var(--text-primary);
}

.vt-close {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  transition: background 140ms, border-color 140ms, color 140ms;
}

.vt-close:hover {
  border-color: var(--border-accent);
  background: var(--bg-hover);
  color: var(--text-primary);
}

.vt-body {
  display: grid;
  gap: 12px;
  padding: 16px 18px;
  overflow-y: auto;
}

.vt-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 18px;
  border-top: 1px solid var(--border);
  background: var(--bg-input);
}

.vt-footer-primary {
  margin-left: auto;
}

.vt-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 36px;
  padding: 0 13px;
  border-radius: var(--radius-sm);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms, border-color 140ms, filter 140ms;
}

.vt-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.vt-btn--ghost {
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
}

.vt-btn--ghost:hover:not(:disabled) {
  border-color: var(--border-strong);
  background: var(--bg-hover);
  color: var(--text-primary);
}

.vt-btn--primary {
  border: 0;
  background: var(--cta-bg);
  color: var(--cta-text);
  box-shadow: var(--cta-shadow);
}

.vt-btn--primary:hover:not(:disabled) {
  background: var(--cta-bg-hover);
  filter: brightness(1.03);
}

.vt-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 112px;
  color: var(--text-secondary);
  font-size: 13px;
}

.vt-spin {
  color: var(--accent-strong);
  animation: vt-spin 900ms linear infinite;
}

@keyframes vt-spin {
  to { transform: rotate(360deg); }
}

.vt-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, var(--error) 30%, transparent);
  background: var(--error-soft);
  color: var(--error);
  font-size: 12.5px;
  line-height: 1.5;
}

.vt-error > span {
  flex: 1 1 160px;
}

.vt-question {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-accent);
  background: var(--accent-glow);
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.55;
}

.vt-field {
  display: grid;
  gap: 6px;
}

.vt-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.vt-field label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
}

.vt-count {
  font: 500 11.5px var(--font-mono);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.vt-count.over {
  color: var(--error);
}

.vt-textarea,
.vt-input {
  width: 100%;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-primary);
  font: 13.5px/1.65 var(--font-body);
  outline: none;
  transition: border-color 140ms, box-shadow 140ms;
}

.vt-textarea {
  padding: 10px 12px;
  resize: vertical;
  min-height: 82px;
}

.vt-input {
  height: 36px;
  padding: 0 11px;
}

.vt-textarea:focus,
.vt-input:focus {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.vt-inline-error {
  margin: 0;
  color: var(--error);
  font-size: 12px;
}

.vt-source-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.vt-row-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
}

.vt-pill-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.vt-pill {
  min-height: 30px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-input);
  color: var(--text-secondary);
  font: 500 12px var(--font-body);
  cursor: pointer;
  transition: border-color 140ms, background 140ms, color 140ms;
}

.vt-pill[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-weight: 600;
}

.vt-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  padding: 4px;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

.vt-tab {
  min-height: 34px;
  padding: 0 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font: 500 12.5px var(--font-body);
  cursor: pointer;
  transition: background 140ms, color 140ms, box-shadow 140ms;
}

.vt-tab[aria-selected='true'] {
  background: var(--bg-surface);
  color: var(--accent-strong);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

.vt-idle,
.vt-empty {
  display: grid;
  place-items: center;
  gap: 10px;
  min-height: 112px;
  padding: 16px;
  border: 1px dashed var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-input);
  text-align: center;
}

.vt-empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-muted);
}

/* ---- Extracted Palette ---- */
.vt-palette {
  display: grid;
  gap: 8px;
}

.vt-palette-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.vt-color-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 28px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-input);
  color: var(--text-secondary);
  font: 500 11px var(--font-mono);
  cursor: pointer;
}

.vt-color-chip:hover {
  border-color: var(--border-accent);
  color: var(--text-primary);
}

.vt-color-dot {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
}

.vt-saved-note {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  color: var(--success);
  font-size: 12px;
  font-weight: 500;
}

/* ---- 3-column Style Library ---- */
.vt-style-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.vt-style-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  overflow: hidden;
  cursor: pointer;
  outline: none;
  transition: border-color 140ms, box-shadow 140ms, background 140ms;
}

.vt-style-card:hover {
  border-color: var(--border-accent);
  background: var(--bg-elevated);
}

.vt-style-card.selected {
  border-color: var(--accent);
  background: var(--accent-glow);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.vt-card-strip {
  display: flex;
  height: 24px;
  width: 100%;
  border-bottom: 1px solid var(--border-subtle);
}

.vt-card-strip > span {
  flex: 1;
}

.vt-card-strip-fallback {
  background: linear-gradient(90deg, var(--bg-elevated), var(--bg-hover));
}

.vt-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  padding: 6px 6px 6px 8px;
  min-width: 0;
}

.vt-card-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-primary);
}

.vt-card-del {
  display: grid;
  place-items: center;
  flex: none;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background 140ms, color 140ms;
}

.vt-card-del:hover {
  background: var(--error-soft);
  color: var(--error);
}

.vt-card-check {
  position: absolute;
  top: 4px;
  right: 4px;
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--accent);
  color: var(--text-inverse);
  box-shadow: var(--shadow-sm);
}

.vt-style-mode {
  display: grid;
  gap: 6px;
  padding-top: 4px;
  border-top: 1px solid var(--border-subtle);
}

.vt-mode-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.vt-mode-option {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms, background 140ms;
}

.vt-mode-option strong {
  font-size: 12.5px;
  font-weight: 600;
}

.vt-mode-option small {
  font-size: 11px;
  color: var(--text-muted);
}

.vt-mode-option[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.vt-mode-option[aria-pressed='true'] strong,
.vt-mode-option[aria-pressed='true'] small {
  color: var(--accent-strong);
}

.vt-mode-option:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.vt-mode-hint {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--text-muted);
}

.vt-trigger:focus-visible,
.vt-applied-clear:focus-visible,
.vt-close:focus-visible,
.vt-btn:focus-visible,
.vt-pill:focus-visible,
.vt-tab:focus-visible,
.vt-style-card:focus-visible,
.vt-mode-option:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

@media (pointer: coarse) {
  .vt-trigger,
  .vt-applied-clear {
    min-height: 40px;
  }
  .vt-btn,
  .vt-tab,
  .vt-pill {
    min-height: 40px;
  }
  .vt-textarea,
  .vt-input {
    font-size: 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .vt-spin {
    animation: none;
  }
}
@media (max-width: 520px) {
  .vt-footer { display: grid; grid-template-columns: repeat(2,minmax(0, 1fr)); gap: 6px; }
  .vt-footer .vt-btn { margin: 0; min-height: 40px; padding: 0 6px; }
  .vt-footer .vt-btn:last-child:nth-child(odd) { grid-column: 1 / -1; }
  .vt-textarea, .vt-input { font-size: 16px; }
}
</style>
