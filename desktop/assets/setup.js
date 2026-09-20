const bridge = window.desktopSetup;
const title = document.querySelector("#title");
const message = document.querySelector("#message");
const form = document.querySelector("#workspace-form");
const input = document.querySelector("#workspace-url");
const error = document.querySelector("#error");
const connect = document.querySelector("#connect");
const recoveryActions = document.querySelector("#recovery-actions");
const retry = document.querySelector("#retry");
const changeUrl = document.querySelector("#change-url");
const quit = document.querySelector("#quit");

function showUrlForm() {
  form.hidden = false;
  recoveryActions.hidden = true;
  input.focus();
}

async function initialize() {
  const state = await bridge.getState();
  input.value = state.workspaceUrl;
  message.textContent = state.message;
  if (state.mode === "recovery") {
    title.textContent = "Can't reach your workspace";
    form.hidden = true;
    recoveryActions.hidden = false;
    retry.focus();
  } else {
    showUrlForm();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.textContent = "";
  connect.disabled = true;
  connect.textContent = "Connecting…";
  try {
    const result = await bridge.saveWorkspaceUrl(input.value);
    if (result.ok) {
      return;
    }
    error.textContent = result.message;
  } catch {
    error.textContent = "Desktop setup could not save the workspace URL.";
  } finally {
    connect.disabled = false;
    connect.textContent = "Connect";
  }
  input.focus();
});

retry.addEventListener("click", async () => {
  retry.disabled = true;
  retry.textContent = "Retrying…";
  try {
    await bridge.retry();
  } catch {
    message.textContent = "Retry could not start. Restart the application.";
    retry.disabled = false;
    retry.textContent = "Retry";
  }
});

changeUrl.addEventListener("click", showUrlForm);
quit.addEventListener("click", () => bridge.quit());

initialize().catch(() => {
  error.textContent = "Desktop setup could not load. Restart the application.";
});
