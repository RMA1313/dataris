import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:5173'
const apiOrigin = process.env.DATARIS_API_ORIGIN ?? 'http://127.0.0.1:8010'
const credentialPath = resolve('../../airflow/.identity/credentials.json')
const credentials = JSON.parse(await readFile(credentialPath, 'utf8'))
const stamp = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`
const persistenceCheck = process.argv.includes('--persistence-check')
const storageLifecycleCheck = process.argv.includes('--storage-lifecycle-check')
const artifacts = resolve('artifacts/m14c')
const storageArtifacts = resolve('artifacts/storage-lifecycle')
await mkdir(artifacts, { recursive: true })
await mkdir(storageArtifacts, { recursive: true })

const browser = await chromium.launch({ channel: 'chrome', headless: true })

async function signIn(page, username, password) {
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
}

async function applicationRequest(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const csrf = document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))
      ?.split('=').slice(1).join('=')
    const headers = { 'Content-Type': 'application/json' }
    if (csrf && method !== 'GET') headers['X-CSRF-Token'] = decodeURIComponent(csrf)
    const response = await fetch(path, {
      method,
      credentials: 'same-origin',
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    return { status: response.status, body: await response.json().catch(() => null) }
  }, { path, method, body })
}

async function createWorkspace(page, name) {
  await page.goto(`${webOrigin}/workspaces`)
  await page.getByLabel('Workspace name').fill(name)
  await page.getByLabel('Description').fill('Synthetic browser acceptance workspace')
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await page.getByRole('heading', { name }).waitFor({ timeout: 5_000 }).catch(async (error) => {
    throw new Error(`Workspace creation failed at ${page.url()}: ${await page.locator('body').innerText()}`, { cause: error })
  })
  const match = page.url().match(/\/workspaces\/([0-9a-f-]+)$/i)
  assert.ok(match, 'workspace creation must navigate to a bookmarkable workspace URL')
  return match[1]
}

async function createProject(page, workspaceId, name) {
  await page.goto(`${webOrigin}/workspaces/${workspaceId}`)
  await page.getByRole('heading', { name: 'Create a project' }).waitFor()
  await page.getByLabel('Project name').fill(name)
  await page.getByLabel('Description').fill('Synthetic browser acceptance project')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.getByRole('heading', { name }).waitFor()
  const match = page.url().match(/\/projects\/([0-9a-f-]+)$/i)
  assert.ok(match, 'project creation must navigate to a bookmarkable project URL')
  return match[1]
}

async function verifyStorageLifecycle(page) {
  const workspaceId = await createWorkspace(page, `Storage lifecycle ${stamp}`)
  const projectId = await createProject(page, workspaceId, `Storage journey ${stamp}`)
  const sourcePath = `/var/lib/dataris/storage/browser-acceptance-${stamp}/source`
  const destinationPath = `/var/lib/dataris/storage/browser-acceptance-${stamp}/destination`
  const apiContainers = execFileSync('docker', [
    'ps', '--filter', 'label=com.docker.compose.project=dataris-public-pilot',
    '--filter', 'label=com.docker.compose.service=api', '--format', '{{.ID}}',
  ], { encoding: 'utf8' }).trim().split(/\r?\n/).filter(Boolean)
  assert.equal(apiContainers.length, 1, 'verification requires the single canonical API container')
  execFileSync('docker', ['exec', apiContainers[0], 'mkdir', '-p', sourcePath, destinationPath], { stdio: 'inherit' })
  const datasetId = crypto.randomUUID()
  const dataset = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets`, 'POST', {
    document: { contract_version: '1.0', id: datasetId, kind: 'dataset', name: `Synthetic lifecycle dataset ${stamp}` },
  })
  assert.equal(dataset.status, 201, JSON.stringify(dataset.body))

  const rootConfiguration = (uri) => ({
    root: { uri },
    access: { read: 'allowed', write: 'allowed' },
    capacity: { minimum_free_bytes: 0 },
    availability: 'required',
  })
  const sourceStorageId = crypto.randomUUID()
  const destinationStorageId = crypto.randomUUID()
  for (const [storageId, uri] of [[sourceStorageId, sourcePath], [destinationStorageId, destinationPath]]) {
    const registered = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/storage/registered`, 'POST', {
      storage_id: storageId,
      type: 'local_filesystem',
      role: 'preserved_data',
      configuration: rootConfiguration(uri),
    })
    assert.equal(registered.status, 201, JSON.stringify(registered.body))
  }
  const allowedRoots = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/storage/locations`, 'PUT', {
    storage_ids: [sourceStorageId, destinationStorageId],
  })
  assert.equal(allowedRoots.status, 200, JSON.stringify(allowedRoots.body))
  const policy = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/storage/policies`, 'PUT', {
    purpose: 'preserved_data',
    storage_id: sourceStorageId,
  })
  assert.equal(policy.status, 200, JSON.stringify(policy.body))
  const quota = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/storage/quota`, 'PUT', {
    quota_bytes: 4096,
    operation_limit_bytes: 2048,
    temporary_limit_bytes: 1024,
  })
  assert.equal(quota.status, 200, JSON.stringify(quota.body))

  const payload = 'record,value\nsynthetic,7\n'
  const uploaded = await page.evaluate(async ({ path, datasetId, payload }) => {
    const csrf = decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
    const form = new FormData()
    form.set('dataset_id', datasetId)
    form.set('description', 'Synthetic browser replication acceptance')
    form.set('file', new File([payload], 'browser-payload.csv', { type: 'text/csv' }))
    const response = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf }, body: form })
    return { status: response.status, body: await response.json() }
  }, { path: `/api/v1/workspaces/${workspaceId}/projects/${projectId}/acquisitions/upload`, datasetId, payload })
  assert.equal(uploaded.status, 200, JSON.stringify(uploaded.body))
  const assetId = uploaded.body.asset_id
  const expectedSha256 = createHash('sha256').update(payload).digest('hex')
  assert.equal(uploaded.body.sha256, expectedSha256)
  const finalized = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`)
  assert.equal(finalized.status, 200, JSON.stringify(finalized.body))
  assert.equal(finalized.body.locations[0].integrity_status, 'verified')
  assert.equal(finalized.body.locations[0].storage_id, sourceStorageId)
  await page.goto(`${webOrigin}/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`)
  await page.getByRole('heading', { name: 'Replication and relocation' }).waitFor()
  await page.getByLabel('Verified source location').selectOption(uploaded.body.location_id)
  await page.getByLabel('Authorized destination').selectOption(destinationStorageId)
  await page.getByLabel('Destination relative path').fill('replica.csv')
  await page.getByRole('button', { name: 'Replicate' }).click()
  const replicationMessage = page.getByRole('status').filter({ hasText: /Operation .* verified/ })
  await replicationMessage.waitFor({ timeout: 15_000 })
  const persistedReplication = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/storage/transfers`)
  assert.equal(persistedReplication.status, 200)
  const replication = persistedReplication.body.find((item) => item.asset_id === assetId && item.kind === 'replicate')
  assert.ok(replication)
  assert.equal(replication.integrity.sha256, expectedSha256)
  assert.equal(replication.status, 'verified')
  await page.screenshot({ path: resolve(storageArtifacts, 'replication-verified.png'), fullPage: true })

  await page.getByLabel('Destination relative path').fill('relocated.csv')
  await page.getByRole('button', { name: 'Relocate' }).click()
  await page.getByRole('status').filter({ hasText: /Operation .* completed/ }).waitFor({ timeout: 15_000 })
  const persistedRelocation = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/storage/transfers`)
  const relocation = persistedRelocation.body.find((item) => item.asset_id === assetId && item.kind === 'relocate')
  assert.ok(relocation)
  assert.equal(relocation.status, 'completed')
  assert.equal(relocation.integrity.sha256, expectedSha256)
  const details = await applicationRequest(page, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}`)
  assert.equal(details.body.id, assetId)
  assert.equal(details.body.integrity.observed_sha256, expectedSha256)
  assert.ok(details.body.locations.some((item) => item.availability === 'deleted'))
  assert.ok(details.body.locations.some((item) => item.availability === 'available' && item.integrity_status === 'verified'))
  await page.screenshot({ path: resolve(storageArtifacts, 'relocation-completed.png'), fullPage: true })
  console.log(JSON.stringify({
    workspace_id: workspaceId,
    project_id: projectId,
    asset_id: assetId,
    sha256: expectedSha256,
    replication_operation_id: replication.id,
    relocation_operation_id: relocation.id,
    replication_state: replication.status,
    relocation_state: relocation.status,
  }))
}

