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

test("team tables open claimed task context", async ({ page }) => {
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
  }
  const workspace = await page.request.get("/api/workspace");
  const owner = (await workspace.json()).current_member;
  const taskId = "b859a25e-89a4-42eb-bb76-3aa96e6ec7dd";
  const context = {
    id: "ee80ac61-7789-4a62-bca5-f98c84f80a34",
    revision: 1,
    approved_spec: {
      title: "Claim context",
      task_description: "Claim synchronized assigned work.",
    },
    acceptance_criteria: ["Only one work session owns the task."],
    context: "Reuse the approved plan and work session.",
    contracts: ["POST /api/agent/claims is idempotent."],
    dependencies: [],
    upstream_evidence: [],
    blockers: ["The shared response shape must change."],
    valid: false,
    repository_instructions: ["AGENTS.md"],
  };
  const claim = {
    id: "4b410833-8954-457b-9068-2b10e6ffd6db",
    status: "active",
    member_id: owner.id,
    work_session_id: "e1bb73f9-3022-45ac-a722-d11984424eea",
    branch: "feat/claim-context",
    worktree: "claim-context",
    claimed_at: "2026-09-11T06:00:00Z",
    acknowledged_context_revision: 1,
    activity: {
      id: "e1bb73f9-3022-45ac-a722-d11984424eea",
      member_id: owner.id,
      label: "Codex",
      summary: "Implementing task claims.",
      last_reported_at: "2026-09-11T06:05:00Z",
      freshness: "recent",
    },
    task: {
      id: taskId,
      key: "claim-api",
      title: "Build task claims",
      owner_member_id: owner.id,
      linear_identifier: "PRO-7",
    },
    context,
  };
  await page.route("**/api/claims", (route) =>
    route.fulfill({ json: [claim] }),
  );
  await page.route(`**/api/tasks/${taskId}`, (route) =>
    route.fulfill({
      json: {
        task: {
          id: taskId,
          key: "claim-api",
          position: 0,
          title: "Build task claims",
          description: "Claim synchronized assigned work.",
          acceptance_criteria: context.acceptance_criteria,
          suggested_owner_member_id: owner.id,
          owner_rationale: "Owns the coordination backend.",
          context: "Reuse the approved plan and work session.",
          contracts: context.contracts,
          dependencies: [],
          linear_issue_id: "linear-issue-7",
          linear_identifier: "PRO-7",
          linear_url: "https://linear.app/product/issue/PRO-7",
        },
        owner,
        context,
        claim,
        reports: [
          {
            id: "f8b192d3-f2ed-4b9d-a82a-35cff6c7aabb",
            report_key: "contract-blocker",
            kind: "blocker",
            blocker_kind: "contract",
            summary: "The shared response shape must change.",
            changed_files: ["backend/app/models.py"],
            contracts: ["POST /api/agent/claims is idempotent."],
            evidence: ["https://github.com/example/repo/pull/10"],
            created_at: "2026-09-11T06:07:00Z",
            author: owner,
            freshness: "recent",
            overlaps: [
              {
                task_id: "741e2655-c50d-41cb-8730-b90386d52d97",
                key: "claim-ui",
                title: "Show task claims",
                reasons: ["Changed file: backend/app/models.py"],
              },
            ],
          },
        ],
        decisions: [
          {
            id: "c7130c70-3c00-44a7-91d4-ec4977c321f0",
            kind: "contract",
            status: "open",
            summary: "The shared response shape must change.",
            evidence: ["https://github.com/example/repo/pull/10"],
            affected_tasks: [],
            reported_by: owner,
            created_at: "2026-09-11T06:07:00Z",
            resolution: null,
            resolved_by: null,
            resolved_at: null,
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await expect(
    page.getByRole("columnheader", { name: "Current work" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "PRO-7 Build task claims" }).click();
  await expect(
    page.getByRole("heading", { name: "Build task claims" }),
  ).toBeVisible();
  await expect(page.getByText("Acknowledged r1")).toBeVisible();
  await expect(page.getByText("Reassessment required")).toBeVisible();
  await expect(page.getByText("Approved spec")).toBeVisible();
  await expect(
    page.getByText("POST /api/agent/claims is idempotent."),
  ).toBeVisible();
  await expect(
    page.getByText("The shared response shape must change.").first(),
  ).toBeVisible();
  await expect(page.getByText(/Possible overlap with claim-ui/)).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({
    path: test.info().outputPath("task-context.png"),
    fullPage: true,
  });
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "Activity" }).click();
  await expect(page.getByText("Revision 1")).toBeVisible();
  await expect(page.getByText("Acknowledged", { exact: true })).toBeVisible();
});

test("coordinator resolves a shared decision", async ({ page }) => {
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
    await page.request.post("/api/login", {
      headers: { "X-Requested-With": "workspace" },
      data: {
        email: "drew@example.com",
        password: "correct horse battery staple",
      },
    });
  }
  let decision = {
    id: "c7130c70-3c00-44a7-91d4-ec4977c321f0",
    kind: "contract",
    status: "open",
    summary: "The shared response shape must change.",
    evidence: ["https://github.com/example/repo/pull/10"],
    affected_tasks: [
      {
        id: "b859a25e-89a4-42eb-bb76-3aa96e6ec7dd",
        key: "reports-api",
        title: "Build task reports",
      },
    ],
    reported_by: { id: "member-1", name: "Alice" },
    created_at: "2026-09-11T06:07:00Z",
    resolution: null as string | null,
    resolved_by: null as { id: string; name: string } | null,
    resolved_at: null as string | null,
  };
  let loads = 0;
  await page.route("**/api/decisions", (route) => {
    loads += 1;
    return loads <= 2
      ? route.abort("connectionfailed")
      : route.fulfill({ json: [decision] });
  });
  await page.route("**/api/decisions/**/resolve", async (route) => {
    decision = {
      ...decision,
      status: "resolved",
      resolution: route.request().postDataJSON().resolution,
      resolved_by: { id: "member-2", name: "Drew" },
      resolved_at: "2026-09-11T06:10:00Z",
    };
    await route.fulfill({ json: decision });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Decisions" }).click();
  await expect(
    page.getByRole("heading", { name: "Decision queue" }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByRole("button", { name: "Refresh decisions" }).click();
  await expect(
    page.getByText("The shared response shape must change."),
  ).toBeVisible();
  await page.getByPlaceholder("Search decisions").fill("missing");
  await expect(
    page.getByText("No decisions match your search and filter."),
  ).toBeVisible();
  await page.getByPlaceholder("Search decisions").clear();
  await page.getByRole("button", { name: "Resolve" }).click();
  await page.getByLabel("Resolution").fill("Keep the approved response shape.");
  await page.getByRole("button", { name: "Save resolution" }).focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("Filter decisions by status").click();
  await page.getByRole("option", { name: "All decisions" }).click();
  await expect(page.getByText("Resolved", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Resolution: Keep the approved response shape."),
  ).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("decision-queue.png"),
    fullPage: true,
  });
});
