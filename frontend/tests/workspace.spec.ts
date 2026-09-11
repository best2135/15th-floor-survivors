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

test("coordinator connects Linear, edits a plan, and approves it", async ({
  page,
}) => {
  const setup = await page.request.post("/api/setup", {
    headers: { "X-Requested-With": "workspace" },
    data: {
      setup_key: "browser-test-setup-key-with-32-characters",
      workspace_name: "15th Floor",
      name: "Drew",
      email: "drew@example.com",
      password: "correct horse battery staple",
    },
  });
  if (setup.status() === 409) {
    const login = await page.request.post("/api/login", {
      headers: { "X-Requested-With": "workspace" },
      data: {
        email: "drew@example.com",
        password: "correct horse battery staple",
      },
    });
    expect(login.status()).toBe(200);
  } else {
    expect(setup.status()).toBe(201);
  }
  await page.goto("/");
  const workspace = await page.request.get("/api/workspace");
  const members = (await workspace.json()).members;
  let connected = false;
  let plan = {
    id: "c2c3d627-f10c-43a0-93c6-8d1f7f2fe579",
    title: "Settings redesign",
    status: "draft",
    revision: 1,
    approved_revision: null as number | null,
    sync_state: "not_started",
    sync_error: null,
    tasks: [
      {
        id: "b859a25e-89a4-42eb-bb76-3aa96e6ec7dd",
        key: "settings-ui",
        position: 0,
        title: "Build settings view",
        description: "Create the settings form.",
        acceptance_criteria: ["Keyboard editing works."],
        suggested_owner_member_id: members[0].id,
        owner_rationale: "Owns the frontend flow.",
        context: "Reuse the existing shadcn controls.",
        contracts: [],
        dependencies: [],
        linear_identifier: null as string | null,
        linear_url: null as string | null,
      },
    ],
  };

  await page.route("**/api/linear/inspect", (route) =>
    route.fulfill({
      json: {
        teams: [
          {
            id: "linear-team-1",
            name: "Product",
            members: members.map(
              (member: { id: string; name: string; email: string }) => ({
                id: `linear-${member.id}`,
                name: member.name,
                email: member.email,
              }),
            ),
          },
        ],
      },
    }),
  );
  await page.route("**/api/linear/connection", (route) => {
    if (route.request().method() === "POST") connected = true;
    return route.fulfill({
      json: connected
        ? {
            connected: true,
            team: { id: "linear-team-1", name: "Product" },
            mappings: members.map(
              (member: { id: string; name: string; email: string }) => ({
                member_id: member.id,
                linear_user_id: `linear-${member.id}`,
                linear_name: member.name,
                linear_email: member.email,
              }),
            ),
          }
        : { connected: false, team: null, mappings: [] },
    });
  });
  await page.route("**/api/plans", (route) => route.fulfill({ json: [plan] }));
  await page.route("**/api/plans/**", async (route) => {
    const request = route.request();
    if (request.method() === "PATCH") {
      const update = request.postDataJSON();
      plan = {
        ...plan,
        title: update.title,
        revision: plan.revision + 1,
        tasks: plan.tasks.map((task, index) => ({
          ...task,
          ...update.tasks[index],
        })),
      };
    } else if (request.url().endsWith("/approve")) {
      plan = {
        ...plan,
        status: "approved",
        approved_revision: plan.revision,
        sync_state: "synced",
        tasks: plan.tasks.map((task) => ({
          ...task,
          linear_identifier: "PRO-42",
          linear_url: "https://linear.app/product/issue/PRO-42",
        })),
      };
    }
    await route.fulfill({ json: plan });
  });

  await page.getByRole("button", { name: "Plan review" }).click();
  await expect(
    page.getByRole("heading", { name: "Plan review" }),
  ).toBeVisible();
  await page.getByLabel("Linear API key").fill("lin_api_browser_test_key_123");
  await page.getByRole("button", { name: "Load Linear workspace" }).click();
  await page.getByRole("button", { name: "Connect selected team" }).click();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await page.getByLabel("Task title").fill("Build polished settings view");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.getByRole("button", { name: "Approve and publish" }).click();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  await expect(page.getByText("PRO-42", { exact: true })).toBeVisible();
  await page
    .getByRole("heading", { name: "Plan review" })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: test.info().outputPath("plan-review.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole("heading", { name: "Plan review" })
    .scrollIntoViewIfNeeded();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: test.info().outputPath("plan-review-mobile.png"),
    fullPage: true,
  });
});