async function signOut(page) {
  const currentSession = (await page.context().cookies(apiOrigin))
    .find((cookie) => cookie.name === 'dataris_session')?.value
  assert.ok(currentSession, 'authenticated browser must hold a Dataris session cookie')
  await page.getByRole('button', { name: /Local (Administrator|Member)/ }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await page.getByRole('heading', { name: 'Sign in to Dataris' }).waitFor()
  const replay = await fetch(`${apiOrigin}/api/v1/auth/me`, {
    headers: { Cookie: `dataris_session=${currentSession}` },
  })
  assert.equal(replay.status, 401, 'logout must revoke replay of the old server-side session')
}

try {
  const memberContext = await browser.newContext()
  const memberPage = await memberContext.newPage()
  await signIn(memberPage, credentials.users.member.username, credentials.users.member.password)
  const memberIdentity = await applicationRequest(memberPage, '/api/v1/auth/me')
  assert.equal(memberIdentity.status, 200)
  if (persistenceCheck) {
    const persistedWorkspaces = await applicationRequest(memberPage, '/api/v1/workspaces')
    assert.equal(persistedWorkspaces.status, 200)
    assert.ok(persistedWorkspaces.body.items.length > 0, 'application workspace data must survive restart')
    await memberPage.screenshot({ path: resolve(artifacts, 'restart-persistence-member.png'), fullPage: true })
  }
  await signOut(memberPage)
  await memberContext.close()
  if (persistenceCheck) {
    console.log('PASS persisted Keycloak identity and workspace data after restart with a new session')
    if (storageLifecycleCheck) {
      const adminContext = await browser.newContext()
      const adminPage = await adminContext.newPage()
      await signIn(adminPage, credentials.users.administrator.username, credentials.users.administrator.password)
      await verifyStorageLifecycle(adminPage)
      await signOut(adminPage)
      await adminContext.close()
      console.log('PASS browser replication and relocation through the existing asset detail page')
    }
  } else {
  console.log('PASS Keycloak authentication created a real unprivileged second application identity')

  const adminContext = await browser.newContext()
  const adminPage = await adminContext.newPage()
  await signIn(adminPage, credentials.users.administrator.username, credentials.users.administrator.password)
  const administratorIdentity = await applicationRequest(adminPage, '/api/v1/auth/me')
  assert.equal(administratorIdentity.status, 200)
  execFileSync('pwsh', ['-NoProfile', '-File', resolve('../../deploy/compose.ps1'), 'bootstrap-admin'], { stdio: 'inherit' })
  const administratorPermissions = await applicationRequest(adminPage, '/api/v1/auth/permissions')
  assert.equal(administratorPermissions.status, 200)
  assert.ok(administratorPermissions.body.permissions.includes('instance:admin'))
  assert.ok(administratorPermissions.body.permissions.includes('project:associate'))
  console.log('PASS explicit audited bootstrap granted platform administration to the prepared owner')

  const workspaceA = await createWorkspace(adminPage, `Acceptance workspace ${stamp}`)
  const candidates = await applicationRequest(adminPage, `/api/v1/workspaces/${workspaceA}/registry-project-candidates`)
  assert.equal(candidates.status, 200)
  assert.ok(candidates.body.items.length > 0, 'retained registry projects must be available for association')
  const retainedProject = candidates.body.items[0]
  await adminPage.getByLabel('Registry project').selectOption(retainedProject.id)
  await adminPage.getByRole('button', { name: 'Associate project' }).click()
  await adminPage.getByRole('status').filter({ hasText: 'Existing project associated.' }).waitFor()
  const association = await applicationRequest(adminPage, `/api/v1/workspaces/${workspaceA}/projects/${retainedProject.id}`)
  assert.equal(association.status, 200)
  assert.equal(association.body.registry_project_id, retainedProject.id)

  const projectA = await createProject(adminPage, workspaceA, `Acceptance project ${stamp}`)
  const projectB = await createProject(adminPage, workspaceA, `Restricted project ${stamp}`)
  const workspaceB = await createWorkspace(adminPage, `Private workspace ${stamp}`)
  const projectC = await createProject(adminPage, workspaceB, `Private project ${stamp}`)

  const memberCandidateResponse = await applicationRequest(adminPage, '/api/v1/members/candidates')
  assert.equal(memberCandidateResponse.status, 200)
  const member = memberCandidateResponse.body.items.find((item) => item.email === `${credentials.users.member.username}@localhost`)
  assert.ok(member, 'the authenticated Keycloak member must be available for membership assignment')
  await adminPage.goto(`${webOrigin}/workspaces/${workspaceA}`)
  await adminPage.getByLabel('Application user').selectOption(member.id)
  await adminPage.getByLabel('Role').selectOption('viewer')
  await adminPage.getByRole('button', { name: 'Add member' }).click()
  await adminPage.getByText(/Local Member · viewer/).waitFor()
  await adminPage.goto(`${webOrigin}/workspaces/${workspaceA}/projects/${projectA}`)
  await adminPage.getByLabel('Application user').selectOption(member.id)
  await adminPage.getByRole('button', { name: 'Add project member' }).click()
  console.log('PASS workspace membership and project membership assigned with distinct viewer/member roles')

  await adminPage.goto(`${webOrigin}/workspaces/${workspaceA}/projects/${projectA}`)
  await adminPage.getByLabel('Name').fill(`Updated acceptance project ${stamp}`)
  await adminPage.getByLabel('Description').fill('Updated synthetic project metadata')
  await adminPage.getByRole('button', { name: 'Save changes' }).click()
  await adminPage.getByRole('heading', { name: `Updated acceptance project ${stamp}` }).waitFor()
  await adminPage.screenshot({ path: resolve(artifacts, 'workspace-project-owner.png'), fullPage: true })
  const restoredOwner = await adminPage.reload()
  assert.equal(restoredOwner.status(), 200)
  const restoredIdentity = await applicationRequest(adminPage, '/api/v1/auth/me')
  assert.equal(restoredIdentity.status, 200, 'refresh must restore the persisted application session')

  const memberContextAgain = await browser.newContext()
  const memberPageAgain = await memberContextAgain.newPage()
  await signIn(memberPageAgain, credentials.users.member.username, credentials.users.member.password)
  const memberWorkspaces = await applicationRequest(memberPageAgain, '/api/v1/workspaces')
  assert.equal(memberWorkspaces.status, 200)
  assert.ok(memberWorkspaces.body.items.some((item) => item.id === workspaceA))
  assert.ok(!memberWorkspaces.body.items.some((item) => item.id === workspaceB))
  assert.equal((await applicationRequest(memberPageAgain, `/api/v1/workspaces/${workspaceA}/projects/${projectA}`)).status, 200)
  assert.equal((await applicationRequest(memberPageAgain, `/api/v1/workspaces/${workspaceA}/projects/${projectB}`)).status, 404)
  assert.equal((await applicationRequest(memberPageAgain, `/api/v1/workspaces/${workspaceB}/projects/${projectC}`)).status, 404)
  assert.equal((await applicationRequest(memberPageAgain, `/api/v1/workspaces/${workspaceA}/projects/${projectA}`, 'PATCH', { name: 'Unauthorized escalation', description: 'denied' })).status, 404)
  assert.equal((await applicationRequest(memberPageAgain, '/api/v1/workspaces', 'POST', { name: 'Unauthorized workspace' })).status, 403)
  await memberPageAgain.goto(`${webOrigin}/workspaces/${workspaceB}/projects/${projectC}`)
  await memberPageAgain.getByRole('alert').getByText('This project is unavailable or you do not have access.').waitFor()
  await memberPageAgain.goto(`${webOrigin}/workspaces/${workspaceA}/projects/${projectA}`)
  await memberPageAgain.getByRole('heading', { name: `Updated acceptance project ${stamp}` }).waitFor()
  await memberPageAgain.screenshot({ path: resolve(artifacts, 'workspace-project-member.png'), fullPage: true })
  console.log('PASS second-user authorization, cross-workspace/project isolation, manipulated URL, and direct API denial')

  await adminPage.goto(`${webOrigin}/workspaces/${workspaceA}/projects/${projectA}`)
  await adminPage.getByRole('button', { name: 'Archive project' }).click()
  await adminPage.waitForURL(`**/workspaces/${workspaceA}`)
  const archived = await applicationRequest(adminPage, `/api/v1/workspaces/${workspaceA}/projects/${projectA}`)
  assert.equal(archived.status, 404)
  const preserved = execFileSync('docker', [
    'exec', 'dataris-postgres-1', 'psql', '-U', 'dataris_pilot', '-d', 'dataris_pilot', '-Atc',
    `SELECT count(*) || ':' || (SELECT status FROM application_workspace_projects WHERE workspace_id='${workspaceA}' AND project_id='${projectA}') FROM projects WHERE id='${projectA}'`,
  ], { encoding: 'utf8' }).trim()
  assert.equal(preserved, '1:archived', 'archival must preserve the canonical registry project and history row')
  console.log('PASS metadata update, archive concealment, and retained registry/history records')

  await signOut(adminPage)
  await adminContext.close()
  await signOut(memberPageAgain)
  await memberContextAgain.close()
  console.log('PASS logout revoked both authenticated sessions')
  }
} finally {
  await browser.close()
}
