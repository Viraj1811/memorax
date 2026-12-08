import { expect, test } from "@playwright/test";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const BOOTSTRAP_TOKEN = process.env.ADMIN_BOOTSTRAP_TOKEN ?? "";

test.describe("MemoraX End-to-End Browser Verification", () => {
  test.skip(!BOOTSTRAP_TOKEN, "ADMIN_BOOTSTRAP_TOKEN must be set in env for live E2E.");

  test("executes complete 15-step workflow across memory lifecycle, conflicts, temporal, graph, and isolation", async ({
    page,
    request,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    // Provision two isolated workspaces (Workspace A & Workspace B) via bootstrap API.
    const suffix = Date.now();
    const wsAResp = await request.post(`${API_BASE}/api/v1/workspaces`, {
      headers: { "X-Bootstrap-Token": BOOTSTRAP_TOKEN },
      data: { name: `Playwright WS A ${suffix}` },
    });
    expect(wsAResp.status()).toBe(201);
    const wsA = await wsAResp.json();
    const keyA: string = wsA.api_key.secret;

    const wsBResp = await request.post(`${API_BASE}/api/v1/workspaces`, {
      headers: { "X-Bootstrap-Token": BOOTSTRAP_TOKEN },
      data: { name: `Playwright WS B ${suffix}` },
    });
    expect(wsBResp.status()).toBe(201);
    const wsB = await wsBResp.json();
    const keyB: string = wsB.api_key.secret;

    // 1. Open Landing Page & navigate to Dashboard
    await page.goto("/");
    await expect(page.getByText("The Problem")).toBeVisible();
    await page.getByRole("link", { name: /Launch Application/i }).first().click();
    await expect(page).toHaveURL(/\/dashboard/);

    // 2. Authenticate via HttpOnly Cookie AuthGuard (confirm no mx_ key leaks into localStorage/sessionStorage)
    await expect(page.getByText("Connect to MemoraX Workspace")).toBeVisible();
    await page.getByLabel("Workspace API Key").fill(keyA);
    await page.getByRole("button", { name: "Connect Workspace" }).click();
    await expect(page.getByText(wsA.workspace.name).first()).toBeVisible();

    const storageAudit = await page.evaluate(() => ({
      localCount: window.localStorage.length,
      sessionMeta: window.sessionStorage.getItem("memorax.workspace.meta.v1") ?? "",
    }));
    expect(storageAudit.localCount).toBe(0);
    expect(storageAudit.sessionMeta).not.toContain(keyA);

    // 3. Create base memory (Python 3.10) in Memory Explorer & verify retrieval
    await page.getByRole("link", { name: "Memory Explorer" }).click();
    await expect(page).toHaveURL(/\/memories/);
    await page.getByRole("button", { name: /Create Memory/i }).click();
    await page.getByPlaceholder("Subject (e.g. billing_service)").fill("checkout_api");
    await page.getByPlaceholder("Predicate (e.g. primary_database)").fill("python_version");
    await page.getByPlaceholder('Value (JSON or string, e.g. "PostgreSQL 16")').fill("Python 3.10");
    await page
      .getByPlaceholder("Human-readable factual statement...")
      .fill("checkout_api runs Python 3.10 in production.");
    await page.getByPlaceholder("Source Identifier (e.g. ADR-101)").fill("ADR-PW-1");
    await page.getByRole("button", { name: "Store Memory" }).click();
    await expect(page.getByText("checkout_api runs Python 3.10 in production.")).toBeVisible();

    // 4. Create dependent memory + DEPENDS_ON edge, then trigger REPLACE & contradictory rumor
    const depResp = await request.post(`${API_BASE}/api/v1/memories`, {
      headers: { Authorization: `Bearer ${keyA}` },
      data: {
        subject: "checkout_dockerfile",
        predicate: "base_runtime",
        structured_value: "python:3.10-slim",
        statement: "checkout_dockerfile uses checkout_api Python runtime.",
        scope: "production",
        context: { environment: "production" },
        confidence: 0.92,
        valid_from: "2026-12-01T00:00:00Z",
        source: {
          source_type: "dockerfile",
          source_identifier: "Dockerfile.checkout",
          original_evidence: "FROM python:3.10-slim for checkout_api.",
          source_timestamp: "2026-12-01T00:00:00Z",
          configured_reliability: 0.92,
        },
      },
    });
    expect(depResp.status()).toBe(201);
    const depMem = await depResp.json();

    const listResp = await request.get(`${API_BASE}/api/v1/memories`, {
      headers: { Authorization: `Bearer ${keyA}` },
    });
    const memList = (await listResp.json()).items as Array<{ id: string; subject: string }>;
    const checkoutMem = memList.find((m) => m.subject === "checkout_api");
    expect(checkoutMem).toBeTruthy();

    await request.post(`${API_BASE}/api/v1/graph/relationships`, {
      headers: { Authorization: `Bearer ${keyA}` },
      data: {
        source_memory_id: depMem.id,
        target_memory_id: checkoutMem!.id,
        relationship_type: "DEPENDS_ON",
        provenance_kind: "VERIFIED",
        evidence_quote: "checkout_dockerfile builds on checkout_api runtime.",
      },
    });

    // Verified temporal upgrade (REPLACE) + uncertain contradictory rumor (FLAG_FOR_REVIEW)
    await request.post(`${API_BASE}/api/v1/memories/ingest`, {
      headers: { Authorization: `Bearer ${keyA}` },
      data: {
        facts: [
          {
            subject: "checkout_api",
            predicate: "python_version",
            value: "Python 3.12",
            previous_value: "Python 3.10",
            statement: "checkout_api upgraded to Python 3.12 in production.",
            scope: "production",
            context: { environment: "production" },
            valid_from: "2026-12-02T00:00:00Z",
            evidence_quote: "checkout_api upgraded to Python 3.12 in production.",
            confidence: 0.96,
          },
        ],
        source: {
          source_type: "deployment_log",
          source_identifier: "DEPLOY-PW-2",
          original_evidence: "checkout_api upgraded to Python 3.12 in production.",
          source_timestamp: "2026-12-02T00:00:00Z",
          configured_reliability: 0.96,
        },
        use_llm_analysis: false,
      },
    });

    await request.post(`${API_BASE}/api/v1/memories/ingest`, {
      headers: { Authorization: `Bearer ${keyA}` },
      data: {
        facts: [
          {
            subject: "checkout_api",
            predicate: "python_version",
            value: "Python 3.9",
            statement: "Rumor says checkout_api downgraded to Python 3.9 in production.",
            scope: "production",
            context: { environment: "production" },
            valid_from: "2026-12-03T00:00:00Z",
            evidence_quote: "Rumor says checkout_api downgraded to Python 3.9 in production.",
            confidence: 0.35,
          },
        ],
        source: {
          source_type: "slack_rumor",
          source_identifier: "SLACK-PW-3",
          original_evidence: "Rumor says checkout_api downgraded to Python 3.9 in production.",
          source_timestamp: "2026-12-03T00:00:00Z",
          configured_reliability: 0.3,
        },
        use_llm_analysis: false,
      },
    });

    // 5-6. Inspect and manually resolve conflict in Conflict Center
    await page.getByRole("link", { name: "Conflict Center" }).click();
    await expect(page).toHaveURL(/\/conflicts/);
    await expect(page.getByText(/SLACK-PW-3|Python 3\.9|checkout_api/i).first()).toBeVisible();
    await page
      .getByPlaceholder("Audit rationale for manual decision (required)...")
      .first()
      .fill("Confirmed production runs Python 3.12; rejecting Slack rumor.");
    await page.getByRole("button", { name: "REJECT", exact: true }).first().click();
    await expect(page.getByText(/Conflict resolved via REJECT/i)).toBeVisible();

    // 7. Inspect Memory Version History & Source Provenance in Memory Explorer Drawer
    await page.getByRole("link", { name: "Memory Explorer" }).click();
    await page.getByText("checkout_api upgraded to Python 3.12 in production.").click();
    await expect(page.getByRole("heading", { name: /Bitemporal Version History/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Source Provenance/i })).toBeVisible();
    await expect(page.getByText(/DEPLOY-PW-2/).first()).toBeVisible();
    await page.getByRole("button", { name: "Close detail drawer" }).click();

    // 8. Query Memory Time Machine & test Snapshot Comparison
    await page.getByRole("link", { name: "Time Machine" }).click();
    await expect(page).toHaveURL(/\/time-machine/);
    await expect(page.getByText(/Snapshot \(/i)).toBeVisible();
    await page.getByLabel("Temporal mode").selectOption("known_at");
    await page.getByLabel("From timestamp").fill("2026-12-01T10:00");
    await page.getByLabel("To timestamp").fill("2026-12-03T10:00");
    await page.getByRole("button", { name: /Compare Snapshots/i }).click();
    await expect(page.getByText(/Unchanged:/i)).toBeVisible();

    // 9. Open Knowledge Graph & verify persisted nodes/edges
    await page.getByRole("link", { name: "Knowledge Graph" }).click();
    await expect(page).toHaveURL(/\/graph/);
    await expect(page.locator(".react-flow__node").first()).toBeVisible();

    // 10. Open Impact Analysis & verify revalidation event
    await page.getByRole("link", { name: "Impact Analysis" }).click();
    await expect(page).toHaveURL(/\/impact/);
    await expect(page.getByText(/Persisted Impact Events \([1-9]/i)).toBeVisible();
    await expect(page.getByText(/DEPENDS_ON/i).first()).toBeVisible();

    // 11. Use AI Playground
    await page.getByRole("link", { name: "AI Playground" }).click();
    await expect(page).toHaveURL(/\/playground/);
    await page
      .getByPlaceholder(
        "Ask a question, query history/conflicts, or write 'Remember that...' to ingest...",
      )
      .fill("What python version does checkout_api use in production?");
    await page.getByRole("button", { name: /Send/i }).click();
    await expect(page.getByText(/checkout_api/i).first()).toBeVisible();

    // 12. Open Analytics
    await page.getByRole("link", { name: "Analytics" }).click();
    await expect(page).toHaveURL(/\/analytics/);
    await expect(page.getByText(/Memories by Status/i)).toBeVisible();

    // 13. Check Developer API, Settings, and Light/Dark Theme toggle
    await page.getByRole("link", { name: "Developer API" }).click();
    await expect(page).toHaveURL(/\/developer/);
    await page.getByRole("link", { name: "Settings" }).click();
    await expect(page).toHaveURL(/\/settings/);
    await page.getByRole("button", { name: "Toggle light and dark theme" }).click();

    // 14. Verify Workspace Isolation & Disconnect
    await page.getByRole("button", { name: "Disconnect workspace" }).click();
    await page.getByLabel("Workspace API Key").fill(keyB);
    await page.getByRole("button", { name: "Connect Workspace" }).click();
    await expect(page.getByText(wsB.workspace.name).first()).toBeVisible();
    await page.getByRole("link", { name: "Memory Explorer" }).click();
    await expect(page.getByText("checkout_api upgraded to Python 3.12 in production.")).not.toBeVisible();

    expect(pageErrors).toEqual([]);
  });
});
