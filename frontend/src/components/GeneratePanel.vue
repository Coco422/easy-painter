<script setup lang="ts">
import ProtectedImage from '@/components/ProtectedImage.vue'
import MediaExpiry from '@/components/MediaExpiry.vue'
import { Check, ChevronDown, History, ImagePlus, Loader2, Sparkles, X } from 'lucide-vue-next'
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue'

import BaseDialog from '@/components/ui/BaseDialog.vue'
import VisionTools from '@/components/VisionTools.vue'
import { confirmAction } from '@/composables/useConfirm'

const ReferenceHistoryDrawer = defineAsyncComponent(() => import('@/components/ReferenceHistoryDrawer.vue'))
import { useReferenceImages } from '@/composables/useReferenceImages'
import { useAppliedStyle } from '@/composables/useAppliedStyle'
import { clipboardImages, multiImageHint, referenceLabel } from '@/lib/reference-inputs'
import { ApiError } from '@/lib/api'
import { resolveImageLayout } from '@/lib/image-layout'
import { modelBaseCreditCost, modelCreditCost } from '@/lib/model-pricing'
import { validGenerationCount } from '@/lib/generation-batch'
import { GENERATION_SIZE_OPTIONS } from '@/lib/generation-sizes'
import { buildCreationPrompt, creationInputError, creationLanguages, creationStyles, creationTemplates, type CreationMode } from '@/lib/creation-presets'
import { withStyle } from '@/lib/vision'
import type { BatchCount, ImageSize, PublicModel, ReferenceImageItem } from '@/lib/types'

const props = defineProps<{
  prompt: string
  mode: CreationMode
  selectedModel: string
  selectedSize: ImageSize
  selectedBatchCount: BatchCount
  models: PublicModel[]
  visionEnabled?: boolean
  maxLength: number
  submitting: boolean
  credits: number | null
}>()

const emit = defineEmits<{
  'update:prompt': [value: string]
  'update:mode': [value: CreationMode]
  'update:model': [value: string]
  'update:size': [value: ImageSize]
  'update:batch-count': [value: BatchCount]
  submit: [promptText: string]
}>()

const {
  selected,
  uploading,
  pendingPreviewUrl,
  pendingFilename,
  getObjectUrl,
  releaseObjectUrls,
  uploadAndSelect,
  select,
  deselect,
  clearSelected,
} = useReferenceImages()

const promptLength = computed(() => props.prompt.length)
const promptOverLimit = computed(() => promptLength.value > props.maxLength)
const template = ref('free')
const style = ref('auto')
const language = ref('auto')
const draftEpoch = ref(0)
const submissionError = ref('')
const presetNotice = ref('')
const visionSources = computed(() =>
  props.mode === 'text' ? [] : selected.value.map(item => `ref:${item.id}`),
)
const visionContext = computed(() => [
  { text: '文字生图', reference: '参考生图', edit: '继续修改' }[props.mode], props.selectedSize,
  currentTemplate.value.label, creationStyles.find(item => item.id === style.value)?.label,
  creationLanguages.find(item => item.id === language.value)?.label,
  appliedStyle.value?.card.name,
].filter(Boolean).join(' · '))
const baseFinalPrompt = computed(() => buildCreationPrompt(props.prompt, {
  mode: props.mode, template: template.value, style: style.value, language: language.value,
}))
const { appliedStyle, styleSyncing, styleError, missingStyle, clearStyle, handleAppliedStyleChange } = useAppliedStyle({
  sources: () => visionSources.value,
  limit: () => referenceLimit.value,
  include: item => { select(item, referenceLimit.value); if (props.mode === 'text') emit('update:mode', 'reference') },
  exclude: deselect,
})
const finalPrompt = computed(() =>
  !missingStyle.value && baseFinalPrompt.value
    ? withStyle(baseFinalPrompt.value, appliedStyle.value, visionSources.value)
    : '',
)
const currentTemplate = computed(() => creationTemplates.find(item => item.id === template.value) ?? creationTemplates[0])
const currentModelLabel = computed(() => selectedModelConfig.value?.label ?? '暂无可用模型')
const editMode = computed(() => props.mode === 'edit')
const templateOptions = computed(() => creationTemplates.map(item => ({ label: item.label, value: item.id })))
const styleOptions = computed(() => creationStyles.map(item => ({ label: item.label, value: item.id })))
const languageOptions = computed(() => creationLanguages.map(item => ({ label: item.label, value: item.id })))
const modelOptions = computed(() => props.models.filter(item => item.enabled).map(model => ({
  label: `${model.label} · ${modelCreditCost(model, props.selectedSize)} 丝${props.mode !== 'text' && model.supports_reference_image === false ? '（不支持参考图）' : ''}`,
  value: model.id,
  disabled: !modelSupportsCurrentInput(model),
})))
const activePresets = computed(() => editMode.value ? [] : [
  { id: 'template', label: currentTemplate.value.label, active: template.value !== 'free' },
  { id: 'style', label: creationStyles.find(item => item.id === style.value)?.label ?? '', active: style.value !== 'auto' },
  { id: 'language', label: creationLanguages.find(item => item.id === language.value)?.label ?? '', active: language.value !== 'auto' },
].filter(item => item.active))

