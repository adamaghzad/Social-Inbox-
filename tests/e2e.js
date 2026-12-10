const { chromium } = require("playwright");

const BASE = "http://localhost:3000";
const errors = [];
const fails = [];
let passed = 0;

function ok(cond, msg) {
  if (cond) { passed++; console.log("  ✓ " + msg); }
  else { fails.push(msg); console.log("  ✗ " + msg); }
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.addInitScript(() => {
    window.__blobExports = 0;
    const orig = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (obj) => {
      if (obj instanceof Blob) window.__blobExports++;
      return orig(obj);
    };
  });
  page.on("console", (m) => { if (m.type() === "error") errors.push("console.error: " + m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));

  console.log("[0] Login moderne");
  await page.goto(BASE + "/login", { waitUntil: "networkidle" });
  ok(await page.isVisible("#loginEmail"), "écran /login affiché");
  ok(await page.isVisible(".login-left"), "panneau de marque animé présent");
  await page.fill("#loginEmail", "");
  await page.fill("#loginPwd", "");
  await page.click("#loginSubmit");
  await page.waitForSelector(".lp-err.show", { timeout: 4000 });
  ok(true, "validation d'erreur affichée");
  await page.fill("#loginEmail", "demo@atlas.ma");
  await page.fill("#loginPwd", "inbox2026");
  await page.click("#loginSubmit");
  await page.waitForSelector('#loginSubmit:has-text("Bienvenue")', { timeout: 5000 }).catch(() => {});
  await page.waitForURL(/\/inbox$/, { timeout: 10000 });
  ok(true, "connexion → /inbox");

  console.log("[1] Boot /inbox + hydratation");
  await page.waitForSelector(".mrow", { timeout: 8000 });
  ok(await page.locator(".mrow").count() === 7, "7 lignes de messages");
  ok((await page.textContent("#cnt-inbox")).trim() === "7", "compteur à valider = 7");
  ok(await page.locator(".nav-item").count() === 8, "8 entrées de navigation");
  ok(await page.isVisible("text=Nadia Benali"), "conversation m1 affichée");
  ok(await page.isVisible("#approveBtn"), "bouton Approuver et envoyer");

  console.log("[2] Démo animée (nouveau message → analyse → brouillon)");
  await page.waitForSelector('.mrow[data-id="demo1"]', { timeout: 4000 });
  ok(true, "ligne démo insérée");
  await page.waitForFunction(() => {
    const el = document.getElementById("scoreNum");
    return el && el.textContent === "72";
  }, { timeout: 5000 });
  ok(true, "score count-up jusqu'à 72");
  await page.waitForFunction(() => {
    const el = document.getElementById("draftText");
    return el && el.textContent.includes("Omar") && el.textContent.length > 100;
  }, { timeout: 12000 });
  ok(true, "brouillon tapé avec le caret");
  await page.waitForSelector(".pcard.ai", { state: "detached", timeout: 6000 }).catch(() => {});
  ok(!(await page.isVisible(".pcard.ai")), "aura IA relâchée quand prêt");

  console.log("[3] Validation (Approuver et envoyer)");
  await page.click("#approveBtn");
  await page.waitForSelector('text=Validation en cours…', { timeout: 1500 }).catch(() => {});
  await page.waitForFunction(() => {
    const r = document.querySelector('.mrow[data-id="demo1"]');
    return r && r.textContent.includes("Envoyé");
  }, { timeout: 6000 });
  ok(true, "statut « Envoyé sur WhatsApp »");
  ok((await page.textContent("#cnt-inbox")).trim() === "7", "compteur revenu à 7");
  ok(await page.isVisible(".toast.ok"), "toast de confirmation");

  console.log("[4] Filtres + critique + clavier");
  await page.click('.chip:has-text("Critique")');
  ok(await page.locator(".mrow").count() === 1, "filtre Critique → 1 message");
  await page.click('.mrow[data-id="m2"]');
  await page.waitForSelector('#approveBtn:has-text("Demander une 2e validation")', { timeout: 5000 });
  ok(true, "bouton 2e validation");
  await page.click("#approveBtn");
  await page.waitForFunction(() => document.querySelector('.mrow[data-id="m2"]').textContent.includes("2e validation"), { timeout: 4000 });
  ok(true, "statut 2e validation requise");
  await page.click('.chip:has-text("À valider")');
  await page.keyboard.press("?");
  ok(await page.isVisible('[role="dialog"]'), "aide clavier ouverte sur ?");
  await page.keyboard.press("Escape");
  ok(!(await page.isVisible('[role="dialog"]')), "Échap ferme l'aide");
  const before = await page.getAttribute(".mrow.on", "data-id");
  await page.keyboard.press("j");
  const after = await page.getAttribute(".mrow.on", "data-id");
  ok(before !== after, "J change la sélection");

  console.log("[5] Navigation vers les 8 écrans");
  for (const r of ["risk", "spam", "categories", "reclassify", "candidates", "stats", "channels", "inbox"]) {
    await Promise.all([
      page.waitForURL(new RegExp("/" + r + "$"), { timeout: 8000 }),
      page.click(`.nav-item:has-text("${label(r)}")`),
    ]);
    await page.waitForSelector("h1", { timeout: 8000 });
    const h1 = (await page.textContent("h1")).trim();
    ok(h1.length > 3, `nav → ${r} (${h1.slice(0, 30)})`);
  }

  console.log("[6] Risque : ajouter une règle");
  await page.click('.nav-item:has-text("Risque")');
  await page.click('button:has-text("Ajouter une règle")');
  await page.fill('input[placeholder*="garantie"]', "contient : garantie, SAV");
  await page.click('button:text-is("Ajouter")');
  ok(await page.locator("#rulesBody tr").count() === 6, "règle ajoutée (6 lignes)");
  await page.click("#rulesBody .toggle");
  ok((await page.getAttribute("#rulesBody .toggle", "aria-checked")) !== null, "toggle basculé");

  console.log("[7] Spam : onglets + actions");
  await Promise.all([
    page.waitForURL(/\/spam$/, { timeout: 8000 }),
    page.click('.nav-item:has-text("Suspects")'),
  ]);
  await page.waitForSelector(".kpi", { timeout: 8000 });
  ok(await page.locator(".kpi").count() === 4, "4 tuiles KPI");
  await page.click('.tab:has-text("Quarantaine")');
  ok(await page.isVisible("text=paiement-secure.co"), "phishing présent");
  await page.click('[data-row="q1"] button:has-text("Bloquer")');
  ok(!(await page.isVisible('[data-row="q1"]')), "ligne bloquée");
  await page.fill("#blInput", "test-spam.example");
  await page.click('button:text-is("Ajouter")');
  ok(await page.isVisible(".bl:has-text('test-spam.example')"), "liste noire mise à jour");

  console.log("[8] Catégories : mot-clé + test");
  await page.click('.nav-item:has-text("Catégories")');
  ok((await page.inputValue("#catName")) === "Demande de stage", "concepteur pré-rempli");
  await page.fill("#kwInput", "pfe-2027");
  await page.keyboard.press("Enter");
  ok(await page.isVisible('.kw:has-text("pfe-2027")'), "mot-clé ajouté");
  await page.click('button:has-text("Tester sur 20")');
  await page.waitForSelector("text=18 sur 20", { timeout: 5000 });
  ok(true, "résultat 18 sur 20");
  await page.click("#act-autosend");
  ok(!(await page.isChecked("#act-autosend")), "auto-envoi reste interdit");

  console.log("[9] Reclassement : progression + Oui/Non + appliquer");
  await page.click('.nav-item:has-text("Reclassement")');
  await page.waitForSelector(".fill-lg", { timeout: 3000 });
  await page.waitForFunction(() => {
    const b = document.querySelector("#applyBtn");
    return b && !b.disabled;
  }, { timeout: 15000 });
  ok(true, "barre de progression terminée, bouton actif");
  await page.click('.tab:has-text("À vérifier")');
  await page.click('button:text-is("Oui")');
  ok(await page.isVisible('.tab:has-text("Sûrs")'), "onglet Sûrs présent");
  const sureTxt = await page.textContent('.tab:has-text("Sûrs")');
  ok(sureTxt.includes("42"), "compteur Sûrs 41 → 42");
  await page.click("#applyBtn");
  await page.waitForFunction(() => document.querySelector("#applyBtn").textContent.includes("Appliqué"), { timeout: 5000 });
  ok(true, "résultats appliqués");

  console.log("[10] Candidats : sélection + statut + export");
  await Promise.all([
    page.waitForURL(/\/candidates$/, { timeout: 8000 }),
    page.click('.nav-item:has-text("Candidats")'),
  ]);
  await page.waitForSelector("[data-cand]", { timeout: 8000 });
  ok(await page.locator("[data-cand]").count() === 5, "5 candidats");
  await page.locator("[data-cand]").nth(2).click();
  ok(await page.isVisible("#cStatus"), "panneau détail");
  await page.selectOption("#cStatus", "Entretien");
  ok(await page.isVisible(".toast:has-text('Statut mis à jour')"), "statut mis à jour + toast");
  const expBefore = await page.evaluate(() => window.__blobExports);
  await page.click("#exportBtn");
  await page.waitForFunction((n) => window.__blobExports > n, expBefore, { timeout: 5000 }).catch(() => {});
  const expAfter = await page.evaluate(() => window.__blobExports);
  ok(expAfter > expBefore, "export CSV déclenché (Blob généré)");

  console.log("[11] Statistiques");
  await Promise.all([
    page.waitForURL(/\/stats$/, { timeout: 8000 }),
    page.click('.nav-item:has-text("Statistiques")'),
  ]);
  await page.waitForSelector(".kpi", { timeout: 8000 });
  ok(await page.locator(".kpi").count() === 4, "4 KPIs");
  ok(await page.locator(".day").count() === 14, "graphe 14 jours");
  await page.waitForFunction(() => {
    const el = document.querySelector(".count");
    return el && el.textContent !== "0";
  }, { timeout: 5000 });
  ok(true, "count-up des KPIs");
  ok(await page.isVisible(".sugg"), "carte suggestion");
  await page.click('button:text-is("Ignorer")');
  ok(!(await page.isVisible(".sugg")), "suggestion ignorée");

  console.log("[12] Canaux : test webhook");
  await Promise.all([
    page.waitForURL(/\/channels$/, { timeout: 8000 }),
    page.click('.nav-item:has-text("Canaux")'),
  ]);
  await page.waitForSelector(".ch-card", { timeout: 8000 });
  ok(await page.locator(".ch-card").count() === 4, "4 cartes canaux");
  await page.click('[data-test="tg"], button:has-text("Tester le webhook")');
  await page.waitForSelector("text=Webhook vérifié", { timeout: 5000 });
  ok(true, "toast webhook vérifié");

  console.log("[13] Retour inbox + responsive");
  await Promise.all([
    page.waitForURL(/\/inbox$/, { timeout: 8000 }),
    page.click('.nav-item:has-text("Boîte")'),
  ]);
  await page.waitForSelector(".mrow");
  await page.setViewportSize({ width: 760, height: 900 });
  await page.waitForTimeout(300);
  ok(await page.isVisible(".nav-item"), "navigation basse visible en mobile");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 2);
  ok(overflow, "pas de défilement horizontal en mobile");

  console.log("[14] Déconnexion");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForTimeout(250);
  await page.click("#logoutBtn");
  await page.waitForURL(/\/login$/, { timeout: 8000 });
  ok(true, "déconnexion → /login");
  ok(await page.isVisible("#loginEmail"), "écran de login ré-affiché");

  await browser.close();

  console.log("\n================ RÉSULTAT ================");
  console.log(`${passed} vérifications réussies, ${fails.length} échecs`);
  if (errors.length) {
    console.log("ERREURS CONSOLE (" + errors.length + "):");
    errors.slice(0, 12).forEach((e) => console.log(" - " + e));
  }
  if (fails.length || errors.length) process.exit(1);
  console.log("TOUS LES TESTS PASSENT — zéro erreur console.");
})().catch((e) => { console.error("FATAL", e); process.exit(1); });

function label(r) {
  return ({
    risk: "Risque", spam: "Suspects", categories: "Catégories", reclassify: "Reclassement",
    candidates: "Candidats", stats: "Statistiques", channels: "Canaux", inbox: "Boîte",
  })[r];
}
