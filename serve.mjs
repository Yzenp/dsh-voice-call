import http from "node:http";
import fs from 'node:fs';
if (!fs.existsSync(process.env.VOICE_CONFIG_FILE || new URL('./voice.local.json', import.meta.url)) && process.env.DEEPSEEK_API_KEY) process.env.TTS_BACKEND ??= 'deepseek';
const { apply } = await import('./plugin/lib/index.js');
const routes = [], disposers = [];
const ctx = { webServer: { register: (r) => {
  routes.push(r);
  return () => {
  };
}, tapIndex() {
} }, sessions: { list: () => [], get: () => null }, get: () => void 0, on() {
}, effect: (f) => {
  const d = f();
  if (typeof d === "function") disposers.push(d);
}, inject() {
} };
apply(ctx);
const port = Number(process.env.VOICE_WEB_PORT || 17860);
const server = http.createServer((req, res) => {
  const pathname = new URL(req.url, "http://localhost").pathname;
  if (pathname === "/") {
    res.writeHead(302, { Location: "/dsh-voice-card/" });
    res.end();
    return;
  }
  const route = routes.find((r) => r.kind === "exact" && r.path === pathname) || routes.find((r) => r.kind === "prefix" && pathname.startsWith(r.path));
  if (!route) {
    res.writeHead(404);
    res.end("Not found");
    return;
  }
  Promise.resolve(route.handler(req, res)).catch(() => {
    if (!res.writableEnded) {
      res.writeHead(500);
      res.end("Request failed");
    }
  });
});
server.listen(port, "127.0.0.1", () => console.log(`Voice call: http://127.0.0.1:${port}/`));
function shutdown() {
  for (const d of disposers) d();
  server.close();
  setTimeout(() => process.exit(), 3500);
}
process.once("SIGINT", shutdown);
process.once("SIGTERM", shutdown);
