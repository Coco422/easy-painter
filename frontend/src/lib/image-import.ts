// File pickers may supply an empty or generic MIME type, especially for HEIC.
const extensions = ['png', 'jpg', 'jpeg', 'jfif', 'webp', 'heic', 'heif', 'avif', 'gif', 'bmp', 'tif', 'tiff', 'ico']
const mimeTypes = ['png', 'jpeg', 'webp', 'heic', 'heif', 'avif', 'gif', 'bmp', 'tiff', 'x-icon']
export const imageAccept = [
  ...mimeTypes.map(type => 'image/' + type),
  ...extensions.map(ext => '.' + ext),
].join(',')

export function isImageFile(file: File) {
  if (file.type.startsWith('image/')) return true
  if (file.type && file.type !== 'application/octet-stream') return false
  return extensions.includes(file.name.split('.').pop()?.toLowerCase() ?? '')
}

function imageFormat(header: string) {
  if (header.startsWith('\x89PNG\r\n\x1a\n')) return 'png'
  if (header.startsWith('\xff\xd8\xff')) return 'jpeg'
  if (header.startsWith('RIFF') && header.slice(8, 12) === 'WEBP') return 'webp'
  if (header.startsWith('GIF87a') || header.startsWith('GIF89a')) return 'gif'
  if (header.startsWith('BM')) return 'bmp'
  if (header.startsWith('\x00\x00\x01\x00')) return 'ico'
  if (header.startsWith('II*\x00') || header.startsWith('MM\x00*')) return 'tiff'
  if (header.slice(4, 8) === 'ftyp') {
    const brand = header.slice(8, 12)
    if (brand === 'avif' || brand === 'avis') return 'avif'
    if (/^(heic|heix|hevc|hevx|mif1|msf1)$/.test(brand)) return 'heif'
  }
}

const decodeError = '无法读取图片，请检查文件是否完整，或换一张图片。'

// Dispose of the entire decoder (including its WASM heap) after each photo.
async function decodePhoto(file: File, format: 'heif' | 'tiff') {
  const worker = new Worker(new URL('./photo-decoder.worker.ts', import.meta.url), { type: 'module' })
  let timeout: number | undefined
  try {
    return await new Promise<{ pixels: ImageData; opaque: boolean }>((resolve, reject) => {
      timeout = window.setTimeout(() => reject(new Error('图片解码超时，请缩小后重试。')), 30000)
      worker.onerror = () => reject(new Error(decodeError))
      worker.onmessage = ({ data }) => data.error ? reject(new Error(data.error)) : resolve(data)
      worker.postMessage({ file, format })
    })
  } finally {
    window.clearTimeout(timeout)
    worker.terminate()
  }
}

function encode(canvas: HTMLCanvasElement, type: string, quality: number) {
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => blob?.size ? resolve(blob) : reject(new Error(decodeError)), type, quality)
  })
}

export async function prepareImageFile(file: File, maxBytes = 10 * 1024 * 1024): Promise<File> {
  const sizeError = `单张图片不能超过 ${maxBytes / 1024 / 1024} MB。`
  if (!file.size) throw new Error('图片不能为空。')
  if (file.size > maxBytes) throw new Error(sizeError)
  const format = imageFormat(String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer())))
  if (!format) throw new Error('请选择 PNG、JPEG、WebP、HEIC/HEIF、AVIF、GIF、BMP、TIFF 或 ICO 图片。')
  if (format === 'png' || format === 'jpeg' || format === 'webp') {
    const type = 'image/' + format
    return file.type === type ? file : new File([file], file.name, { type })
  }

  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error(decodeError)
  let type = 'image/webp'
  try {
    if (format === 'heif' || format === 'tiff') {
      const { pixels, opaque } = await decodePhoto(file, format)
      canvas.width = pixels.width
      canvas.height = pixels.height
      ctx.putImageData(pixels, 0, 0)
      if (opaque) type = 'image/jpeg'
    } else {
      // createImageBitmap uses the first frame of animated files.
      const bitmap = await createImageBitmap(file).catch(() => { throw new Error(decodeError) })
      try {
        if (bitmap.width * bitmap.height > 40_000_000) throw new Error('图片超过 4000 万像素，请缩小后导入。')
        canvas.width = bitmap.width
        canvas.height = bitmap.height
        ctx.drawImage(bitmap, 0, 0)
      } finally {
        bitmap.close()
      }
    }
    let blob = await encode(canvas, type, 0.92)
    if (blob.size > maxBytes && blob.type !== 'image/png') blob = await encode(canvas, type, 0.8)
    if (blob.size > maxBytes) throw new Error('转换后' + sizeError)
    const ext = blob.type === 'image/jpeg' ? 'jpg' : blob.type.slice(6)
    return new File([blob], file.name.replace(/\.[^.]*$/, '') + '.' + ext, { type: blob.type })
  } finally {
    canvas.width = canvas.height = 0
  }
}
