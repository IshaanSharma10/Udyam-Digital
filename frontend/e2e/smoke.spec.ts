import { test, expect } from "@playwright/test";

test("clinic persona walks end to end to activation", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Advisor →" }).first().click();
  await page.waitForURL("**/advisor");

  await page.getByRole("button", { name: "See my quote" }).click({ timeout: 15000 });
  await page.waitForURL("**/quote");
  await expect(page.getByText("Monthly incl. GST")).toBeVisible();

  await page.getByRole("button", { name: "Continue to KYC" }).click();
  await page.waitForURL("**/kyc");
  await page.getByRole("button", { name: "I consent" }).click();
  await expect(page.getByText("Consent recorded")).toBeVisible();

  await page.getByRole("button", { name: "Demo tools" }).click();
  await page.selectOption("select", "K02");
  await page.getByRole("button", { name: "Re-run live" }).click();
  await expect(page.getByRole("button", { name: "Get combined verdict" })).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Get combined verdict" }).click();
  await expect(page.getByText("Overall KYC verdict")).toBeVisible({ timeout: 20000 });
  await expect(page.locator(".badge-pass").last()).toBeVisible();

  await page.getByRole("button", { name: "Continue to checkout" }).click();
  await page.waitForURL("**/checkout");
  await page.fill('input[placeholder="Type your full name to sign"]', "Asha Verma");
  await page.fill('input[placeholder="Enter OTP"]', "123456");
  await page.getByRole("button", { name: "Confirm & pay" }).click();
  await page.waitForURL("**/tracker", { timeout: 15000 });
  await expect(page.getByText("Order tracker")).toBeVisible();

  await page.getByRole("button", { name: "Time fast-forwarded" }).click();
  await page.getByRole("button", { name: "Time fast-forwarded" }).click();
  await page.getByRole("button", { name: "Time fast-forwarded" }).click();
  await page.getByRole("button", { name: "Time fast-forwarded" }).click();
  await expect(page.getByText("Activated", { exact: true })).toBeVisible();
});