function applyTemplate(id: string) {
  const item = creationTemplates.find(entry => entry.id === id)
  if (!item) return
  template.value = id
  if (!props.prompt.trim()) {
    emit('update:prompt', item.example)
    presetNotice.value = `已填入${item.label}示例，可以继续修改。`
  } else {
    presetNotice.value = `已选择${item.label}，保留了你写的描述。`
  }
}
const promptInput = ref<HTMLTextAreaElement | null>(null)
const isUploading = computed(() => uploading.value || uploadingBatch.value || styleSyncing.value)
function resetDraft() {
  if (props.submitting || isUploading.value || styleSyncing.value) return false
  clearStyle()
  draftEpoch.value += 1
  template.value = 'free'
  style.value = 'auto'
  language.value = 'auto'
  submissionError.value = ''
  presetNotice.value = ''
  referenceError.value = ''
  drawerOpen.value = false
  sizePickerOpen.value = false
  clearSelected()
  emit('update:prompt', '')
  emit('update:mode', 'text')
  return true
}
function focusPrompt() { promptInput.value?.focus({ preventScroll: true }) }
defineExpose({ applyTemplate, resetDraft, focusPrompt, isUploading })
const sizeOptions = GENERATION_SIZE_OPTIONS
const batchOptions: BatchCount[] = [1, 2, 4]

const fileInput = ref<HTMLInputElement | null>(null)
const isDragging = ref(false)
const drawerOpen = ref(false)
const drawerMounted = ref(false)
const sizePickerOpen = ref(false)

function openReferenceDrawer() {
  drawerMounted.value = true
  drawerOpen.value = true
}
const referenceError = ref('')
const uploadingBatch = ref(false)
const referenceLimit = computed(() => selectedModelConfig.value?.supports_reference_image === false ? 0 : (selectedModelConfig.value?.max_reference_images ?? 5))
const visionLimit = computed(() =>
  props.mode === 'text' && selected.value.length > 0
    ? Math.max(0, referenceLimit.value - selected.value.length)
    : referenceLimit.value,
)
const referencesOverLimit = computed(() => props.mode !== 'text' && selected.value.length > referenceLimit.value)
const selectedSizeOption = computed(() => sizeOptions.find((option) => option.value === props.selectedSize) ?? sizeOptions[0])
const selectedSizeLayout = computed(() => resolveImageLayout(selectedSizeOption.value.value))
const selectedModelConfig = computed(() => props.models.find((model) => model.id === props.selectedModel))
const unitCost = computed(() => modelCreditCost(selectedModelConfig.value, props.selectedSize))
const baseUnitCost = computed(() => modelBaseCreditCost(selectedModelConfig.value, props.selectedSize))
const hasDiscount = computed(() => baseUnitCost.value !== unitCost.value)
const estimatedCost = computed(() => unitCost.value * props.selectedBatchCount)
const estimatedBalance = computed(() => props.credits === null ? null : props.credits - estimatedCost.value)
const insufficientCredits = computed(() => estimatedBalance.value !== null && estimatedBalance.value < 0)

onBeforeUnmount(() => {
  releaseObjectUrls()
})

function handleSubmit() {
  if (missingStyle.value || uploading.value || uploadingBatch.value || styleSyncing.value || referencesOverLimit.value || props.submitting) return
  if (!validGenerationCount(props.selectedBatchCount)) { submissionError.value = '生成数量需为正整数。'; return }
  submissionError.value = creationInputError(props.mode, props.prompt, finalPrompt.value, selected.value.length, props.maxLength)
  if (!submissionError.value) emit('submit', finalPrompt.value)
}

