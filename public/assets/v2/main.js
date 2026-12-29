document.documentElement.classList.remove("no-js");
const motion = matchMedia("(prefers-reduced-motion: reduce)");

// Header turns solid once the page scrolls.
const header = document.querySelector(".site-header");
const onScroll = () => header?.classList.toggle("scrolled", scrollY > 24);
addEventListener("scroll", onScroll, { passive: true }); onScroll();

// Fade sections in as they arrive.
const revealer = new IntersectionObserver((entries) => {
  for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); revealer.unobserve(e.target); }
}, { rootMargin: "0px 0px -10% 0px" });
document.querySelectorAll(".reveal").forEach((el) => revealer.observe(el));

// Demo videos play only while on screen; reduced-motion visitors get controls instead.
// data-controls keeps the controls for everyone, and a video the visitor paused stays paused.
const videos = new Map();
const held = new WeakSet();
function syncVideos() {
  for (const [video, visible] of videos) {
    if (!visible || document.hidden) video.pause();
    else if (!motion.matches && !held.has(video)) video.play().catch(() => {});
  }
}
const player = new IntersectionObserver((entries) => {
  for (const entry of entries) videos.set(entry.target, entry.isIntersecting && entry.intersectionRatio >= 0.35);
  syncVideos();
}, { threshold: [0, 0.35] });
document.querySelectorAll("video[data-autoplay]").forEach((video) => {
  video.controls = motion.matches || video.hasAttribute("data-controls"); video.removeAttribute("autoplay");
  video.addEventListener("pause", () => { if (videos.get(video) && !document.hidden) held.add(video); });
  video.addEventListener("play", () => held.delete(video));
  videos.set(video, false); player.observe(video);
});
motion.addEventListener("change", () => {
  for (const video of videos.keys()) { video.controls = motion.matches || video.hasAttribute("data-controls"); if (motion.matches) video.pause(); }
  syncVideos();
});

// SVG dash animation repaints: run it only while its diagram is visible.
const animated = new IntersectionObserver((entries) => {
  for (const entry of entries) entry.target.classList.toggle("animation-visible", entry.isIntersecting);
});
document.querySelectorAll("#arch-svg").forEach((diagram) => animated.observe(diagram));
function onVisibility() {
  document.documentElement.classList.toggle("page-hidden", document.hidden);
  syncVideos();
}
document.addEventListener("visibilitychange", onVisibility); onVisibility();

// Which CDN served this page? Both copies are live; DNS picks one and fails over automatically.
const served = document.getElementById("served-by");
if (served) {
  fetch("/health.json", { cache: "no-store" }).then((r) => {
    const server = r.headers.get("server") || "";
    const name = /netlify/i.test(server) ? "Netlify (primary)" : /bunny/i.test(server) ? "Bunny CDN (standby)" : "an edge cache";
    const pop = (server.match(/BunnyCDN-([A-Z]+)/) || [])[1];
    served.textContent = name + (pop ? `, edge ${pop}` : "");
    if (/netlify|bunny/i.test(server)) document.querySelector(/netlify/i.test(server) ? "#arch-netlify" : "#arch-bunny")?.classList.add("serving");
  }).catch(() => { served.textContent = "unknown (offline?)"; });
}
