import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { unzipSync, strFromU8 } from 'fflate'

test('demo navigation and responsive keyboard access', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible()
  await expect(page.getByText('Synthetic demonstration data')).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Review Queue', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Review queue' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'IF-DEMO-2100', exact: true })).toBeVisible()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Inspections', exact: true }).click()
  await page.getByRole('textbox', { name: 'Search inspections' }).fill('IF-DEMO-2100')
  await expect(page.getByRole('link', { name: 'IF-DEMO-2100', exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'IF-DEMO-2101', exact: true })).toHaveCount(0)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Switch to dark mode' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

test('creates a persisted inspection, extracts PDF and local OCR, then packages genuine evidence', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/new')
  await page.getByLabel('Client name').fill('Test Client')
  await page.getByLabel('Supplier name').fill('Test Supplier')
  await page.getByLabel('Assigned reviewer').fill('Test Reviewer')
  await page.getByRole('button', { name: 'Create and add invoices' }).click()
  await page.getByLabel('Upload invoices').setInputFiles('public/demo/2100-invoice.pdf')
  await expect(page.getByRole('button', { name: /^2100-invoice.pdf Invoice/ })).toBeVisible()
  await expect(page.getByRole('img', { name: '2100-invoice.pdf, page 1' })).toBeVisible()
  await page.getByRole('button', { name: 'Continue to artwork' }).click()
  await page.getByLabel('Upload artwork').setInputFiles('public/demo/2100-label.png')
  await expect(page.getByRole('img', { name: 'Original document 2100-label.png' })).toBeVisible()
  await page.getByRole('button', { name: 'Continue to checklist' }).click()
  await page.getByRole('button', { name: 'Continue to extraction' }).click()
  await page.getByRole('button', { name: 'Process documents' }).click()
  await page.getByRole('button', { name: 'Review results' }).click({ timeout: 60000 })
  await expect(page.getByRole('heading', { name: 'Source evidence' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('INV-DUP', { exact: true }).first()).toBeVisible()
  await page.getByLabel('Source document').selectOption({ label: '2100-label.png' })
  await expect(page.getByText('Silver Dune Tea', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Accept passing findings' }).click()
  await expect(page.getByText('Accepted', { exact: true }).first()).toBeVisible()
  await page.reload()
  await expect(page.getByText('Accepted', { exact: true }).first()).toBeVisible()
  const openFindings = page.getByRole('row').filter({ has: page.getByText('Pending', { exact: true }) })
  let attempts = await openFindings.count()
  while (attempts-- > 0) {
    const row = openFindings.first()
    const count = await openFindings.count()
    await row.getByText('Review result', { exact: true }).click()
    await row.getByLabel('Reason').fill('Reviewed against the source.')
    await row.getByRole('button', { name: 'Save decision' }).click()
    await expect(openFindings).toHaveCount(count - 1)
  }
  await page.getByRole('button', { name: 'Continue to approval' }).click()
  await page.getByRole('button', { name: 'Approve inspection' }).click()
  await expect(page.getByText('Approved', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Continue to reports' }).click()
  const result = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download package' }).click()
  const artifact = await result
  const bytes = new Uint8Array(await readFile((await artifact.path())!))
  const files = unzipSync(bytes)
  const manifest: { files: { path: string; size: number; sha256: string }[] } = JSON.parse(strFromU8(files['manifest.json']))
  for (const file of manifest.files) {
    expect(files[file.path].byteLength).toBe(file.size)
    expect(createHash('sha256').update(files[file.path]).digest('hex')).toBe(file.sha256)
  }
  const pdf = manifest.files.find(entry => entry.path.endsWith('.pdf'))!
  const word = manifest.files.find(entry => entry.path.endsWith('.docx'))!
  const workbook = manifest.files.find(entry => entry.path.endsWith('.xlsx'))!
  expect(strFromU8(files[pdf.path].slice(0, 5))).toBe('%PDF-')
  expect(unzipSync(files[word.path])['word/document.xml']).toBeDefined()
  expect(unzipSync(files[workbook.path])['xl/workbook.xml']).toBeDefined()
  expect(JSON.parse(strFromU8(files['results.json'])).status).toBe('Approved')
  await expect(page.getByRole('button', { name: 'Download saved ZIP' })).toBeVisible()
  expect(errors).toEqual([])
})

test('keeps valid extraction results when another file fails decoding', async ({ page }) => {
  await page.goto('/new')
  await page.getByLabel('Client name').fill('Fictional Client')
  await page.getByLabel('Supplier name').fill('Fictional Supplier')
  await page.getByRole('button', { name: 'Create and add invoices' }).click()
  await page.getByLabel('Upload invoices').setInputFiles([
    { name: '2113-invoice.pdf', mimeType: 'application/pdf', buffer: await readFile('public/demo/2113-invoice.pdf') },
    { name: 'incomplete.png', mimeType: 'image/png', buffer: Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]) },
  ])
  await expect(page.getByRole('button', { name: /^incomplete.png Invoice/ })).toBeVisible()
  await page.getByRole('link', { name: '5 Extract' }).click()
  await page.getByRole('button', { name: 'Process documents' }).click()
  await page.getByRole('button', { name: 'Review results' }).click({ timeout: 60000 })
  await expect(page.getByRole('heading', { name: 'Source evidence' })).toBeVisible()
  await expect(page.getByText('INV-2113', { exact: true }).first()).toBeVisible()
  await page.getByLabel('Source document').selectOption({ label: 'incomplete.png' })
  await page.locator('.evidence-runs summary').filter({ hasText: /ocr.*Error/ }).click()
  await expect(page.locator('.evidence-runs [role="alert"]')).toContainText(/unable to read|ocr/i)
})