async function handleUpload(file: File) {
  if (uploading.value) {
    referenceError.value = '已有参考图正在上传，请稍候。'
    return
  }
  referenceError.value = ''
  try {
    await uploadAndSelect(file, false, referenceLimit.value)
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.detail?.max_reference_images) {
      const limit = error.detail.max_reference_images as number
      const current = error.detail.current_count as number | undefined
      const evict = error.detail.evict_count as number | undefined
      const summary = current === undefined ? `参考图已达到 ${limit} 张上限。` : `当前已有 ${current}/${limit} 张参考图。`
      const confirmed = await confirmAction({
        title: '参考图已达数量上限',
        description: `${summary}\n继续上传将自动淘汰最早上传的 ${evict ?? 1} 张参考图，此操作不可恢复。`,
        confirmText: '淘汰并继续上传',
        tone: 'danger',
      })
      if (confirmed) {
        try {
          await uploadAndSelect(file, true, referenceLimit.value)
          return
        } catch (retryError) {
          referenceError.value = retryError instanceof Error ? retryError.message : '参考图上传失败，请稍后重试。'
          return
        }
      }
      referenceError.value = '已取消上传；你可以先在参考图历史中手动整理。'
      return
    }
    referenceError.value = error instanceof Error ? error.message : '参考图上传失败，请稍后重试。'
  }
}

async function handleFiles(files: File[]) {
  if (!files.length) return
  if (uploadingBatch.value || uploading.value || props.submitting) return
  if (selected.value.length + files.length > referenceLimit.value) {
    referenceError.value = `当前模型单次最多支持 ${referenceLimit.value} 张参考图，已选 ${selected.value.length} 张。`
    return
  }
  uploadingBatch.value = true
  try {
    for (const file of files) {
      await handleUpload(file)
      if (referenceError.value) break
    }
  } finally {
    uploadingBatch.value = false
  }
}

function handlePromptKeydown(event: KeyboardEvent) {
  if (!event.isComposing && !event.repeat && (event.metaKey || event.ctrlKey) && event.key === 'Enter') {
    event.preventDefault()
    handleSubmit()
  }
}

function handlePaste(event: ClipboardEvent) {
  const files = clipboardImages(event.clipboardData)
  if (files.length) {
    event.preventDefault()
    void handleFiles(files)
  }
}

function handleDragOver() {
  isDragging.value = true
}

function handleDragLeave(event: DragEvent) {
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) {
    isDragging.value = false
  }
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  void handleFiles(Array.from(event.dataTransfer?.files ?? []).filter((entry) => entry.type.startsWith('image/')))
}

function handleReferenceFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  void handleFiles(files)
}

function openReferencePicker() {
  fileInput.value?.click()
}

function handleSelect(item: ReferenceImageItem) {
  referenceError.value = ''
  try { select(item, referenceLimit.value) }
  catch (error) { referenceError.value = error instanceof Error ? error.message : '选择失败。' }
}

function modelSupportsCurrentInput(model: PublicModel) {
  return model.enabled && (props.mode === 'text' || model.supports_reference_image !== false)
}

function updateTemplate(value: string | number | null) {
  if (typeof value !== 'string') return
  template.value = value
  presetNotice.value = ''
}

function updateStyle(value: string | number | null) {
  if (typeof value === 'string') style.value = value
}

function updateLanguage(value: string | number | null) {
  if (typeof value === 'string') language.value = value
}

function updateModel(value: string | number | null) {
  if (typeof value === 'string') emit('update:model', value)
}

function sizeSupportedBySelectedModel(size: ImageSize) {
  const model = selectedModelConfig.value
  return !model?.supported_sizes.length || model.supported_sizes.includes(size)
}

function sizePreviewStyle(size: ImageSize) {
  const layout = resolveImageLayout(size)
  return {
    aspectRatio: layout.aspectRatio,
    '--image-ratio': layout.ratio,
  }
}

function openSizePicker() {
  sizePickerOpen.value = true
}

function chooseSize(size: ImageSize) {
  if (!sizeSupportedBySelectedModel(size)) return
  emit('update:size', size)
  sizePickerOpen.value = false
}

