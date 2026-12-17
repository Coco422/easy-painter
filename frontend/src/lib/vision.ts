import { apiRequest, fetchJob, fetchReferenceImages, uploadReferenceImage } from './api'
import { authState, fetchImageFile } from './auth'
import { sameOriginMedia } from './media-state'
import { validStyle, type StyleCard } from './style-card'

export { withStyle, type AppliedStyle, type StyleCard } from './style-card'

function libraryKey() {
  if (!authState.user?.id) throw new Error('请先登录。')
  return 'easy-painter:styles:' + authState.user.id
}

export function listStyles(): StyleCard[] {
  if (!authState.user?.id) return []
  const raw = localStorage.getItem(libraryKey())
  if (!raw) return []
  try {
    const cards: unknown = JSON.parse(raw)
    return Array.isArray(cards) ? cards.filter(validStyle).slice(0, 100) : []
  } catch {
    return []
  }
}

export function saveStyle(card: StyleCard) {
  if (!validStyle(card)) throw new Error('风格卡内容无效，请重新提取。')
  const cards = listStyles().filter(c => c.id !== card.id)
  if (cards.length >= 100) throw new Error('已保存 100 张风格卡，请先移除不需要的风格。')
  const { id, name, description, colors, source } = card
  localStorage.setItem(libraryKey(), JSON.stringify([{ id, name, description, colors, source }, ...cards]))
}

export function removeStyle(id: string) {
  localStorage.setItem(libraryKey(), JSON.stringify(listStyles().filter(c => c.id !== id)))
}

async function sourceBlob(source: string, owner: string) {
  if (/^asset:[0-9a-f]{64}$/.test(source)) {
    const { getAsset } = await import('./canvas/storage')
    return (await getAsset(owner, source.slice(6))).blob
  }
  if (!/^(job|ref):[a-zA-Z0-9_-]{1,64}$/.test(source)) throw new Error('来源图片无效。')
  const id = source.slice(4)
  const url = source.startsWith('ref:') ? '/api/v1/reference-images/' + id + '/file' : (await fetchJob(id)).image_url
  if (!url || !sameOriginMedia(url, location.origin)) throw new Error('来源图已失效，请重新选择。')
  const response = await fetchImageFile(url)
  if (!response.ok) throw new Error('无法读取来源图，请重新选择。')
  return response.blob()
}

export async function resolveStyleImage(source: string) {
  const owner = authState.user?.id
  const session = authState.sessionId
  if (!owner) throw new Error('请先登录。')
  if (source.startsWith('ref:')) {
    const id = source.slice(4)
    for (let page = 1; ; page++) {
      const response = await fetchReferenceImages(page, 100)
      const match = response.items.find(item => item.id === id)
      if (match) return match
      if (!response.items.length || page * response.page_size >= response.total) break
    }
    throw new Error('来源图已失效，可切换为纯风格。')
  }
  const blob = await sourceBlob(source, owner)
  if (authState.sessionId !== session || authState.user?.id !== owner) throw new Error('登录状态已变化。')
  return uploadReferenceImage(new File([blob], 'style.' + blob.type.split('/')[1], { type: blob.type }))
}

async function preview(blob: Blob) {
  const image = await createImageBitmap(blob)
  try {
    const scale = Math.min(1, 1024 / Math.max(image.width, image.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.width * scale))
    canvas.height = Math.max(1, Math.round(image.height * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('无法生成分析预览。')
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(b => b ? resolve(b) : reject(new Error('无法读取图片。')), 'image/jpeg', 0.88)
    })
  } finally {
    image.close()
  }
}

interface VisionResult {
  prompt: string
  question: string
  name: string
  description: string
  colors: string[]
}

export async function analyze(action: 'optimize' | 'reverse' | 'style', prompt: string, sources: string[], context: string) {
  const owner = authState.user?.id
  const session = authState.sessionId
  function check() {
    if (!owner || authState.user?.id !== owner || session !== authState.sessionId) throw new Error('登录状态已变化。')
  }
  if (!owner) throw new Error('请先登录。')
  if (sources.length > 10) throw new Error('优化最多支持十张参考图。')
  const data = new FormData()
  data.set('action', action)
  if (action === 'optimize') {
    data.set('prompt', prompt)
    data.set('context', context)
  }
  for (const source of sources) {
    check()
    data.append('images', await preview(await sourceBlob(source, owner)), 'preview.jpg')
  }
  check()
  const result = await apiRequest<VisionResult>('/api/v1/vision', { method: 'POST', body: data })
  check()
  return result
}
