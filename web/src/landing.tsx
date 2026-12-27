import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CirclePlay,
  Download,
  Minus,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import "./launch.css";

const only = import.meta.env.VITE_LANDING_ONLY === "1";
const download =
  "https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe";
const menu = [
  ["overview", "Overview"],
  ["highlights", "Highlights"],
  ["explore", "Explore"],
  ["demo", "Demo"],
  ["faq", "FAQ"],
];
const steps = [
  {
    label: "Propagating",
    title: "Deployment succeeded",
    note: "GitHub reports a successful deployment. The page still serves the old revision. Give it ten minutes to update.",
    button: "Skip grace period",
  },
  {
    label: "Incident open",
    title: "The site is still stale",
    note: "Two checks after the grace period found the old revision. Pulse opens one incident. Check the artifact, URL and cache.",
    button: "Serve the new revision",
  },
  {
    label: "Resolved",
    title: "Recovery verified",
    note: "Two checks found the new revision on the page. Pulse closed the same incident and kept its history.",
    button: "Restart demo",
  },
];
const faq = [
  [
    "What does a verified check prove?",
    "A marker in the served HTML identifies the revision that page declares. A matching version file proves only that file changed. A text match alone cannot identify a revision.",
  ],
  [
    "How do I connect GitHub Pages?",
    "Stamp the final HTML after your build. Approve the exact public hostname in Pulse and enter a revision or choose the repository and Pages environment. GitHub access is read-only.",
  ],
  [
    "Where does my data go?",
    "Pulse saves checks and history in local SQLite. Only approved sites and configured sources are contacted. Email is optional. The simulation on this page sends no monitoring requests.",
  ],
  [
    "Does it keep checking when my computer sleeps?",
    "No. Checks need the local worker. The dashboard marks a late worker unknown and records gaps. This launch page does not run a worker.",
  ],
  [
    "Can Pulse see every visitor’s cache?",
    "No. Each probe samples one network path at a point in time. Browser caches, other CDN regions and JavaScript-rendered changes can differ.",
  ],
];

function useMotion() {
  useEffect(() => {
    const root = document.documentElement;
    const items = document.querySelectorAll<HTMLElement>(".reveal");
    const observer = new IntersectionObserver(
      (entries) => {
        for (const item of entries)
          if (item.isIntersecting) {
            item.target.classList.add("arrived");
            observer.unobserve(item.target);
          }
      },
      { rootMargin: "0px 0px -5% 0px" },
    );
    for (const el of items) observer.observe(el);
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const stage = document.querySelector<HTMLElement>(".tour-stage");
    let frame = 0;
    const paint = () => {
      frame = 0;
      if (!stage) return;
      const top = stage.getBoundingClientRect().top;
      const fraction = media.matches
        ? 1
        : Math.min(1, Math.max(0, (innerHeight - top) / (innerHeight * 0.74)));
      stage.style.setProperty("--entry", String(fraction));
    };
    const queue = () => {
      if (!frame) frame = requestAnimationFrame(paint);
    };
    root.classList.add("motion-ready");
    paint();
    window.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    media.addEventListener("change", paint);
    return () => {
      observer.disconnect();
      root.classList.remove("motion-ready");
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", queue);
      window.removeEventListener("resize", queue);
      media.removeEventListener("change", paint);
    };
  }, []);
}

