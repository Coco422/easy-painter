import { isImageFile } from './image-import.ts'
export { imageAccept } from './image-import.ts'

export function referenceLabel(index: number) {
  const n = index + 1
  const digits = '〇一二三四五六七八九'
  if (n <= 9) return '图' + digits[n]
  if (n >= 100) return '图' + n
  return '图' + (n < 20 ? '' : digits[Math.floor(n / 10)]) + '十' + (n % 10 ? digits[n % 10] : '')
}

export const multiImageHint = '例如：保留图一的主体，参考图二的配色和光线'

export function clipboardImages(data: DataTransfer | null) {
  const files = Array.from(data?.files ?? []).filter(isImageFile)
  if (files.length) return files
  return Array.from(data?.items ?? [])
    .map(item => item.getAsFile()).filter((file): file is File => file !== null && isImageFile(file))
}
