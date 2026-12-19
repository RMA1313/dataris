import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const config = Object.fromEntries([
  'WEB_ORIGIN', 'USERNAME', 'PASSWORD', 'API_CONTAINER', 'EXECUTION_ID',
  'WORKSPACE_ID', 'PROJECT_ID', 'RECOVERY_OPERATION_ID', 'ARTIFACTS',
].map((key) => [key, process.env[`DATARIS_VERIFY_${key}`]]))
for (const [key, value] of Object.entries(config)) if (!value) throw new Error(`Missing isolated setting ${key}`)

const artifacts = resolve(config.ARTIFACTS)
await mkdir(artifacts, { recursive: true })
const owner = await import('node:child_process').then(({ execFileSync }) => execFileSync(
  'docker', ['inspect', '--format', '{{index .Config.Labels "org.dataris.verify.execution"}}', config.API_CONTAINER], { encoding: 'utf8' },
)).then((value) => value.trim())
assert.equal(owner, config.EXECUTION_ID, 'API container belongs to this verification execution')
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  await page.goto(`${config.WEB_ORIGIN}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(config.USERNAME)
  await page.locator('#password').fill(config.PASSWORD)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 45_000 })

  const operationPath = `/workspaces/${config.WORKSPACE_ID}/projects/${config.PROJECT_ID}/operations/${config.RECOVERY_OPERATION_ID}`
  const readOperation = () => page.evaluate(async (path) => {
    const response = await fetch(path, { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  }, `/api/v1${operationPath}`)
  const eligible = await readOperation()
  assert.equal(eligible.status, 200)
  assert.equal(eligible.body.recovery_eligible, true)
  await page.goto(`${config.WEB_ORIGIN}${operationPath}`)
  await page.getByRole('button', { name: 'Recover operation' }).waitFor()
  page.once('dialog', (dialog) => dialog.accept())
  const outcomeResponse = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().endsWith(`/operations/${config.RECOVERY_OPERATION_ID}/recover`))
  await page.getByRole('button', { name: 'Recover operation' }).click()
  const outcome = await outcomeResponse
  assert.equal(outcome.status(), 200, await outcome.text())
  const persistedOutcome = await outcome.json()
  assert.equal(persistedOutcome.state, 'recoverable')

  const deadline = Date.now() + 30_000
  let persisted
  while (Date.now() < deadline) {
    persisted = await readOperation()
    if (persisted.body.status === 'failed' && persisted.body.recovery_eligible === true) break
    await page.waitForTimeout(500)
  }
  assert.equal(persisted.status, 200)
  assert.equal(persisted.body.status, 'failed')
  assert.equal(persisted.body.recovery_eligible, true)
  await page.reload({ waitUntil: 'domcontentloaded' })
  await page.getByRole('button', { name: 'Recover operation' }).waitFor()
  await page.screenshot({ path: resolve(artifacts, 'operation-recover-persisted.png'), fullPage: true })
  const evidence = {
    action: 'authenticated Recover operation button',
    operation_id: config.RECOVERY_OPERATION_ID,
    response_status: outcome.status(),
    response: persistedOutcome,
    persisted_after_refresh: { status: persisted.body.status, recovery_eligible: persisted.body.recovery_eligible, attempt: persisted.body.attempt },
    journeys_run: 1,
  }
  await writeFile(resolve(artifacts, 'recover-action-evidence.json'), `${JSON.stringify(evidence, null, 2)}\n`)
  console.log(JSON.stringify(evidence))
} finally {
  await browser.close()
}
