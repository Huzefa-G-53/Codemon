import { expect, test } from "@playwright/test";

test.describe("Codemon E2E Smoke Flows", () => {
  test("1. unauthenticated protected route redirects to /login and session login opens /studio", async ({
    page,
  }) => {
    await page.goto("/skill-tree");
    await expect(page).toHaveURL(/\/login/);

    const demoPersona = page.locator("button", { hasText: "@huzaifa" }).first();
    await expect(demoPersona).toBeVisible();
    await demoPersona.click();

    await expect(page).toHaveURL(/\/studio/, { timeout: 15_000 });
  });

  test("2-5. studio -> skill-tree -> workspace -> arena -> profile flow", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.locator("#username-input").fill("huzaifa");
    await page.getByRole("button", { name: /^Enter$/i }).click();
    await expect(page).toHaveURL(/\/studio/, { timeout: 15_000 });

    // Skill tree renders curriculum nodes
    await page.goto("/skill-tree");
    await expect(page.getByText(/Variables/i).first()).toBeVisible({ timeout: 15_000 });

    // Workspace learn + practice navigation
    await page.goto("/workspace/variables-control-flow");
    await expect(page.getByText(/Variables/i).first()).toBeVisible({ timeout: 15_000 });

    // Arena loads cleanly
    await page.goto("/arena");
    await expect(page.getByText(/Arena|Boss|Battle/i).first()).toBeVisible({
      timeout: 15_000,
    });

    // Profile loads cleanly
    await page.goto("/profile");
    await expect(page.getByText(/Profile|Mastery|Cognitive|huzaifa/i).first()).toBeVisible({
      timeout: 15_000,
    });
  });
});
