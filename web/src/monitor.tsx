import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  ChevronDown,
  CircleCheck,
  Clock3,
  CodeXml,
  FileCheck2,
  FlaskConical,
  Globe2,
  History,
  ListChecks,
  RotateCcw,
  ShieldCheck,
  Timer,
  TriangleAlert,
  Unplug,
  Waypoints,
} from "lucide-react";
import { useState } from "react";
import {
  type Check,
  freshness,
  type Incident,
  labels,
  type Monitor,
  modeTitles,
  sourceLabels,
  time,
  timezone,
} from "./model";
import { Badge, Busy, Compare, LocalTime, type Tone } from "./shared";
export type DemoStep = "start" | "advance" | "recover" | "missing" | "outage" | "reset";
const verdictTone: Record<Check["verdict"], Tone> = {
  pending: "waiting",
  verified: "good",
  mismatch: "warn",
  unreachable: "bad",
  unverified: "neutral",
};
export function Verification({ m, stale }: { m: Monitor; stale: boolean }) {
  const c = m.latest;
  const historic = stale || m.stale || m.paused;
  const tone = m.paused ? "paused" : historic || !c ? "neutral" : verdictTone[c.verdict];
  const detail = historic
    ? m.paused
      ? "Resume checks to see current results."
      : "Monitoring has a gap. The last observation may be out of date."
    : c?.action;
  const isMarker = m.mode === "marker" || m.mode === "file";
  const Source =
    m.source_state === "success" ? BadgeCheck : m.source_state === "failed" ? AlertTriangle : Waypoints;
  return (
    <section className="panel verification">
      <div className="panel-head">
        <h2>
          <Activity />
          Deployment check
        </h2>
        <span className={`source ${m.source_state === "success" ? "positive" : ""}`}>
          <Source />
          {m.mode === "health"
            ? "HTTP only"
            : m.mode === "text"
              ? "Text assertion"
              : sourceLabels[m.source_state]}
        </span>
      </div>
      <div className="verify-inner">
        <Badge tone={tone}>{freshness(m, stale)}</Badge>
        {isMarker ? (
          <Compare
            expected={m.expected}
            observed={c?.observed ?? null}
            same={c?.verdict === "verified"}
            observedLabel={m.mode === "file" ? "File revision" : "Served revision"}
          />
        ) : (
          <h3 className="assertion">
            {m.mode === "text" ? (
              <>
                Look for <code>{m.expected}</code>
              </>
            ) : (
              "HTTP reachability only"
            )}
          </h3>
        )}
        {m.repo && (
          <p className="source-detail">
            {m.repo} · {m.environment} · {m.source_detail}
          </p>
        )}
        <div className={`advice ${tone}`}>
          {tone === "good" ? (
            <CircleCheck />
          ) : tone === "warn" || tone === "bad" ? (
            <TriangleAlert />
          ) : (
            <Clock3 />
          )}
          <span>{detail || "Waiting for the first check."}</span>
        </div>
      </div>
      <dl className="numbers">
        <div>
          <dt>
            <Globe2 />
            Reachability
          </dt>
          <dd
            className={
              historic
                ? ""
                : c?.reachability === "up"
                  ? "positive"
                  : c?.reachability === "down"
                    ? "error-text"
                    : ""
            }
          >
            {historic || !c || c.reachability === "unknown" ? (
              "Unknown"
            ) : (
              <>
                {c.status ? `HTTP ${c.status}` : "No response"}
                <span>{c.reachability === "up" ? " · Up" : " · Down"}</span>
              </>
            )}
          </dd>
        </div>
        <div>
          <dt>
            <Timer />
            Last latency
          </dt>
          <dd>{c ? `${c.latency_ms} ms` : "—"}</dd>
        </div>
        <div>
          <dt>
            <BadgeCheck />
            Last verified
          </dt>
          <dd>
            <LocalTime value={m.last_verified} empty="Never" />
          </dd>
        </div>
      </dl>
    </section>
  );
}
export function GuidedDemo({
  m,
  busy,
  play,
}: {
  m: Monitor;
  busy: string;
  play: (step: DemoStep) => void;
}) {
  const c = m.latest;
  const recovered = c?.verdict === "verified" && !m.incidents.some((i) => !i.closed_at);
  const pending = c?.verdict === "pending";
  const issue =
    c?.verdict === "unreachable"
      ? "The fixture returned an HTTP error."
      : c?.verdict === "unverified"
        ? "The build marker is missing."
        : c?.verdict === "verified"
          ? "A match was recorded. Confirm recovery."
          : "The page is reachable but serves an older revision.";
  const action: DemoStep = pending ? "advance" : recovered ? "reset" : "recover";
  return (
    <section className="guide">
      <div className="guide-top">
        <span>
          <FlaskConical />
          Guided demo
        </span>
        <button
          disabled={!!busy}
          type="button"
          onClick={() => play("reset")}
          aria-label="Restart demo"
          title="Restart demo"
          className="icon"
        >
          <RotateCcw />
        </button>
      </div>
      <div className="guide-mid">
        <h2>
          {pending
            ? "Allow for propagation"
            : recovered
              ? "Recovery verified"
              : c?.verdict === "unreachable"
                ? "Site unavailable"
                : c?.verdict === "unverified"
                  ? "No revision to verify"
                  : "Stale deployment"}
        </h2>
        <p>
          {pending
            ? "A new build succeeded. Skip the grace period and check the page twice."
            : recovered
              ? "Two matching checks closed the incident. See the full timeline in Incidents."
              : `${issue} Serve the expected build and run two checks.`}
        </p>
        <fieldset className="guide-track" aria-label="Demo progress">
          {["Deploy", "Detect", "Recover"].map((v, i) => (
            <span className={i <= (pending ? 0 : recovered ? 2 : 1) ? "active" : ""} key={v}>
              {v}
            </span>
          ))}
        </fieldset>
      </div>
      <button
        disabled={!!busy || m.paused}
        type="button"
        className="demo-cta"
        onClick={() => play(action)}
      >
        {busy === action ? <Busy /> : null}
        {m.paused
          ? "Resume checks to continue"
          : pending
            ? "Skip grace period"
            : recovered
              ? "Try again"
              : "Recover demo site"}
        <ArrowRight />
      </button>
      <div className="demo-controls">
        <button type="button" disabled={!!busy || m.paused} onClick={() => play("missing")}>
          <CodeXml />
          Missing marker
        </button>
        <button type="button" disabled={!!busy || m.paused} onClick={() => play("outage")}>
          <Unplug />
          Outage
        </button>
      </div>
    </section>
  );
}
export function Checks({ m }: { m: Monitor }) {
  const [all, show] = useState(false);
  return (
    <section className="panel history">
      <div className="panel-head">
        <h2>
          <ListChecks />
          Recent checks
        </h2>
        <span className="small">{timezone}</span>
      </div>
      {m.checks.length ? (
        <div className="checks">
          <div className="check-head">
            <span>Checked</span>
            <span>HTTP</span>
            <span>Observed</span>
            <span>Latency</span>
            <span>Result</span>
            <span />
          </div>
          {m.checks.slice(0, all ? undefined : 5).map((c) => (
            <details key={c.id}>
              <summary>
                <span>
                  <LocalTime value={c.checked_at} short />
                </span>
                <span>{c.status ?? "—"}</span>
                <code>{c.observed || "—"}</code>
                <span>{c.latency_ms} ms</span>
                <Badge tone={verdictTone[c.verdict]}>{labels[c.verdict]}</Badge>
                <ChevronDown />
              </summary>
              <div className="evidence">
                <strong>
                  {time(c.checked_at)} · {timezone}
                </strong>
                <p>{c.final_url}</p>
                <p>
                  Expected <code>{c.expected || "—"}</code> · Observed <code>{c.observed || "—"}</code>
                </p>
                <p>
                  {c.evidence} {c.action}
                </p>
              </div>
            </details>
          ))}
          {m.checks.length > 5 && (
            <button type="button" className="clear expand" onClick={() => show(!all)}>
              {all ? "Show fewer checks" : `Show all ${m.checks.length} checks`}
            </button>
          )}
        </div>
      ) : (
        <p className="empty">No checks recorded yet.</p>
      )}
      <div className="uptime">
        <span>
          Sampled uptime <b>{m.uptime === null ? "Unknown" : `${m.uptime.toFixed(2)}%`}</b>
        </span>
        <span>
          Missing checks <b>{m.gaps}</b>
        </span>
      </div>
    </section>
  );
}
export function IncidentRow({ incident: i }: { incident: Incident }) {
  return (
    <details className="incident-row">
      <summary>
        <div>
          <div className="row-title">
            <Badge tone={i.closed_at ? "good" : "warn"}>{i.closed_at ? "Resolved" : "Open"}</Badge>
            <span>#{i.id}</span>
          </div>
          <strong>{i.reason}</strong>
          <p>
            <LocalTime value={i.opened_at} />
            {i.closed_at && (
              <>
                {" "}
                → <LocalTime value={i.closed_at} />
              </>
            )}
          </p>
        </div>
        <ChevronDown />
      </summary>
      <ol className="events">
        {i.events.map((e) => (
          <li key={e.at + e.message}>
            <span>
              <LocalTime value={e.at} />
            </span>
            {e.message}
          </li>
        ))}
      </ol>
    </details>
  );
}
export function LatestIncident({ m, onOpen }: { m: Monitor; onOpen: () => void }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>
          <History />
          Latest incident
        </h2>
        <button type="button" className="clear shortcut" onClick={onOpen}>
          View all <ArrowUpRight />
        </button>
      </div>
      {m.incidents[0] ? (
        <IncidentRow incident={m.incidents[0]} />
      ) : (
        <p className="empty">No incidents recorded.</p>
      )}
    </section>
  );
}
export function MonitorDetails({ m, audit, busy }: { m: Monitor; audit: () => void; busy: boolean }) {
  return (
    <section className="panel monitor-details">
      <div className="panel-head">
        <h2>
          <FileCheck2 />
          Monitor details
        </h2>
      </div>
      <dl className="key-values">
        <div>
          <dt>Evidence</dt>
          <dd>{modeTitles[m.mode]}</dd>
        </div>
        <div>
          <dt>Last check</dt>
          <dd>
            <LocalTime value={m.latest?.checked_at ?? null} />
          </dd>
        </div>
        <div>
          <dt>Next check</dt>
          <dd>
            {m.paused ? (
              "Paused"
            ) : m.demo ? (
              "On demand"
            ) : (
              <LocalTime value={m.next_check} empty="Unscheduled" />
            )}
          </dd>
        </div>
        <div>
          <dt>Grace period</dt>
          <dd>{m.grace_s} s</dd>
        </div>
        <div>
          <dt>Incident policy</dt>
          <dd>
            {m.failures} failures · {m.recoveries} successes
          </dd>
        </div>
      </dl>
      {m.latest && <p className="footnote">{m.latest.evidence}</p>}
      {!m.demo && (
        <button type="button" className="audit-button" disabled={busy} onClick={audit}>
          <ShieldCheck />
          Run site audit
        </button>
      )}
      {m.audit && (
        <dl className="key-values">
          {Object.entries(m.audit).map(([k, v]) => (
            <div key={k}>
              <dt>{k.replaceAll("_", " ")}</dt>
              <dd>{String(v)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
export function Timeline({ m }: { m: Monitor }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>
          <Waypoints />
          Deployment timeline
        </h2>
      </div>
      {m.deployments.length ? (
        <ol className="events">
          {m.deployments.map((d) => (
            <li key={d.at + d.revision + d.state}>
              <span>
                <LocalTime value={d.at} /> · {timezone}
              </span>
              <code>{d.revision || "Unknown revision"}</code> · {d.state}
            </li>
          ))}
        </ol>
      ) : (
        <p className="empty">No deployments recorded.</p>
      )}
    </section>
  );
}
