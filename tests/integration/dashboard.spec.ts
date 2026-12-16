import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function login(page: import("@playwright/test").Page) {
  await page.goto("/login");
  await page.locator("#loginEmail").fill("browser@fixture.test");
  await page.locator("#loginPwd").fill("Browser-fixture-password-123");
  await page.locator("#loginSubmit").click();
  await expect(page).toHaveURL(/\/inbox$/, { timeout: 20000 });
  await expect(page.locator(".mrow").first()).toBeVisible();
}

test("real session, all eight screens, persisted rule and Excel download", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await login(page);
  await expect(page.locator(".nav-item")).toHaveCount(8);
  for (const route of ["risk", "spam", "categories", "reclassify", "candidates", "stats", "channels", "inbox"]) {
    await page.locator(`.nav-item[href='/${route}']`).click();
    await expect(page).toHaveURL(new RegExp("/" + route + "$"));
    await expect(page.locator("h1")).toBeVisible();
    await page.evaluate(async () => {
      const finite = document.getAnimations().filter((animation) => animation.effect?.getTiming().iterations !== Infinity);
      await Promise.all(finite.map((animation) => animation.finished.catch(() => undefined)));
    });
    const accessibility = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(accessibility.violations.filter((v) => v.impact === "critical" || v.impact === "serious").map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) }))).toEqual([]);
  }
  await page.locator(".nav-item[href='/risk']").click();
  await page.getByRole("button", { name: "Ajouter une règle" }).click();
  await page.locator("#ruleCond").fill("contient : contrat-fixture");
  await page.locator("#ruleTo").selectOption("Élevé");
  await page.locator("#ruleSave").click();
  await expect(page.locator("#rulesBody")).toContainText("contrat-fixture");
  await page.reload();
  await expect(page.locator("#rulesBody")).toContainText("contrat-fixture");
  await page.locator(".nav-item[href='/candidates']").click();
  await expect(page.locator("[data-cand]")).toHaveCount(1);
  const download = page.waitForEvent("download");
  await page.locator("#exportBtn").click();
  expect((await download).suggestedFilename()).toMatch(/\.xlsx$/);
  await page.setViewportSize({ width: 760, height: 900 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth+2)).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.locator("#logoutBtn").click();
  await expect(page).toHaveURL(/\/login$/);
  expect(errors).toEqual([]);
});

test("button labels are not clipped on desktop widths", async ({ page }) => {
  await login(page);
  for (const width of [1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of ["inbox", "risk", "spam", "categories", "reclassify", "candidates", "stats", "channels"]) {
      await page.locator(`.nav-item[href='/${route}']`).click();
      await expect(page).toHaveURL(new RegExp("/" + route + "$"));
      if (route === "inbox") await expect(page.locator(".reply-bar")).toBeVisible();
      await page.evaluate(async () => {
        const finite = document.getAnimations().filter((animation) => animation.effect?.getTiming().iterations !== Infinity);
        await Promise.all(finite.map((animation) => animation.finished.catch(() => undefined)));
      });
      const clipped = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".btn")]
        .filter((button) => button.offsetParent && button.scrollWidth > button.clientWidth + 1)
        .map((button) => button.textContent?.trim()));
      expect(clipped, `${route} at ${width}px`).toEqual([]);
    }
  }
});

test("editing a draft persists and duplicate critical approvals are refused", async ({ page }) => {
  await login(page);
  await page.locator(".chip").filter({ hasText: "Critique" }).click();
  await page.locator(".mrow").first().click();
  await page.getByRole("button", { name: "Modifier", exact: true }).click();
  await page.locator("#draftEdit").fill("Réponse manuelle révisée par un administrateur.");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(page.locator("#draftText")).toContainText("Réponse manuelle révisée");
  await page.locator("#approveBtn").click();
  await expect(page.locator(".toast").filter({ hasText: "Seconde validation requise" })).toBeVisible();
  await page.locator("#approveBtn").click();
  await expect(page.locator(".toast").filter({ hasText: "déjà validé" })).toBeVisible();
  await page.reload();
  await page.locator(".chip").filter({ hasText: "Critique" }).click();
  await page.locator(".mrow").first().click();
  await expect(page.locator("#draftText")).toContainText("Réponse manuelle révisée");
});

test("expired WhatsApp template parameters persist in the reviewed draft", async ({ page }) => {
  await login(page);
  await page.locator(".mrow").filter({ hasText: "Client modèle fixture" }).click();
  await page.getByRole("combobox", { name: "Modèle WhatsApp approuvé" }).selectOption("bonjour_variable:fr");
  await page.getByRole("textbox", { name: "Corps — variable 1" }).fill("Sanae");
  await page.getByRole("textbox", { name: "Corps — variable 2" }).fill("D123");
  await page.getByRole("button", { name: "Préparer le brouillon du modèle" }).click();
  await expect(page.locator("#draftText")).toHaveText("Bonjour Sanae, votre référence est D123.");
  await page.reload();
  await page.locator(".mrow").filter({ hasText: "Client modèle fixture" }).click();
  await expect(page.locator("#draftText")).toHaveText("Bonjour Sanae, votre référence est D123.");
  await page.locator("#approveBtn").click();
  await expect(page.locator(".toast").filter({ hasText: "envoi en file" })).toBeVisible();
  await expect(page.locator("#approveBtn")).toBeDisabled();
});
