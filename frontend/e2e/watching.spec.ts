import { expect, test } from '@playwright/test'

test('the Watching page shows the folders and changes the main setting', async ({ page }) => {
  let mode = 'auto'
  await page.route('**/api/editor/config', (route) =>
    route.fulfill({ json: { mode: 'server', source: 'database', file_name: null, exists: false } }),
  )
  await page.route('**/api/editor/rules', (route) => route.fulfill({ status: 404, json: {} }))
  await page.route('**/api/accounts', (route) => route.fulfill({ json: [] }))
  await page.route('**/api/watch', (route) => {
    if (route.request().method() === 'PUT') mode = route.request().postDataJSON().mode
    const folder = { folder: 'INBOX', name: 'INBOX', mode: 'auto', live: true, reason: 'inbox' }
    return route.fulfill({
      json: {
        mode,
        watcher_enabled: true,
        accounts: [{ account_id: 'a', name: 'Home', live_count: 1, folders: [folder] }],
      },
    })
  })

  await page.goto('/settings')
  await page
    .getByRole('list', { name: 'Settings sections' })
    .getByRole('link', { name: 'Watching' })
    .click()
  await expect(page).toHaveURL(/\/settings\/watching$/)
  await expect(page.getByRole('list', { name: 'Folders of Home' })).toContainText('Live: INBOX')
  const main = page.getByRole('radiogroup', { name: 'All folders' })
  await main.getByRole('radio', { name: 'Scheduled' }).click()
  await expect(main.getByRole('radio', { name: 'Scheduled' })).toBeChecked()
})
