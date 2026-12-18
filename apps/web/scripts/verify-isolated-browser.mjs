import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { chromium } from '@playwright/test'

const webOrigin = process.env.DATARIS_VERIFY_WEB_ORIGIN
const apiOrigin = process.env.DATARIS_VERIFY_API_ORIGIN
const issuer = `${process.env.DATARIS_VERIFY_KEYCLOAK_ORIGIN}/realms/dataris`
const username = process.env.DATARIS_VERIFY_USERNAME
const password = process.env.DATARIS_VERIFY_PASSWORD
const subject = process.env.DATARIS_VERIFY_SUBJECT
const apiContainer = process.env.DATARIS_VERIFY_API_CONTAINER
for (const [name, value] of Object.entries({ webOrigin, apiOrigin, username, password, subject, apiContainer })) {
  if (!value) throw new Error(`Missing isolated browser setting: ${name}`)
}

const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage()
  const apiStatuses = []
  page.on('response', (response) => {
    if (response.url().includes('/api/v1/')) apiStatuses.push(response.status())
  })
  await page.goto(`${webOrigin}/sign-in`)
  await page.getByRole('link', { name: /Continue with your identity provider/ }).click()
  await page.locator('#username').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: /sign in/i }).click()
  await page.waitForURL('**/overview', { timeout: 45_000 })
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
  const identity = await page.evaluate(async () => {
    const response = await fetch('/api/v1/auth/me', { credentials: 'same-origin' })
    return { status: response.status, identity: await response.json() }
  })
  assert.equal(identity.status, 200, 'authenticated browser can reach the application API')
  assert.ok(apiStatuses.includes(200), 'browser receives a successful API response')

  execFileSync('docker', ['exec', apiContainer, 'dataris-admin', '--issuer', issuer, '--subject', subject], { stdio: 'inherit' })
  const stamp = `${Date.now()}`
  await page.goto(`${webOrigin}/workspaces`)
  const workspaceName = `Verification workspace ${stamp}`
  await page.getByLabel('Workspace name').fill(workspaceName)
  await page.getByLabel('Description').fill('Synthetic isolated browser acceptance')
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await page.getByRole('heading', { name: workspaceName }).waitFor()
  const workspaceId = page.url().match(/\/workspaces\/([0-9a-f-]+)$/i)?.[1]
  assert.ok(workspaceId, 'workspace route is bookmarkable')

  const projectName = `Verification project ${stamp}`
  await page.getByLabel('Project name').fill(projectName)
  await page.getByLabel('Description').fill('Synthetic project scoped access')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.getByRole('heading', { name: projectName }).waitFor()
  const projectId = page.url().match(/\/projects\/([0-9a-f-]+)$/i)?.[1]
  assert.ok(projectId, 'project route is bookmarkable')
  const projectResponse = await page.evaluate(async ({ workspaceId, projectId }) => {
    const response = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}`, { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  }, { workspaceId, projectId })
  assert.equal(projectResponse.status, 200)
  assert.equal(projectResponse.body.id, projectId)

  const refreshed = await page.reload({ waitUntil: 'domcontentloaded' })
  assert.equal(refreshed.status(), 200)
  await page.getByRole('heading', { name: projectName }).waitFor()
  const afterRefresh = await page.evaluate(async ({ workspaceId, projectId }) => {
    const response = await fetch(`/api/v1/workspaces/${workspaceId}/projects/${projectId}`, { credentials: 'same-origin' })
    return { status: response.status, body: await response.json() }
  }, { workspaceId, projectId })
  assert.equal(afterRefresh.status, 200)
  assert.equal(afterRefresh.body.id, projectId)
  console.log(JSON.stringify({
    oidc_login: 'passed', api_statuses: apiStatuses, workspace_id: workspaceId,
    project_id: projectId, project_persisted_after_refresh: true,
    frontend_origin: webOrigin, keycloak_issuer: issuer,
  }))
} finally {
  await browser.close()
}