function Header() {
  const [open, setOpen] = useState(false);
  const [current, choose] = useState("overview");
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const select = () => {
      const active = menu.filter(
        ([id]) =>
          (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) < innerHeight * 0.42,
      );
      choose(active.at(-1)?.[0] ?? "overview");
    };
    const closeOnEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        toggle.current?.focus();
      }
    };
    const closeOnLink = (e: MouseEvent) => {
      if (e.target instanceof Element && e.target.closest(".product-nav a")) setOpen(false);
    };
    select();
    window.addEventListener("scroll", select, { passive: true });
    if (open) {
      window.addEventListener("keydown", closeOnEscape);
      window.addEventListener("click", closeOnLink);
    }
    return () => {
      window.removeEventListener("scroll", select);
      window.removeEventListener("keydown", closeOnEscape);
      window.removeEventListener("click", closeOnLink);
    };
  }, [open]);
  return (
    <header className="product-nav">
      <div className="launch-wrap product-nav-inner">
        <a href="#intro" className="product-lockup">
          <strong>Pulse</strong>
          <span>Deployment verification</span>
        </a>
        <button
          type="button"
          className="nav-drawer"
          aria-label="Sections"
          ref={toggle}
          aria-expanded={open}
          aria-controls="page-sections"
          onClick={() => setOpen(!open)}
        >
          <ChevronDown />
        </button>
        <nav id="page-sections" className={open ? "is-open" : ""} aria-label="On this page">
          {menu.map(([key, name]) => (
            <a href={`#${key}`} aria-current={current === key ? "location" : undefined} key={key}>
              {name}
            </a>
          ))}
        </nav>
        <a className="launch-cta nav-cta" href="#setup">
          Download
        </a>
      </div>
    </header>
  );
}

// Perspective projection of a 1216 × 720 browser capture onto the photographed display.
function projection() {
  const [x0, y0, x1, y1, x2, y2, x3, y3] = [359, 111, 1439, 88, 1423, 743, 342, 726];
  const ax = x1 - x2,
    bx = x3 - x2,
    cx = x0 - x1 + x2 - x3;
  const ay = y1 - y2,
    by = y3 - y2,
    cy = y0 - y1 + y2 - y3;
  const g = (cx * by - bx * cy) / (ax * by - bx * ay);
  const h = (ax * cy - cx * ay) / (ax * by - bx * ay);
  return (
    "matrix3d(" +
    [
      (x1 - x0 + g * x1) / 1216,
      (y1 - y0 + g * y1) / 1216,
      0,
      g / 1216,
      (x3 - x0 + h * x3) / 720,
      (y3 - y0 + h * y3) / 720,
      0,
      h / 720,
      0,
      0,
      1,
      0,
      x0,
      y0,
      0,
      1,
    ].join(",") +
    ")"
  );
}

function HeroImage() {
  const holder = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const item = holder.current;
    if (!item) return;
    const fit = () =>
      item.style.setProperty("--ratio", String(item.getBoundingClientRect().width / 1536));
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(item);
    return () => observer.disconnect();
  }, []);
  return (
    <div ref={holder} className="device-photo">
      <div className="device-art">
        <img
          className="hardware"
          src="./media/macbook.webp"
          width={1536}
          height={1024}
          fetchPriority="high"
          alt=""
        />
        <img
          className="device-screen"
          style={{ transform: projection() }}
          src="./media/dashboard-night.png"
          fetchPriority="high"
          width={1216}
          height={720}
          alt="Pulse on a space black MacBook Pro. A simulated GitHub Pages deployment succeeded but still serves the old revision."
        />
      </div>
    </div>
  );
}

const highlights = [
  ["HTTP 200 can hide a stale page.", "Read the revision in the HTML visitors receive."],
  ["Give the build time to arrive.", "Allow for propagation before a mismatch becomes an incident."],
  ["One incident, from start to fix.", "Keep a timeline of every failed check and the recovery."],
];
function Visuals({ index }: { index: number }) {
  if (index === 0)
    return (
      <div className="metal-art" aria-hidden="true">
        <div className="metal-code">200</div>
        <div className="status-glass">
          <CircleAlert /> Revision mismatch
        </div>
      </div>
    );
  if (index === 1)
    return (
      <div className="dial-art" aria-hidden="true">
        <svg viewBox="0 0 560 560" fill="none" role="presentation">
          <circle cx="280" cy="280" r="251" stroke="#233e5e" strokeWidth="1" />
          {Array.from({ length: 120 }, (_, n) => (
            <path
              key={String(n * 3)}
              transform={`rotate(${n * 3} 280 280)`}
              d={n % 5 === 0 ? "M280 42V72" : "M280 42V55"}
              stroke={n < 94 ? "#9ad0ff" : "#324052"}
              strokeWidth={n % 5 === 0 ? "3.5" : "1.8"}
            />
          ))}
          <circle cx="280" cy="280" r="188" stroke="#1d354f" strokeWidth="2" />
          <circle
            cx="280"
            cy="280"
            r="188"
            stroke="#77b9ff"
            strokeWidth="3"
            strokeDasharray="920 1182"
            transform="rotate(-90 280 280)"
          />
        </svg>
        <div>
          10:00<span>Default grace period</span>
        </div>
      </div>
    );
  return (
    <div className="history-art" aria-hidden="true">
      <div className="history-alert">
        <CircleAlert />
        <div>
          <b>Mismatch detected</b>
          <span>Expected b82f614 · Served a17c093</span>
        </div>
      </div>
      <div className="history-alert">
        <CheckCircle2 />
        <div>
          <b>Revision restored</b>
          <span>Two matches · Incident resolved</span>
        </div>
      </div>
    </div>
  );
}

