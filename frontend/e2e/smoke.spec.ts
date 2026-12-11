import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('Aegis Hospital SPA Smoke, Responsive & Accessibility Audit', () => {
  test('patient portal loads cleanly without horizontal overflow or critical a11y issues', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/')

    await expect(page.getByText(/Aegis/i).first()).toBeVisible()
    await expect(page.locator('textarea, input[type="text"]').first()).toBeVisible()

    // Ensure no horizontal page overflow on desktop
    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    )
    expect(desktopOverflow).toBe(false)

    // WCAG 2.1 AA automated accessibility scan via axe-core
    const a11yResults = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()

    const seriousOrCritical = a11yResults.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    )
    expect(seriousOrCritical).toEqual([])
  })

  test('patient portal stays responsive at 390x844 mobile viewport', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/')

    await expect(page.locator('textarea, input[type="text"]').first()).toBeVisible()
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    )
    expect(mobileOverflow).toBe(false)
  })

  test('admin route renders protected login gate cleanly', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 })
    await page.goto('/admin')

    await expect(page.getByPlaceholder(/ADMIN_SECRET_KEY/i)).toBeVisible()
  })
})
