import {
  ArrowLeft,
  ArrowRight,
  Check,
  Globe2,
  Mail,
  PauseCircle,
  PlayCircle,
  Settings2,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import {
  type Config,
  configOf,
  defaultConfig,
  type Mode,
  type Monitor,
  modeTitles,
  type Settings,
  validate,
} from "./model";
import { Busy, Modal } from "./shared";

type Base = { busy: boolean; error: string; close: () => void };
type FormProps = Base & { settings: Settings; monitor?: Monitor; save: (value: Config) => void };
const bounds = {
  interval_s: ["Check interval (s)", 60, 86400],
  grace_s: ["Grace period (s)", 0, 86400],
  timeout_s: ["Timeout (s)", 1, 30],
  retries: ["Retries", 0, 2],
  failures: ["Failures to open", 1, 10],
  recoveries: ["Checks to recover", 1, 10],
} as const;
export function Setup({ monitor, settings, save, busy, error, close }: FormProps) {
  const [form, set] = useState(() => configOf(monitor ?? defaultConfig));
  const [step, next] = useState(1);
  const [problem, report] = useState("");
  const [kind, source] = useState(form.pages_workflow ? "pages" : form.repo ? "github" : "manual");
  const github = kind !== "manual";
  function patch(data: Partial<Config>) {
    set({ ...form, ...data });
    report("");
  }
  const revision = form.mode === "marker" || form.mode === "file";
  const review = () => {
    const c = configOf({ ...form, name: form.name.trim(), url: form.url.trim() });
    return revision && github && !form.repo
      ? "Enter a repository such as owner/name."
      : validate(c, settings.hosts);
  };
  return (
    <Modal title={monitor ? "Edit monitor" : "Add monitor"} close={close} busy={busy}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const p = review();
          if (p) {
            report(p);
            next(1);
            return;
          }
          if (step === 1) {
            next(2);
            return;
          }
          save(configOf({ ...form, name: form.name.trim(), url: form.url.trim() }));
        }}
      >
        <div className="dialog-body">
          <p className="steps">
            <span>Step {step} of 2</span>{" "}
            {step === 1 ? "Choose a site and evidence" : "Configure checks and alerts"}
          </p>
          {step === 1 ? (
            <fieldset disabled={busy}>
              <label>
                Monitor name
                <input
                  required
                  maxLength={60}
                  value={form.name}
                  placeholder="Portfolio"
                  onChange={(e) => patch({ name: e.target.value })}
                />
              </label>
              <label>
                Public URL
                <input
                  type="url"
                  required
                  autoComplete="off"
                  placeholder="https://example.com/project/"
                  value={form.url}
                  onChange={(e) => patch({ url: e.target.value })}
                />
              </label>
              <div className="hint">
                {settings.hosts.length ? (
                  <span>Approved hosts · {settings.hosts.join(", ")}</span>
                ) : (
                  <>
                    In the Pulse window, enter the exact hostname of a site you control and select My
                    sites. Then add your monitor here.
                  </>
                )}
              </div>
              <label>
                Verification method
                <select
                  value={form.mode}
                  onChange={(e) => {
                    patch({ mode: e.target.value as Mode, repo: "", pages_workflow: "", expected: "" });
                    source("manual");
                  }}
                >
                  {Object.entries(modeTitles).map(([key, value]) => (
                    <option value={key} key={key}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>
              <div className="hint">
                {
                  {
                    marker: "Read the pulse-revision meta tag on the target page.",
                    file: "Use the URL of a plain version file. The result only applies to that file.",
                    text: "A text match cannot identify an exact revision.",
                    health: "Measure HTTP reachability only. No build evidence.",
                  }[form.mode]
                }
              </div>
              {revision && (
                <label>
                  Deployment source
                  <select
                    value={kind}
                    onChange={(e) => {
                      source(e.target.value);
                      patch({
                        repo: e.target.value === "manual" ? "" : form.repo,
                        expected: "",
                        pages_workflow: e.target.value === "pages" ? "deploy.yml" : "",
                      });
                    }}
                  >
                    <option value="manual">Manual revision</option>
                    <option value="github">GitHub deployment SHA</option>
                    {form.mode === "marker" && <option value="pages">GitHub Pages build ID</option>}
                  </select>
                </label>
              )}
              {revision && kind === "pages" && (
                <>
                  <label>
                    Workflow filename
                    <input
                      required
                      maxLength={104}
                      value={form.pages_workflow}
                      onChange={(e) => patch({ pages_workflow: e.target.value })}
                    />
                  </label>
                  <p className="hint">
                    For pages-RUN-ATTEMPT markers, with jobs named build and deploy. Requires read
                    access to Actions and Deployments.
                  </p>
                </>
              )}
              {revision && github ? (
                <div className="two">
                  <label>
                    Repository
                    <input
                      required
                      placeholder="owner/project"
                      value={form.repo}
                      onChange={(e) => patch({ repo: e.target.value })}
                    />
                  </label>
                  <label>
                    Environment
                    <input
                      required
                      value={form.environment}
                      onChange={(e) => patch({ environment: e.target.value })}
                    />
                  </label>
                </div>
              ) : (
                form.mode !== "health" && (
                  <label>
                    {form.mode === "text" ? "Expected text" : "Expected revision"}
                    <input
                      required
                      maxLength={form.mode === "text" ? 160 : 64}
                      value={form.expected}
                      placeholder={form.mode === "text" ? "Text included in the HTML" : "b82f614"}
                      onChange={(e) => patch({ expected: e.target.value })}
                    />
                  </label>
                )
              )}
            </fieldset>
          ) : (
            <fieldset disabled={busy}>
              <div className="summary-line">
                <Globe2 />
                <div>
                  <strong>{form.name}</strong>
                  <p>{form.url}</p>
                </div>
              </div>
              <div className="two">
                {(Object.keys(bounds) as (keyof typeof bounds)[]).map((k) => {
                  const [label, min, max] = bounds[k];
                  return (
                    <label key={k}>
                      {label}
                      <input
                        type="number"
                        required
                        min={min}
                        max={max}
                        value={Number.isNaN(form[k]) ? "" : form[k]}
                        onChange={(e) => patch({ [k]: e.currentTarget.valueAsNumber })}
                      />
                    </label>
                  );
                })}
              </div>
              <label className="tick">
                <input
                  type="checkbox"
                  checked={form.public}
                  onChange={(e) => patch({ public: e.target.checked })}
                />
                Show this name, status and incident summaries on the local status page.
              </label>
              <p className="hint">
                <ShieldCheck size={16} />
                Saving enables recurring requests to this approved site unless paused. Only monitor
                sites you have permission to check.
              </p>
            </fieldset>
          )}
          {(problem || error) && (
            <p className="form-error" role="alert">
              {problem || error}
            </p>
          )}
        </div>
        <footer>
          <button type="button" disabled={busy} onClick={() => (step === 1 ? close() : next(1))}>
            {step === 2 && <ArrowLeft />}
            {step === 1 ? "Cancel" : "Back"}
          </button>
          <button key={step} className="primary" type="submit" disabled={busy}>
            {busy && <Busy />}
            {step === 1 ? (
              <>
                Continue <ArrowRight />
              </>
            ) : monitor ? (
              "Save changes"
            ) : (
              "Add monitor"
            )}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
export function Options({
  monitor: m,
  choose,
  ...props
}: Base & {
  monitor: Monitor;
  choose: (action: "edit" | "pause" | "resume" | "audit" | "delete") => void;
}) {
  return (
    <Modal title="Monitor options" {...props}>
      <div className="dialog-body actions">
        <div className="summary-line">
          <Globe2 />
          <div>
            <strong>{m.name}</strong>
            <p>{m.url}</p>
          </div>
        </div>
        {!m.demo && (
          <button disabled={props.busy} type="button" onClick={() => choose("edit")}>
            <Settings2 />
            Edit monitor
          </button>
        )}
        <button
          disabled={props.busy}
          type="button"
          onClick={() => choose(m.paused ? "resume" : "pause")}
        >
          {m.paused ? <PlayCircle /> : <PauseCircle />}
          {m.paused ? "Resume" : "Pause"} checks
        </button>
        {!m.demo && (
          <button disabled={props.busy} type="button" onClick={() => choose("audit")}>
            <ShieldCheck />
            Run site audit
          </button>
        )}
        <button disabled={props.busy} type="button" className="danger" onClick={() => choose("delete")}>
          <Trash2 />
          Delete monitor
        </button>
        {props.error && (
          <p role="alert" className="form-error">
            {props.error}
          </p>
        )}
      </div>
    </Modal>
  );
}
export function Preferences({
  settings,
  save,
  ...props
}: Base & { settings: Settings; save: (value: Pick<Settings, "email" | "retention_days">) => void }) {
  const [email, change] = useState(settings.email);
  const [days, period] = useState(settings.retention_days);
  return (
    <Modal title="Notification settings" {...props}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          save({ email, retention_days: days });
        }}
      >
        <div className="dialog-body">
          <fieldset disabled={props.busy}>
            <div className="summary-line">
              <Mail />
              <p>Incidents always appear in Pulse. Choose how to handle opening and recovery emails.</p>
            </div>
            <label>
              Email delivery
              <select value={email} onChange={(e) => change(e.target.value as Settings["email"])}>
                <option value="off">Off · in-app only</option>
                <option value="capture">Capture locally</option>
                <option value="smtp" disabled={!settings.smtp_ready}>
                  Send via SMTP{!settings.smtp_ready ? " · not configured" : ""}
                </option>
              </select>
            </label>
            <p className="hint">
              {email === "capture"
                ? "Captured email stays on this computer."
                : email === "smtp"
                  ? "This enables real email to your configured recipient."
                  : "No outgoing messages."}
            </p>
            <label>
              Raw history retention (days)
              <input
                type="number"
                required
                min={1}
                max={365}
                value={Number.isNaN(days) ? "" : days}
                onChange={(event) => period(event.currentTarget.valueAsNumber)}
              />
            </label>
            <p className="hint">
              Older observations are removed during cleanup. Export or back up history before shortening
              retention.
            </p>
          </fieldset>
          {props.error && (
            <p role="alert" className="form-error">
              {props.error}
            </p>
          )}
        </div>
        <footer>
          <button type="button" disabled={props.busy} onClick={props.close}>
            Cancel
          </button>
          <button className="primary" disabled={props.busy} type="submit">
            {props.busy ? <Busy /> : <Check />}Save settings
          </button>
        </footer>
      </form>
    </Modal>
  );
}
