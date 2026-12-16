import assert from 'node:assert/strict'
import { mkdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:8088'
const workspaceId = 'a5c27b2d-fa1f-43a5-ad26-e7fafe818216'
const datasetId = 'dc8dc5ca-70ba-47e0-97fb-d22ae45da9e4'
const inputRootId = '324e22eb-774b-4cba-99e2-a35bde1ff13c'
const outputRootId = '277241f7-17fa-478a-ba8f-181e88ef87e7'
const credentials = JSON.parse(await readFile(resolve('../../airflow/.identity/credentials.json'), 'utf8')).users
const credential = credentials.administrator
const artifactDirectory = resolve('artifacts/r04a')
await mkdir(artifactDirectory, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })

try {
  const context = await browser.newContext()
  const page = await context.newPage()
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(credential.username)
  await page.locator('#password').fill(credential.password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })

  async function api(path, method = 'GET', body) {
    return page.evaluate(async ({ path, method, body }) => {
      const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
      const response = await fetch(`/api/v1${path}`, { method, credentials: 'same-origin', headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...(method === 'GET' ? {} : { 'X-CSRF-Token': csrf }) }, ...(body ? { body: JSON.stringify(body) } : {}) })
      return { status: response.status, body: await response.json().catch(() => null) }
    }, { path, method, body })
  }

  const projectResponse = await api(`/workspaces/${workspaceId}/projects`, 'POST', {
    name: `R04-A Bronze execution ${new Date().toISOString()}`,
    description: 'Owned synthetic project for authenticated Bronze execution acceptance.',
  })
  assert.equal(projectResponse.status, 201, JSON.stringify(projectResponse.body))
  const projectId = projectResponse.body.id
  const association = await api(`/workspaces/${workspaceId}/projects/${projectId}/catalog/associations`, 'POST', { entity_id: datasetId, entity_kind: 'dataset' })
  assert.equal(association.status, 201, JSON.stringify(association.body))

  const registered = await api(`/workspaces/${workspaceId}/storage/registered`)
  assert.equal(registered.status, 200)
  assert.ok(registered.body.items.some((item) => item.id === outputRootId))
  const locations = await api(`/workspaces/${workspaceId}/projects/${projectId}/storage/locations`, 'PUT', { storage_ids: [inputRootId, outputRootId] })
  assert.equal(locations.status, 200, JSON.stringify(locations.body))
  for (const [purpose, storage_id] of [['preserved_data', inputRootId], ['bronze_outputs', outputRootId]]) {
    const policy = await api(`/workspaces/${workspaceId}/projects/${projectId}/storage/policies`, 'PUT', { purpose, storage_id })
    assert.equal(policy.status, 200, JSON.stringify(policy.body))
  }

  async function upload(filename, contents) {
    return page.evaluate(async ({ workspaceId, projectId, datasetId, filename, contents }) => {
      const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
      const form = new FormData()
      form.append('dataset_id', datasetId)
      form.append('file', new Blob([contents], { type: 'text/csv' }), filename)
      const response = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}/acquisitions/upload`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf }, body: form })
      return { status: response.status, body: await response.json().catch(() => null) }
    }, { workspaceId, projectId, datasetId, filename, contents })
  }
  const makeCsv = (prefix) => `Year,Region,Value\n${Array.from({ length: 300000 }, (_, index) => `${1900 + index % 120},${prefix}-${index % 17},${index % 1000}`).join('\n')}\n`
  const uploads = await Promise.all(['a', 'b', 'c', 'd'].map((suffix) => upload(`r04a-synthetic-${suffix}.csv`, makeCsv(`synthetic-${suffix}`))))
  for (const result of uploads) assert.ok([200, 201].includes(result.status), JSON.stringify(result.body))
  const assetIds = uploads.map((result) => result.body.asset_id)
  const [assetId, ...otherAssetIds] = assetIds

  await page.goto(`${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`)
  await page.getByRole('heading', { name: 'r04a-synthetic-a.csv' }).waitFor()
  const otherOperations = []
  for (const otherAssetId of otherAssetIds) {
    const submitted = await api(`/workspaces/${workspaceId}/projects/${projectId}/operations/bronze`, 'POST', { asset_id: otherAssetId })
    assert.equal(submitted.status, 202, JSON.stringify(submitted.body))
    otherOperations.push(submitted.body)
  }
  await page.getByRole('button', { name: 'Submit Bronze operation' }).click()
  const queued = page.getByRole('status').filter({ hasText: 'Queued operation' })
  await queued.waitFor({ timeout: 30_000 })
  const firstOperationId = (await queued.innerText()).match(/[0-9a-f-]{36}/i)?.[0]
  assert.ok(firstOperationId)
  const operationIds = [firstOperationId, ...otherOperations.map((item) => item.operation_id)]
  const excess = await api(`/workspaces/${workspaceId}/projects/${projectId}/operations/bronze`, 'POST', { asset_id: assetIds[0] })
  assert.equal(excess.status, 429, JSON.stringify(excess.body))

  const results = new Map()
  const measurements = []
  const deadline = Date.now() + 180_000
  let responsivenessMeasured = false
  while (Date.now() < deadline) {
    for (const id of operationIds) {
      const current = await api(`/workspaces/${workspaceId}/projects/${projectId}/operations/${id}`)
      assert.equal(current.status, 200, JSON.stringify(current.body))
      results.set(id, current.body)
    }
    if (!responsivenessMeasured && [...results.values()].some((item) => item.status === 'running')) {
      const activeOperationId = [...results.entries()].find(([, item]) => item.status === 'running')?.[0] ?? firstOperationId
      const requestStart = performance.now()
      const unrelated = await api('/status')
      measurements.push({ route: '/api/v1/status', status: unrelated.status, response_ms: performance.now() - requestStart })
      const statusStart = performance.now()
      const active = await api(`/workspaces/${workspaceId}/projects/${projectId}/operations/${activeOperationId}`)
      measurements.push({ route: 'operation status', status: active.status, response_ms: performance.now() - statusStart, operation_status: active.body?.status })
      assert.equal(active.status, 200)
      assert.equal(active.body.status, 'running')
      responsivenessMeasured = true
    }
    if ([...results.values()].every((item) => ['succeeded', 'failed'].includes(item.status))) break
    await page.waitForTimeout(1000)
  }
  assert.ok([...results.values()].every((item) => item.status === 'succeeded'), JSON.stringify([...results.values()]))
  const repeatedDispatch = await api(`/workspaces/${workspaceId}/projects/${projectId}/operations/${firstOperationId}/dispatch`, 'POST')
  assert.equal(repeatedDispatch.status, 409, JSON.stringify(repeatedDispatch.body))
  await page.reload()
  await page.getByRole('heading', { name: /succeeded · attempt 1/i }).waitFor()
  await page.screenshot({ path: resolve(artifactDirectory, 'completed.png'), fullPage: true })
  const memberContext = await browser.newContext()
  const memberPage = await memberContext.newPage()
  await memberPage.goto(`${webOrigin}/sign-in`)
  await memberPage.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await memberPage.locator('#username').fill(credentials.member.username)
  await memberPage.locator('#password').fill(credentials.member.password)
  await memberPage.getByRole('button', { name: /sign in/i }).click()
  await memberPage.waitForURL('**/overview', { timeout: 30_000 })
  const denied = await memberPage.evaluate(async ({ workspaceId, projectId, operationId, assetId }) => {
    const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
    const status = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}/operations/${operationId}`)
    const submit = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}/operations/bronze`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ asset_id: assetId }) })
    return { status_access: status.status, submission: submit.status }
  }, { workspaceId, projectId, operationId: firstOperationId, assetId })
  assert.equal(denied.status_access, 404)
  assert.equal(denied.submission, 404)
  await memberContext.close()
  const evidence = { operationIds, projectId, workspaceId, assetIds, excessSubmissionStatus: excess.status, repeatedDispatchStatus: repeatedDispatch.status, measurements, denied, results: [...results.values()].map(({ operation_id, status, attempt, airflow_run_id, execution_id, output_asset_ids, result }) => ({ operation_id, status, attempt, airflow_run_id, execution_id, output_asset_ids, outcome: result?.processing?.outcome })), screenshot: 'artifacts/r04a/completed.png' }
  await (await import('node:fs/promises')).writeFile(resolve(artifactDirectory, 'acceptance.json'), `${JSON.stringify(evidence, null, 2)}\n`)
  console.log(JSON.stringify(evidence, null, 2))
  await context.close()
} finally {
  await browser.close()
}
