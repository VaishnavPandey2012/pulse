import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { build } from "vite";

const canonical = "https://pulse.invalid/preview/";
process.env.VITE_LANDING_ONLY = "1";
for (const [variant, url] of [
  ["preview", ""],
  ["indexable-fixture", canonical],
]) {
  process.env.VITE_PUBLIC_URL = url;
  const outDir = join(".static-test", variant);
  await build({ logLevel: "error", build: { outDir, emptyOutDir: true } });
  const read = (file) => readFileSync(join(outDir, file), "utf8");
  const page = read("index.html");
  const robots = read("robots.txt");
  const js = readdirSync(join(outDir, "assets"))
    .filter((file) => file.endsWith(".js"))
    .map((file) => read(join("assets", file)))
    .join("\n");
  assert.doesNotMatch(js, /\/api\/|Notification settings|Monitor options/);
  assert.match(js, /Skip grace period/);
  assert.doesNotMatch(js + page, /python -m|Copy demo command/i);
  assert.ok(
    js.includes(
      "https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe",
    ),
  );
  for (const name of [
    "macbook.webp",
    "macbook-front.webp",
    "dashboard-full.png",
    "dashboard-night.png",
    "pulse-walkthrough.mp4",
    "pulse-walkthrough.vtt",
    "pulse-launch.mp4",
    "pulse-intro.mp4",
    "pulse-launch.vtt",
    "pulse-launch.jpg",
  ]) {
    assert.ok(js.includes(`media/${name}`), name);
    assert.ok(existsSync(join(outDir, "media", name)), name);
  }
  const card = readFileSync(join(outDir, "media", "pulse-social.png"));
  assert.equal(card.readUInt32BE(16), 1200);
  assert.equal(card.readUInt32BE(20), 630);
  assert.equal(read("media/pulse-walkthrough.vtt").match(/-->/g)?.length, 7);
  assert.match(read("THIRD_PARTY.txt"), /SIL OPEN FONT LICENSE/i);
  if (url) {
    assert.ok(page.includes(`<link rel="canonical" href="${url}">`));
    assert.ok(page.includes(`property="og:image" content="${url}media/pulse-social.png"`));
    assert.match(page, /content="index,follow"/);
    assert.ok(read("sitemap.xml").includes(`<loc>${url}</loc>`));
    assert.ok(robots.includes(`Sitemap: ${url}sitemap.xml`));
  } else {
    assert.doesNotMatch(page, /canonical|og:image/);
    assert.match(page, /content="noindex,nofollow"/);
    assert.match(robots, /Disallow: \//);
    assert.ok(!existsSync(join(outDir, "sitemap.xml")));
  }
  console.log(`Static ${variant} passed. Only the local simulation is included.`);
}