function Highlights({ film }: { film: () => void }) {
  const [active, show] = useState(0);
  const [running, play] = useState(
    () => !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [visible, track] = useState(false);
  const [hold, setHold] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const touch = useRef(0);
  const moving = running && visible && !hold;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(([entry]) => track(entry.isIntersecting), { threshold: 0.35 });
    obs.observe(el);
    return () => obs.disconnect();
  }, []);
  useEffect(() => {
    if (!moving) return;
    const timer = setTimeout(() => {
      if (active === highlights.length - 1) {
        play(false);
        return;
      }
      show(active + 1);
    }, 7500);
    return () => clearTimeout(timer);
  }, [active, moving]);
  const select = (n: number) => {
    play(false);
    show(Math.max(0, Math.min(highlights.length - 1, n)));
  };
  return (
    <section className="highlights" id="highlights" aria-labelledby="high-title">
      <div className="launch-wrap launch-heading reveal">
        <h2 id="high-title">Get the highlights.</h2>
        <button
          type="button"
          className="film-btn"
          onClick={() => {
            play(false);
            film();
          }}
        >
          Watch the walkthrough <CirclePlay />
        </button>
      </div>
      <div
        className="gallery"
        ref={ref}
        onTouchStart={(e) => {
          touch.current = e.touches[0].clientX;
          setHold(true);
        }}
        onTouchEnd={(e) => {
          const diff = touch.current - e.changedTouches[0].clientX;
          if (Math.abs(diff) > 42) select(active + Math.sign(diff));
          setHold(false);
        }}
        onTouchCancel={() => setHold(false)}
      >
        <div className="launch-wrap gallery-stage">
          <div
            className="gallery-strip"
            style={{ transform: `translate3d(calc(${-100 * active}% - var(--gap) * ${active}),0,0)` }}
          >
            {highlights.map(([title, desc], index) => (
              <article
                className={`highlight-scene scene-${index} ${active === index ? "in-focus" : ""}`}
                key={title}
                aria-hidden={active !== index}
              >
                <div className="highlight-caption">
                  <h3>{title}</h3>
                  <p>{desc}</p>
                </div>
                <Visuals index={index} />
              </article>
            ))}
          </div>
        </div>
      </div>
      <div className="launch-wrap gallery-controls">
        <div className="page-dots">
          {highlights.map(([title], n) => (
            <button
              type="button"
              aria-label={title}
              aria-pressed={n === active}
              key={title}
              onClick={() => select(n)}
            >
              <span>{n === active && moving ? <i /> : null}</span>
            </button>
          ))}
        </div>
        <button
          className="round"
          type="button"
          aria-label={running ? "Pause highlights" : "Play highlights"}
          onClick={() => {
            if (!running && active === highlights.length - 1) show(0);
            play(!running);
          }}
        >
          {running ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
        </button>
        <div className="gallery-jump">
          <button
            className="round"
            type="button"
            disabled={active === 0}
            onClick={() => select(active - 1)}
            aria-label="Previous highlight"
          >
            <ChevronLeft />
          </button>
          <button
            className="round"
            type="button"
            disabled={active === highlights.length - 1}
            onClick={() => select(active + 1)}
            aria-label="Next highlight"
          >
            <ChevronRight />
          </button>
        </div>
      </div>
    </section>
  );
}

