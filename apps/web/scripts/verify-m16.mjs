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
const credentialPath = resolve('../../airflow/.identity/credentials.json')
const credentials = JSON.parse(await readFile(credentialPath, 'utf8'))
const artifacts = resolve('artifacts/m16')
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
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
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
  console.log(JSON.stringify({ asset_id: assetId, sha256: expectedHash, byte_size: csv.length, screenshots: ['artifacts/m16/upload-form.png', 'artifacts/m16/uploaded-asset.png'], url_acquisition_status: deniedNetwork.status }))
} finally {
  await context.close()
  await browser.close()
}
