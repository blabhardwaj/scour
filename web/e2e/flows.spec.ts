import { expect, test, type Page } from "@playwright/test";

async function signUp(page: Page) {
  const email = `e2e-${Date.now()}-${Math.round(Math.random() * 1e6)}@example.test`;
  const response = await page.request.post("/api/v1/auth/register", { data: { name: "E2E Tester", email, password: "e2e password only" } });
  expect(response.status()).toBe(201);
}

async function pickPlace(page: Page, label: string | RegExp, typed: string, option: RegExp) {
  const box = page.getByRole("combobox", { name: label });
  await box.fill(typed);
  await page.getByRole("option", { name: option }).first().click();
}

test("a clear request runs to a brief and a number opens its claim drawer", async ({ page }) => {
  await signUp(page);
  await page.goto("/");
  await page.getByLabel("Role", { exact: true }).fill("Data analyst");
  await pickPlace(page, "Location", "Bengaluru", /Bengaluru, Karnataka/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page).toHaveURL(/\/scouts\//);
  const pay = page.getByRole("button", { name: "Open the evidence for pay" });
  await expect(pay).toBeVisible({ timeout: 30_000 });
  await pay.click();
  const drawer = page.getByRole("dialog");
  await expect(drawer).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Pay band" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Who decided" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: /^Counted · [1-9]/ })).toBeVisible();
  await expect(drawer.getByRole("listitem").first()).toBeVisible();
  await expect(drawer.getByRole("button", { name: "Close the evidence lens" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
});

test("a broad request asks in the inbox, is answered and finishes", async ({ page }) => {
  await signUp(page);
  await page.goto("/");
  await page.getByLabel("Role", { exact: true }).fill("Engineer");
  await pickPlace(page, "Location", "Texas", /^Texas/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page).toHaveURL(/\/scouts\//);
  await page.getByRole("link", { name: /Inbox/ }).click();
  const form = page.getByRole("form", { name: "Needs you: Engineer" });
  await expect(form).toBeVisible({ timeout: 30_000 });
  await form.getByLabel(/specialisation/i).fill("Software engineer");
  const location = form.getByRole("combobox");
  if (await location.count()) {
    await location.fill("Austin");
    await page.getByRole("option", { name: /Austin, Texas/ }).first().click();
  }
  await form.getByRole("button", { name: "Answer and run" }).click();
  await page.getByRole("link", { name: "Watch it run" }).click();
  await expect(page.getByRole("button", { name: "Open the evidence for pay" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Software engineer").first()).toBeVisible();
  await page.getByRole("link", { name: /Inbox/ }).click();
  await expect(page.getByText("Nothing is waiting for you.")).toBeVisible();
});
