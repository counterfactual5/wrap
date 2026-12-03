import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const root = new URL('../', import.meta.url)
const read = (name) => readFileSync(fileURLToPath(new URL(name, root)), 'utf8')
assert.match(read('README.md'), /Not released/)
assert.match(read('README.md'), /Privacy and costs/)
assert.match(read('SECURITY.md'), /Missing or ambiguous pricing/)
assert.match(read('LICENSE'), /MIT License/)
console.log('Release preparation documentation checks passed')
