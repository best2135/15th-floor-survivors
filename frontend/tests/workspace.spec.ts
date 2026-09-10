import { test, expect } from "@playwright/test";

test("coordinator invites a member who joins and signs back in", async ({
  page,
  browser,
}) => {
  await page.goto("/");
  await page.getByLabel("Workspace name").fill("15th Floor");
  await page.getByLabel("Your name").fill("Drew");
  await page.getByLabel("Email").fill("drew@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("correct horse battery staple");
  await page
    .getByLabel("Setup key")
    .fill("browser-test-setup-key-with-32-characters");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(
    page.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Role" })).toBeVisible();
  await page.getByPlaceholder("Search members").fill("missing person");
  await expect(
    page.getByText("No members match your search and filter."),
  ).toBeVisible();
  await page.getByPlaceholder("Search members").clear();
  await page.getByLabel("Filter members by role").click();
  await page.getByRole("option", { name: "Member", exact: true }).click();
  await expect(
    page.getByText("No members match your search and filter."),
  ).toBeVisible();
  await page.getByLabel("Filter members by role").click();
  await page.getByRole("option", { name: "All roles" }).click();
  await page.getByRole("tab", { name: "Activity" }).click();
  await expect(
    page.getByRole("columnheader", { name: "Activity" }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Members" }).click();
  await page
    .getByRole("button", { name: "Invite member", exact: true })
    .first()
    .click();
  await page.getByLabel("Email address").fill("alice@example.com");
  await page.getByRole("button", { name: "Create invitation" }).click();
  await expect(
    page.getByRole("cell", { name: "alice@example.com" }),
  ).toHaveCount(0);
  const invite = await page.getByLabel("Invitation link").inputValue();
  const context = await browser.newContext();
  const member = await context.newPage();
  await member.goto(invite);
  await member.getByLabel("Your name").fill("Alice");
  await member
    .getByLabel("Password", { exact: true })
    .fill("secure member passphrase");
  await member.route("**/api/workspace", (route) => route.abort(), {
    times: 1,
  });
  await member.getByRole("button", { name: "Join workspace" }).click();
  await member.getByRole("button", { name: "Retry connection" }).click();
  await expect(
    member.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await expect(
    member.getByText("Alice", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    member.getByRole("button", { name: "Invite member", exact: true }),
  ).toHaveCount(0);
  await member.reload();
  await expect(
    member.getByText("Alice", { exact: true }).first(),
  ).toBeVisible();
  await member.getByRole("button", { name: "Sign out" }).click();
  await member.getByLabel("Email").fill("alice@example.com");
  await member
    .getByLabel("Password", { exact: true })
    .fill("secure member passphrase");
  await member.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    member.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Alice", { exact: true }).first()).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("overview-dark.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.screenshot({
    path: test.info().outputPath("overview-light.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: test.info().outputPath("overview-mobile.png"),
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await context.close();
});

test("agent reports are visible and revoked access becomes unknown", async ({
  page,
}) => {
  await page.request.post("/api/setup", {
    headers: { "X-Requested-With": "workspace" },
    data: {
      setup_key: "browser-test-setup-key-with-32-characters",
      workspace_name: "15th Floor",
      name: "Drew",
      email: "drew@example.com",
      password: "correct horse battery staple",
    },
  });
  await page.request.post("/api/logout", {
    headers: { "X-Requested-With": "workspace" },
  });
  await page.goto("/");
  await page.getByLabel("Email").fill("drew@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("correct horse battery staple");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("tab", { name: "Activity" }).click();
  await expect(
    page.getByRole("heading", { name: "Work sessions" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Connect Codex", exact: true })
    .click();
  await expect(
    page.getByText("Run these commands in PowerShell from your repository."),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Revoke my agent access" }),
  ).toBeVisible();
  const credential = await page.request.post("/api/agent-credentials", {
    headers: { "X-Requested-With": "workspace" },
  });
  expect(credential.status()).toBe(201);
  const token = (await credential.json()).token;
  const headers = {
    "X-Requested-With": "workspace",
    Authorization: `Bearer ${token}`,
  };
  const id = "0989ff51-2cb8-4d10-b186-6af799448e5d";
  expect(
    (
      await page.request.post("/api/agent/work-sessions", {
        headers,
        data: { id, label: "Codex CLI" },
      })
    ).status(),
  ).toBe(200);
  expect(
    (
      await page.request.post(`/api/agent/work-sessions/${id}/activity`, {
        headers,
        data: { summary: "Inspecting approved work." },
      })
    ).status(),
  ).toBe(200);
  await page.getByRole("button", { name: "Refresh work sessions" }).click();
  await page.getByPlaceholder("Search activity").fill("Inspecting approved");
  await expect(page.getByText("Inspecting approved work.")).toBeVisible();
  await page.getByLabel("Filter activity by status").click();
  await page.getByRole("option", { name: "Recent report" }).click();
  await expect(
    page
      .getByRole("table", { name: "Work sessions" })
      .getByText("Recent report", { exact: true }),
  ).toBeVisible();
  await page.getByPlaceholder("Search activity").clear();
  await page.getByLabel("Filter activity by status").click();
  await page.getByRole("option", { name: "All statuses" }).click();
  await page.getByRole("button", { name: "Revoke my agent access" }).click();
  await expect(page.getByText("Unknown", { exact: true })).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("work-sessions.png"),
    fullPage: true,
  });
});
