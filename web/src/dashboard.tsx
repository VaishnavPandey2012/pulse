import {
  Activity,
  ArrowRight,
  Bell,
  CheckCircle2,
  ChevronDown,
  Ellipsis,
  FlaskConical,
  Globe2,
  History,
  LayoutDashboard,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Settings2,
  TriangleAlert,
  WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { request, resolveMonitor, type State, timezone } from "./model";
import {
  Checks,
  type DemoStep,
  GuidedDemo,
  IncidentRow,
  LatestIncident,
  MonitorDetails,
  Timeline,
  Verification,
} from "./monitor";
import { Options, Preferences, Setup } from "./setup";
import { Brand, Busy, Center, LocalTime, Modal, Offline } from "./shared";

const tabs = { Overview: LayoutDashboard, Incidents: History, Notifications: Bell };
type Tab = keyof typeof tabs;
type Dialog = "add" | "edit" | "settings" | "options" | "delete" | "worker" | "switch" | null;
const message = (error: unknown) =>
  error instanceof Error && !(error instanceof TypeError)
    ? error.message
    : "Pulse is offline. Check that the local service is running.";
export default function Dashboard() {
  const [data, update] = useState<State | null>(null);
  const [offline, setOffline] = useState("");
  const [tab, openTab] = useState<Tab>("Overview");
  const [selected, select] = useState<number>();
  const [dialog, show] = useState<Dialog>(null);
  const [busy, working] = useState("");
  const [error, report] = useState("");
  const [toast, say] = useState("");
  const pending = useRef(false);
  const serial = useRef(0);
  const load = useCallback(async () => {
    if (pending.current) return;
    const n = ++serial.current;
    try {
      const result = await request<State>("state", undefined, AbortSignal.timeout(8500));
      if (n === serial.current) {
        update(result);
        setOffline("");
      }
    } catch (e) {
      if (n === serial.current) setOffline(message(e));
    }
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);
    return () => {
      clearInterval(timer);
      ++serial.current;
    };
  }, [load]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => say(""), 4000);
    return () => clearTimeout(timer);
  }, [toast]);
  if (!data)
    return offline ? (
      <Offline error={offline} retry={load} />
    ) : (
      <Center>
        <Busy />
        Loading your monitors…
      </Center>
    );
  const locked = dialog === "options" || dialog === "edit" || dialog === "delete";
  const m = resolveMonitor(data.monitors, selected, locked);
  const worker = data.worker;
  const stale = worker.stale || !!offline;
  const count = data.monitors
    .flatMap((monitor) => monitor.incidents)
    .filter((item) => !item.closed_at).length;
  function change(d: Dialog) {
    // A background refresh can reorder the list while the confirmation is open.
    if (d === "options") select(m?.id);
    report("");
    show(d);
  }
  function focusOn(id?: number) {
    select(id);
    openTab("Overview");
    change(null);
  }
  async function mutate(action: string, path: string, body: object = {}, feedback = "Saved") {
    if (pending.current) return;
    pending.current = true;
    ++serial.current;
    working(action);
    report("");
    say("");
    try {
      const result = await request<State>(path, body, AbortSignal.timeout(95000));
      update(result);
      setOffline("");
      change(null);
      say(feedback);
      if (path === "demo") focusOn(result.monitors.find((item) => item.demo)?.id);
      if (path === "monitors")
        focusOn(result.monitors.find((item) => !data?.monitors.some((old) => old.id === item.id))?.id);
      if (action === "delete") focusOn();
      if (action === "audit")
        requestAnimationFrame(() =>
          document.querySelector(".monitor-details")?.scrollIntoView({ block: "start" }),
        );
    } catch (e) {
      report(message(e));
      if (e instanceof TypeError) setOffline(message(e));
    } finally {
      working("");
      pending.current = false;
    }
  }
  const demo = (step: DemoStep) =>
    mutate(step, "demo", { step }, step === "recover" ? "Demo site recovered" : "Simulation updated");
  const op = (action: "resume" | "pause" | "delete" | "check" | "audit") =>
    m &&
    mutate(
      action,
      `monitors/${m.id}/${action}`,
      action === "delete" ? { confirm: true } : {},
      {
        pause: "Checks paused",
        resume: "Checks resumed",
        delete: "Monitor deleted",
        check: "Check complete",
        audit: "Audit complete",
      }[action],
    );
  const common = { close: () => change(null), error, busy: !!busy };
  return (
    <>
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="site-header">
        <div className="wrap bar">
          <Brand />
          <nav aria-label="Dashboard">
            {(Object.keys(tabs) as Tab[]).map((key) => {
              const Icon = tabs[key];
              return (
                <button
                  type="button"
                  key={key}
                  aria-current={key === tab ? "page" : undefined}
                  onClick={() => openTab(key)}
                >
                  <Icon />
                  {key}
                  {key === "Incidents" && count > 0 ? <span className="count">{count}</span> : null}
                </button>
              );
            })}
          </nav>
          <div className="tools">
            <button
              type="button"
              className={`worker clear ${stale ? "lost" : ""}`}
              onClick={() => change("worker")}
            >
              <span />
              Worker {stale ? "offline" : "online"}
            </button>
            <button
              type="button"
              className="icon clear"
              aria-label="Notification settings"
              title="Notification settings"
              onClick={() => change("settings")}
            >
              <Settings2 />
            </button>
          </div>
        </div>
      </header>
      <main id="content" className="wrap dashboard">
        {stale && (
          <div className="banner" role="alert">
            <WifiOff />
            {offline || "Worker heartbeat is stale."} Current status is unknown.{" "}
            <button type="button" onClick={load}>
              Retry
            </button>
          </div>
        )}
        {error && !dialog && (
          <div className="banner" role="alert">
            <TriangleAlert />
            {error}
            <button type="button" onClick={() => report("")}>
              Dismiss
            </button>
          </div>
        )}
        {tab === "Overview" &&
          (m ? (
            <>
              <div className="page-head">
                <div className="identity">
                  <div className="globe">
                    <Globe2 />
                  </div>
                  <div>
                    <div className="name">
                      <h1>
                        {data.monitors.length > 1 ? (
                          <button
                            type="button"
                            className="clear chooser"
                            onClick={() => change("switch")}
                          >
                            {m.name}
                            <ChevronDown />
                          </button>
                        ) : (
                          m.name
                        )}
                      </h1>
                      {!!m.demo && (
                        <span className="simulated">
                          <FlaskConical />
                          Simulated
                        </span>
                      )}
                    </div>
                    <p>{m.url}</p>
                  </div>
                </div>
                <div className="actions-bar">
                  <button
                    type="button"
                    disabled={!!busy}
                    onClick={() => (m.paused ? op("resume") : op("check"))}
                  >
                    {busy === "check" ? <Busy /> : m.paused ? <Play /> : <RefreshCw />}
                    {m.paused ? "Resume checks" : "Run check"}
                  </button>
                  <button
                    type="button"
                    className="primary"
                    disabled={!!busy}
                    onClick={() => change("add")}
                  >
                    <Plus />
                    Add monitor
                  </button>
                  <button
                    type="button"
                    className="icon"
                    title="Monitor options"
                    aria-label="Monitor options"
                    disabled={!!busy}
                    onClick={() => change("options")}
                  >
                    <Ellipsis />
                  </button>
                </div>
              </div>
              <div className="workspace">
                <Verification m={m} stale={stale} />
                {m.demo ? (
                  <GuidedDemo m={m} play={demo} busy={busy} />
                ) : (
                  <LatestIncident m={m} onOpen={() => openTab("Incidents")} />
                )}
                <div className="stack">
                  <Checks m={m} />
                  <Timeline m={m} />
                </div>
                <aside className="stack">
                  {!!m.demo && <LatestIncident m={m} onOpen={() => openTab("Incidents")} />}
                  <MonitorDetails m={m} audit={() => op("audit")} busy={!!busy} />
                </aside>
              </div>
            </>
          ) : (
            <section className="welcome panel">
              <div className="globe">
                <Activity />
              </div>
              <h1>Did your site update?</h1>
              <p>
                Compare the build you shipped with the page visitors see. Add an approved site or
                explore a local simulation.
              </p>
              <div className="actions-bar">
                <button className="primary" type="button" onClick={() => change("add")}>
                  <Plus />
                  Add monitor
                </button>
                <button type="button" disabled={!!busy} onClick={() => demo("start")}>
                  {busy ? <Busy /> : <FlaskConical />}Try a stale deployment
                </button>
              </div>
            </section>
          ))}
        {tab === "Incidents" && (
          <>
            <div className="page-head">
              <div>
                <h1>Incidents</h1>
                <p>
                  {count} open · Times in {timezone}
                </p>
              </div>
            </div>
            <div className="stack">
              {data.monitors.some((m) => m.incidents.length) ? (
                data.monitors
                  .filter((m) => m.incidents.length)
                  .map((site) => (
                    <section className="panel" key={site.id}>
                      <div className="panel-head">
                        <h2>
                          {site.name}
                          {site.demo ? " · Simulated" : ""}
                        </h2>
                        <button
                          className="clear shortcut"
                          type="button"
                          onClick={() => focusOn(site.id)}
                        >
                          View monitor <ArrowRight />
                        </button>
                      </div>
                      {site.incidents.map((i) => (
                        <IncidentRow key={i.id} incident={i} />
                      ))}
                    </section>
                  ))
              ) : (
                <p className="panel empty">
                  No incidents yet. Opening and recovery events will appear here.
                </p>
              )}
            </div>
          </>
        )}
        {tab === "Notifications" && (
          <>
            <div className="page-head">
              <div>
                <h1>Notifications</h1>
                <p>Delivery history · {timezone}</p>
              </div>
              <button type="button" onClick={() => change("settings")}>
                <Settings2 />
                Notification settings
              </button>
            </div>
            <section className="panel">
              <div className="panel-head">
                <h2>
                  <Bell />
                  Incident alerts
                </h2>
                <span className="small">Email · {data.settings.email}</span>
              </div>
              {data.notifications.length ? (
                data.notifications.map((n) => (
                  <div key={n.id} className="notification">
                    <div>
                      <strong>
                        {data.monitors.find((m) => m.id === n.monitor_id)?.name ?? "Removed monitor"} ·
                        Incident {n.kind}
                      </strong>
                      <p>{n.detail}</p>
                    </div>
                    <div>
                      <b>{n.state}</b> · {n.attempts} attempts
                      <p>
                        <LocalTime value={n.at} />
                      </p>
                    </div>
                  </div>
                ))
              ) : (
                <p className="empty">
                  No delivery attempts yet. Choose local capture to test notifications without sending
                  email.
                </p>
              )}
            </section>
          </>
        )}
        <footer className="site-footer">
          <span>Local workspace · {timezone}</span>
          <div>
            {m && !data.monitors.some((site) => site.demo) && (
              <button
                type="button"
                className="clear shortcut"
                disabled={!!busy}
                onClick={() => demo("start")}
              >
                Try a stale deployment
              </button>
            )}
            <a href="./status">Status page</a>
            <a href="./welcome">About Pulse</a>
          </div>
        </footer>
      </main>
      {dialog === "switch" && (
        <Modal title="Select monitor" close={common.close}>
          <div className="dialog-body actions">
            {data.monitors.map((site) => (
              <button type="button" key={site.id} onClick={() => focusOn(site.id)}>
                {site.paused ? <Pause /> : <Globe2 />}
                {site.name}
                {site.demo ? " · Simulated" : ""}
                {site.id === m?.id && <CheckCircle2 />}
              </button>
            ))}
          </div>
        </Modal>
      )}
      {locked && !m && (
        <Modal title="Monitor removed" close={common.close}>
          <p className="dialog-body">This monitor no longer exists. No changes were made.</p>
        </Modal>
      )}
      {(dialog === "add" || (dialog === "edit" && m)) && (
        <Setup
          {...common}
          settings={data.settings}
          monitor={dialog === "edit" ? m : undefined}
          save={(config) =>
            mutate(
              "save",
              dialog === "edit" ? `monitors/${selected}/edit` : "monitors",
              config,
              "Monitor saved",
            )
          }
        />
      )}
      {dialog === "options" && m && (
        <Options
          monitor={m}
          {...common}
          choose={(choice) => (choice === "edit" || choice === "delete" ? change(choice) : op(choice))}
        />
      )}
      {dialog === "settings" && (
        <Preferences
          {...common}
          settings={data.settings}
          save={(config) => mutate("settings", "settings", config, "Settings saved")}
        />
      )}
      {dialog === "worker" && (
        <Modal title="Worker heartbeat" close={common.close}>
          <div className="dialog-body">
            <p>
              {stale
                ? "Current status is unknown. Restart Pulse to resume monitoring."
                : "The scheduler is running on this computer."}
            </p>
            <dl className="key-values">
              {(
                [
                  ["Last heartbeat", worker.heartbeat],
                  ["Last completed check", worker.last_check],
                  ["Next scheduled check", worker.next_check],
                ] as const
              ).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>
                    <LocalTime value={v} />
                  </dd>
                </div>
              ))}
            </dl>
            <p>Times in {timezone}. Demo checks run on demand.</p>
          </div>
        </Modal>
      )}
      {dialog === "delete" && m && (
        <Modal title="Delete monitor?" close={common.close} busy={!!busy}>
          <div className="dialog-body">
            <p>
              This permanently removes <strong>{m.name}</strong> and its local check and incident
              history.
            </p>
            {error && (
              <p role="alert" className="form-error">
                {error}
              </p>
            )}
          </div>
          <footer>
            <button type="button" disabled={!!busy} onClick={common.close}>
              Cancel
            </button>
            <button
              type="button"
              disabled={!!busy}
              className="danger filled"
              onClick={() => op("delete")}
            >
              Delete monitor
            </button>
          </footer>
        </Modal>
      )}
      <div aria-live="polite" role="status" className={toast ? "toast" : ""}>
        {toast && <CheckCircle2 />}
        {toast}
      </div>
    </>
  );
}
