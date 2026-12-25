import createHeif from 'libheif-js/libheif-wasm/libheif-bundle.mjs'
import UTIF from 'utif'

function checkSize(width: number, height: number) {
  if (!(width > 0 && height > 0 && width * height <= 40_000_000)) {
    throw new RangeError('图片尺寸无效或超过 4000 万像素，请缩小后导入。')
  }
}

function decodeTiff(buffer: ArrayBuffer) {
  const [page] = UTIF.decode(buffer)
  // TIFF tags 256 and 257 give the dimensions before pixel allocation.
  checkSize(Number(page.t256), Number(page.t257))
  UTIF.decodeImage(buffer, page)
  const pixels = new ImageData(new Uint8ClampedArray(UTIF.toRGBA8(page)), page.width, page.height)
  return { pixels, opaque: false }
}

async function decodeHeif(buffer: ArrayBuffer) {
  const { HeifDecoder } = createHeif()
  const images = new HeifDecoder().decode(new Uint8Array(buffer))
  const image = images.find(frame => frame.is_primary()) ?? images[0]
  const width = image.get_width(), height = image.get_height()
  checkSize(width, height)
  const pixels = new ImageData(width, height)
  await new Promise<void>((resolve, reject) => {
    image.display(pixels, result => result ? resolve() : reject())
  })
  return { pixels, opaque: !image.has_alpha_channel() }
}

self.onmessage = async ({ data }: MessageEvent<{ file: File; format: 'heif' | 'tiff' }>) => {
  try {
    const buffer = await data.file.arrayBuffer()
    const result = data.format === 'heif' ? await decodeHeif(buffer) : decodeTiff(buffer)
    self.postMessage(result, { transfer: [result.pixels.data.buffer] })
  } catch (error) {
    self.postMessage({ error: error instanceof RangeError ? error.message : '图片损坏或编码不受支持，请换一张图片。' })
  }
}
