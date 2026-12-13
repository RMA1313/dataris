import assert from 'node:assert/strict'
import { mkdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:5173'
const apiOrigin = process.env.DATARIS_API_ORIGIN ?? 'http://127.0.0.1:8010'
const workspaceId = process.env.DATARIS_M15_WORKSPACE_ID ?? 'a5c27b2d-fa1f-43a5-ad26-e7fafe818216'
const projectId = process.env.DATARIS_M15_PROJECT_ID ?? 'd408d357-7752-44cd-9238-44d47f048723'
const restrictedProjectId = process.env.DATARIS_M15_RESTRICTED_PROJECT_ID ?? '638c1419-137b-433a-b631-d20552827715'
const restrictedWorkspaceId = process.env.DATARIS_M15_RESTRICTED_WORKSPACE_ID ?? 'a5c27b2d-fa1f-43a5-ad26-e7fafe818216'
const credentialPath = resolve('../../airflow/.identity/credentials.json')
const credentials = JSON.parse(await readFile(credentialPath, 'utf8'))
const artifacts = resolve('artifacts/m15')
await mkdir(artifacts, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const base = `/workspaces/${workspaceId}/projects/${projectId}/catalog`

async function signIn(page, username, password) {
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 30_000 })
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
}

async function api(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const csrf = document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))
      ?.split('=').slice(1).join('=')
    const headers = {}
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (csrf && method !== 'GET') headers['X-CSRF-Token'] = decodeURIComponent(csrf)
    const response = await fetch(path.replace(/^http:\/\/127\.0\.0\.1:8010/, ''), {
      method,
      credentials: 'same-origin',
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    return { status: response.status, body: await response.json().catch(() => null) }
  }, { path: `${apiOrigin}${path}`, method, body })
}