watch([() => props.prompt, () => props.mode, template, style, language, selected, appliedStyle], () => { submissionError.value = '' })

function removePreset(id: string) {
  if (id === 'template') template.value = 'free'
  if (id === 'style') style.value = 'auto'
  if (id === 'language') language.value = 'auto'
}
</script>

<template>
  <div class="generate-panel" id="create">
    <div class="composer-section">
      <div class="composer-head">
        <label for="creation-prompt" class="composer-title">{{ editMode ? '修改要求' : '画面描述' }}</label>
        <span class="char-count" :class="{ over: promptOverLimit }">{{ promptLength }} / {{ maxLength }}</span>
      </div>
      <div
        class="prompt-card"
        :class="{ dragging: isDragging, 'is-submitting': submitting }"
        @paste="handlePaste"
        @dragover.prevent="handleDragOver"
        @dragleave="handleDragLeave"
        @drop.prevent="handleDrop"
      >
        <textarea
          ref="promptInput"
          id="creation-prompt"
          :value="prompt"
          :disabled="submitting"
          class="prompt-textarea"
          :placeholder="mode !== 'text' && selected.length > 1 ? multiImageHint : editMode ? '例如：将标题改成英文，保留其他内容与布局' : '描述你想看到的画面。像和画师聊天一样写，也可以粘贴或拖入参考图。'"
          @keydown="handlePromptKeydown"
          @input="emit('update:prompt', ($event.target as HTMLTextAreaElement).value)"
        />

        <div v-if="selected.length || uploading" class="reference-chips">
          <div v-for="(item, index) in selected" :key="item.id" class="reference-chip">
            <ProtectedImage :src="getObjectUrl(item.id) || item.thumbnail_url" :expires-at="item.media_expires_at" :alt="item.filename" />
            <span class="reference-chip-details">
              <span class="reference-chip-name">{{ referenceLabel(index) }} · {{ item.filename }}</span>
              <MediaExpiry class="selected-reference-expiry" state="available" :expires-at="item.media_expires_at" />
            </span>
            <button type="button" :aria-label="`取消使用参考图 ${index + 1}`" :disabled="submitting || uploadingBatch" @click="deselect(item.id)">
              <X :size="14" />
            </button>
          </div>
          <div v-if="uploading" class="reference-chip uploading">
            <img v-if="pendingPreviewUrl" :src="pendingPreviewUrl" :alt="pendingFilename" />
            <span class="reference-chip-name">{{ pendingFilename }}</span>
            <Loader2 :size="16" class="reference-chip-spinner" />
          </div>
        </div>
        <p v-if="selected.length || mode !== 'text'" class="reference-count" :class="{ 'reference-error': referencesOverLimit }" aria-live="polite">
          {{ mode === 'text' && selected.length ? `已保留 ${selected.length} 张参考图，本次不会使用` : `${selected.length} / ${referenceLimit} 张参考图` }}{{ referencesOverLimit ? '，请移除多余图片后提交' : '' }}
        </p>
        <p v-if="referenceError" class="reference-error">{{ referenceError }}</p>
        <p v-if="styleError" class="reference-error" role="alert">{{ styleError }}</p>

        <div class="prompt-toolbar">
          <button
            type="button"
            class="prompt-tool-button"
            title="上传参考图"
            aria-label="上传参考图"
            :disabled="uploading || uploadingBatch || submitting || selected.length >= referenceLimit"
            @click="openReferencePicker"
          >
            <ImagePlus :size="15" />
            <span>参考图</span>
          </button>
          <button
            type="button"
            class="prompt-tool-button"
            title="参考图历史"
            aria-label="参考图历史"
            :disabled="uploading || uploadingBatch || submitting"
            @click="openReferenceDrawer"
          >
            <History :size="15" />
            <span>历史</span>
          </button>
          <VisionTools v-if="visionEnabled" :key="draftEpoch"
            :prompt="prompt"
            :sources="visionSources"
            :context="visionContext"
            :max-length="maxLength"
            :limit="visionLimit"
            :applied="appliedStyle"
            :disabled="submitting || uploading || uploadingBatch || styleSyncing"
            @update:prompt="emit('update:prompt', $event)"
            @update:applied="handleAppliedStyleChange"
          />

        </div>
        <input
          ref="fileInput"
          type="file"
          multiple
          accept="image/png,image/jpeg,image/webp"
          hidden
          @change="handleReferenceFileChange"
        />
      </div>
    </div>

    <ReferenceHistoryDrawer v-if="drawerMounted" v-model:open="drawerOpen" :selection-limit="referenceLimit" :selection-disabled="uploadingBatch || submitting" @select="handleSelect" />

    <p v-if="presetNotice && !editMode" class="creation-notice" role="status">{{ presetNotice }}</p>

    <div class="parameter-pills" role="group" aria-label="生成参数">
      <div class="pill pill--select pill--model">
        <label class="pill-label" for="creation-model">模型<em v-if="hasDiscount" class="discount-badge">优惠</em></label>
        <div class="parameter-select-wrap">
          <select
            id="creation-model"
            name="model"
            class="parameter-select"
            aria-label="模型"
            :value="selectedModel"
            :disabled="submitting || uploading || uploadingBatch"
            @change="updateModel(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="option in modelOptions" :key="option.value" :value="option.value" :disabled="option.disabled">
              {{ option.label }}
            </option>
          </select>
          <ChevronDown :size="13" class="parameter-select-chevron" aria-hidden="true" />
        </div>
      </div>
      <div v-if="!editMode" class="pill pill--select">
        <label class="pill-label" for="creation-template">创作用途</label>
        <div class="parameter-select-wrap">
          <select
            id="creation-template"
            name="template"
            class="parameter-select"
            aria-label="创作用途"
            :value="template"
            :disabled="submitting"
            @change="updateTemplate(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="option in templateOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
          <ChevronDown :size="13" class="parameter-select-chevron" aria-hidden="true" />
        </div>
      </div>
      <div v-if="!editMode" class="pill pill--select">
        <label class="pill-label" for="creation-style">视觉风格</label>
        <div class="parameter-select-wrap">
          <select
            id="creation-style"
            name="style"
            class="parameter-select"
            aria-label="视觉风格"
            :value="style"
            :disabled="submitting"
            @change="updateStyle(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="option in styleOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
          <ChevronDown :size="13" class="parameter-select-chevron" aria-hidden="true" />
        </div>
      </div>
      <div v-if="!editMode" class="pill pill--select">
        <label class="pill-label" for="creation-language">图中文字</label>
        <div class="parameter-select-wrap">
          <select
            id="creation-language"
            name="language"
            class="parameter-select"
            aria-label="图中文字"
            :value="language"
            :disabled="submitting"
            @change="updateLanguage(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="option in languageOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
          <ChevronDown :size="13" class="parameter-select-chevron" aria-hidden="true" />
        </div>
      </div>
      <div class="pill pill--action pill--size">
        <span class="pill-label">尺寸</span>
        <button
          type="button"
          class="size-picker-trigger"
          aria-haspopup="dialog"
          :aria-expanded="sizePickerOpen"
          :disabled="submitting"
          @click="openSizePicker"
        >
          <span
            class="size-trigger-preview"
            :class="{ 'is-auto': selectedSizeOption.value === 'auto' }"
            :style="{ aspectRatio: selectedSizeLayout.aspectRatio, '--image-ratio': selectedSizeLayout.ratio }"
            aria-hidden="true"
          />
          <span class="size-trigger-copy">{{ selectedSizeOption.label }} <small>{{ selectedSizeOption.detail }}</small></span>
          <ChevronDown :size="13" aria-hidden="true" />
        </button>
      </div>
      <div class="pill pill--action pill--quantity">
        <span class="pill-label">数量</span>
        <span class="batch-segmented" role="group" aria-label="生成数量">
          <button
            v-for="count in batchOptions"
            :key="count"
            type="button"
            :class="{ active: selectedBatchCount === count }"
            :aria-pressed="selectedBatchCount === count"
            :disabled="submitting"
            @click="emit('update:batch-count', count)"
          >
            {{ count }} 张
          </button>
        </span>
        <input class="batch-custom-count" type="number" min="1" step="1" aria-label="自定义生成数量" :value="selectedBatchCount" :disabled="submitting" @input="emit('update:batch-count', Number(($event.target as HTMLInputElement).value))" />
      </div>
      <div v-if="activePresets.length" class="active-presets-row">
        <button
          v-for="preset in activePresets"
          :key="preset.id"
          type="button"
          class="pill pill--removable"
          :aria-label="`移除预设 ${preset.label}`"
          :disabled="submitting"
          @click="removePreset(preset.id)"
        >
          <span>{{ preset.label }}</span><X :size="12" aria-hidden="true" />
        </button>
      </div>
    </div>

    <p v-if="submissionError" class="creation-submit-error" role="alert">{{ submissionError }}</p>

    <div class="submit-footer">
      <div class="billing-estimate" :class="{ insufficient: insufficientCredits }" aria-live="polite">
        <strong>{{ unitCost }} 丝 × {{ selectedBatchCount }} 张 = {{ estimatedCost }} 丝</strong>
        <span v-if="insufficientCredits">余额 {{ credits }} 丝，还差 {{ Math.abs(estimatedBalance ?? 0) }} 丝</span>
        <span v-else-if="credits !== null">余额 {{ credits }} 丝</span>
        <span v-else>登录后查看余额</span>
      </div>
      <button class="primary-button" :disabled="submitting || uploading || uploadingBatch || styleSyncing || missingStyle || referencesOverLimit || !selectedModel || !validGenerationCount(selectedBatchCount)" @click="handleSubmit">
        <Sparkles :size="16" aria-hidden="true" />{{ submitting ? '正在提交…' : editMode ? '生成修改版' : '开始创作' }}
      </button>
      <p class="foot-note">
        <template v-if="hasDiscount">原价 {{ baseUnitCost * selectedBatchCount }} 丝 · </template>按张独立预扣，失败全额退回。
      </p>
    </div>

    <details class="creation-advanced">
      <summary>{{ currentModelLabel }} · 最终提示词 <span>{{ finalPrompt.length }} / {{ maxLength }}</span></summary>
      <div class="creation-final-prompt">{{ finalPrompt || '填写描述后，可以在这里检查包含预设的完整提示词。' }}</div>
    </details>

    <BaseDialog v-model:open="sizePickerOpen" aria-labelledby="size-picker-title">
        <section class="size-picker-dialog">
          <header class="size-picker-header">
            <div>
              <p class="section-label">Canvas Size</p>
              <h2 id="size-picker-title">选择画幅与清晰度</h2>
              <span>方框展示成图的真实宽高比例，价格随清晰度档位实时联动。</span>
            </div>
            <button type="button" aria-label="关闭尺寸选择" @click="sizePickerOpen = false"><X :size="18" /></button>
          </header>

          <div class="size-picker-grid" role="listbox" aria-label="画布尺寸">
            <button
              v-for="option in sizeOptions"
              :key="option.value"
              type="button"
              class="size-option-card"
              :class="{ selected: selectedSize === option.value, 'is-auto': option.value === 'auto' }"
              :disabled="!sizeSupportedBySelectedModel(option.value)"
              role="option"
              :aria-selected="selectedSize === option.value"
              @click="chooseSize(option.value)"
            >
              <span class="size-option-visual" aria-hidden="true">
                <span class="size-option-shape" :style="sizePreviewStyle(option.value)">
                  <small v-if="option.value === 'auto'">AUTO</small>
                </span>
              </span>
              <span class="size-option-copy">
                <strong>{{ option.label }}</strong>
                <small>{{ option.detail }}</small>
                <span v-if="sizeSupportedBySelectedModel(option.value)" class="size-option-price">{{ modelCreditCost(selectedModelConfig, option.value) }} 丝</span>
                <em v-else>当前模型不支持</em>
              </span>
              <Check v-if="selectedSize === option.value" :size="15" class="size-option-check" aria-hidden="true" />
            </button>
          </div>
          <p class="size-picker-note">遵循 OpenAI 官方尺寸上限。4K 高于 2560 × 1440，属于实验性尺寸，仅在渠道明确支持时开放；自动按 1K 计费。</p>
        </section>
    </BaseDialog>
  </div>
