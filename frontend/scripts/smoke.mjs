// Run with Vite or the combined host. Only local read-only requests are allowed.
import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
const origin = process.env.SMOKE_ORIGIN || 'http://127.0.0.1:5173'
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d{1,5}$/)
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 960 },
    reducedMotion: 'reduce',
  })
  page.setDefaultTimeout(8000)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  page.on('console', (m) => {
    if (m.type() === 'error') {
      const category = m.text().match(/(?:img|script|style|font|connect|default)-src|status of \d{3}/)
      errors.push('Browser console error · ' + (category?.[0] ?? 'unclassified'))
    }
  })
  page.on('response', r => {
    if (r.status() >= 400) errors.push('Failed ' + r.request().resourceType() + ' ' + r.status())
  })
  await page.route('**/*', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (
      url.origin !== origin ||
      req.method() !== 'GET' ||
      (url.pathname.startsWith('/api/') && !['/api/ready', '/api/v1/demo'].includes(url.pathname))
    ) {
      errors.push('Unexpected request')
      return route.abort()
    }
    return route.continue()
  })
  const button = (name) => page.getByRole('button', { name, exact: true })
  const go = async (name) => {
    if (page.viewportSize().width <= 900) await button('Open menu').click()
    await page.getByRole('navigation').getByRole('link', { name, exact: true }).click()
    const heading = name === 'Overview' ? /Find your next bounty/ : name
    await page.getByRole('heading', { level: 1, name: heading }).waitFor()
  }
  const check = async () => {
    await page.waitForTimeout(200)
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth),
      page.viewportSize().width,
      page.url(),
    )
  }
  const snap = async (name) => {
    await check()
    if (process.argv.includes('--screenshots'))
      await page.screenshot({ path: '../docs/screenshots/' + name + '.png', fullPage: true })
  }
  await page.goto(origin + '/', { waitUntil: 'networkidle', timeout: 20000 })
  await go('Discover')
  await page.reload({ waitUntil: 'networkidle' })
  await page.getByRole('heading', { name: 'Discover', exact: true }).waitFor()
  await go('Overview')
  await page.getByText('Connected', { exact: true }).waitFor()
  await snap('overview')
  await button('Toggle sidebar').click()
  await button('Toggle sidebar').click()
  await button('Demo mode').click()
  await page.getByText('[DEMO] Python pytest fix', { exact: true }).waitFor()
  await snap('demo')
  await go('Discover')
  await snap('discover')
  await button('List view').click()
  await button('View details').first().click()
  await snap('evidence')
  await button('Save to add notes').click()
  await page.getByLabel('Personal notes').fill('Review the synthetic evidence')
  await button('Save notes').click()
  await page.keyboard.press('Escape')
  await go('Saved')
  await button('View details').click()
  assert.equal(
    await page.getByLabel('Personal notes').inputValue(),
    'Review the synthetic evidence',
  )
  await page.keyboard.press('Escape')
  await page.getByLabel(/Select all/).check()
  const download = page.waitForEvent('download')
  await button('Export JSON 1').click()
  assert.equal((await download).suggestedFilename(), 'bountysense-demo.json')
  await go('Discover')
  await button('Repeat search').click()
  await button('Held (1)').waitFor()
  await go('Analytics')
  await page.locator('.recharts-surface').first().waitFor()
  await page.waitForTimeout(900)
  await snap('analytics')
  await button('Switch to light theme').click()
  await go('Overview')
  await snap('light')
  await button('Switch to dark theme').click()
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 })
    if (width === 390) await snap('mobile')
    for (const name of [
      'Discover',
      'Search history',
      'Evidence explorer',
      'Saved',
      'Settings',
      'Analytics',
      'Overview',
    ]) {
      await go(name)
      if (name === 'Discover') await page.locator('summary').click()
      await check()
    }
  }
  await button('Exit demo').click()
  await go('Saved')
  await page.getByText('No saved opportunities').waitFor()
  assert.deepEqual(errors, [])
  console.log(
    'Chrome checks passed at 1440, 390 and 320 px. No unexpected requests or browser errors.',
  )
} finally {
  await browser.close()
}
