import { existsSync } from "node:fs";
import { defineConfig } from "vite";
import { notices } from "./licenses.mjs";

const landing = process.env.VITE_LANDING_ONLY === "1";
const hasScreenshot = existsSync("public/media/pulse-social.png");
const url = process.env.VITE_PUBLIC_URL;
if (
  url &&
  (!landing ||
    !/^https:\/\/[a-zA-Z0-9.-]+(?:\/[a-zA-Z0-9._-]+)*\/$/.test(url) ||
    new URL(url).href !== url ||
    !hasScreenshot)
) {
  throw new Error(
    "A public build requires VITE_LANDING_ONLY=1, a static screenshot and an approved canonical https URL ending with a slash.",
  );
}
export default defineConfig({
  base: "./",
  define: { "import.meta.env.HAS_SCREENSHOT": JSON.stringify(hasScreenshot) },
  plugins: [
    {
      name: "pulse-public-metadata",
      transformIndexHtml(html) {
        if (!landing) return html;
        const page = html
          .replace('href="./pulse.svg"', 'href="./media/pulse-night.svg"')
          .replace(
            "<title>Pulse · Deployment verification</title>",
            "<title>Pulse · Verify your GitHub Pages deployment</title>",
          );
        if (!url) return page;
        return page.replace("noindex,nofollow", "index,follow").replace(
          "</head>",
          `
        <link rel="canonical" href="${url}">
        <meta property="og:title" content="Your build passed. Did your site update?">
        <meta property="og:description" content="Verify your GitHub Pages deployment and follow a stale page through recovery.">
        <meta property="og:type" content="website">
        <meta property="og:url" content="${url}">
        <meta property="og:image" content="${url}media/pulse-social.png">
        <meta property="og:image:width" content="1200">
        <meta property="og:image:height" content="630">
        <meta property="og:image:alt" content="Pulse on a MacBook Pro showing a simulated deployment mismatch.">
        <meta name="twitter:card" content="summary_large_image">
        </head>`,
        );
      },
      generateBundle() {
        this.emitFile({ type: "asset", fileName: "THIRD_PARTY.txt", source: notices() });
        this.emitFile({
          type: "asset",
          fileName: "robots.txt",
          source: url
            ? `User-agent: *\nAllow: /\nSitemap: ${url}sitemap.xml\n`
            : "User-agent: *\nDisallow: /\n",
        });
        if (url)
          this.emitFile({
            type: "asset",
            fileName: "sitemap.xml",
            source: `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>${url}</loc></url></urlset>`,
          });
      },
    },
  ],
});