</template>

<style scoped>
.generate-panel {
  display: grid;
  min-width: 0;
  gap: 16px;
  padding: 18px;
}

.composer-section {
  display: grid;
  gap: 8px;
}
.composer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.composer-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-secondary);
  letter-spacing: 0.02em;
}
.char-count {
  font: 500 11.5px var(--font-mono);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.char-count.over { color: var(--error); }

.prompt-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-input);
  transition: border-color 160ms, box-shadow 160ms;
}
.prompt-card:focus-within {
  border-color: var(--border-accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.prompt-card.dragging {
  border-color: var(--accent);
  background: var(--accent-glow);
}
.prompt-card.is-submitting { opacity: 0.72; }
.prompt-textarea {
  display: block;
  width: 100%;
  min-height: 110px;
  padding: 13px 14px 6px;
  border: 0;
  background: transparent;
  color: var(--text-primary);
  resize: none;
  outline: none;
  font: 13.5px/1.7 var(--font-body);
}
.prompt-textarea::placeholder { color: var(--text-muted); }
.prompt-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  padding: 6px 8px;
  border-top: 1px solid var(--border-subtle);
}
.prompt-tool-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 29px;
  padding: 0 9px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  flex: none;
  transition: background 140ms, color 140ms;
}
.prompt-tool-button:hover:not(:disabled) { background: var(--bg-hover); color: var(--accent-strong); }
.prompt-tool-button:disabled { opacity: 0.5; cursor: not-allowed; }
.reference-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 10px 6px; }
.reference-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  padding: 4px 6px 4px 4px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-surface);
}
.reference-chip > button { border: 0; background: transparent; color: var(--text-secondary); cursor: pointer; padding: 2px; }
.reference-chip :deep(.protected-image) { width: 32px; height: 32px; min-height: 0; flex: 0 0 32px; border-radius: 5px; }
.reference-chip :deep(.image-placeholder) { min-height: 0; padding: 2px; font-size: 9px; }
.reference-chip-details { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.reference-chip-name { font-size: 11.5px; max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.selected-reference-expiry { font-size: 10px; white-space: normal; }
.reference-count { margin: 0 12px 6px; font-size: 11.5px; color: var(--text-muted); }
.reference-error { margin: 0 12px 8px; color: var(--error); font-size: 12px; line-height: 1.6; }

/* Architectural Parameter Tiles */
.parameter-pills {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.pill {
  position: relative;
  display: grid;
  gap: 4px;
  width: 100%;
  min-width: 0;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-primary);
  font: inherit;
  font-size: 12.5px;
  transition: border-color 150ms, background 150ms;
}
.pill:hover { border-color: var(--border-accent); background: var(--bg-elevated); }
.pill-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  white-space: nowrap;
}
.discount-badge {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 10px;
  font-style: normal;
  font-weight: 600;
}
.parameter-select-wrap {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
  min-width: 0;
}
.parameter-select {
  appearance: none;
  -webkit-appearance: none;
  width: 100%;
  min-width: 0;
  height: 26px;
  padding: 0 20px 0 0;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-primary);
  font: 500 12.5px var(--font-body);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}
