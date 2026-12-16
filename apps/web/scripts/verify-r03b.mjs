import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const origin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:8088'
const credentials = JSON.parse(await readFile(resolve('../../airflow/.identity/credentials.json'), 'utf8'))
const stamp = Date.now().toString()
const artifacts = resolve('artifacts/r03b')
await mkdir(artifacts, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })

async function signIn(page, username, password) {
  await page.goto(`${origin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })
}

async function api(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
    const headers = method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }
    const response = await fetch(path, { method, credentials: 'same-origin', headers, ...(body === undefined ? {} : { body: JSON.stringify(body) }) })
    return { status: response.status, body: await response.json().catch(() => null) }
  }, { path, method, body })
}

async function createWorkspace(page, name) {
  await page.goto(`${origin}/workspaces`)
  await page.getByLabel('Workspace name').fill(name)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await page.getByRole('heading', { name }).waitFor()
  return page.url().match(/\/workspaces\/([0-9a-f-]+)$/i)[1]
}

async function createProject(page, workspaceId, name) {
  await page.goto(`${origin}/workspaces/${workspaceId}`)
  await page.getByLabel('Project name').fill(name)
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.getByRole('heading', { name }).waitFor()
  return page.url().match(/\/projects\/([0-9a-f-]+)$/i)[1]
}

try {
  const ownerContext = await browser.newContext({ viewport: { width: 1440, height: 1100 } })
  const owner = await ownerContext.newPage()
  await signIn(owner, credentials.users.administrator.username, credentials.users.administrator.password)
  const me = await api(owner, '/api/v1/auth/me')
  assert.equal(me.status, 200)
  const retainedStorage = await api(owner, '/api/v1/workspaces/33339123-3ab8-4d8f-8007-cef1f2194fb6/projects/3458aa4f-6845-47e3-a353-659ee39034ba/storage')
  assert.equal(retainedStorage.status, 200)
  assert.ok(retainedStorage.body.items.some((item) => item.selected_for === 'preserved_data'))
  const retainedDataset = await api(owner, '/api/v1/workspaces/a5c27b2d-fa1f-43a5-ad26-e7fafe818216/projects/d408d357-7752-44cd-9238-44d47f048723/catalog/datasets/dc8dc5ca-70ba-47e0-97fb-d22ae45da9e4')
  assert.equal(retainedDataset.status, 200)
  execFileSync('pwsh', ['-NoProfile', '-File', resolve('../../deploy/compose.ps1'), 'bootstrap-admin'], { stdio: 'inherit' })

  const workspaceId = await createWorkspace(owner, `R03-B storage ${stamp}`)
  const projectA = await createProject(owner, workspaceId, `R03-B quota A ${stamp}`)
  const projectB = await createProject(owner, workspaceId, `R03-B quota B ${stamp}`)
  const base = `/api/v1/workspaces/${workspaceId}`
  const rootA = `/var/lib/dataris/storage/r03b/${stamp}/a`
  const rootB = `/var/lib/dataris/storage/r03b/${stamp}/b`
  const rootConfig = (path, minimumFreeBytes = 0) => ({ root: { uri: path }, access: { read: 'allowed', write: 'allowed' }, capacity: { minimum_free_bytes: minimumFreeBytes }, availability: 'required' })
  const storageA = crypto.randomUUID(); const storageB = crypto.randomUUID()
  for (const [storageId, path] of [[storageA, rootA], [storageB, rootB]]) {
    const result = await api(owner, `${base}/storage/registered`, 'POST', { storage_id: storageId, type: 'local_filesystem', role: 'preserved_data', configuration: rootConfig(path) })
    assert.equal(result.status, 201, JSON.stringify(result.body))
  }
  const update = await api(owner, `${base}/storage/registered/${storageA}`, 'PATCH', { configuration: rootConfig(rootA, 1) })
  assert.equal(update.status, 200)
  execFileSync('docker', ['exec', 'dataris-api-1', 'mkdir', '-p', rootA, rootB])
  const projectPath = (id) => `/api/v1/workspaces/${workspaceId}/projects/${id}`
  for (const projectId of [projectA, projectB]) {
    const location = projectId === projectA ? storageA : storageB
    assert.equal((await api(owner, `${projectPath(projectId)}/storage/locations`, 'PUT', { storage_ids: [location] })).status, 200)
    assert.equal((await api(owner, `${projectPath(projectId)}/storage/policies`, 'PUT', { purpose: 'preserved_data', storage_id: location })).status, 200)
  }
  const validation = await api(owner, `${projectPath(projectA)}/storage/${storageA}/validate`, 'POST', {})
  assert.equal(validation.status, 200)
  assert.equal(validation.body.status, 'available')
  await owner.goto(`${origin}/workspaces/${workspaceId}/projects/${projectA}/storage`)
  await owner.getByRole('heading', { name: 'Project storage' }).waitFor()
  await owner.getByRole('button', { name: 'Validate connectivity' }).first().click()
  await owner.getByRole('status').filter({ hasText: 'Connected' }).waitFor()
  assert.equal((await api(owner, `${base}/storage/registered/${storageA}`, 'PATCH', { enabled: false })).status, 409)
  assert.equal((await api(owner, `${projectPath(projectA)}/storage/locations`, 'PUT', { storage_ids: [] })).status, 409)

  await owner.goto(`${origin}/workspaces/${workspaceId}/projects/${projectA}/storage`)
  await owner.getByRole('heading', { name: 'Project storage' }).waitFor()
  await owner.screenshot({ path: resolve(artifacts, 'storage-admin.png'), fullPage: true })

  const datasetId = crypto.randomUUID()
  const dataset = await api(owner, `${projectPath(projectA)}/catalog/datasets`, 'POST', { document: { contract_version: '1.0', id: datasetId, kind: 'dataset', name: `R03-B synthetic dataset ${stamp}` } })
  assert.equal(dataset.status, 201)
  assert.equal((await api(owner, `${projectPath(projectA)}/storage/quota`, 'PUT', { quota_bytes: 32, operation_limit_bytes: 32, temporary_limit_bytes: 8 })).status, 200)

  async function upload(bytes, filename, targetProjectId = projectA) {
    return owner.evaluate(async ({ projectPath, datasetId, bytes, filename }) => {
      const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
      const form = new FormData(); form.set('dataset_id', datasetId); form.set('file', new File([new Uint8Array(bytes)], filename, { type: 'application/octet-stream' }))
      const response = await fetch(`${projectPath}/acquisitions/upload`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf }, body: form })
      return { status: response.status, body: await response.json().catch(() => null) }
    }, { projectPath: projectPath(targetProjectId), datasetId, bytes, filename })
  }
  const initial = await api(owner, `${projectPath(projectA)}/storage/quota`)
  const uploaded = await upload([1, 2, 3, 4], 'four.bin')
  assert.equal(uploaded.status, 200, JSON.stringify(uploaded.body))
  const afterUpload = await api(owner, `${projectPath(projectA)}/storage/quota`)
  assert.equal(afterUpload.body.committed_bytes, 4)
  assert.equal(afterUpload.body.reserved_bytes, 0)
  assert.equal(afterUpload.body.available_bytes, 28)
  const oversized = await upload(Array(33).fill(7), 'oversized.bin')
  assert.equal(oversized.status, 413)
  const afterOversized = await api(owner, `${projectPath(projectA)}/storage/quota`)
  assert.equal(afterOversized.body.committed_bytes, 4)
  assert.equal(afterOversized.body.reserved_bytes, 0)
  const concurrent = await Promise.all([upload(Array(16).fill(8), 'concurrent-a.bin'), upload(Array(16).fill(9), 'concurrent-b.bin')])
  assert.equal(concurrent.filter((item) => item.status === 200).length, 1)
  assert.equal(concurrent.filter((item) => item.status === 413).length, 1)
  const afterConcurrent = await api(owner, `${projectPath(projectA)}/storage/quota`)
  assert.equal(afterConcurrent.body.committed_bytes, 20)
  assert.equal(afterConcurrent.body.reserved_bytes, 0)
  assert.equal(afterConcurrent.body.available_bytes, 12)
  const crossProjectUpload = await upload([5], 'cross-project.bin', projectB)
  assert.equal(crossProjectUpload.status, 404)

  const memberContext = await browser.newContext({ viewport: { width: 1440, height: 1100 } })
  const member = await memberContext.newPage()
  await signIn(member, credentials.users.member.username, credentials.users.member.password)
  const memberCandidates = await api(owner, '/api/v1/members/candidates')
  const memberRecord = memberCandidates.body.items.find((item) => item.email === `${credentials.users.member.username}@localhost`)
  assert.ok(memberRecord)
  assert.equal((await api(owner, `${base}/members`, 'PUT', { user_id: memberRecord.id, role: 'viewer' })).status, 200)
  assert.equal((await api(member, `${base}/storage/registered`, 'POST', { storage_id: crypto.randomUUID(), type: 'local_filesystem', role: 'preserved_data', configuration: rootConfig(rootB) })).status, 404)
  assert.equal((await api(member, `${projectPath(projectA)}/storage/policies`, 'PUT', { purpose: 'preserved_data', storage_id: storageB })).status, 404)
  assert.equal((await api(member, `${projectPath(projectA)}/storage/quota`, 'PUT', { quota_bytes: 99, operation_limit_bytes: 99, temporary_limit_bytes: 99 })).status, 404)
  assert.equal((await api(member, `${projectPath(projectA)}/storage/${storageA}/validate`, 'POST', {})).status, 404)
  await member.goto(`${origin}/workspaces/${workspaceId}/projects/${projectA}/storage`)
  await member.getByRole('alert').first().waitFor()
  await member.screenshot({ path: resolve(artifacts, 'storage-member.png'), fullPage: true })
  await memberContext.close()

  const db = execFileSync('docker', ['exec', 'dataris-postgres-1', 'psql', '-U', 'dataris_pilot', '-d', 'dataris_pilot', '-Atc', `select state || ':' || coalesce(actual_bytes::text, '') || ':' || reserved_bytes from project_storage_reservations where project_id='${projectA}' order by created_at`], { encoding: 'utf8' }).trim().split(/\r?\n/)
  assert.equal(db.filter((line) => line === 'committed:4:4').length, 1)
  assert.equal(db.filter((line) => line === 'committed:16:16').length, 1)
  assert.equal(db.filter((line) => line === 'released::0').length, 2)
  const assetCount = execFileSync('docker', ['exec', 'dataris-postgres-1', 'psql', '-U', 'dataris_pilot', '-d', 'dataris_pilot', '-Atc', `select count(*) from assets where dataset_id='${datasetId}'`], { encoding: 'utf8' }).trim()
  assert.equal(assetCount, '2')
  const fourDigest = execFileSync('docker', ['exec', 'dataris-api-1', 'sha256sum', `${rootA}/uploads/${datasetId}/${uploaded.body.asset_id}/four.bin`], { encoding: 'utf8' }).trim().split(/\s+/)[0]
  assert.equal(fourDigest, uploaded.body.sha256)
  const winningUpload = concurrent.find((item) => item.status === 200)
  const winningName = concurrent[0].status === 200 ? 'concurrent-a.bin' : 'concurrent-b.bin'
  const winnerDigest = execFileSync('docker', ['exec', 'dataris-api-1', 'sha256sum', `${rootA}/uploads/${datasetId}/${winningUpload.body.asset_id}/${winningName}`], { encoding: 'utf8' }).trim().split(/\s+/)[0]
  assert.equal(winnerDigest, winningUpload.body.sha256)
  assert.equal((await api(owner, `${projectPath(projectB)}/storage/quota`)).body.committed_bytes, 0)
  await owner.goto(`${origin}/workspaces/${workspaceId}/projects/${projectA}/storage`)
  await owner.getByRole('heading', { name: 'Project storage' }).waitFor()
  await owner.screenshot({ path: resolve(artifacts, 'quota-accounting.png'), fullPage: true })
  console.log(JSON.stringify({ result: 'PASS', statusCodes: { upload: uploaded.status, oversized: oversized.status, concurrent: concurrent.map((item) => item.status), crossProjectUpload: crossProjectUpload.status, unauthorized: [404, 404, 404] }, quotaBefore: initial.body, afterUpload: afterUpload.body, afterOversized: afterOversized.body, afterConcurrent: afterConcurrent.body, reservations: db, acceptedAssetCount: assetCount, storedSha256: [fourDigest, winnerDigest], screenshots: ['storage-admin.png', 'storage-member.png', 'quota-accounting.png'] }, null, 2))
  await ownerContext.close()
} finally {
  await browser.close()
}
