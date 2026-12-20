import { expect, test, type Page } from '@playwright/test'
import { ACCOUNT_ID, logIn, mockServer } from './mail-mock'

const RULES = `rules:
  - name: Invoices
    locations:
      - account_id: ${ACCOUNT_ID}
    when:
      type: all
      conditions:
        - type: any
          conditions:
            - type: text
              field: subject
              operator: contains
              value: invoice
            - type: text
              field: subject
              operator: contains
              value: bill
        - type: bool
          field: seen
          value: false
    actions:
      - type: flag
`

/** A leaf matches when its value is `invoice`, or when it is not a text condition. */
const mockCheck = async (page: Page): Promise<string[][]> => {
  const requests: string[][] = []
  await page.route('**/api/dry-run/check', (route) => {
    const body = route.request().postDataJSON() as {
      leaves: Record<string, { value: unknown }>
      locations: unknown[]
    }
    requests.push(Object.values(body.leaves).map((leaf) => String(leaf.value)))
    return route.fulfill({
      json: {
        flags: [],
        leaves: Object.fromEntries(
          Object.entries(body.leaves).map(([key, leaf]) => [
            key,
            {
              matched: leaf.value === 'invoice' || typeof leaf.value !== 'string',
              missing: false,
              values: [{ text: 'your invoice', hit: leaf.value === 'invoice' }],
              more: 0,
              expected: [],
              error: null,
            },
          ]),
        ),
        locations: body.locations.map(() => true),
      },
    })
  })
  return requests
}

test('checks the open mail from the mail screen and from the rule', async ({ page }) => {
  await mockServer(page, false, RULES)
  const requests = await mockCheck(page)
  await page.goto('/mail')
  await logIn(page)
  await page.locator('.mail-list').getByText('Subject 3').click()
  await page.getByRole('button', { name: 'Rule ▾' }).click()
  await page.getByRole('menuitem', { name: 'Check rules …' }).click()
  const dialog = page.getByRole('dialog', { name: 'Rule check' })
  await dialog.getByRole('button', { name: /Invoices\s+matches/ }).click()
  await expect(dialog.getByText('Matches, it would flag.')).toBeVisible()
  await expect(dialog.getByText('needs one, 1 of 2 match')).toBeVisible()
  await expect(dialog.getByText('The mail has:').first()).toBeVisible()

  await dialog.getByRole('button', { name: 'Open rule' }).click()
  const bar = page.locator('.check-bar')
  await expect(bar).toContainText('Matches, it would flag.')
  await expect(page.locator('.node-any > .node-bar .check-mark')).toHaveText('✓')

  // Editing one condition asks for that one only, and the mark bubbles up.
  const before = requests.length
  await page.locator('.node-any .node-text input:not([type])').first().fill('nothing')
  await expect(page.locator('.node-any > .node-bar .check-mark')).toHaveText('✗')
  await expect(bar).toContainText('Does not match.')
  expect(requests.slice(before).flat()).toEqual(['nothing'])

  await bar.getByRole('button', { name: 'Details' }).click()
  await expect(dialog.getByText('needs all, 1 of 2 match')).toBeVisible()
})

test('highlights only the matching rules in the list', async ({ page }) => {
  const other = `  - name: Newsletters
    locations:
      - account_id: ${ACCOUNT_ID}
    when:
      type: text
      field: subject
      operator: contains
      value: newsletter
    actions:
      - type: flag
`
  await mockServer(page, false, RULES + other)
  await mockCheck(page)
  await page.goto('/mail')
  await logIn(page)
  await page.locator('.mail-list').getByText('Subject 3').click()
  await page.getByRole('button', { name: 'Rule ▾' }).click()
  await page.getByRole('menuitem', { name: 'Check rules …' }).click()
  const dialog = page.getByRole('dialog', { name: 'Rule check' })
  const matching = dialog.getByRole('button', { name: /Invoices\s+matches/ })
  const failing = dialog.getByRole('button', { name: /Newsletters\s+does not match/ })
  await expect(matching).toHaveClass(/\bacts\b/)
  await expect(failing).not.toHaveClass(/\bacts\b/)
  await expect(failing).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await expect(matching).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await dialog.screenshot({ path: 'test-results/rule-check-list.png' })
})

test('adds a condition from the rule check and highlights it', async ({ page }) => {
  await mockServer(page, false, RULES)
  await mockCheck(page)
  await page.goto('/mail')
  await logIn(page)
  await page.locator('.mail-list').getByText('Subject 3').click()
  await page.getByRole('button', { name: 'Rule ▾' }).click()
  await page.getByRole('menuitem', { name: 'Check rules …' }).click()
  const dialog = page.getByRole('dialog', { name: 'Rule check' })
  await dialog.getByRole('button', { name: /Invoices\s+matches/ }).click()
  await dialog.getByRole('button', { name: 'Add from this mail' }).click()
  await dialog.getByRole('button', { name: 'Insert into Invoices, whole rule, position 3' }).click()

  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(/\/rules\/0$/)
  const added = page.locator('.node.flash')
  await expect(added).toHaveClass(/node-address/)
  await expect(added).toBeInViewport()
  await expect(page.locator('.node.flash')).toHaveCount(0)
})

test('starts a rule from the rule check and scrolls to it', async ({ page }) => {
  const many = Array.from(
    { length: 40 },
    (_, i) => `  - name: filler ${i}
    locations:
      - account_id: ${ACCOUNT_ID}
    when:
      type: bool
      field: seen
    actions:
      - type: flag
`,
  ).join('')
  await mockServer(page, false, RULES + many)
  await mockCheck(page)
  await page.goto('/mail')
  await logIn(page)
  await page.locator('.mail-list').getByText('Subject 3').click()
  await page.getByRole('button', { name: 'Rule ▾' }).click()
  await page.getByRole('menuitem', { name: 'Check rules …' }).click()
  const dialog = page.getByRole('dialog', { name: 'Rule check' })
  await dialog.getByRole('button', { name: 'New rule from this mail' }).click()

  await expect(page).toHaveURL(/\/rules\/41$/)
  const entry = page.locator('.rule-list li.flash')
  await expect(entry).toContainText('From ')
  await expect(entry).toBeInViewport()
  await expect(page.locator('.rule-list li.flash')).toHaveCount(0)
})