.parameter-select:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.parameter-select option {
  background-color: var(--bg-surface);
  color: var(--text-primary);
}
.parameter-select-chevron {
  pointer-events: none;
  position: absolute;
  right: 0;
  color: var(--text-muted);
}
@supports (appearance: base-select) {
  .parameter-select,
  .parameter-select::picker(select) {
    appearance: base-select;
  }
  .parameter-select {
    display: flex;
    align-items: center;
  }
  .parameter-select::picker-icon {
    display: none;
  }
  .parameter-select::picker(select) {
    margin-top: 6px;
    padding: 4px;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-md);
    background: var(--bg-surface);
    color: var(--text-primary);
    box-shadow: var(--shadow-md);
    font: 500 12.5px/1.4 var(--font-body);
  }
  .parameter-select option {
    padding: 7px 10px;
    border-radius: 7px;
    color: var(--text-primary);
    cursor: pointer;
  }
  .parameter-select option:hover {
    background: var(--bg-hover);
  }
  .parameter-select option:checked {
    background: var(--accent-soft);
    color: var(--accent-strong);
    font-weight: 600;
  }
  .parameter-select option:disabled {
    color: var(--text-muted);
    cursor: not-allowed;
  }
  .parameter-select option::checkmark {
    color: var(--accent-strong);
    font-size: 11px;
  }
}

