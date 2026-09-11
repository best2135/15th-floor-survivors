export async function api<T>(
  path: string,
  method = "GET",
  body?: object,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-Requested-With": "workspace",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(
      "Cannot reach your workspace. Check your connection and try again.",
    );
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Check the information entered and try again.",
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
