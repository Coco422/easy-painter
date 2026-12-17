import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  newProject,
  newNode,
  zoomAt,
  worldPoint,
  connect,
  generationInputs,
  moveReferenceLeft,
  freePosition,
  removeNodes,
  validateProject,
  assetIds,
} from '../src/lib/canvas/model.ts'
import { canvasGenerationSizes } from '../src/lib/generation-sizes.ts'

test('zoom remains anchored to the pointer and is bounded', () => {
  const viewport = { x: -300, y: 90, scale: 0.5 },
    pointer = { x: 400, y: 250 }
  const before = worldPoint(pointer, viewport),
    after = zoomAt(viewport, pointer, 2)
  assert.deepEqual(worldPoint(pointer, after), before)
  assert.equal(zoomAt(viewport, pointer, 0).scale, 0.1)
  assert.equal(zoomAt(viewport, pointer, 100).scale, 3)
})

test('ordered references include groups and deduplicate repeated images', () => {
  const p = newProject('owner'),
    a = newNode('image', { x: 0, y: 0 }),
    b = newNode('image', { x: 0, y: 0 }),
    g = newNode('group', { x: 0, y: 0 }),
    t = newNode('text', { x: 0, y: 0 }),
    output = newNode('generation', { x: 0, y: 0 })
  a.assetId = 'a'.repeat(64)
  b.assetId = 'b'.repeat(64)
  b.groupId = g.id
  t.text = 'a prompt'
  p.nodes.push(a, b, g, t, output)
  connect(p, g.id, output.id)
  connect(p, a.id, output.id)
  connect(p, b.id, output.id)
  connect(p, t.id, output.id)
  assert.deepEqual(generationInputs(p, output.id), {
    assets: [b.assetId, a.assetId],
    text: 'a prompt',
    missing: 0,
    directEdges: [],
  })
  assert.throws(() => connect(p, output.id, a.id))
  connect(p, g.id, output.id)
  assert.equal(p.edges.length, 4)
})

test('generation nodes default to the 1K canvas size', () => {
  const p = newProject('owner'), generation = newNode('generation', { x: 0, y: 0 })
  p.nodes.push(generation)
  assert.equal(generation.size, '1024x1024')
  assert.equal(validateProject(p, 'owner').nodes[0].size, '1024x1024')
})

test('canvas size picker offers common sizes when unrestricted and respects configured sizes', () => {
  const unrestricted = canvasGenerationSizes()
  assert.ok(unrestricted.includes('auto') && unrestricted.includes('1024x1024') && unrestricted.includes('2048x2048') && unrestricted.includes('3840x2160'))
  assert.deepEqual(canvasGenerationSizes(['auto', '1024x1024']), ['1024x1024', 'auto'])
  assert.deepEqual(canvasGenerationSizes(['auto', '2048x1024']), ['auto', '2048x1024'])
})

test('removing nodes leaves paid tasks intact and ungrouping preserves children', () => {
  const p = newProject('owner'),
    group = newNode('group', { x: 0, y: 0 }),
    image = newNode('image', { x: 0, y: 0 })
  image.groupId = group.id
  p.nodes = [group, image]
  p.runs = [
    {
      id: 'r1',
      nodeId: image.id,
      sourceId: 'gen',
      prompt: 'test',
      model: 'm',
      size: 'auto',
      referenceIds: [],
      uploadedIds: [],
      status: 'queued',
      jobId: 'job-1',
      assetId: 'a'.repeat(64),
    },
  ]
  removeNodes(p, [group.id])
  assert.equal(p.nodes.length, 1)
  assert.equal(p.nodes[0].groupId, undefined)
  removeNodes(p, [image.id])
  assert.equal(p.runs[0].jobId, 'job-1')
  assert.deepEqual(assetIds(p), ['a'.repeat(64)])
})

