import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

// Load the presentation logic without mounting the Hermes renderer.
const source = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
  .replace(/import\s*\{[^}]*\}\s*from\s*'[^']+'\s*/g, '')
const stubs = `const Codicon = 'Codicon'; const jsx = (type, props) => ({ type, ...props }); const jsxs = jsx;\n`
const plugin = await import(`data:text/javascript,${encodeURIComponent(stubs + source)}`)
const render = p => plugin.ProviderSummary({ p, t: (key, when) => when ? `${when}にリセット` : '短時間枠の上限に到達' })
const window = (kind, used, scope = 'account', reset = null) => ({ kind, used, scope, reset })
const claude = (...windows) => ({ id: 'anthropic', windows })

test('an exhausted account window shows a warning icon with the reset in its title', () => {
  const reset = '2026-12-14T10:50:00Z'
  const [icon, text] = render(claude(window('session', 100, 'account', reset), window('week', 51)))?.children ?? []
  assert.equal(icon?.children?.name, 'warning')
  assert.match(icon.title, /短時間枠の上限に到達 · .+にリセット/)
  assert.equal(text, 'Claude 51%')
})

test('a short-term window below 100% does not trigger the warning', () => {
  assert.deepEqual(render(claude(window('session', 99.9), window('week', 51)))?.children, [null, 'Claude 51%'])
})

test('a model-specific cap does not trigger an account-wide warning', () => {
  assert.deepEqual(render(claude(window('session', 100, 'model'), window('week', 51)))?.children, [null, 'Claude 51%'])
})

test('the existing weekly warning remains independent of short-term usage', () => {
  assert.deepEqual(render(claude(window('session', null), window('week', 100)))?.children, [null, 'Claude 100%!'])
})

test('a missing reset or weekly value does not hide the warning', () => {
  const [icon, text] = render(claude(window('session', 100)))?.children ?? []
  assert.equal(icon?.title, '短時間枠の上限に到達')
  assert.equal(text, 'Claude —')
})
