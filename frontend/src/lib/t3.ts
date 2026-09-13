export type T3Project = {
  id: string;
  title: string;
};

export type T3Thread = {
  id: string;
  projectId: string;
  title: string;
};

export type T3Snapshot = {
  projects: T3Project[];
  threads: T3Thread[];
};

export type T3Connection = T3Snapshot & {
  environmentId: string;
};

export type T3ThreadLink = {
  environmentUrl: string;
  environmentId: string;
  threadId: string;
  threadTitle: string;
};

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function namedRecords(value: unknown, project = false) {
  if (!Array.isArray(value))
    throw new Error("T3 returned invalid workspace data.");
  return value.map((item) => {
    if (
      !object(item) ||
      typeof item.id !== "string" ||
      typeof item.title !== "string" ||
      (!project && typeof item.projectId !== "string")
    ) {
      throw new Error("T3 returned invalid workspace data.");
    }
    return project
      ? { id: item.id, title: item.title }
      : { id: item.id, title: item.title, projectId: item.projectId as string };
  });
}

async function json(url: string, token?: string) {
  const response = await fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) throw new Error("T3 rejected this local connection.");
  return response.json() as Promise<unknown>;
}

export async function connectT3(
  environmentUrl: string,
  token: string,
): Promise<T3Connection> {
  const [descriptor, snapshot] = await Promise.all([
    json(`${environmentUrl}/.well-known/t3/environment`),
    json(`${environmentUrl}/api/orchestration/snapshot`, token),
  ]);
  if (
    !object(descriptor) ||
    typeof descriptor.environmentId !== "string" ||
    !object(snapshot)
  ) {
    throw new Error("T3 returned invalid environment data.");
  }
  return {
    environmentId: descriptor.environmentId,
    projects: namedRecords(snapshot.projects, true),
    threads: namedRecords(snapshot.threads) as T3Thread[],
  };
}

export function t3ThreadUrl(link: T3ThreadLink) {
  return `${link.environmentUrl}/${encodeURIComponent(link.environmentId)}/${encodeURIComponent(link.threadId)}`;
}
