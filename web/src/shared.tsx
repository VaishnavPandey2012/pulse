import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleHelp,
  Clock3,
  Copy,
  LoaderCircle,
  Pause,
  WifiOff,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type Moment, time, timezone } from "./model";
export function Brand({ href = "/" }: { href?: string }) {
  return (
    <a className="brand" href={href}>
      <img src="./pulse.svg" alt="" width="32" height="32" />
      Pulse
    </a>
  );
}
export function Busy() {
  return <LoaderCircle size={16} className="spin" aria-hidden="true" />;
}
export function Center({ children }: { children: ReactNode }) {
  return <main className="centered wrap">{children}</main>;
}
export function Offline({ retry, error }: { retry: () => void; error: string }) {
  return (
    <Center>
      <WifiOff size={28} />
      <h1>Can’t reach Pulse</h1>
      <p>{error}</p>
      <button className="primary" onClick={retry} type="button">
        Try again
      </button>
    </Center>
  );
}
export function LocalTime({
  value,
  short = false,
  empty = "—",
}: {
  value: Moment;
  short?: boolean;
  empty?: string;
}) {
  return value ? (
    <time dateTime={value} title={`${time(value)} · ${timezone}`}>
      {time(value, short)}
    </time>
  ) : (
    empty
  );
}
export function CopyButton({ value, label }: { value: string; label: string }) {
  const [state, set] = useState("Copy");
  useEffect(() => {
    if (state === "Copy") return;
    const timer = setTimeout(() => set("Copy"), 2400);
    return () => clearTimeout(timer);
  }, [state]);
  return (
    <button
      type="button"
      className="icon clear copy"
      title={`${state} ${label}`}
      aria-label={`${state} ${label}`}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          set("Copied");
        } catch {
          set("Select and copy");
        }
      }}
    >
      {state === "Copied" ? <Check /> : <Copy />}
      <span aria-live="polite">{state === "Copy" ? "" : state}</span>
    </button>
  );
}
export type Tone = "good" | "warn" | "bad" | "neutral" | "waiting" | "paused";
export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  const Icon = {
    good: CheckCircle2,
    warn: AlertTriangle,
    bad: AlertTriangle,
    neutral: CircleHelp,
    waiting: Clock3,
    paused: Pause,
  }[tone];
  return (
    <span className={`badge ${tone}`}>
      <Icon size={14} aria-hidden="true" />
      {children}
    </span>
  );
}
export function Modal({
  title,
  close,
  children,
  busy = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  busy?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <header>
        <h2 id="dialog-title">{title}</h2>
        <button
          type="button"
          className="icon clear"
          aria-label="Close dialog"
          disabled={busy}
          onClick={close}
        >
          <X />
        </button>
      </header>
      {children}
    </dialog>
  );
}
export function Compare({
  expected,
  observed,
  same = false,
  expectedLabel = "Expected revision",
  observedLabel = "Served revision",
  copy = true,
}: {
  expected: string;
  observed: string | null;
  same?: boolean;
  expectedLabel?: string;
  observedLabel?: string;
  copy?: boolean;
}) {
  return (
    <div className="comparison">
      <div>
        <span>{expectedLabel}</span>
        <div className="hash">
          <code>{expected || "Unknown"}</code>
          {copy && expected && <CopyButton value={expected} label={expectedLabel} />}
        </div>
      </div>
      <ArrowRight className="arrow" size={21} aria-hidden="true" />
      <div>
        <span>{observedLabel}</span>
        <div className={`hash ${same ? "positive" : observed ? "negative" : ""}`}>
          <code>{observed || "Unknown"}</code>
          {copy && observed && <CopyButton value={observed} label={observedLabel} />}
        </div>
      </div>
    </div>
  );
}