try {
  const ownerContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const owner = await ownerContext.newPage()
  await signIn(owner, credentials.users.administrator.username, credentials.users.administrator.password)

  const project = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}`)
  assert.equal(project.status, 200, 'the real administrator must read the retained pilot project')
  await owner.goto(`${webOrigin}${base}/datasets`)
  await owner.getByRole('heading', { name: 'Data catalog' }).waitFor()
  await owner.getByRole('link', { name: 'Data catalog' }).waitFor()
  await owner.getByLabel('Search datasets').fill('M13-C synthetic annual global series')
  await owner.getByRole('button', { name: 'Search' }).click()
  await owner.getByText('M13-C synthetic annual global series').waitFor()
  await owner.screenshot({ path: resolve(artifacts, 'catalog-datasets.png'), fullPage: true })
  const datasetRow = owner.getByRole('row').filter({ hasText: 'M13-C synthetic annual global series' })
  await datasetRow.getByRole('link', { name: 'Open' }).click()
  await owner.getByRole('heading', { name: 'M13-C synthetic annual global series' }).waitFor()
  await owner.reload()
  await owner.getByRole('heading', { name: 'M13-C synthetic annual global series' }).waitFor()

  const datasetId = 'dc8dc5ca-70ba-47e0-97fb-d22ae45da9e4'
  const detail = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${datasetId}`)
  assert.equal(detail.status, 200)
  const canonical = detail.body
  for (const relation of ['sources', 'publishers', 'releases', 'distributions', 'assets']) {
    assert.ok(detail.body[relation]?.length, `retained pilot must include related ${relation}`)
  }
  const evidence = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${datasetId}/evidence`)
  assert.equal(evidence.status, 200)
  assert.ok(evidence.body.schema.items.some((field) => field.name === 'year'))
  assert.ok(evidence.body.profiling.items.some((profile) => profile.fields.some((field) => field.name === 'year')))
  assert.ok(evidence.body.acceptance.items.some((item) => item.decision === 'accepted'))
  assert.ok(!JSON.stringify(evidence.body).includes('representative_values'), 'profile summaries must not include sampled cell values')
  await owner.getByText('Schema, profiling, quality and acceptance').waitFor()
  await owner.getByText(/accepted/, { exact: false }).waitFor()
  await owner.screenshot({ path: resolve(artifacts, 'catalog-dataset-evidence.png'), fullPage: true })

  for (const relation of ['publishers', 'sources', 'releases', 'distributions']) {
    const record = detail.body[relation][0]
    const response = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/${relation}/${record.id}`)
    assert.equal(response.status, 200, `${relation} detail must remain in project scope`)
    if (relation === 'sources') assert.ok(!Object.hasOwn(response.body, 'configuration'), 'sensitive source configuration must not be exposed')
    const related = owner.locator('.catalog-related a').filter({ hasText: record.id }).first()
    await related.click()
    await owner.getByText(record.id).waitFor()
    await owner.goto(`${webOrigin}${base}/datasets/${datasetId}`)
    await owner.getByRole('heading', { name: canonical.name }).waitFor()
  }
  await owner.goto(`${webOrigin}${base}/snapshots`)
  await owner.getByRole('heading', { name: 'Data catalog' }).waitFor()
  await owner.goto(`${webOrigin}${base}/datasets/${datasetId}`)
  await owner.getByRole('heading', { name: canonical.name }).waitFor()

  const csv = detail.body.assets.find((asset) => asset.original_filename === 'global-series.csv')
  assert.ok(csv, 'the selected synthetic CSV asset must be registered')
  await owner.locator('.catalog-related a').filter({ hasText: csv.id }).click()
  await owner.getByRole('heading', { name: 'global-series.csv' }).waitFor()
  await owner.getByRole('button', { name: 'Preview registered data' }).first().click()
  await owner.getByText('2022', { exact: true }).waitFor()
  await owner.getByText('2023', { exact: true }).waitFor()
  await owner.screenshot({ path: resolve(artifacts, 'catalog-asset-preview.png'), fullPage: true })

  await owner.goto(`${webOrigin}${base}/datasets`)
  const existingDescriptive = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets?q=${encodeURIComponent('M15 browser descriptive record')}`)
  let registeredId
  if (existingDescriptive.body.total) {
    registeredId = existingDescriptive.body.items[0].id
    const existingEntity = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${registeredId}`)
    assert.equal(existingEntity.status, 200)
    await owner.goto(`${webOrigin}${base}/datasets/${registeredId}`)
    await owner.getByRole('heading', { name: existingEntity.body.name }).waitFor()
    await owner.locator('details.catalog-register').filter({ hasText: 'Edit descriptive metadata' }).locator('summary').click()
    await owner.locator('details.catalog-register').filter({ hasText: 'Edit descriptive metadata' }).locator('textarea').fill('Updated through the authorized catalog form and retained in PostgreSQL.')
    await owner.getByRole('button', { name: 'Save descriptive metadata' }).click()
    await owner.getByRole('status').filter({ hasText: 'Metadata updated.' }).waitFor()
  } else {
    await owner.getByText('Register a descriptive catalog record').click()
    await owner.getByLabel('Record type').selectOption('datasets')
    const registeredName = `M15 browser descriptive record ${Date.now()}`
    await owner.getByLabel('Name', { exact: true }).last().fill(registeredName)
    await owner.getByLabel('Description', { exact: true }).last().fill('Registered through the authorized catalog form.')
    await owner.getByRole('button', { name: 'Register record' }).click()
    await owner.getByRole('status').filter({ hasText: 'Registered canonical record' }).waitFor()
  }
  const registeredList = await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets?q=${encodeURIComponent(existingDescriptive.body.total ? 'M15 browser descriptive record' : 'M15 browser descriptive record')}`)
  assert.equal(registeredList.status, 200)
  assert.ok(registeredList.body.items.some((item) => item.id === registeredId) || !registeredId)
  if (!registeredId) registeredId = registeredList.body.items[0].id
  await owner.goto(`${webOrigin}${base}/datasets`)

  const targetDiscovery = await api(
    owner,
    `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/discovery/datasets/candidates?q=${encodeURIComponent(canonical.name)}`,
  )
  assert.equal(targetDiscovery.status, 200)
  const existingAssociation = await api(owner, `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/datasets?q=${encodeURIComponent(canonical.name)}`)
  if (!existingAssociation.body.items.some((item) => item.id === datasetId)) {
    assert.ok(targetDiscovery.body.items.some((item) => item.id === datasetId))
    const association = await api(
      owner,
      `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/associations`,
      'POST',
      { entity_kind: 'dataset', entity_id: datasetId },
    )
    assert.equal(association.status, 201)
  }
  const identity = await api(
    owner,
    `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/identity/datasets/${datasetId}`,
  )
  assert.equal(identity.body.entity.id, datasetId, 'association must preserve the canonical dataset UUID')
  assert.equal((await api(owner, `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/datasets?q=${encodeURIComponent(canonical.name)}`)).body.total, 1)
  assert.equal((await api(owner, `/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${registeredId}`)).status, 200)
  console.log('PASS retained records, evidence, preview, descriptive registration/update and canonical association')

  await ownerContext.close()
  const memberContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const member = await memberContext.newPage()
  await signIn(member, credentials.users.member.username, credentials.users.member.password)
  const inaccessibleList = await api(
    member,
    `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/datasets?q=${encodeURIComponent(canonical.name)}&offset=0&limit=1`,
  )
  assert.equal(inaccessibleList.status, 404)
  const manipulatedDetail = await api(
    member,
    `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/datasets/${datasetId}`,
  )
  assert.equal(manipulatedDetail.status, 404)
  const crossWorkspace = await api(
    member,
    `/api/v1/workspaces/00000000-0000-4000-8000-000000000001/projects/${projectId}/catalog/datasets`,
  )
  assert.equal(crossWorkspace.status, 404)
  const directMutation = await api(
    member,
    `/api/v1/workspaces/${restrictedWorkspaceId}/projects/${restrictedProjectId}/catalog/datasets/${datasetId}`,
    'PATCH',
    { name: 'Unauthorized catalog update' },
  )
  assert.equal(directMutation.status, 404)
  await member.goto(`${webOrigin}${base}/datasets/${datasetId}`)
  await member.getByRole('alert').waitFor()
  await member.screenshot({ path: resolve(artifacts, 'catalog-access-denied.png'), fullPage: true })
  console.log('PASS restricted second identity cannot search, retrieve or mutate the retained catalog record')
  await memberContext.close()

  const unauthenticated = await fetch(`${apiOrigin}/api/v1/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets`)
  assert.equal(unauthenticated.status, 401)
  console.log('PASS unauthenticated catalog request denied')
} finally {
  await browser.close()
}
