import { test, expect } from '@playwright/test'

test('01 - Landing page and connectivity', async ({page}) => {
  await page.goto('/')

  await expect(
    page.getByText('SYSTEM ONLINE', {exact:true})
  ).toBeVisible({timeout:30000})

  await expect(page.locator('.orbital')).toBeVisible()

  await page.screenshot({
    path: '../storage/verification/chronos-home.png',
    fullPage: true
  })
})

test('02 - All workspace sections', async ({page}) => {
  const errors: string[] = []

  page.on('pageerror', error => errors.push(error.message))

  await page.goto('/')

  await expect(
    page.getByText('SYSTEM ONLINE', {exact:true})
  ).toBeVisible({timeout:30000})

  await page.getByRole('button', {
    name:/Enter workspace/
  }).click()

  for (const section of [
    'Overview',
    'Pipelines',
    'Performance',
    'Investigation',
    'Security',
    'Deployment'
  ]) {

    await page.locator('aside .nav')
      .filter({hasText:section}).click()

    await expect(
      page.getByRole('heading', {
        name:section,
        exact:true
      })
    ).toBeVisible()

    expect(errors).toEqual([])

    console.log('[PASS]', section)
  }

  await page.locator('aside .nav')
    .filter({hasText:'Overview'}).click()

  await page.screenshot({
    path:'../storage/verification/chronos-workspace.png',
    fullPage:true
  })
})

test('03 - Pipeline filtering', async ({page}) => {
  await page.goto('/')

  await expect(
    page.getByText('SYSTEM ONLINE', {exact:true})
  ).toBeVisible()

  await page.getByRole('button', {
    name:/Enter workspace/
  }).click()

  await page.locator('aside .nav')
    .filter({hasText:'Pipelines'}).click()

  await page.locator('select').selectOption('blocked')

  const records = page.locator('.record')

  expect(await records.count()).toBeGreaterThan(0)

  for (const record of await records.all()) {
    await expect(
      record.locator('.status')
    ).toHaveText('blocked')
  }
})

test('04 - Evidence inspection', async ({page}) => {
  await page.goto('/')

  await expect(
    page.getByText('SYSTEM ONLINE', {exact:true})
  ).toBeVisible()

  await page.getByRole('button', {
    name:/Enter workspace/
  }).click()

  await page.locator('aside .nav')
    .filter({hasText:'Pipelines'}).click()

  await page.locator('.record').first().click()

  await expect(
    page.getByRole('dialog')
  ).toBeVisible()

  await expect(
    page.getByText('Execution evidence', {exact:true})
  ).toBeVisible()

  await page.getByRole('button', {
    name:/Close/
  }).click()

  await expect(
    page.getByRole('dialog')
  ).toHaveCount(0)
})

test('05 - Real release verification', async ({page}) => {
  await page.goto('/')

  await expect(
    page.getByText('SYSTEM ONLINE', {exact:true})
  ).toBeVisible()

  await page.getByRole('button', {
    name:/Enter workspace/
  }).click()

  await page.locator('aside .nav')
    .filter({hasText:'Deployment'}).click()

  const verify = page.getByRole('button', {
    name:/^Verify/
  }).first()

  await expect(verify).toBeEnabled()

  await verify.click()

  await expect(
    page.locator('.job .status')
  ).toHaveText('completed', {
    timeout:60000
  })

  await expect(
    page.locator('.job pre')
  ).toContainText(
    '[PASS] Release integrity verified'
  )

  await page.getByRole('button', {
    name:'Dismiss'
  }).click()

  await expect(page.locator('.job')).toHaveCount(0)
})

test('06 - Mobile responsiveness', async ({page}) => {
  await page.setViewportSize({
    width:390,
    height:844
  })

  await page.goto('/')

  await expect(
    page.getByRole('button', {
      name:/Enter workspace/
    })
  ).toBeVisible()

  const layout = await page.evaluate(()=>({
    viewport:window.innerWidth,
    document:document.documentElement.scrollWidth
  }))

  expect(layout.document)
    .toBeLessThanOrEqual(layout.viewport+2)

  await page.screenshot({
    path:'../storage/verification/chronos-mobile.png',
    fullPage:true
  })
})
