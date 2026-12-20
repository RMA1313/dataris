import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const config = Object.fromEntries([
  'WEB_ORIGIN', 'API_ORIGIN', 'KEYCLOAK_ORIGIN', 'USERNAME', 'PASSWORD', 'SUBJECT', 'API_CONTAINER',
  'EXECUTION_ID', 'USERNAME_UNAUTHORIZED', 'PASSWORD_UNAUTHORIZED', 'SUBJECT_UNAUTHORIZED',
  'WORKSPACE_ID', 'PROJECT_ID', 'ASSET_ID', 'OTHER_PROJECT_ID', 'OTHER_WORKSPACE_ID', 'ARTIFACTS',
  'RECOVERY_OPERATION_ID',
].map((key) => [key, process.env[`DATARIS_VERIFY_${key}`]]))
for (const [key, value] of Object.entries(config)) if (!value) throw new Error(`Missing isolated setting ${key}`)

const artifactDirectory = resolve(config.ARTIFACTS)
await mkdir(artifactDirectory, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const evidence = { oidc: 'pending', project_id: config.PROJECT_ID, operations: {}, authorization: {} }
const docker = (...args) => execFileSync('docker', args, { encoding: 'utf8' }).trim()
const owner = docker('inspect', '--format', '{{index .Config.Labels "org.dataris.verify.execution"}}', config.API_CONTAINER)
assert.equal(owner, config.EXECUTION_ID, 'API container is owned by this verification execution')

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } })
  await context.addInitScript(() => { if (!localStorage.getItem('dataris-language')) localStorage.setItem('dataris-language', 'fa') })
  const page = await context.newPage()
  const apiResponses = []
  page.on('response', (response) => { if (response.url().includes('/api/v1/')) apiResponses.push({ status: response.status(), path: new URL(response.url()).pathname }) })
  const login = async (targetPage, username, password) => {
    await targetPage.goto(`${config.WEB_ORIGIN}/sign-in`)
    await targetPage.locator('.identity-signin').click()
    assert.match(targetPage.url(), /ui_locales=fa/, 'application locale reaches Keycloak through its supported OIDC locale parameter')
    await targetPage.locator('#username').waitFor()
    assert.match(await targetPage.locator('label[for="username"]').textContent(), /رایانامه|نام کاربری/, 'Keycloak login form uses Persian messages')
    await targetPage.locator('#username').fill(username)
    await targetPage.locator('#password').fill(password)
    await targetPage.locator('#kc-login').click()
    await targetPage.waitForURL('**/overview', { timeout: 45_000 })
  }
  const base = `/workspaces/${config.WORKSPACE_ID}/projects/${config.PROJECT_ID}`
  const operationPath = `${base}/operations`
  const api = async (url) => page.evaluate(async (path) => {
    const response = await fetch(path, { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  }, url)
  await login(page, config.USERNAME, config.PASSWORD)
  assert.equal(await page.locator('html').getAttribute('dir'), 'rtl')
  const datasetPage = await api(`/api/v1/workspaces/${config.WORKSPACE_ID}/projects/${config.PROJECT_ID}/catalog/datasets?limit=1&offset=0`)
  const datasetId = datasetPage.body.items?.[0]?.id
  const routePaths = [
    '/overview', '/workspaces', `/workspaces/${config.WORKSPACE_ID}`,
    `/workspaces/${config.WORKSPACE_ID}/projects/${config.PROJECT_ID}`,
    `${base}/catalog`, ...['datasets', 'sources', 'publishers', 'releases', 'collectors', 'snapshots', 'distributions', 'assets'].map((kind) => `${base}/catalog/${kind}`),
    ...(datasetId ? [`${base}/catalog/datasets/${datasetId}`] : []), `${base}/catalog/assets/${config.ASSET_ID}`,
    `${base}/acquisitions`, `${base}/storage`, `${base}/operations`, `${base}/operations/${config.RECOVERY_OPERATION_ID}`, '/_identity/probe',
  ]
  for (const route of routePaths) {
    const response = await page.goto(`${config.WEB_ORIGIN}${route}`, { waitUntil: 'domcontentloaded' })
    assert.equal(response?.status(), 200, `Persian authenticated route loads: ${route}`)
    await page.locator('main').first().waitFor()
    assert.equal(await page.locator('html').getAttribute('dir'), 'rtl', `Persian direction is retained: ${route}`)
  }
  await page.goto(`${config.WEB_ORIGIN}/overview`)
  await page.getByRole('combobox', { name: 'زبان' }).selectOption('en')
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
  await page.reload({ waitUntil: 'domcontentloaded' })
  assert.equal(await page.locator('html').getAttribute('dir'), 'ltr', 'English preference persists through authenticated refresh')
  for (const route of routePaths) {
    const response = await page.goto(`${config.WEB_ORIGIN}${route}`, { waitUntil: 'domcontentloaded' })
    assert.equal(response?.status(), 200, `English authenticated route loads: ${route}`)
    await page.locator('main').first().waitFor()
    assert.equal(await page.locator('html').getAttribute('dir'), 'ltr', `English direction is retained: ${route}`)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForTimeout(500)
  const mobileSize = await page.evaluate(() => ({ client: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth }))
  assert.ok(mobileSize.scroll <= mobileSize.client, `mobile layout does not overflow: ${JSON.stringify(mobileSize)}`)
  await page.setViewportSize({ width: 1440, height: 1100 })
  const themeButton = page.locator('.theme-button')
  await themeButton.click()
  await themeButton.click()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
  await themeButton.click()
  assert.ok(['light', 'dark'].includes(await page.locator('html').getAttribute('data-theme') ?? ''))
  evidence.localization = { keycloak_login: 'Persian', authenticated_routes_per_locale: routePaths.length, locales: ['fa', 'en'], mobile_no_overflow: true, light_dark_theme_controls: 'passed', persisted_after_refresh_and_navigation: true }
  evidence.oidc = 'authenticated primary identity'
  const identity = await api('/api/v1/auth/me')
  assert.equal(identity.status, 200)
  assert.ok(identity.body.id)
  await page.goto(`${config.WEB_ORIGIN}${operationPath}`)
  await page.getByRole('heading', { name: 'Operations', exact: true }).waitFor()
  const list = await api(`/api/v1${operationPath}?limit=20&offset=0`)
  assert.equal(list.status, 200)
  assert.ok(Array.isArray(list.body.items))
  assert.equal(list.body.limit, 20)
  assert.ok(list.body.items.length > 0 && list.body.items.length <= list.body.limit)
  const secondPage = await api(`/api/v1${operationPath}?limit=1&offset=1`)
  assert.equal(secondPage.status, 200)
  assert.equal(secondPage.body.offset, 1)
  assert.equal(secondPage.body.limit, 1)
  assert.ok(list.body.items.every((item) => item.project_id === config.PROJECT_ID))
  assert.equal(list.body.has_more, false, 'the isolated fixture contains fewer records than one page')
  evidence.operations.pagination = { first_page_count: list.body.items.length, second_page_count: secondPage.body.items.length, has_more: list.body.has_more }
  const pagination = page.getByRole('navigation', { name: 'Operation pages' })
  await page.getByText('Page 1', { exact: true }).waitFor()
  await assert.equal(await pagination.getByRole('button', { name: 'Next' }).isDisabled(), true)
  const firstOp = list.body.items[0]
  assert.ok(firstOp, 'real persisted Bronze operation is listed')
  assert.equal(firstOp.project_id, config.PROJECT_ID)
  assert.equal(firstOp.progress, null)
  assert.equal(firstOp.progress_known, false)
  evidence.operations.listed = { operation_id: firstOp.operation_id, status: firstOp.status, offset: list.body.offset, has_more: list.body.has_more }
  await page.getByRole('link', { name: `${firstOp.type} operation` }).first().click()
  await page.getByRole('heading', { name: 'Operation details' }).waitFor()
  assert.match(page.url(), new RegExp(firstOp.operation_id))
  await page.getByText('Verified progress is not available yet.').waitFor()
  await page.screenshot({ path: resolve(artifactDirectory, 'operation-detail.png'), fullPage: true })
  evidence.operations.detail = firstOp.operation_id
  const detail = await api(`/api/v1${operationPath}/${firstOp.operation_id}`)
  assert.equal(detail.status, 200)
  assert.ok(detail.body.attempt_history.length >= 1)
  assert.equal(detail.body.progress_known, false)
  evidence.operations.visibility = { attempts: detail.body.attempt_history.length, checkpoint: detail.body.current_checkpoint?.stage ?? null, quota: detail.body.quota_reservation_state, result_asset_ids: detail.body.output_asset_ids }

  const waitForOperation = async (id, statuses, timeout = 120_000) => {
    const deadline = Date.now() + timeout
    while (Date.now() < deadline) {
      const current = await api(`/api/v1${operationPath}/${id}`)
      if (statuses.includes(current.body.status)) return current.body
      await page.waitForTimeout(1000)
    }
    throw new Error(`Operation ${id} did not reach ${statuses.join('/')}`)
  }
  const clickConfirm = async (buttonName) => {
    page.once('dialog', (dialog) => dialog.accept())
    await page.getByRole('button', { name: buttonName }).click()
  }

  // Make a deterministic failed operation through the existing Bronze gate, then retry from its detail page.
  await page.goto(`${config.WEB_ORIGIN}${operationPath}`)
  const recoveryId = config.RECOVERY_OPERATION_ID
  const recoverable = await api(`/api/v1${operationPath}/${recoveryId}`)
  assert.equal(recoverable.body.status, 'failed')
  assert.equal(recoverable.body.recovery_eligible, true)
  assert.ok(recoverable.body.available_actions.includes('retry'))
  await page.goto(`${config.WEB_ORIGIN}${operationPath}/${recoveryId}`)
  await page.getByRole('button', { name: /Retry/ }).waitFor()
  const retryResponse = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().endsWith(`/operations/${recoveryId}/retry`))
  await clickConfirm(/Retry/)
  const retryResult = await retryResponse
  assert.equal(retryResult.status(), 202, await retryResult.text())
  const retried = await waitForOperation(recoveryId, ['succeeded'])
  evidence.operations.retry_recovery = { operation_id: recoveryId, attempt: retried.attempt, status: retried.status, attempts: retried.attempt_history.length, result_assets: retried.output_asset_ids }
  assert.ok(retried.attempt >= 2)
  assert.ok(retried.output_asset_ids.length > 0)
  await page.goto(`${config.WEB_ORIGIN}${operationPath}/${recoveryId}`)
  await page.getByRole('heading', { name: 'Result assets' }).waitFor()
  await page.getByRole('link', { name: retried.output_asset_ids[0] }).first().waitFor()
  await page.reload({ waitUntil: 'domcontentloaded' })
  await page.getByText(`Attempt ${retried.attempt}`, { exact: true }).waitFor()
  const refreshed = await api(`/api/v1${operationPath}/${recoveryId}`)
  assert.equal(refreshed.body.status, 'succeeded')
  assert.deepEqual(refreshed.body.output_asset_ids, retried.output_asset_ids)
  evidence.operations.refresh_persistence = { status: refreshed.body.status, attempt: refreshed.body.attempt, result_assets: refreshed.body.output_asset_ids }
  await page.screenshot({ path: resolve(artifactDirectory, 'operation-retry-persisted.png'), fullPage: true })

  // Submit a second real operation from the asset page, then cancel it from its detail page.
  await page.goto(`${config.WEB_ORIGIN}${base}/catalog/assets/${config.ASSET_ID}`)
  await page.getByRole('heading', { name: /bronze-input\.csv/i }).waitFor()
  await page.getByRole('button', { name: /Submit Bronze operation/ }).waitFor()
  execFileSync('docker', ['exec', config.API_CONTAINER, 'sh', '-ec', 'rm -f /var/lib/dataris/bronze-gate /var/lib/dataris/bronze-gate.started /var/lib/dataris/bronze-gate.child /var/lib/dataris/bronze-gate.release; printf cancel > /var/lib/dataris/bronze-gate-mode; printf waiting > /var/lib/dataris/bronze-gate-operation'])
  const submittedResponse = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().endsWith('/operations/bronze'))
  await page.getByRole('button', { name: /Submit Bronze operation/ }).click()
  const submission = await submittedResponse
  assert.equal(submission.status(), 202)
  const submitted = await submission.json()
  const cancellationId = submitted.operation_id
  assert.match(cancellationId, /^[0-9a-f-]{36}$/i)
  execFileSync('docker', ['exec', config.API_CONTAINER, 'sh', '-ec', `printf '%s' '${cancellationId}' > /var/lib/dataris/bronze-gate-operation`])
  const gateDeadline = Date.now() + 90_000
  let gateReached = false
  while (Date.now() < gateDeadline) {
    try {
      docker('exec', config.API_CONTAINER, 'test', '-s', '/var/lib/dataris/bronze-gate.started')
      gateReached = true
      break
    } catch { /* Wait for the persisted task to reach the deterministic gate. */ }
    await page.waitForTimeout(500)
  }
  assert.ok(gateReached, 'submitted operation reached the deterministic execution gate')
  const liveOperation = await api(`/api/v1${operationPath}/${cancellationId}`)
  assert.equal(liveOperation.body.status, 'running', JSON.stringify(liveOperation.body))
  await page.goto(`${config.WEB_ORIGIN}${operationPath}/${cancellationId}`)
  await page.getByRole('button', { name: 'Cancel operation' }).waitFor()
  await clickConfirm('Cancel operation')
  const pendingVisible = await page.getByText('Cancellation requested. The operation has not yet confirmed cancellation.').waitFor({ timeout: 5000 }).then(() => true).catch(() => false)
  const pending = await waitForOperation(cancellationId, ['running', 'cancelled'])
  evidence.operations.cancellation_requested = { operation_id: cancellationId, status: pending.status, cancellation_requested: pending.cancellation_requested, pending_message_visible: pendingVisible }
  const terminal = await waitForOperation(cancellationId, ['cancelled'])
  await page.getByText('Cancelled', { exact: true }).first().waitFor()
  evidence.operations.cancellation_confirmed = { operation_id: terminal.operation_id, status: terminal.status, attempt: terminal.attempt }
  await page.screenshot({ path: resolve(artifactDirectory, 'operation-cancelled.png'), fullPage: true })

  // Project scope and unauthorized identity are verified using actual API responses.
  const wrongProject = await api(`/api/v1/workspaces/${config.OTHER_WORKSPACE_ID}/projects/${config.OTHER_PROJECT_ID}/operations/${recoveryId}`)
  assert.equal(wrongProject.status, 404)
  evidence.authorization.project_scope = { status: wrongProject.status, outcome: 'cross-project operation concealed' }
  await page.goto(`${config.WEB_ORIGIN}${base}/catalog/assets/${config.ASSET_ID}`)
  await page.getByRole('heading', { name: /bronze-input\.csv/i }).waitFor()
  assert.equal(await page.getByRole('button', { name: /retry/i }).count(), 0, 'asset page has no retry control')
  await page.screenshot({ path: resolve(artifactDirectory, 'operation-asset-operations.png'), fullPage: true })

  const unauthorizedContext = await browser.newContext({ viewport: { width: 1440, height: 1100 } })
  const unauthorizedPage = await unauthorizedContext.newPage()
  const unauthorizedResponses = []
  unauthorizedPage.on('response', (response) => {
    if (response.url().includes('/api/v1/')) unauthorizedResponses.push({ status: response.status(), path: new URL(response.url()).pathname })
  })
  await login(unauthorizedPage, config.USERNAME_UNAUTHORIZED, config.PASSWORD_UNAUTHORIZED)
  const unauthorizedIdentity = await unauthorizedPage.evaluate(async () => {
    const response = await fetch('/api/v1/auth/me', { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  })
  assert.equal(unauthorizedIdentity.status, 200)
  await unauthorizedPage.goto(`${config.WEB_ORIGIN}/workspaces/${config.OTHER_WORKSPACE_ID}/projects/${config.OTHER_PROJECT_ID}/operations`)
  await unauthorizedPage.getByRole('alert').waitFor()
  const denialResponse = unauthorizedResponses.find((response) => response.path.endsWith(`/projects/${config.OTHER_PROJECT_ID}/operations`) && response.status === 404)
  assert.ok(denialResponse, 'unauthorized identity receives a concealed 404 from the real project operations API')
  evidence.authorization.unauthorized_identity = { authenticated: true, project_status: denialResponse.status }
  await unauthorizedPage.screenshot({ path: resolve(artifactDirectory, 'operation-access-denied.png'), fullPage: true })
  await unauthorizedContext.close()

  const sanitized = { ...evidence, api_responses: [...apiResponses, ...unauthorizedResponses].filter((item) => item.path.includes('/operations')).map((item) => ({ status: item.status, path: item.path.replace(/[0-9a-f-]{36}/gi, ':id') })), screenshots: ['operation-detail.png', 'operation-cancelled.png', 'operation-retry-persisted.png', 'operation-asset-operations.png', 'operation-access-denied.png'] }
  await writeFile(resolve(artifactDirectory, 'browser-evidence.json'), `${JSON.stringify(sanitized, null, 2)}\n`, 'utf8')
  console.log(JSON.stringify(sanitized, null, 2))
} finally {
  await browser.close()
}
