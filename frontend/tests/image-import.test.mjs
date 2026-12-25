import assert from 'node:assert/strict'
import { test } from 'node:test'
import { imageAccept, prepareImageFile } from '../src/lib/image-import.ts'
import { clipboardImages } from '../src/lib/reference-inputs.ts'

test('picker and paste accept common formats with absent or generic MIME types', () => {
  const formats = ['heic', 'heif', 'gif', 'avif', 'tif', 'tiff', 'bmp', 'ico', 'jfif', 'jpg', 'jpeg', 'png', 'webp']
  for (const ext of formats) assert.ok(imageAccept.split(',').includes('.' + ext))
  const files = formats.map(ext => new File([], 'camera.' + ext.toUpperCase()))
  assert.deepEqual(clipboardImages({ files: [...files, new File([], 'notes.txt')] }), files)
  const heic = new File([], 'photo.HEIC', { type: 'application/octet-stream' })
  assert.deepEqual(clipboardImages({ items: [{ getAsFile: () => null }, { getAsFile: () => heic }] }), [heic])
})

test('existing formats retain the original bytes and correct a missing MIME from the signature', async () => {
  for (const [type, signature] of [
    ['image/jpeg', '\xff\xd8\xff'], ['image/png', '\x89PNG\r\n\x1a\n'], ['image/webp', 'RIFF1234WEBP'],
  ]) {
    const bytes = Buffer.from(signature, 'latin1')
    const original = new File([bytes], 'sample', { type })
    assert.equal(await prepareImageFile(original), original)
    const file = await prepareImageFile(new File([bytes], 'sample'))
    assert.equal(file.type, type)
    assert.deepEqual(Buffer.from(await file.arrayBuffer()), bytes)
  }
})

test('empty, unsupported and oversized files fail before allocating a decoder', async () => {
  await assert.rejects(prepareImageFile(new File([], 'photo.heic')), /不能为空/)
  await assert.rejects(prepareImageFile(new File(['<svg/>'], 'photo.heic', { type: 'image/png' })), /请选择/)
  await assert.rejects(prepareImageFile(new File(['GIF89a'], 'test.gif'), 5), /不能超过/)
})

test('photo worker receives HEIF or TIFF by content, returns a compatible file and always terminates', async t => {
  let terminated = 0
  const formats = []
  class Worker {
    postMessage({ format, file }) {
      formats.push(format)
      this.onmessage({ data: file.name === 'bad.tif'
        ? { error: '图片损坏' }
        : { pixels: { width: 10, height: 8 }, opaque: format === 'heif' } })
    }
    terminate() { terminated++ }
  }
  const canvas = {
    getContext: () => ({ putImageData() {} }),
    toBlob(callback, type) { callback(new Blob(['encoded'], { type })) },
  }
  Object.assign(globalThis, { Worker, window: globalThis, document: { createElement: () => canvas } })
  t.after(() => { delete globalThis.Worker; delete globalThis.window; delete globalThis.document })
  for (const brand of ['heic', 'mif1', 'heix']) {
    const photo = await prepareImageFile(new File(['1234ftyp' + brand], 'camera.01.HEIC'))
    assert.equal(photo.name, 'camera.01.jpg')
    assert.equal(photo.type, 'image/jpeg')
  }
  const page = await prepareImageFile(new File(['II*\x00'], 'scan.tiff'))
  assert.equal(page.name, 'scan.webp')
  assert.equal(page.type, 'image/webp')
  await assert.rejects(prepareImageFile(new File(['MM\x00*'], 'bad.tif')), /损坏/)
  assert.deepEqual(formats, ['heif', 'heif', 'heif', 'tiff', 'tiff'])
  assert.equal(terminated, 5)
})
