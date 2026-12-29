export type Moment = string | null;
export type Mode = "marker" | "text" | "file" | "health";
export interface Check {
  id: number;
  checked_at: string;
  expected: string;
  observed: string | null;
  status: number | null;
  latency_ms: number;
  final_url: string;
  reachability: "up" | "down" | "unknown";
  verdict: "pending" | "verified" | "mismatch" | "unverified" | "unreachable";
  evidence: string;
  action: string;
}
export type Incident = {
  id: number;
  opened_at: string;
  closed_at: Moment;
  reason: string;
  events: { at: string; message: string }[];
};
export interface Config {
  name: string;
  url: string;
  expected: string;
  mode: Mode;
  repo: string;
  pages_workflow: string;
  environment: string;
  interval_s: number;
  grace_s: number;
  timeout_s: number;
  retries: number;
  failures: number;
  recoveries: number;
  public: boolean;
}
export interface Monitor extends Config {
  id: number;
  paused: boolean;
  demo: boolean;
  fixture: string | null;
  created_at: string;
  deployed_at: Moment;
  next_check: Moment;
  last_verified: Moment;
  source_state: "manual" | "success" | "pending" | "failed" | "unknown";
  source_detail: string;
  stale: boolean;
  uptime: number | null;
  gaps: number;
  latest: Check | null;
  checks: Check[];
  incidents: Incident[];
  deployments: { revision: string; at: string; state: string }[];
  audit: Record<string, string> | null;
}
export type Settings = {
  email: "off" | "capture" | "smtp";
  smtp_ready: boolean;
  retention_days: number;
  hosts: string[];
};
export type State = {
  monitors: Monitor[];
  worker: { heartbeat: Moment; stale: boolean; last_check: Moment; next_check: Moment };
  settings: Settings;
  notifications: {
    id: number;
    monitor_id: number;
    at: string;
    kind: "opened" | "resolved";
    state: string;
    attempts: number;
    detail: string;
  }[];
  demo: boolean;
};
export type PublicState = {
  sites: {
    name: string;
    status: string;
    incidents: { opened_at: string; closed_at: Moment; summary: string }[];
  }[];
};
export const defaultConfig: Config = {
  name: "",
  url: "",
  expected: "",
  mode: "marker",
  repo: "",
  pages_workflow: "",
  environment: "github-pages",
  interval_s: 300,
  grace_s: 600,
  timeout_s: 8,
  retries: 1,
  failures: 2,
  recoveries: 2,
  public: false,
};
export const modeTitles: Record<Mode, string> = {
  marker: "HTML marker",
  file: "Version file",
  text: "Expected text",
  health: "HTTP health",
};
export const sourceLabels = {
  manual: "Manual revision",
  success: "Deployment succeeded",
  pending: "Deployment pending",
  failed: "Deployment failed",
  unknown: "Source unavailable",
};
export const labels = {
  pending: "Propagating",
  verified: "Verified",
  mismatch: "Mismatch",
  unverified: "Unverified",
  unreachable: "Unreachable",
} as const;
export function freshness(m: Monitor, workerStale: boolean) {
  if (m.paused) return "Paused";
  if (workerStale || m.stale) return "Unknown";
  if (!m.latest) return "Awaiting check";
  if (
    (m.source_state === "unknown" || m.source_state === "pending" || m.source_state === "failed") &&
    m.latest.verdict === "verified"
  )
    return "Last revision matched";
  if (m.mode === "health" && m.latest.verdict === "verified") return "Reachable";
  if (m.mode === "text")
    return m.latest.verdict === "verified"
      ? "Text found"
      : m.latest.verdict === "mismatch"
        ? "Text missing"
        : labels[m.latest.verdict];
  if (m.mode === "file" && m.latest.verdict === "verified") return "File matched";
  return m.latest.verdict === "mismatch" ? "Revision mismatch" : labels[m.latest.verdict];
}
export function validate(config: Config, hosts: string[]) {
  if (!config.name.trim() || config.name.trim().length > 60)
    return "Enter a name of 1 to 60 characters.";
  try {
    const url = new URL(config.url);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.port ||
      url.username ||
      url.password ||
      /[?#]/.test(config.url)
    )
      return "Use a public HTTP or HTTPS URL without credentials, custom ports, a query or a fragment.";
    if (!hosts.includes(url.hostname))
      return "This host has not been approved. Approve the exact hostname in the Pulse window and choose My sites.";
  } catch {
    return "Enter a complete URL, including https:// or http://.";
  }
  if (config.mode === "health") return "";
  if (config.mode === "text")
    return config.expected.trim() && config.expected.length <= 160
      ? ""
      : "Enter the exact text to find, up to 160 characters.";
  if (
    config.pages_workflow &&
    (config.mode !== "marker" ||
      !config.repo ||
      !/^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}\.ya?ml$/.test(config.pages_workflow))
  )
    return "Use a workflow filename such as deploy.yml for the HTML marker.";
  if (config.repo)
    return /^[\w.-]+\/[\w.-]+$/.test(config.repo) && config.environment.trim()
      ? ""
      : "Enter the repository as owner/name and specify the deployment environment.";
  return /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(config.expected)
    ? ""
    : "Use a 1–64 character revision starting with a letter or number. Dots, dashes and underscores are allowed.";
}
export function configOf(m: Config): Config {
  const c = { ...defaultConfig };
  for (const key of Object.keys(c) as (keyof Config)[]) Object.assign(c, { [key]: m[key] });
  const revision = c.mode === "marker" || c.mode === "file";
  if (!revision) c.repo = "";
  if (!c.repo || c.mode !== "marker") c.pages_workflow = "";
  if (c.mode === "health" || c.repo) c.expected = "";
  return c;
}
export function resolveMonitor(monitors: Monitor[], selected: number | undefined, locked: boolean) {
  const target = monitors.find((monitor) => monitor.id === selected);
  return target ?? (locked ? undefined : monitors[0]);
}
export const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
export function time(d: Moment, short = false) {
  if (!d) return "—";
  return new Date(d).toLocaleString("en-GB", {
    ...(!short && { day: "numeric", month: "short", year: "numeric" }),
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}
export async function request<T>(path: string, data?: object, signal?: AbortSignal) {
  const response = await fetch(`/api/${path}`, {
    cache: "no-store",
    signal,
    ...(data
      ? {
          method: "POST",
          headers: { "X-Pulse": "1", "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {}),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => null);
    throw new Error(
      err?.error || `Pulse returned HTTP ${response.status}. Reload to renew your session.`,
    );
  }
  return (await response.json()) as T;
}