const tour = [
  {
    name: "Deployments",
    body: "Start with a manual revision or the latest successful deployment in your GitHub environment.",
    x: 6.8,
    y: 55.5,
    scale: 1.75,
  },
  {
    name: "Live revision",
    body: "Read the marker in the served HTML. A missing or malformed marker stays unverified.",
    x: 6.6,
    y: 12,
    scale: 1.74,
  },
  {
    name: "Reachability",
    body: "See status, latency and the last verified time independently of the revision.",
    x: 6.6,
    y: 26.5,
    scale: 1.74,
  },
  {
    name: "Check history",
    body: "Inspect repeated observations. A missed sample is a gap, never proof of uptime.",
    x: 6.6,
    y: 44,
    scale: 1.74,
  },
  {
    name: "Incidents",
    body: "Two consecutive failures open a single incident. Two matches resolve it by default.",
    x: 60.6,
    y: 43,
    scale: 2.7,
  },
  {
    name: "Monitoring",
    body: "See when the last check completed and when the next one is due. A late heartbeat means the status is unknown.",
    x: 60.6,
    y: 64,
    scale: 2.7,
  },
];
function Explorer() {
  const [detail, pick] = useState<number | null>(null);
  const chosen = detail === null ? null : tour[detail];
  return (
    <section className="explorer" id="explore" aria-labelledby="tour-title">
      <div className="launch-wrap reveal">
        <h2 id="tour-title">Take a closer look.</h2>
      </div>
      <div className="tour-stage">
        <div className="tour-controls">
          {tour.map((item, n) => (
            <div className={detail === n ? "tour-item active" : "tour-item"} key={item.name}>
              <button
                type="button"
                aria-expanded={detail === n}
                aria-controls={`tour-${n}`}
                onClick={() => pick(detail === n ? null : n)}
              >
                <span>{detail === n ? <Minus /> : <Plus />}</span>
                {item.name}
              </button>
              <div id={`tour-${n}`} className="tour-body" aria-hidden={detail !== n}>
                <div>
                  <p>{item.body}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
        <figure className="tour-device">
          <img
            className="hardware"
            src="./media/macbook-front.webp"
            alt=""
            loading="lazy"
            width="1536"
            height="1024"
          />
          <div className="tour-screen">
            <img
              src="./media/dashboard-full.png"
              alt="The Pulse dashboard in dark mode, showing a simulated stale deployment"
              loading="lazy"
              style={{
                transform: chosen
                  ? `scale(${chosen.scale}) translate(${-chosen.x}%, ${-chosen.y}%)`
                  : "scale(1) translate(0%, 0%)",
              }}
            />
          </div>
        </figure>
      </div>
    </section>
  );
}

function Demo() {
  const [step, change] = useState(0);
  const stage = steps[step];
  return (
    <section className="live-demo" id="demo">
      <div className="launch-wrap">
        <div className="launch-heading reveal">
          <h2>Try a stale deployment.</h2>
          <span className="sim-label">Simulation</span>
        </div>
        <div className={`revision-demo phase-${step}`}>
          <div className="demo-reading">
            <div className="demo-reading-top">
              <span>
                <CheckCircle2 />
                HTTP 200
              </span>
              <span>{stage.label}</span>
            </div>
            <div className="demo-pair">
              <div>
                <span>Expected revision</span>
                <code>b82f614</code>
              </div>
              <Activity className="demo-wave" strokeWidth={1.4} />
              <div>
                <span>Served revision</span>
                <code key={step}>{step === 2 ? "b82f614" : "a17c093"}</code>
              </div>
            </div>
          </div>
          <div className="demo-narrative">
            <div aria-live="polite" aria-atomic="true" key={stage.title}>
              <h3>{stage.title}</h3>
              <p>{stage.note}</p>
            </div>
            <button
              type="button"
              className="launch-cta"
              onClick={() => change((step + 1) % steps.length)}
            >
              {step === 2 && <RotateCcw />}
              {stage.button}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

function Setup() {
  return (
    <section className="setup" id="setup">
      <div className="launch-wrap reveal">
        <Activity className="end-mark" strokeWidth={1.55} />
        <h2>Pulse for Windows.</h2>
        <p>
          Open the downloaded file to run Pulse on your PC. The dashboard opens in your browser with an
          offline demo. Choose My sites in the Pulse window to monitor your own site.
        </p>
        <a href={download} className="launch-cta exe-link">
          <Download size={19} aria-hidden="true" /> Download for Windows
        </a>
        <p className="small-note">Windows x64 · v0.1.0-rc.1 · Portable EXE</p>
        <p className="small-note">
          This preview is unsigned. Windows may show a warning.{" "}
          <a href="https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.1.0-rc.1">
            Release notes and SHA-256
          </a>
        </p>
        {!only && (
          <a className="launch-cta" href="./?theme=dark">
            Open local dashboard
          </a>
        )}
      </div>
    </section>
  );
}

function Intro({ covered }: { covered: boolean }) {
  const video = useRef<HTMLVideoElement>(null);
  const stage = useRef<HTMLElement>(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  const [ended, setEnded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [requested, request] = useState(false);
  const [auto, setAuto] = useState(
    () =>
      (!location.hash || location.hash === "#intro") &&
      !matchMedia("(prefers-reduced-motion: reduce)").matches &&
      !(navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData,
  );
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);
  const active = visible && !covered && !paused && !ended && !failed && (auto || requested);

  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const preference = matchMedia("(prefers-reduced-motion: reduce)");
    const reduce = () => {
      if (preference.matches) {
        setAuto(false);
        setPaused(true);
      }
    };
    let onScreen = false;
    const visibility = () => setVisible(onScreen && !document.hidden);
    const observer = new IntersectionObserver(
      ([entry]) => {
        onScreen = entry.intersectionRatio >= 0.6;
        visibility();
      },
      { threshold: [0, 0.6] },
    );
    observer.observe(el);
    document.addEventListener("visibilitychange", visibility);
    preference.addEventListener("change", reduce);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", visibility);
      preference.removeEventListener("change", reduce);
    };
  }, []);

  useEffect(() => {
    const movie = video.current;
    if (!movie) return;
    if (!active) {
      movie.pause();
      return;
    }
    let stale = false;
    if (!movie.hasAttribute("src")) movie.src = "./media/pulse-intro.mp4";
    movie.play().catch(() => {
      if (!stale) setPaused(true);
    });
    return () => {
      stale = true;
    };
  }, [active]);

  const toggle = () => {
    const movie = video.current;
    if (!movie) return;
    if (playing) {
      setPaused(true);
      return;
    }
    if (failed) movie.load();
    if (ended) movie.currentTime = 0;
    setFailed(false);
    setEnded(false);
    setPaused(false);
    request(true);
    if (!movie.hasAttribute("src")) movie.src = "./media/pulse-intro.mp4";
    void movie.play().catch(() => setPaused(true));
  };

  return (
    <section id="intro" className="pulse-intro" aria-label="Pulse launch film" ref={stage}>
      <div className="intro-mobile-title" aria-hidden="true">
        Know what
        <br />
        <em>went live.</em>
      </div>
      <video
        className="intro-picture"
        ref={video}
        poster="./media/pulse-launch.jpg"
        muted={muted}
        playsInline
        preload="none"
        aria-label="Meet Pulse for GitHub Pages, 28 seconds"
        onPlaying={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onError={() => {
          setPlaying(false);
          setFailed(true);
        }}
        onTimeUpdate={(e) => {
          const v = e.currentTarget;
          if (v.duration)
            stage.current?.style.setProperty("--played", String(v.currentTime / v.duration));
        }}
        onEnded={() => {
          setPlaying(false);
          setEnded(true);
          if (
            !document.hidden &&
            window.scrollY < 8 &&
            !matchMedia("(prefers-reduced-motion: reduce)").matches
          ) {
            document.getElementById("overview")?.scrollIntoView({ behavior: "smooth" });
          }
        }}
      >
        <track kind="captions" label="English" srcLang="en" src="./media/pulse-launch.vtt" />
      </video>
      <div className="intro-controls">
        <a href="#overview" className="intro-continue">
          Explore Pulse <ChevronDown aria-hidden="true" />
        </a>
        <div className="intro-buttons">
          <button
            type="button"
            aria-label={muted ? "Unmute intro" : "Mute intro"}
            onClick={() => setMuted(!muted)}
          >
            {muted ? <VolumeX /> : <Volume2 />}
          </button>
          <button
            type="button"
            aria-label={
              failed ? "Retry intro" : ended ? "Replay intro" : playing ? "Pause intro" : "Play intro"
            }
            onClick={toggle}
          >
            <svg className="intro-progress" viewBox="0 0 48 48" aria-hidden="true">
              <circle cx="24" cy="24" r="22" pathLength="1" />
            </svg>
            {ended || failed ? (
              <RotateCcw />
            ) : playing ? (
              <Pause fill="currentColor" />
            ) : (
              <Play fill="currentColor" />
            )}
          </button>
        </div>
      </div>
    </section>
  );
}

function Film({ launch, close }: { launch: boolean; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      className="film-modal"
      aria-label={launch ? "Pulse launch film" : "Pulse walkthrough"}
      onClose={close}
    >
      <button
        className="round"
        type="button"
        aria-label="Close film"
        onClick={() => ref.current?.close()}
      >
        <X />
      </button>
      <video
        src={launch ? "./media/pulse-launch.mp4" : "./media/pulse-walkthrough.mp4"}
        autoPlay
        playsInline
        controls
        preload="metadata"
        poster={launch ? "./media/pulse-launch.jpg" : "./media/dashboard-night.png"}
      >
        <track
          kind="captions"
          label="English"
          srcLang="en"
          src={launch ? "./media/pulse-launch.vtt" : "./media/pulse-walkthrough.vtt"}
        />
      </video>
    </dialog>
  );
}

export default function Landing() {
  useMotion();
  useEffect(() => {
    // The standalone build lazy-loads this view, so the browser can miss the initial fragment.
    const target = document.getElementById(window.location.hash.slice(1));
    if (target) void document.fonts.ready.then(() => target.scrollIntoView({ behavior: "instant" }));
  }, []);
  const [film, showFilm] = useState<"launch" | "walkthrough" | null>(null);
  return (
    <div className="launch">
      <a className="launch-skip" href="#overview">
        Skip to content
      </a>
      <Header />
      <main id="main-content">
        <Intro covered={film !== null} />
        <section id="overview" className="hero-shot">
          <div className="launch-wrap hero-inner reveal">
            <div className="hero-type">
              <h1>
                <span>Your build passed.</span>Did your site
                <br />
                <em>update?</em>
              </h1>
              <p>
                Pulse compares the revision you deployed to GitHub Pages with the one visitors actually
                see.
              </p>
              <div className="hero-actions">
                <a href="#demo" className="launch-cta">
                  Try the demo
                </a>
                <button type="button" className="film-btn" onClick={() => showFilm("launch")}>
                  Watch the film <CirclePlay />
                </button>
              </div>
            </div>
            <HeroImage />
          </div>
        </section>
        <Highlights film={() => showFilm("walkthrough")} />
        <Explorer />
        <Demo />
        <Setup />
        <section className="questions" id="faq">
          <div className="launch-wrap">
            <h2 className="reveal">Questions? Answered.</h2>
            <div>
              {faq.map(([q, a]) => (
                <details key={q}>
                  <summary>
                    {q}
                    <Plus />
                  </summary>
                  <p>{a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>
      </main>
      <footer className="launch-footer">
        <div className="launch-wrap">
          <span>Pulse by Vaishnav Pandey</span>
          <a href="https://github.com/VaishnavPandey2012/pulse">View on GitHub</a>
          <a href="#intro">Back to top</a>
        </div>
      </footer>
      {film && <Film launch={film === "launch"} close={() => showFilm(null)} />}
    </div>
  );
}
