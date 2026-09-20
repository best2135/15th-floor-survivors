import { test, expect } from "@playwright/test";

test("coordinator invites a member who joins and signs back in", async ({
  page,
  browser,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign up" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Sign up" })).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("auth-sign-up-first-run.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page).toHaveURL(/\/create-workspace$/);
  await page.screenshot({
    path: test.info().outputPath("create-workspace.png"),
    fullPage: true,
  });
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
  await member.goto("/");
  await member.screenshot({
    path: test.info().outputPath("auth-sign-in.png"),
    fullPage: true,
  });
  await member.getByRole("tab", { name: "Sign up" }).click();
  await member.screenshot({
    path: test.info().outputPath("auth-sign-up.png"),
    fullPage: true,
  });
  await member.getByRole("button", { name: "Join workspace" }).click();
  await member.screenshot({
    path: test.info().outputPath("invitation-entry.png"),
    fullPage: true,
  });
  await member.getByLabel("Invitation link").fill(invite);
  await member.getByRole("button", { name: "Continue" }).click();
  await expect(
    member.getByRole("heading", { name: "Create your member account" }),
  ).toBeVisible();
  await member.getByLabel("Your name").fill("Alice");
  await member
    .getByLabel("Password", { exact: true })
    .fill("secure member passphrase");
  await member.route("**/api/workspace", (route) => route.abort(), {
    times: 1,
  });
  await member.getByRole("button", { name: "Create member account" }).click();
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
  await expect(member.getByRole("tab", { name: "Sign up" })).toBeVisible();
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
  let githubConnected = false;
  const githubRepository = {
    id: "101",
    name: "example/project",
    url: "https://github.com/example/project",
    default_branch: "main",
    required_checks: ["test"],
    required_checks_known: true,
  };
  const githubCollaborators = members.map(
    (member: { id: string; name: string }) => ({
      id: `github-${member.id}`,
      login: member.name.toLowerCase().replaceAll(" ", ""),
    }),
  );
  await page.route("**/api/github/inspect", (route) =>
    route.fulfill({
      json: {
        repository: githubRepository,
        collaborators: githubCollaborators,
      },
    }),
  );
  await page.route("**/api/github/connection", (route) => {
    if (route.request().method() === "POST") githubConnected = true;
    return route.fulfill({
      json: githubConnected
        ? {
            connected: true,
            repository: githubRepository,
            mappings: members.map((member: { id: string; name: string }) => ({
              member_id: member.id,
              github_user_id: `github-${member.id}`,
              github_login: member.name.toLowerCase().replaceAll(" ", ""),
            })),
          }
        : { connected: false, repository: null, mappings: [] },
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
  await page.getByLabel("Repository").fill("example/project");
  await page
    .getByLabel("Fine-grained token")
    .fill("github_pat_browser_test_token");
  await page.getByRole("button", { name: "Load repository" }).click();
  await page.getByRole("button", { name: "Connect repository" }).click();
  await expect(page.getByText("GitHub connected")).toBeVisible();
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
        context: {
          ...context,
          id: "8d93c8e9-8534-40c2-93d5-3bdf7874501b",
          revision: 2,
          approved_spec: {
            ...context.approved_spec,
            task_description: "Claim revised synchronized work.",
          },
        },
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
        reassignment: null,
        handoff: null,
        dependencies: [
          {
            task_id: "741e2655-c50d-41cb-8730-b90386d52d97",
            key: "claim-contract",
            title: "Publish the claim contract",
            linear_identifier: "PRO-6",
            status: "waiting",
            reason: "Waiting for claim-contract to merge.",
            contract: null,
            shared_contracts: ["POST /api/agent/claims is idempotent."],
            evidence_url: null,
          },
        ],
        eligibility: {
          eligible: false,
          reason: "Waiting for claim-contract to merge.",
        },
        reassessment: {
          id: "a7cf2d80-bdb7-41bb-a20e-739919686424",
          source: "linear",
          status: "pending",
          summary: "Linear changed description on claim-api.",
          changed_fields: ["description"],
          affected_tasks: [
            { id: taskId, key: "claim-api", title: "Build task claims" },
          ],
          previous_owner: owner,
          proposed_owner: owner,
          created_at: "2026-09-11T06:08:00Z",
          approved_at: null,
        },
        context_diff: [
          {
            field: "Description",
            before: "Claim synchronized assigned work.",
            after: "Claim revised synchronized work.",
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
  await expect(
    page.getByRole("table", { name: "Context changes" }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Claim revised synchronized work." }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Approve revision" }),
  ).toBeVisible();
  await expect(
    page.getByRole("table", { name: "Task dependencies" }),
  ).toBeVisible();
  await expect(page.getByText("Publish the claim contract")).toBeVisible();
  await expect(page.getByRole("button", { name: "Authorize" })).toBeVisible();
  await expect(page.getByText("Approved spec")).toBeVisible();
  await expect(
    page.getByText("POST /api/agent/claims is idempotent.").last(),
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

test("coordinator reassigns unfinished work after an uncertain sync", async ({
  page,
  browser,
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
    await page.request.post("/api/login", {
      headers: { "X-Requested-With": "workspace" },
      data: {
        email: "drew@example.com",
        password: "correct horse battery staple",
      },
    });
  }
  let workspace = await page.request.get("/api/workspace");
  let members = (await workspace.json()).members;
  if (!members.some((member: { name: string }) => member.name === "Alice")) {
    const invitation = await page.request.post("/api/invitations", {
      headers: { "X-Requested-With": "workspace" },
      data: { email: "alice@example.com" },
    });
    const memberContext = await browser.newContext();
    const memberPage = await memberContext.newPage();
    await memberPage.request.post("/api/join", {
      headers: { "X-Requested-With": "workspace" },
      data: {
        token: (await invitation.json()).token,
        name: "Alice",
        password: "secure member password",
      },
    });
    await memberContext.close();
    workspace = await page.request.get("/api/workspace");
    members = (await workspace.json()).members;
  }
  const drew = members.find(
    (member: { name: string }) => member.name === "Drew",
  )!;
  const alice = members.find(
    (member: { name: string }) => member.name === "Alice",
  )!;
  const taskId = "b859a25e-89a4-42eb-bb76-3aa96e6ec7dd";
  const task = {
    id: taskId,
    key: "reassign-task",
    position: 0,
    title: "Move unfinished coordination work",
    description: "Transfer ownership without losing context.",
    acceptance_criteria: ["The old claim becomes invalid."],
    suggested_owner_member_id: drew.id,
    owner_rationale: "Owns the original implementation.",
    context: "Preserve the unfinished branch reference.",
    contracts: [],
    dependencies: [],
    linear_issue_id: "linear-issue-9",
    linear_identifier: "PRO-9",
    linear_url: "https://linear.app/product/issue/PRO-9",
  };
  let context = {
    id: "ee80ac61-7789-4a62-bca5-f98c84f80a34",
    revision: 1,
    approved_spec: {
      title: "Safe reassignment",
      task_description: task.description,
    },
    acceptance_criteria: task.acceptance_criteria,
    context: task.context,
    contracts: [],
    dependencies: [],
    upstream_evidence: [] as string[],
    blockers: [] as string[],
    valid: true,
    repository_instructions: ["AGENTS.md"],
  };
  const claim = {
    id: "4b410833-8954-457b-9068-2b10e6ffd6db",
    status: "active",
    member_id: drew.id,
    work_session_id: "e1bb73f9-3022-45ac-a722-d11984424eea",
    branch: "feat/original-work",
    worktree: "original-work",
    claimed_at: "2026-09-11T10:00:00Z",
    acknowledged_context_revision: 1,
    activity: {
      id: "e1bb73f9-3022-45ac-a722-d11984424eea",
      member_id: drew.id,
      label: "Codex",
      summary: "Work stopped before reassignment.",
      last_reported_at: "2026-09-11T10:05:00Z",
      freshness: "unknown",
    },
    task: {
      id: taskId,
      key: task.key,
      title: task.title,
      owner_member_id: drew.id,
      linear_identifier: "PRO-9",
    },
    context,
  };
  let activeClaim: typeof claim | null = claim;
  let owner = drew;
  let reassignment: null | {
    id: string;
    task_id: string;
    request_key: string;
    previous_owner: typeof drew;
    new_owner: typeof alice;
    unfinished_work: string;
    state: "uncertain" | "synced";
    attempts: number;
    last_error: string | null;
    created_at: string;
    completed_at: string | null;
  } = null;
  await page.route("**/api/claims", (route) =>
    route.fulfill({ json: activeClaim ? [activeClaim] : [] }),
  );
  await page.route("**/api/plans", (route) =>
    route.fulfill({
      json: [
        {
          id: "c2c3d627-f10c-43a0-93c6-8d1f7f2fe579",
          title: "Safe reassignment",
          status: "approved",
          revision: 1,
          approved_revision: 1,
          sync_state: "synced",
          sync_error: null,
          tasks: [task],
        },
      ],
    }),
  );
  await page.route(`**/api/tasks/${taskId}`, (route) =>
    route.fulfill({
      json: {
        task,
        owner,
        context,
        claim: activeClaim,
        reports: [],
        decisions: [],
        reassignment,
        handoff: null,
        dependencies: [],
        eligibility: {
          eligible: true,
          reason: "This task has no prerequisites.",
        },
      },
    }),
  );
  await page.route(`**/api/tasks/${taskId}/reassign`, async (route) => {
    const body = route.request().postDataJSON();
    activeClaim = null;
    context = {
      ...context,
      valid: false,
      blockers: [`Reassignment pending: ${body.unfinished_work}`],
    };
    reassignment = {
      id: "12ccdb8a-6395-4c94-bdad-93d0c41d3f94",
      task_id: taskId,
      request_key: body.request_key,
      previous_owner: drew,
      new_owner: alice,
      unfinished_work: body.unfinished_work,
      state: "uncertain",
      attempts: 1,
      last_error: "Linear did not confirm reassignment. Retry synchronization.",
      created_at: "2026-09-11T10:10:00Z",
      completed_at: null,
    };
    await route.fulfill({ status: 201, json: reassignment });
  });
  await page.route("**/api/reassignments/**/retry", async (route) => {
    owner = alice;
    context = {
      ...context,
      id: "76df16c3-4686-43ae-b4c5-ddd84e440c96",
      revision: 2,
      valid: true,
      blockers: [],
      upstream_evidence: [
        "Unfinished work: Keep the original branch for reference.",
      ],
    };
    reassignment = {
      ...reassignment!,
      state: "synced",
      attempts: 2,
      last_error: null,
      completed_at: "2026-09-11T10:12:00Z",
    };
    await route.fulfill({ json: reassignment });
  });
  await page.goto("/");
  await page.getByRole("button", { name: `PRO-9 ${task.title}` }).click();
  await page.getByRole("button", { name: "Reassign" }).click();
  await page
    .getByLabel("Unfinished work handling")
    .fill("Keep the original branch for reference.");
  await page.getByRole("button", { name: "Confirm reassignment" }).click();
  await expect(
    page.getByRole("dialog").getByText("uncertain", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(
      "Linear did not confirm reassignment. Retry synchronization.",
    ),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Plan review" }).click();
  await page.getByRole("button", { name: "Details" }).click();
  await expect(
    page.getByRole("dialog").getByText("uncertain", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Retry synchronization" }).click();
  await expect(
    page.getByRole("dialog").getByText("synced", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(/Owned by Alice · Context revision 2/),
  ).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("reassignment.png"),
    fullPage: true,
  });
});

test("review handoff shows GitHub evidence and policy violations", async ({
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
    await page.request.post("/api/login", {
      headers: { "X-Requested-With": "workspace" },
      data: {
        email: "drew@example.com",
        password: "correct horse battery staple",
      },
    });
  }
  const workspace = await page.request.get("/api/workspace");
  const owner = (await workspace.json()).current_member;
  const task = {
    id: "b859a25e-89a4-42eb-bb76-3aa96e6ec7dd",
    key: "github-handoff",
    position: 0,
    title: "Verify GitHub review evidence",
    description: "Track checks, review, and merge truth.",
    acceptance_criteria: ["Merged work remains evidence-backed."],
    suggested_owner_member_id: owner.id,
    owner_rationale: "Owns the integration.",
    context: "Use the connected repository.",
    contracts: [],
    dependencies: [],
    linear_issue_id: "linear-issue-7",
    linear_identifier: "PRO-7",
    linear_url: "https://linear.app/product/issue/PRO-7",
  };
  const context = {
    id: "ee80ac61-7789-4a62-bca5-f98c84f80a34",
    revision: 1,
    approved_spec: {
      title: "GitHub review",
      task_description: task.description,
    },
    acceptance_criteria: task.acceptance_criteria,
    context: task.context,
    contracts: [],
    dependencies: [],
    upstream_evidence: [],
    blockers: [],
    valid: true,
    repository_instructions: ["AGENTS.md"],
  };
  let handoff = {
    id: "6605d056-03c1-4851-8a66-b52924d0a392",
    claim_id: "4b410833-8954-457b-9068-2b10e6ffd6db",
    member_id: owner.id,
    task: {
      id: task.id,
      key: task.key,
      title: task.title,
      owner_member_id: owner.id,
      linear_identifier: "PRO-7",
    },
    pull_number: 18,
    pull_request_url: "https://github.com/example/project/pull/18",
    base_branch: "main",
    head_branch: "feat/github-handoff",
    head_sha: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    status: "awaiting_review",
    verification_evidence: ["pytest: 28 passed", "npm test: 6 passed"],
    required_checks: ["test"],
    required_checks_known: true,
    checks: [{ name: "test", status: "completed", conclusion: "success" }],
    peer_review: {
      login: "alice",
      state: "APPROVED",
      url: "https://github.com/example/project/pull/18#review-1",
    },
    policy_status: "pending",
    policy_violations: [] as string[],
    merge_commit_sha: null as string | null,
    linear_sync_state: "not_started",
    last_error: null as string | null,
    submitted_at: "2026-09-11T10:00:00Z",
    refreshed_at: "2026-09-11T10:05:00Z",
    merged_at: null as string | null,
  };
  await page.route("**/api/claims", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/review-handoffs", (route) =>
    route.fulfill({ json: [handoff] }),
  );
  await page.route("**/api/review-handoffs/**/refresh", async (route) => {
    handoff = {
      ...handoff,
      status: "merged",
      checks: [{ name: "test", status: "completed", conclusion: "failure" }],
      peer_review: null,
      policy_status: "violation",
      policy_violations: [
        "Required check not successful: test",
        "Another mapped team member has not approved this commit.",
      ],
      merge_commit_sha: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      linear_sync_state: "synced",
      refreshed_at: "2026-09-11T10:10:00Z",
      merged_at: "2026-09-11T10:09:00Z",
    };
    await route.fulfill({ json: handoff });
  });
  await page.route(`**/api/tasks/${task.id}`, (route) =>
    route.fulfill({
      json: {
        task,
        owner,
        context,
        claim: null,
        reports: [],
        decisions: [],
        reassignment: null,
        handoff,
        dependencies: [],
        eligibility: {
          eligible: true,
          reason: "This task has no prerequisites.",
        },
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: `PR #18 ${task.title}` }).click();
  await expect(page.getByRole("heading", { name: task.title })).toBeVisible();
  await expect(page.getByText("Awaiting review")).toBeVisible();
  await expect(page.getByText("Approved by @alice")).toBeVisible();
  await page.getByRole("button", { name: "Refresh review evidence" }).click();
  await expect(page.getByText("Policy violation")).toBeVisible();
  await expect(page.getByText("Merge policy warning")).toBeVisible();
  await expect(page.getByText("Linear synced")).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("review-policy-warning.png"),
    fullPage: true,
  });
});

test("team creates a prompt session with chat, approvals, and ideas", async ({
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
  }
  await page.goto("/");
  const initialWorkspace = await page.request.get("/api/workspace");
  const initialWorkspaceData = await initialWorkspace.json();
  const github = await page.request.post("/api/github/connection", {
    headers: { "X-Requested-With": "workspace" },
    data: {
      token: "github_pat_browser_test_token",
      repository: "best2135/15th-floor-survivors",
      mappings: initialWorkspaceData.members.map(
        (member: { id: string }, index: number) => ({
          member_id: member.id,
          github_user_id: String(index + 1),
        }),
      ),
    },
  });
  expect(github.status()).toBe(200);
  await page.getByRole("button", { name: "New session" }).click();
  await page.getByLabel("Session title").fill("Improve onboarding");
  await expect(
    page.getByRole("button", { name: /Prompt session/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Start session" }).click();
  await expect(
    page.getByRole("heading", { name: "Improve onboarding" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Share Codex usage" }).click();
  await expect(
    page.getByText("Usage pairing code", { exact: true }),
  ).toBeVisible();
  await page
    .getByLabel("Message or prompt")
    .fill("Let us simplify the first-run experience.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(
    page.getByText("Let us simplify the first-run experience."),
  ).toBeVisible();

  await page.getByLabel("Message target").click();
  await page.getByRole("option", { name: "Drew's Codex" }).click();
  await page
    .getByLabel("Message or prompt")
    .fill("Review onboarding and propose the smallest useful improvement.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(
    page.getByText(
      "Review onboarding and propose the smallest useful improvement.",
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approve request" }).click();
  await expect(
    page.getByRole("heading", { name: "Choose branch" }),
  ).toBeVisible();
  await expect(
    page.getByRole("option", { name: /main.*Protected/i }),
  ).toBeDisabled();
  await page.getByRole("option", { name: /codex\/branch-picker/ }).click();
  await expect(page.getByText("approved", { exact: true })).toBeVisible();
  await expect(
    page.getByText("codex/branch-picker", { exact: true }),
  ).toBeVisible();

  const branchSessionList = await page.request.get(
    "/api/collaboration-sessions",
  );
  const session = (await branchSessionList.json()).find(
    (item: { title: string }) => item.title === "Improve onboarding",
  );
  const sessionResponse = await page.request.get(
    `/api/collaboration-sessions/${session.id}`,
  );
  const promptLease = (await sessionResponse.json()).prompt_requests[0]
    .branch_lease;
  const confirmedBranch = await page.request.post(
    `/api/branch-leases/${promptLease.id}/confirm`,
    {
      headers: { "X-Requested-With": "workspace" },
      data: {
        confirmation_key: "browser-branch-confirmation",
        environment_key: "environment-1",
        base_commit: "a".repeat(40),
        head_commit: "b".repeat(40),
        ahead_count: 1,
        behind_count: 0,
        clean: true,
      },
    },
  );
  expect(confirmedBranch.status()).toBe(200);

  await page.getByLabel("Idea title").fill("Readiness summary");
  await page
    .getByLabel("Idea details")
    .fill("Show repository readiness before the first agent request.");
  await page.getByRole("button", { name: "Add idea" }).click();
  await expect(
    page.getByText("Readiness summary", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Accept" }).click();
  await expect(page.getByText("accepted", { exact: true })).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("prompt-session.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: /Promote to structured/ }).click();
  await expect(
    page.getByRole("heading", { name: "Promote to Structured delivery" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Readiness summary/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    page.getByRole("button", { name: "Promote session" }),
  ).toBeEnabled();
  await page.screenshot({
    path: test.info().outputPath("promotion-context.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page
    .getByRole("button", { name: "Start session from Readiness summary" })
    .click();
  await expect(page.getByLabel("Session title")).toHaveValue(
    "Readiness summary",
  );
  await expect(page.getByText("Accepted idea · revision 1")).toBeVisible();
  await page
    .getByRole("button", { name: "Start session", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Readiness summary" }),
  ).toBeVisible();
  await expect(page.getByText("From accepted idea")).toBeVisible();
  await expect(page.getByText("Revision 1")).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("idea-session.png"),
    fullPage: true,
  });

  const pairing = await page.request.post("/api/environments/pairing-codes", {
    headers: { "X-Requested-With": "workspace" },
  });
  const pairingBody = await pairing.json();
  const paired = await page.request.post("/api/agent-environments/pair", {
    headers: { "X-Requested-With": "workspace" },
    data: {
      code: pairingBody.code,
      environment_id: crypto.randomUUID(),
      label: "Drew Windows",
      platform: "windows",
    },
  });
  const environment = await paired.json();
  await page.request.post("/api/agent-environments/heartbeat", {
    headers: {
      Authorization: `Bearer ${environment.token}`,
      "X-Requested-With": "workspace",
    },
    data: {
      usage_sharing: true,
      session_remaining: 0,
      session_resets_at: new Date(Date.now() + 3_600_000).toISOString(),
      usage_checked_at: new Date().toISOString(),
    },
  });
  await page.getByRole("button", { name: "Improve onboarding" }).click();
  await page.getByLabel("Message target").click();
  await page.getByRole("option", { name: "Drew's Codex" }).click();
  await page.getByLabel("Message or prompt").fill("Start another run.");
  await expect(
    page.getByText("Drew's Codex usage is exhausted.", { exact: false }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await page.screenshot({
    path: test.info().outputPath("usage-exhausted.png"),
    fullPage: true,
  });
  await page.request.post("/api/agent-environments/heartbeat", {
    headers: {
      Authorization: `Bearer ${environment.token}`,
      "X-Requested-With": "workspace",
    },
    data: {
      usage_sharing: true,
      session_remaining: 50,
      session_resets_at: new Date(Date.now() + 3_600_000).toISOString(),
      usage_checked_at: new Date().toISOString(),
    },
  });
  await page.route("**/api/github/connection", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        connected: true,
        repository: { name: "best2135/15th-floor-survivors" },
        mappings: [],
      }),
    });
  });
  await page.getByRole("button", { name: "Open agent workspace" }).click();
  await expect(
    page.getByRole("heading", { name: "Agent workspace" }),
  ).toBeVisible();
  const environmentUrl = page.getByLabel("T3 Code environment URL");
  await environmentUrl.fill("http://example.com");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Use HTTPS, or an HTTP loopback address",
  );
  await environmentUrl.fill("http://127.0.0.1:41235");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(
    page.locator('iframe[title="Local T3 Code agent workspace"]'),
  ).toHaveAttribute("src", "http://localhost:41235");
  const t3Commands: Record<string, unknown>[] = [];
  let firstApprovalResolved = false;
  const t3Thread = () => {
    const starts = t3Commands.filter(
      (command) => command.type === "thread.turn.start",
    ).length;
    const interrupted = t3Commands.some(
      (command) => command.type === "thread.turn.interrupt",
    );
    return {
      id: "thread-1",
      projectId: "project-1",
      title: "Frontend cleanup",
      interactionMode: "default",
      latestTurn:
        starts === 0
          ? null
          : starts === 1
            ? {
                turnId: "turn-2",
                state: firstApprovalResolved ? "completed" : "running",
              }
            : {
                turnId: "turn-3",
                state: interrupted ? "interrupted" : "running",
              },
      checkpoints: firstApprovalResolved
        ? [
            {
              turnId: "turn-2",
              checkpointRef: "refs/t3/checkpoints/thread-1/turn/2",
              status: "ready",
              files: [
                {
                  path: "frontend/src/App.tsx",
                  kind: "modified",
                  additions: 7,
                  deletions: 2,
                },
              ],
            },
          ]
        : [],
      activities:
        starts === 1
          ? [
              ...(firstApprovalResolved
                ? [
                    {
                      id: "activity-approval-resolved",
                      kind: "approval.resolved",
                      payload: { requestId: "approval-request-1" },
                    },
                  ]
                : []),
              {
                id: "activity-approval-requested",
                kind: "approval.requested",
                payload: {
                  requestId: "approval-request-1",
                  requestKind: "command",
                },
              },
            ]
          : [],
    };
  };
  await page.route(
    "http://localhost:41235/.well-known/t3/environment",
    async (route) => {
      await route.fulfill({
        contentType: "application/json",
        headers: { "Access-Control-Allow-Origin": "*" },
        body: JSON.stringify({ environmentId: "environment-1" }),
      });
    },
  );
  await page.route(
    "http://localhost:41235/api/orchestration/snapshot",
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await route.fulfill({
          status: 204,
          headers: {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "authorization",
          },
        });
        return;
      }
      await route.fulfill({
        contentType: "application/json",
        headers: { "Access-Control-Allow-Origin": "*" },
        body: JSON.stringify({
          projects: [
            {
              id: "project-1",
              title: "15th-floor",
              repositoryIdentity: {
                owner: "best2135",
                name: "15th-floor-survivors",
              },
            },
            {
              id: "project-2",
              title: "another-repository",
              repositoryIdentity: {
                owner: "someone-else",
                name: "another-repository",
              },
            },
          ],
          threads: [
            t3Thread(),
            {
              id: "thread-2",
              projectId: "project-2",
              title: "Wrong repository",
              interactionMode: "default",
              latestTurn: null,
              checkpoints: [],
              activities: [],
            },
          ],
        }),
      });
    },
  );
  await page.route(
    "http://localhost:41235/api/orchestration/threads/thread-1",
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await route.fulfill({
          status: 204,
          headers: {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "authorization",
          },
        });
        return;
      }
      await route.fulfill({
        contentType: "application/json",
        headers: { "Access-Control-Allow-Origin": "*" },
        body: JSON.stringify({ snapshotSequence: 42, thread: t3Thread() }),
      });
    },
  );
  await page.route(
    "http://localhost:41235/api/orchestration/dispatch",
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await route.fulfill({
          status: 204,
          headers: {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "authorization,content-type",
          },
        });
        return;
      }
      t3Commands.push(route.request().postDataJSON());
      await route.fulfill({
        contentType: "application/json",
        headers: { "Access-Control-Allow-Origin": "*" },
        body: JSON.stringify({ sequence: 42 }),
      });
    },
  );
  await page.getByLabel("T3 bridge token").fill("local-only-token");
  await page.getByRole("button", { name: "Link T3 API" }).click();
  await expect(
    page.getByText("Showing T3 threads for best2135/15th-floor-survivors."),
  ).toBeVisible();
  await page.getByRole("combobox", { name: "T3 thread" }).click();
  await expect(
    page.getByRole("option", { name: /Wrong repository/ }),
  ).toHaveCount(0);
  await page
    .getByRole("option", { name: "Frontend cleanup · 15th-floor" })
    .click();
  await page.getByRole("button", { name: "Link session" }).click();
  await expect(page.getByText("Session linked")).toBeVisible();
  await expect(
    page.locator('iframe[title="Local T3 Code agent workspace"]'),
  ).toHaveAttribute("src", "http://localhost:41235/environment-1/thread-1");
  const localLinks = await page.evaluate(() =>
    localStorage.getItem("team-workspace:t3-thread-links"),
  );
  expect(localLinks).toContain("thread-1");
  expect(localLinks).not.toContain("local-only-token");
  const runInT3 = page.getByRole("button", {
    name: /Run “Review onboarding and propose the smallest useful improvement/,
  });
  await runInT3.click();
  await expect.poll(() => t3Commands.length).toBe(1);
  expect(t3Commands[0]).toMatchObject({
    type: "thread.turn.start",
    threadId: "thread-1",
    runtimeMode: "approval-required",
    interactionMode: "default",
    message: {
      role: "user",
      text: "Review onboarding and propose the smallest useful improvement.",
      attachments: [],
    },
  });
  await expect(runInT3).toBeHidden();
  const sessions = await page.request.get("/api/collaboration-sessions");
  const sourceSession = (await sessions.json()).find(
    (item: { title: string }) => item.title === "Improve onboarding",
  );
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `/api/collaboration-sessions/${sourceSession.id}`,
        );
        const detail = await response.json();
        return detail.prompt_requests[0].status;
      },
      { timeout: 10_000 },
    )
    .toBe("needs_input");
  await page.getByRole("button", { name: "Improve onboarding" }).click();
  await expect(page.getByText("needs input", { exact: true })).toBeVisible();
  await expect(
    page.getByText(
      "T3 is waiting for command approval in the linked Agent workspace.",
    ),
  ).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("t3-permission-wait.png"),
    fullPage: true,
  });
  firstApprovalResolved = true;
  await page.getByRole("button", { name: "Review in Agent workspace" }).click();
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `/api/collaboration-sessions/${sourceSession.id}`,
        );
        const detail = await response.json();
        return detail.prompt_requests[0].status;
      },
      { timeout: 10_000 },
    )
    .toBe("completed");
  await page.getByRole("button", { name: "Improve onboarding" }).click();
  await expect(
    page.getByText("T3 completed the approved prompt in the linked thread."),
  ).toBeVisible();
  await expect(page.getByText("completed", { exact: true })).toBeVisible();
  await expect(page.getByText("1 changed file")).toBeVisible();
  await expect(page.getByText("frontend/src/App.tsx")).toBeVisible();
  await expect(page.getByText("+7 −2")).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("t3-dispatched-prompt.png"),
    fullPage: true,
  });

  const workspace = await page.request.get("/api/workspace");
  const currentMember = (await workspace.json()).current_member;
  const cancellable = await page.request.post(
    `/api/collaboration-sessions/${sourceSession.id}/prompt-requests`,
    {
      headers: { "X-Requested-With": "workspace" },
      data: {
        request_key: "cancel-linked-t3",
        target_member_id: currentMember.id,
        prompt: "Inspect the cancellation path.",
        permission_mode: "read_only",
      },
    },
  );
  const cancellablePrompt = await cancellable.json();
  await page.request.post(
    `/api/prompt-requests/${cancellablePrompt.id}/approve`,
    { headers: { "X-Requested-With": "workspace" } },
  );
  await page.getByRole("button", { name: "Open agent workspace" }).click();
  await page
    .getByRole("button", { name: /Run “Inspect the cancellation path/ })
    .click();
  await expect.poll(() => t3Commands.length).toBe(2);
  await expect
    .poll(async () => {
      const response = await page.request.get(
        `/api/collaboration-sessions/${sourceSession.id}`,
      );
      const detail = await response.json();
      return detail.prompt_requests.find(
        (prompt: { id: string }) => prompt.id === cancellablePrompt.id,
      ).status;
    })
    .toBe("running");
  await page.getByRole("button", { name: "Improve onboarding" }).click();
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect.poll(() => t3Commands.length).toBe(3);
  expect(t3Commands[2]).toMatchObject({
    type: "thread.turn.interrupt",
    threadId: "thread-1",
    turnId: "turn-3",
  });
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `/api/collaboration-sessions/${sourceSession.id}`,
        );
        const detail = await response.json();
        return detail.prompt_requests.find(
          (prompt: { id: string }) => prompt.id === cancellablePrompt.id,
        ).status;
      },
      { timeout: 10_000 },
    )
    .toBe("interrupted");
  await page.getByRole("button", { name: "Improve onboarding" }).click();
  await expect(page.getByText("interrupted", { exact: true })).toBeVisible();
  await page
    .getByText("Inspect the cancellation path.", { exact: true })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: test.info().outputPath("t3-cancelled-prompt.png"),
    fullPage: true,
  });
});
