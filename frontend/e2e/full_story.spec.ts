import { test, expect } from "@playwright/test";

test("one number, full story: active GSTIN shows all six panels", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Start with your GST number/ }).click();
  await page.waitForURL("**/full-story");

  await page.fill('input[placeholder="Enter your 15-digit GST number"]', "33MFTXS9954Q1Z9");
  await page.getByRole("button", { name: "See my full story" }).click();

  await expect(page.getByText("Your digital readiness")).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("What similar businesses chose")).toBeVisible();
  await expect(page.getByText("KYC, already a head start")).toBeVisible();
  await expect(page.getByText("Share with your partner")).toBeVisible();

  // panel 4: remove an optional item and see the total change
  const total = await page.locator(".line-item.total .money").first().innerText();
  await page.getByRole("button", { name: "Remove" }).first().click();
  await expect(page.locator(".line-item.total .money").first()).not.toHaveText(total, { timeout: 10000 });

  // panel 6: share message mentions the business and the price
  await expect(page.getByText(/Hi, I'm looking at/)).toBeVisible();
});

test("one number, full story: cancelled GSTIN shows the fallback only", async ({ page }) => {
  await page.goto("/full-story");
  await page.fill('input[placeholder="Enter your 15-digit GST number"]', "37IHKXV5167L1ZS");
  await page.getByRole("button", { name: "See my full story" }).click();

  await expect(page.getByText("What you can do")).toBeVisible({ timeout: 20000 });
  await expect(page.locator(".badge-reject")).toHaveText("Cancelled");
  await expect(page.getByText("Your digital readiness")).toHaveCount(0);
});
