import assert from 'node:assert/strict'
import { mkdir, readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:5173'
const apiOrigin = process.env.DATARIS_API_ORIGIN ?? 'http://127.0.0.1:8010'
const workspaceId = process.env.DATARIS_M15_WORKSPACE_ID ?? 'a5c27b2d-fa1f-43a5-ad26-e7fafe818216'
const projectId = process.env.DATARIS_M15_PROJECT_ID ?? 'd408d357-7752-44cd-9238-44d47f048723'
const datasetName = process.env.DATARIS_M16_DATASET_NAME ?? 'M13-C synthetic annual global series'
const credentials = process.env.DATARIS_VERIFY_USERNAME ? {
  users: { administrator: { username: process.env.DATARIS_VERIFY_USERNAME, password: process.env.DATARIS_VERIFY_PASSWORD } },
  workspace_id: process.env.DATARIS_VERIFY_WORKSPACE_ID, project_id: process.env.DATARIS_VERIFY_PROJECT_ID,
  dataset_id: process.env.DATARIS_VERIFY_DATASET_ID, source_id: process.env.DATARIS_VERIFY_SOURCE_ID,
} : JSON.parse(await readFile(resolve('../../airflow/.identity/credentials.json'), 'utf8'))
const artifacts = resolve(process.env.DATARIS_VERIFY_ARTIFACTS ?? 'artifacts/m16')
await mkdir(artifacts, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
const page = await context.newPage()
page.on('response', async (response) => {
  if (response.url().endsWith('/acquisitions/upload')) {
    console.log(`upload response ${response.status()} ${JSON.stringify(await response.allHeaders())} ${JSON.stringify(await response.json().catch(() => null))}`)
  }
})
const csv = Buffer.from('series,year,value\nsynthetic,2026,16\n', 'utf8')
const expectedHash = createHash('sha256').update(csv).digest('hex')

try {
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/i }).click()
  await page.locator('#username').fill(credentials.users.administrator.username)
  await page.locator('#password').fill(credentials.users.administrator.password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })
  await page.goto(`${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/acquisitions`)
  await page.getByRole('heading', { name: 'Add data' }).waitFor()
  await page.getByLabel('Dataset').waitFor()
  await page.waitForFunction((name) => [...document.querySelector('#dataset-id')?.options ?? []].some((option) => option.text === name), datasetName).catch(() => {})
  await page.getByLabel('Dataset').selectOption({ label: datasetName })
  const datasetId = await page.getByLabel('Dataset').inputValue()
  assert.ok(datasetId, 'dataset must be selected before upload')
  await page.getByLabel('File').setInputFiles({ name: '../../m16-owned-synthetic.csv', mimeType: 'text/csv', buffer: csv })
  await page.screenshot({ path: resolve(artifacts, 'upload-form.png'), fullPage: true })
  await page.getByRole('button', { name: 'Upload and register' }).click()
  await page.getByRole('status').filter({ hasText: expectedHash }).waitFor({ timeout: 10_000 }).catch(async () => {
    throw new Error(`Upload did not complete: ${await page.locator('main').last().innerText()}`)
  })
  const assetId = (await page.getByRole('status').innerText()).match(/Asset ([0-9a-f-]+)/i)?.[1]
  assert.ok(assetId)
  const detail = await page.evaluate(async ({ apiOrigin, workspaceId, projectId, assetId }) => {
    const response = await fetch(`${apiOrigin}/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`, { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  }, { apiOrigin, workspaceId, projectId, assetId })
  assert.equal(detail.status, 200)
  assert.equal(detail.body.state, 'finalized')
  assert.equal(detail.body.integrity.observed_sha256, expectedHash)
  assert.equal(detail.body.byte_size, csv.length)
  await page.goto(`${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`)
  await page.getByRole('heading', { name: 'm16-owned-synthetic.csv' }).waitFor()
  await page.getByText('synthetic', { exact: true }).waitFor()
  await page.screenshot({ path: resolve(artifacts, 'uploaded-asset.png'), fullPage: true })
  const deniedNetwork = await page.evaluate(async ({ apiOrigin, workspaceId, projectId, datasetId }) => {
    const csrf = document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=')
    const response = await fetch(`${apiOrigin}/api/v1/workspaces/${workspaceId}/projects/${projectId}/acquisitions/url`, {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': decodeURIComponent(csrf ?? '') },
      body: JSON.stringify({ source_id: '00000000-0000-4000-8000-000000000001', dataset_id: datasetId, url: 'http://127.0.0.1/' }),
    })
    return { status: response.status, body: await response.json() }
  }, { apiOrigin, workspaceId, projectId, datasetId })
  assert.equal(deniedNetwork.status, 501)
  const apiEndpoint = process.env.DATARIS_VERIFY_API_FIXTURE_URL
  if (apiEndpoint) {
    await page.goto(`${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/acquisitions`)
    await page.getByLabel(/API endpoint|نشانی API/).fill(apiEndpoint)
    await page.getByLabel(/Query parameters|پارامترهای پرس‌وجو/).fill('{}')
    await page.getByRole('button', { name: /Acquire API data|دریافت داده API/ }).click()
    await page.getByRole('status').filter({ hasText: /Queued operation|عملیات در صف/ }).waitFor({ timeout: 20_000 })
    const operationId = (await page.getByRole('status').filter({ hasText: /Queued operation|عملیات در صف/ }).innerText()).match(/[0-9a-f]{8}-[0-9a-f-]{27}/i)?.[0]
    assert.ok(operationId, 'API operation id must be visible')
    const deadline = Date.now() + 120_000
    let operation
    while (Date.now() < deadline) {
      operation = await page.evaluate(async ({ apiOrigin, workspaceId, projectId, operationId }) => {
        const response = await fetch(`${apiOrigin}/api/v1/workspaces/${workspaceId}/projects/${projectId}/operations/${operationId}`, { credentials: 'same-origin' })
        return response.json()
      }, { apiOrigin, workspaceId, projectId, operationId })
      if (operation.status === 'succeeded' || operation.status === 'failed') break
      await page.waitForTimeout(1000)
    }
    assert.equal(operation?.status, 'succeeded', JSON.stringify(operation))
    assert.ok(operation.output_asset_ids?.length, 'API output asset must be persisted')
    const persisted = await page.evaluate(async ({ apiOrigin, workspaceId, projectId, assetId }) => {
      const response = await fetch(`${apiOrigin}/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`, { credentials: 'same-origin' })
      return response.json()
    }, { apiOrigin, workspaceId, projectId, assetId: operation.output_asset_ids[0] })
    assert.equal(persisted.state, 'finalized')
    console.log(JSON.stringify({ m1602_asset_id: assetId, m1602_sha256: expectedHash, m1603_operation_id: operationId, m1603_status: operation.status, m1603_asset_id: persisted.id }))
  } else console.log(JSON.stringify({ m1602_asset_id: assetId, m1602_sha256: expectedHash, url_acquisition_status: deniedNetwork.status }))
} finally {
  await context.close()
  await browser.close()
}
