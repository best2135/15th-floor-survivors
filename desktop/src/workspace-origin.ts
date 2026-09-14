export interface WorkspaceOriginOptions {
  allowLoopbackHttp?: boolean;
}

export function developmentWorkspaceOverride(argv: string[]): string | null {
  const prefix = "--workspace-url=";
  const argument = argv.find((value) => value.startsWith(prefix));
  if (argument === undefined) {
    return null;
  }
  const value = argument.slice(prefix.length);
  return value === "" ? null : value;
}

export function parseWorkspaceOrigin(
  input: string,
  options: WorkspaceOriginOptions = {},
): string {
  let url: URL;
  try {
    url = new URL(input);
  } catch {
    throw invalidWorkspaceOrigin();
  }

  const secure = url.protocol === "https:";
  const developmentLoopback =
    options.allowLoopbackHttp === true &&
    url.protocol === "http:" &&
    ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);

  if (
    (!secure && !developmentLoopback) ||
    url.username !== "" ||
    url.password !== "" ||
    (url.pathname !== "" && url.pathname !== "/") ||
    url.search !== "" ||
    url.hash !== ""
  ) {
    throw invalidWorkspaceOrigin();
  }

  return url.origin;
}

function invalidWorkspaceOrigin(): Error {
  return new Error(
    "Enter the HTTPS origin of your workspace, for example " +
      "https://workspace.example.com.",
  );
}