test('import validation rejects malformed nodes, links and task recovery data', () => {
  const p = newProject('old-owner')
  p.nodes.push(newNode('text', { x: 0, y: 0 }))
  assert.equal(validateProject(p, 'new-owner').ownerId, 'new-owner')
  assert.throws(() =>
    validateProject({ ...p, nodes: [...p.nodes, ...p.nodes] }, 'owner'),
  )
  assert.throws(() =>
    validateProject(
      { ...p, viewport: { x: 0, y: 0, scale: Infinity } },
      'owner',
    ),
  )
  assert.throws(() =>
    validateProject(
      { ...p, edges: [{ id: 'e1', from: 'unknown', to: p.nodes[0].id }] },
      'owner',
    ),
  )
  assert.throws(() =>
    validateProject({ ...p, runs: [{ id: 'r1', status: 'queued' }] }, 'owner'),
  )
  assert.throws(() =>
    validateProject(
      {
        ...p,
        nodes: [{ ...p.nodes[0], assetId: 'https://untrusted.invalid/x.png' }],
      },
      'owner',
    ),
  )
})

test('direct reference controls reorder only this generator, keep text and block unfinished sources', () => {
  const p = newProject('owner')
  const [a, b, note, first, second, queued] = ['image', 'image', 'text', 'generation', 'generation', 'image'].map(type => newNode(type, { x: 0, y: 0 }))
  a.assetId = 'a'.repeat(64)
  b.assetId = 'b'.repeat(64)
  note.text = '保留图一'
  p.nodes.push(a, b, note, first, second, queued)
  for (const source of [a, note, b]) connect(p, source.id, first.id)
  connect(p, a.id, second.id)
  const before = generationInputs(p, first.id)
  moveReferenceLeft(p, first.id, 1)
  const after = generationInputs(p, first.id)
  assert.deepEqual(before.assets, [a.assetId, b.assetId])
  assert.deepEqual(after.assets, [b.assetId, a.assetId])
  assert.deepEqual(after.directEdges, before.directEdges.toReversed())
  assert.equal(after.text, note.text)
  assert.deepEqual(generationInputs(p, second.id).assets, [a.assetId])
  p.edges = p.edges.filter(edge => edge.id !== after.directEdges[0])
  assert.deepEqual(generationInputs(p, first.id).assets, [a.assetId])
  assert.ok(p.nodes.includes(b))
  connect(p, queued.id, first.id)
  assert.equal(generationInputs(p, first.id).missing, 1)
  queued.assetId = b.assetId
  assert.equal(generationInputs(p, first.id).missing, 0)
})

test('repeated branch creation finds space below existing outputs', () => {
  const p = newProject('owner')
  p.nodes.push(newNode('image', { x: 400, y: 320 }), newNode('image', { x: 400, y: 0 }))
  assert.deepEqual(freePosition(p, { x: 400, y: 0 }, 280, 260), { x: 400, y: 640 })
})

test('style edges keep image order, reuse the same source and survive project restore', () => {
  const p = newProject('owner')
  const [style, a, b, generator] = ['style','image','image','generation'].map(type => newNode(type, {x:0,y:0}))
  Object.assign(style, { colors: Array(7).fill('#4A789C'), text: '淡墨', assetId:'b'.repeat(64), enhanced:false })
  a.assetId='a'.repeat(64)
  b.assetId=style.assetId
  p.nodes.push(style,a,b,generator)
  connect(p,style.id,generator.id)
  connect(p,a.id,generator.id)
  const inputs=()=>generationInputs(p,generator.id)
  assert.deepEqual(inputs().assets,[a.assetId])
  assert.match(inputs().text,/淡墨/)
  assert.doesNotMatch(inputs().text,/图二/)
  style.enhanced=true
  assert.deepEqual(inputs().assets,[a.assetId,b.assetId])
  assert.match(inputs().text,/图二/)
  connect(p,b.id,generator.id)
  assert.deepEqual(inputs().assets,[a.assetId,b.assetId])
  moveReferenceLeft(p,generator.id,1)
  assert.deepEqual(inputs().assets,[b.assetId,a.assetId])
  assert.match(inputs().text,/图一/)
  assert.deepEqual(generationInputs(validateProject(p,'owner'),generator.id),inputs())
  style.colors[2]='url(https://example.invalid)'
  assert.throws(()=>validateProject(p,'owner'))
})
