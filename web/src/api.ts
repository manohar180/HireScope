import { QueryClient, useQuery, useMutation } from "@tanstack/react-query";
import type { components } from "./schema";
export type Schema = components["schemas"];
export type Job = Schema["Status"];
export type Brief = Schema["MarketBrief"];
export const demoOnly = import.meta.env.MODE === "demo";
const base = demoOnly
  ? "/api/v1"
  : (
      import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1"
    ).replace(/\/$/, "");
export class Failure extends Error {
  constructor(
    message: string,
    readonly status = 0,
  ) {
    super(message);
  }
}
export const cache = new QueryClient({
  defaultOptions: {
    queries: {
      networkMode: "always",
      retry: (n, error) =>
        n < 2 &&
        (!(error instanceof Failure) || !error.status || error.status >= 500),
      staleTime: 1000,
    },
    mutations: { retry: false, networkMode: "always" },
  },
});
let operator = "";
export const live = () => !demoOnly && Boolean(operator);
let session: Promise<string> | undefined;
async function send(path: string, token: string, body?: unknown, key?: string) {
  try {
    const r = await fetch(base + path, {
      method:
        body === undefined ? "GET" : path === "/preferences" ? "PUT" : "POST",
      headers: {
        ...(token && { Authorization: "Bearer " + token }),
        ...(body !== undefined && { "Content-Type": "application/json" }),
        ...(key && { "Idempotency-Key": key }),
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(30000),
      redirect: "error",
    });
    if (!r.ok) {
      const message: Record<number, string> = {
        401: "Session unavailable. Reconnect to your workspace.",
        404: "This research is unavailable in this session. Check your history.",
        409: "This step has changed. Check the latest status before continuing.",
        429: "Too many requests or active searches. Finish pending research or try again later.",
      };
      const info = await r.json().catch(() => null);
      const reasons: Record<string, string> = {
        budget_exhausted:
          "Research allowance exhausted. Check the saved allowances before trying again.",
        provider_configuration:
          "Provider settings are incomplete. Check the backend credentials and model, then restart the service.",
        live_disabled:
          "Live research is disabled. Check operator access and the backend live setting.",
        database_unavailable:
          "Storage is unavailable. Check the database connection and try again.",
      };
      throw new Failure(
        reasons[info?.code] ||
          message[r.status] ||
          (info?.code && typeof info.message === "string" && r.status < 500
            ? info.message
            : "Research service unavailable. Check the server and try again."),
        r.status,
      );
    }
    return r;
  } catch (e) {
    if (e instanceof Failure) throw e;
    throw new Failure(
      "Connection interrupted. Check your connection and try again.",
    );
  }
}
async function identity() {
  if (operator) return operator;
  const saved = sessionStorage.getItem("demo");
  if (saved) return saved;
  return (session ??= send("/demo-session", "", {})
    .then((r) => r.json())
    .then(({ token }: Schema["Token"]) => {
      sessionStorage.setItem("demo", token);
      return token;
    })
    .finally(() => {
      session = undefined;
    }));
}
export async function connect(token: string) {
  if (demoOnly)
    throw new Failure("This workspace uses synthetic examples only.");
  if (token.startsWith("demo_") || !token)
    throw new Failure("Enter an operator credential.");
  await send("/preferences", token);
  cache.clear();
  operator = token;
  sessionStorage.setItem("privateMode", "1");
}
export function disconnect() {
  operator = "";
  cache.clear();
  sessionStorage.removeItem("privateMode");
  window.location.replace("/");
}
export async function api<T>(
  path: string,
  body?: unknown,
  key?: string,
): Promise<T> {
  return (await send(path, await identity(), body, key)).json();
}
export function usePrefs() {
  return useQuery({
    queryKey: ["preferences"],
    queryFn: () => api<Schema["Preferences"]>("/preferences"),
  });
}
export const active = (s: Job) => ["queued", "processing"].includes(s.status);
export function useHistory(offset: number, limit: number) {
  return useQuery({
    queryKey: ["history", offset, limit],
    queryFn: () => api<Job[]>("/research?offset=" + offset + "&limit=" + limit),
    refetchInterval: (q) =>
      q.state.data?.some(active) && !q.state.error ? 2000 : false,
  });
}
export async function download(
  id: string,
  name: string,
  format: "json" | "markdown",
) {
  const file = await (
    await send("/research/" + id + "/export/" + format, await identity())
  ).blob();
  const a = document.createElement("a");
  a.download =
    "HireScope-" +
    name.replace(/[^\w-]+/g, "-") +
    "-" +
    id.slice(0, 8) +
    (format === "json" ? ".json" : ".md");
  a.href = URL.createObjectURL(file);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
type Action = {
  path: string;
  body: Schema["Start"] | Schema["Resume"] | Schema["Revision"];
};
// A lost response may already have committed. Retain only the digest and key across reloads.
const inflight = new Map<string, Promise<Job>>();
async function submit({ path, body }: Action) {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(JSON.stringify([live(), path, body])),
  );
  const slot = "intent-" + Array.from(new Uint8Array(digest)).join("-");
  const prior = inflight.get(slot);
  if (prior) return prior;
  const key = sessionStorage.getItem(slot) || crypto.randomUUID();
  sessionStorage.setItem(slot, key);
  const task = api<Job>(path, body, key)
    .then(async (job) => {
      await cache.cancelQueries({ queryKey: ["job", job.id] });
      cache.setQueryData<Job>(["job", job.id], (old) =>
        old && old.revision > job.revision ? old : job,
      );
      sessionStorage.removeItem(slot);
      return job;
    })
    .finally(() => inflight.delete(slot));
  inflight.set(slot, task);
  return task;
}
export function useAction(done?: (job: Job) => void) {
  return useMutation({
    mutationFn: submit,
    onSuccess: done,
    onSettled: (_, error) => {
      cache.invalidateQueries({ queryKey: ["history"] });
      if (error) cache.invalidateQueries({ queryKey: ["job"] });
    },
  });
}
