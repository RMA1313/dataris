import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:8088'
const workspaceId = 'a5c27b2d-fa1f-43a5-ad26-e7fafe818216'
const projectId = '0db2545c-4ea1-4d69-af41-9d0f0b93c901'
const crossProjectId = '23c09f52-cbe7-44f9-8832-744717b121bd'
const datasetId = 'dc8dc5ca-70ba-47e0-97fb-d22ae45da9e4'
const phase = process.env.DATARIS_R04B1_PHASE ?? 'submit'
const credentials = JSON.parse(await readFile(resolve('../../airflow/.identity/credentials.json'), 'utf8')).users
const artifactDirectory = resolve(process.env.DATARIS_R04B1_ARTIFACTS ?? '../../.cache/verify/r04b1')
const evidencePath = resolve(process.env.DATARIS_R04B1_EVIDENCE ?? artifactDirectory, process.env.DATARIS_R04B1_EVIDENCE ? '' : 'journey.json')
await mkdir(artifactDirectory, { recursive: true })

const browser = await chromium.launch({ channel: 'chrome', headless: true })

async function signIn(page, username, password) {
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })
}

async function api(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
    const response = await fetch(`/api/v1${path}`, {
      method,
      credentials: 'same-origin',
      headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(method === 'GET' ? {} : { 'X-CSRF-Token': csrf }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    return { status: response.status, body: await response.json().catch(() => null) }
  }, { path, method, body })
}

const assetPage = (assetId) => `${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`
const operationPath = (assetId, operationId) => `/workspaces/${workspaceId}/projects/${projectId}/operations/${operationId}`

async function main() {
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } })
  const page = await context.newPage()
  await signIn(page, credentials.administrator.username, credentials.administrator.password)

  if (phase === 'submit') {
    const stamp = new Date().toISOString().replaceAll(/[^0-9]/g, '').slice(0, 17)
    const filename = `r04b1-owned-synthetic-${stamp}.csv`
    const csv = `Year,Region,Value\n${Array.from({ length: 48 }, (_, index) => `${1980 + index},owned-synthetic-${index % 4},${index * 2}`).join('\n')}\n`
    const inputSha256 = createHash('sha256').update(csv).digest('hex')
    const upload = await page.evaluate(async ({ workspaceId, projectId, datasetId, filename, csv }) => {
      const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
      const form = new FormData()
      form.append('dataset_id', datasetId)
      form.append('file', new Blob([csv], { type: 'text/csv' }), filename)
      const response = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}/acquisitions/upload`, {
        method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf }, body: form,
      })
      return { status: response.status, body: await response.json().catch(() => null) }
    }, { workspaceId, projectId, datasetId, filename, csv })
    assert.ok([200, 201].includes(upload.status), JSON.stringify(upload.body))
    const assetId = upload.body.asset_id
    assert.ok(assetId)
    assert.equal(upload.body.sha256, inputSha256)

    await page.goto(assetPage(assetId))
    await page.getByRole('heading', { name: filename }).waitFor()
    await page.screenshot({ path: resolve(artifactDirectory, 'submitted-asset.png'), fullPage: true })
    await page.getByRole('button', { name: 'Submit Bronze operation' }).click()
    const queued = page.getByRole('status').filter({ hasText: 'Queued operation' })
    await queued.waitFor({ timeout: 30_000 })
    const operationId = (await queued.innerText()).match(/[0-9a-f-]{36}/i)?.[0]
    assert.ok(operationId)
    const operation = await api(page, operationPath(assetId, operationId))
    assert.equal(operation.status, 200)
    assert.equal(operation.body.status, 'queued')
    assert.equal(operation.body.attempt, 0)
    assert.equal(operation.body.current_checkpoint, null)

    const evidence = { workspace_id: workspaceId, project_id: projectId, dataset_id: datasetId, input_asset_id: assetId, input_filename: filename, input_byte_size: Buffer.byteLength(csv), input_sha256: inputSha256, operation_id: operationId, submitted_status: operation.body.status, submitted_attempt: operation.body.attempt }
    await writeFile(evidencePath, `${JSON.stringify(evidence, null, 2)}\n`)
    console.log(JSON.stringify(evidence, null, 2))
    await context.close()
    return
  }

  const evidence = JSON.parse(await readFile(evidencePath, 'utf8'))
  const statusPath = operationPath(evidence.input_asset_id, evidence.operation_id)

  if (phase === 'checkpoint') {
    const deadline = Date.now() + 180_000
    let result
    while (Date.now() < deadline) {
      result = await api(page, statusPath)
      assert.equal(result.status, 200)
      if (result.body.status === 'failed' && result.body.current_checkpoint) break
      await page.waitForTimeout(1000)
    }
    assert.equal(result?.body.status, 'failed', JSON.stringify(result?.body))
    const checkpoint = result.body.current_checkpoint
    assert.equal(checkpoint.stage, 'verified_processing_execution')
    assert.equal(checkpoint.attempt, 1)
    assert.equal(checkpoint.resume_eligible, true)
    assert.equal(checkpoint.committed_progress.processing_reused, false)
    assert.ok(checkpoint.verified_outputs.length > 0)
    await page.goto(assetPage(evidence.input_asset_id))
    await page.getByRole('heading', { name: evidence.input_filename }).waitFor()
    await page.getByRole('heading', { name: /failed · attempt 1/i }).waitFor()
    await page.getByRole('button', { name: 'Resume from verified work' }).waitFor()
    await page.getByText(/Verified checkpoint: completed Bronze execution · attempt 1/).waitFor()
    await page.screenshot({ path: resolve(artifactDirectory, 'checkpoint-persisted.png'), fullPage: true })
    evidence.interrupted_status = result.body.status
    evidence.interrupted_attempt = result.body.attempt
    evidence.checkpoint = checkpoint
    evidence.previous_attempts_after_interruption = result.body.previous_attempts
    evidence.retry_eligible = result.body.retry_available && result.body.resume_eligible
    await writeFile(evidencePath, `${JSON.stringify(evidence, null, 2)}\n`)
    console.log(JSON.stringify({ operation_id: evidence.operation_id, status: evidence.interrupted_status, attempt: evidence.interrupted_attempt, checkpoint, retry_eligible: evidence.retry_eligible }, null, 2))
    await context.close()
    return
  }

  assert.equal(phase, 'retry', `Unsupported phase: ${phase}`)
  const before = await api(page, statusPath)
  assert.equal(before.status, 200)
  assert.equal(before.body.status, 'failed')
  assert.equal(before.body.retry_available, true)
  assert.equal(before.body.resume_eligible, true)
  const originalAttempt = before.body.attempt
  const checkpoint = before.body.current_checkpoint
  assert.equal(checkpoint.stage, 'verified_processing_execution')
  assert.equal(checkpoint.resume_eligible, true)
  evidence.checkpoint = checkpoint
  evidence.interrupted_attempt = originalAttempt
  await page.goto(assetPage(evidence.input_asset_id))
  await page.getByRole('heading', { name: evidence.input_filename }).waitFor()
  await page.getByRole('heading', { name: new RegExp(`failed · attempt ${originalAttempt}`, 'i') }).waitFor()
  await page.getByText(new RegExp(`Verified checkpoint: completed Bronze execution · attempt ${checkpoint.attempt}`)).waitFor()
  const resumeButton = page.getByRole('button', { name: 'Resume from verified work' })
  await resumeButton.waitFor()
  const dispatchResponse = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().includes(`/operations/${evidence.operation_id}/dispatch`), { timeout: 30_000 })
  await resumeButton.click()
  const dispatch = await dispatchResponse
  const dispatchStatus = dispatch.status()
  const dispatchBody = await dispatch.json()
  assert.equal(dispatchStatus, 202)
  assert.equal(dispatchBody.attempt, originalAttempt + 1)
  assert.equal(dispatchBody.airflow_run_id, `dataris_${evidence.operation_id.replaceAll('-', '')}_attempt_${originalAttempt + 1}`)
  const repeated = await api(page, `${statusPath}/dispatch`, 'POST')
  const repeatedDispatchStatus = repeated.status
  assert.equal(repeatedDispatchStatus, 409)
  const deadline = Date.now() + 180_000
  let result
  while (Date.now() < deadline) {
    result = await api(page, statusPath)
    assert.equal(result.status, 200)
    if (['succeeded', 'failed'].includes(result.body.status)) break
    await page.waitForTimeout(1000)
  }
  assert.equal(result?.body.status, 'succeeded', JSON.stringify(result?.body))
  assert.equal(result.body.attempt, originalAttempt + 1)
  assert.equal(result.body.execution_id, checkpoint.execution_id)
  assert.equal(result.body.current_checkpoint.execution_id, checkpoint.execution_id)
  assert.equal(result.body.current_checkpoint.attempt, originalAttempt + 1)
  assert.equal(result.body.current_checkpoint.committed_progress.processing_reused, true)
  assert.deepEqual(result.body.previous_attempts.map((item) => item.attempt).sort(), Array.from({ length: originalAttempt + 1 }, (_, index) => index + 1))
  assert.equal(result.body.previous_attempts.find((item) => item.attempt === checkpoint.attempt).execution_id, checkpoint.execution_id)
  assert.equal(result.body.output_asset_ids.length, 1)
  assert.deepEqual(result.body.output_asset_ids, [checkpoint.verified_outputs[0].asset_id])
  const output = await api(page, `/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${result.body.output_asset_ids[0]}`)
  assert.equal(output.status, 200)
  assert.equal(output.body.integrity.observed_sha256, result.body.current_checkpoint.verified_outputs[0].sha256)

  await page.goto(assetPage(evidence.input_asset_id))
  await page.getByRole('heading', { name: new RegExp(`succeeded · attempt ${originalAttempt + 1}`, 'i') }).waitFor()
  await page.getByText(new RegExp(`Previous attempt ${checkpoint.attempt}`)).waitFor()
  await page.getByText(new RegExp(`Verified checkpoint: completed Bronze execution · attempt ${originalAttempt + 1}`)).waitFor()
  await page.getByText(result.body.output_asset_ids[0]).waitFor()
  await page.screenshot({ path: resolve(artifactDirectory, 'recovered-result.png'), fullPage: true })

  const memberContext = await browser.newContext()
  const memberPage = await memberContext.newPage()
  await signIn(memberPage, credentials.member.username, credentials.member.password)
  const denied = await memberPage.evaluate(async ({ workspaceId, projectId, crossProjectId, operationId }) => {
    const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
    const scoped = `/api/v1/workspaces/${workspaceId}/projects/${projectId}/operations/${operationId}`
    const cross = `/api/v1/workspaces/${workspaceId}/projects/${crossProjectId}/operations/${operationId}`
    const status = await fetch(scoped, { credentials: 'same-origin' })
    const crossProjectStatus = await fetch(cross, { credentials: 'same-origin' })
    const retry = await fetch(`${scoped}/dispatch`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } })
    const crossProjectRetry = await fetch(`${cross}/dispatch`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } })
    return { status_access: status.status, retry: retry.status, cross_project_status: crossProjectStatus.status, cross_project_retry: crossProjectRetry.status }
  }, { workspaceId, projectId, crossProjectId, operationId: evidence.operation_id })
  assert.deepEqual(denied, { status_access: 404, retry: 404, cross_project_status: 404, cross_project_retry: 404 })
  await memberContext.close()

  evidence.retry_dispatch_status = dispatchStatus
  evidence.repeated_dispatch_status = repeatedDispatchStatus
  evidence.final = result.body
  evidence.output_asset = { id: output.body.id, byte_size: output.body.byte_size, sha256: output.body.integrity.observed_sha256 }
  evidence.authorization = denied
  evidence.screenshots = ['recovered-result.png']
  await writeFile(evidencePath, `${JSON.stringify(evidence, null, 2)}\n`)
  console.log(JSON.stringify({ operation_id: evidence.operation_id, status: result.body.status, attempt: result.body.attempt, execution_id: result.body.execution_id, output_asset_ids: result.body.output_asset_ids, previous_attempts: result.body.previous_attempts, retry_dispatch_status: dispatchStatus, repeated_dispatch_status: repeatedDispatchStatus, authorization: denied }, null, 2))
  await context.close()
} finally {
  await browser.close()
}
}

await main()