.pill--model,
.pill--quantity { grid-column: 1 / -1; }
.pill--model { background: var(--accent-glow); border-color: var(--border-accent); }
.pill--quantity { display: flex; align-items: center; gap: 10px; padding: 7px 10px 7px 12px; }

.size-picker-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
  height: 26px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: 500 12.5px var(--font-body);
  text-align: left;
  cursor: pointer;
}
.size-trigger-preview {
  width: 13px;
  height: min(19px, calc(13px / var(--image-ratio, 1)));
  border: 1.5px solid var(--accent-strong);
  border-radius: 2px;
  flex: 0 0 auto;
}
.size-trigger-preview.is-auto { border-style: dashed; }
.size-trigger-copy {
  display: inline-flex;
  flex: 1 1 auto;
  min-width: 0;
  align-items: baseline;
  gap: 5px;
  overflow: hidden;
  white-space: nowrap;
}
.size-trigger-copy small {
  overflow: hidden;
  color: var(--text-muted);
  font: 500 10.5px var(--font-mono);
  text-overflow: ellipsis;
}

.batch-segmented {
  display: inline-flex;
  flex: 1 1 auto;
  min-width: 0;
  gap: 3px;
  padding: 2px;
  border-radius: 7px;
  background: var(--bg-elevated);
}
.batch-segmented button {
  flex: 1 1 0;
  min-width: 0;
  min-height: 26px;
  padding: 0 6px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-secondary);
  font: 500 12px var(--font-body);
  white-space: nowrap;
  cursor: pointer;
  transition: background 140ms, color 140ms, box-shadow 140ms;
}
.batch-segmented button.active {
  background: var(--bg-surface);
  color: var(--accent-strong);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
.batch-segmented button:disabled { opacity: 0.5; cursor: not-allowed; }
.batch-custom-count {
  width: 44px;
  height: 28px;
  padding: 0 6px;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--bg-surface);
  color: var(--text-primary);
  font: 600 12px var(--font-mono);
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.active-presets-row {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.pill--removable {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  width: fit-content;
  min-height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  color: var(--accent-strong);
  border-color: var(--border-accent);
  background: var(--accent-soft);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.pill--removable svg { opacity: 0.75; }

/* Submit Footer */
.submit-footer {
  display: grid;
  gap: 9px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}
.billing-estimate {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  color: var(--text-secondary);
}
.billing-estimate strong {
  font: 600 12.5px/1.4 var(--font-mono);
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}
.billing-estimate span {
  font-size: 11.5px;
  color: var(--text-muted);
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.billing-estimate.insufficient strong,
.billing-estimate.insufficient span { color: var(--error); }

.primary-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  min-height: 46px;
  padding: 0 18px;
  border: 0;
  border-radius: var(--radius-md);
  background: var(--cta-bg);
  color: var(--cta-text);
  font: 600 14.5px var(--font-body);
  box-shadow: var(--cta-shadow);
  cursor: pointer;
  transition: filter 160ms, transform 120ms;
}
.primary-button:hover:not(:disabled) {
  background: var(--cta-bg-hover);
  filter: brightness(1.03);
}
.primary-button:active:not(:disabled) { transform: scale(0.99); }
.primary-button:disabled { opacity: 0.5; cursor: not-allowed; }

.foot-note {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--text-muted);
  text-align: center;
}

.creation-notice { margin: 0; font-size: 12px; color: var(--text-secondary); line-height: 1.6; }
.creation-submit-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, var(--error) 30%, transparent);
  background: var(--error-soft);
  color: var(--error);
  font-size: 12.5px;
  line-height: 1.6;
}
.creation-advanced summary {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 4px 10px;
  cursor: pointer;
  font-size: 11.5px;
  color: var(--text-muted);
}
.creation-advanced summary span { flex: none; margin-left: auto; font-family: var(--font-mono); }
.creation-final-prompt {
  margin-top: 8px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-input);
  color: var(--text-secondary);
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.7;
}

.size-option-price {
  display: inline-block;
  margin-top: 2px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-strong);
  font: 600 10.5px var(--font-mono);
}
.size-picker-note { margin: 14px 0 0; font-size: 11.5px; color: var(--text-muted); line-height: 1.6; }

.generate-panel button:focus-visible,
.generate-panel select:focus-visible,
.generate-panel summary:focus-visible,
.size-picker-trigger:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

@media (max-width: 360px) {
  .parameter-pills { grid-template-columns: minmax(0, 1fr); }
  .batch-custom-count { width: 38px; }
}
@media (pointer: coarse) {
  .prompt-textarea, .batch-custom-count { font-size: 16px; }
  .prompt-tool-button { min-height: 40px; }
}
</style>
