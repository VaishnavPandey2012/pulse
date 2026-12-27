import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";
import "./responsive.css";
import "./night.css";

const pathname = window.location.pathname.replace(/\/+$/, "");
const showcase = import.meta.env.VITE_LANDING_ONLY === "1" || pathname === "/welcome";
if (showcase || new URLSearchParams(location.search).get("theme") === "dark") {
  document.documentElement.dataset.pulseTheme = showcase ? "launch" : "night";
  document.querySelector('link[rel="icon"]')?.setAttribute("href", "./media/pulse-night.svg");
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", "#050609");
}
if (showcase) document.title = "Pulse — Deployment verification for GitHub Pages";
const App = showcase
  ? lazy(() => import("./landing"))
  : pathname === "/status"
    ? lazy(() => import("./public"))
    : lazy(() => import("./dashboard"));
const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <Suspense fallback={<p className="empty">Loading Pulse…</p>}>
      <App />
    </Suspense>,
  );
