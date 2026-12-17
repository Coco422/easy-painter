import { test } from 'node:test'
import assert from 'node:assert/strict'
import { validStyle, withStyle } from '../src/lib/style-card.ts'

test('pure style excludes source and enhanced style requires a matching numbered reference', () => {
  const card = { id: 'abc', description:'水彩', colors:Array(7).fill('#ccbbaa'), name:'春日', source:'ref:one' }
  assert.ok(validStyle(card))
  assert.equal(validStyle({...card,source:'data:image/png;base64,aaaa'}),false)
  assert.equal(validStyle({...card,colors:['#000000']}),false)
  assert.equal(withStyle('花',null,[]),'花')
  assert.doesNotMatch(withStyle('花',{card,enhanced:false},[]),/图一|one/)
  assert.throws(()=>withStyle('花',{card,enhanced:true},[]))
  assert.match(withStyle('花',{card,enhanced:true},['job:orig','ref:one']),/图二/)
})

import fs from 'node:fs'
import * as vue from 'vue'
import { compileModule, node, renderer } from './helpers/vue-renderer.mjs'

function mountStyle(resolveStyleImage) {
  const authState = vue.reactive({ sessionId: 'one' })
  const sources = vue.ref(['job:original'])
  const { useAppliedStyle } = compileModule(fs.readFileSync(new URL('../src/composables/useAppliedStyle.ts', import.meta.url), 'utf8'), {
    vue, '@/lib/auth': {authState}, '@/lib/vision': {resolveStyleImage},
  })
  let state
  const app = renderer.createApp({
    setup() {
      state = useAppliedStyle({
        sources: () => sources.value,
        limit: () => 2,
        include: item => sources.value.push('ref:' + item.id),
        exclude: id => { sources.value = sources.value.filter(source => source !== 'ref:' + id) },
      })
      return () => vue.h('div')
    },
  })
  app.mount(node('root'))
  return {app, state, authState, sources}
}

test('enhanced source is appended only once, detaches only if temporary, and never removes the original', async () => {
  const {app, state, sources} = mountStyle(async () => ({id:'extra'}))
  const apply = state.handleAppliedStyleChange
  try {
    await apply({card:{source:'job:original'}, enhanced:true})
    assert.deepEqual(sources.value, ['job:original'])
    await apply({card:{source:'job:other'}, enhanced:true})
    assert.deepEqual(sources.value, ['job:original','ref:extra'])
    assert.equal(state.appliedStyle.value.card.source,'ref:extra')
    await apply(null)
    assert.deepEqual(sources.value,['job:original'])
    sources.value.push('ref:extra')
    await apply({card:{source:'ref:extra'}, enhanced:true})
    await apply(null)
    assert.deepEqual(sources.value,['job:original','ref:extra'])
  } finally { app.unmount() }
})

test('a delayed style resolution cannot add a reference after the session changes', async () => {
  let resolve
  const {app, state, authState, sources} = mountStyle(() => new Promise(done => { resolve=done }))
  try {
    const task = state.handleAppliedStyleChange({card:{source:'job:other'}, enhanced:true})
    authState.sessionId = 'two'
    await vue.nextTick()
    resolve({id:'other'})
    await task
    assert.deepEqual(sources.value,['job:original'])
    assert.equal(state.appliedStyle.value,null)
  } finally { app.unmount() }
})
