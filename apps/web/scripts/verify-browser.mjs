import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'

const frontendOrigin = process.env.DATARIS_WEB_ORIGIN ?? 'http://127.0.0.1:5173'
const apiContainer = process.env.DATARIS_API_CONTAINER

if (!apiContainer) {
  throw new Error('Set DATARIS_API_CONTAINER to the running Compose API container name.')
}

const artifacts = resolve('artifacts')
await mkdir(artifacts, { recursive: true })

const browser = await chromium.launch({ channel: 'chrome', headless: true })
let apiStopped = false

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const statusResponses = []
  page.on('response', (response) => {
    if (response.url().endsWith('/api/v1/status')) {
      statusResponses.push(response.status())
    }
  })

  await page.goto(frontendOrigin, { waitUntil: 'domcontentloaded' })
  await page.waitForURL('**/overview')
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
  await page.locator('.status-grid').getByText('Dataris 0.1.0').waitFor()
  await page.getByText('CPython >=3.12,<3.13').waitFor()
  await page.getByText('Connection check passed').waitFor()
  await page.getByRole('status').filter({ hasText: 'API connected' }).waitFor()
  assert.ok(statusResponses.some((status) => status === 200), 'browser must receive live API status')
  assert.equal(await page.getByRole('link', { name: /Overview/ }).getAttribute('aria-current'), 'page')
  assert.equal(await page.locator('.nav-item.disabled').filter({ hasText: 'Data catalog' }).getAttribute('aria-disabled'), 'true')
  await page.screenshot({ path: resolve(artifacts, 'status-overview-desktop.png'), fullPage: true })
  console.log('PASS live status: app, engine runtime, database readiness and safe capability information rendered')

  await page.getByRole('link', { name: /Overview/ }).click()
  await page.reload({ waitUntil: 'domcontentloaded' })
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
  await page.getByText('Connection check passed').waitFor()
  console.log('PASS route navigation and refresh: /overview remains usable with live status')

  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForFunction(
    () => document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    null,
    { timeout: 2_000 },
  )
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }))
  assert.ok(dimensions.scrollWidth <= dimensions.clientWidth, `mobile layout overflows horizontally: ${JSON.stringify(dimensions)}`)
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('navigation').waitFor()
  await page.getByRole('link', { name: /Overview/ }).click()
  await page.getByRole('heading', { name: 'System overview' }).waitFor()
  await page.waitForFunction(() => !document.querySelector('.sidebar')?.classList.contains('mobile-open'))
  console.log('PASS responsive navigation: 390px viewport has no horizontal overflow and menu navigates')

  const ownership = execFileSync(
    'docker',
    ['inspect', '--format', '{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}', apiContainer],
    { encoding: 'utf8' },
  ).trim()
  assert.equal(
    ownership,
    'dataris-public-pilot|api',
    'outage verification may stop only the Dataris application API service',
  )
  const running = execFileSync('docker', ['inspect', '--format', '{{.State.Running}}', apiContainer], { encoding: 'utf8' }).trim()
  assert.equal(running, 'true', `API container ${apiContainer} must be running before outage check`)
  execFileSync('docker', ['stop', '--time', '5', apiContainer], { stdio: 'ignore' })
  apiStopped = true
  await page.getByText('Live refresh failed. Showing the last successful status while reconnecting.').waitFor({ timeout: 25_000 })
  assert.ok(statusResponses.some((status) => status >= 400), 'browser must receive a failed live API response during outage')
  console.log('PASS API outage: browser reports stale live status and retries after a failed API response')

  const recoveredResponse = page.waitForResponse(
    (response) => response.url().endsWith('/api/v1/status') && response.ok(),
    { timeout: 45_000 },
  )
  execFileSync('docker', ['start', apiContainer], { stdio: 'ignore' })
  apiStopped = false
  await recoveredResponse
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.waitForFunction(() => {
    const sidebar = document.querySelector('.sidebar')
    const mainColumn = document.querySelector('.main-column')
    return sidebar && mainColumn
      ? Math.abs(mainColumn.getBoundingClientRect().left - sidebar.getBoundingClientRect().width) < 1
      : false
  }, null, { timeout: 2_000 })
  await page.getByText('Connection check passed').waitFor({ timeout: 45_000 })
  await page.getByRole('status').filter({ hasText: 'API connected' }).waitFor()
  await page.screenshot({ path: resolve(artifacts, 'status-overview-recovered.png'), fullPage: true })
  console.log('PASS API recovery: polling reconnects and actual database readiness returns')
} finally {
  if (apiStopped) {
    execFileSync('docker', ['start', apiContainer], { stdio: 'ignore' })
  }
  await browser.close()
}
