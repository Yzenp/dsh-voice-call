import fs from "node:fs";
import path from "node:path";
import net from "node:net";
import { spawn } from "node:child_process";
import { stopOwnedChild } from "./owned-child.js";
import { randomUUID, createHash } from "node:crypto";
import { validateWave, speechStatus } from "./speech.js";
import { SyncLedger } from "./sync-ledger.js";
import { normalizeStartConfig } from "./start-config.js";
import { fileURLToPath } from "node:url";
import os from 'node:os'
import {vault,describe,localRequest,providerEnv} from './providers.js'
const account=vault(path.join(process.env.LOCALAPPDATA || os.homedir(),'DSH-Voice-Public'))
const PKG = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ROOT = path.resolve(PKG, "..");
const localConfigPath = process.env.VOICE_CONFIG_FILE || path.join(ROOT, "voice.local.json");
if (fs.existsSync(localConfigPath)) {
  const local = JSON.parse(fs.readFileSync(localConfigPath, "utf8").replace(/^\uFEFF/, ""));
  if (!local || Array.isArray(local) || typeof local !== "object") throw new Error("voice.local.json must be an object");
  for (const [key, value] of Object.entries(local)) {
    if (!/^[A-Z][A-Z0-9_]*$/.test(key)) throw new Error("Invalid configuration key");
    if (process.env[key] === void 0) process.env[key] = Array.isArray(value) ? JSON.stringify(value) : String(value);
  }
}
const DIST = path.join(ROOT, "web", "dist");
const BOT_DIR = path.join(ROOT, "bot");
const LOG_DIR = path.join(ROOT, "logs");
const LOG = path.join(LOG_DIR, "bot.log");
const VENV_PY = process.env.VOICE_PYTHON || path.join(ROOT, ".venv", ...process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"]);
const BASE_PORT = 7860;
const MAX_PORT_TRIES = 10;
const name = "voice-card-v2";
const inject = ["webServer", "sessions"];
let botProc = null;
let botPid = null;
let currentPort = BASE_PORT;
let effectiveConfig = null;
let instanceId = null;
let starting = false;
const SETTINGS_SCHEMA_PATH = path.join(BOT_DIR, "settings_schema.json");
function readSettingsSchema() {
  try {
    return JSON.parse(fs.readFileSync(SETTINGS_SCHEMA_PATH, "utf8"));
  } catch (e) {
    console.warn("[dsh-voice-card-v2] settings_schema.json 读取失败:", String(e && e.message || e).slice(0, 120));
    return null;
  }
}
const compatState = { webServer_register: false, webServer_tapIndex: false, ctx_sessions: false, ctx_effect: false, session_event: false };
const MEMORY_PATH = path.join(BOT_DIR, ".memory", "memory.jsonl");
function readMemoryEntries() {
  try {
    return fs.readFileSync(MEMORY_PATH, "utf8").split(/\r?\n/).filter(Boolean).map((l) => {
      try {
        return JSON.parse(l);
      } catch {
        return null;
      }
    }).filter(Boolean);
  } catch {
    return [];
  }
}
function writeMemoryEntries(entries) {
  try {
    fs.mkdirSync(path.dirname(MEMORY_PATH), { recursive: true });
    const tmp = MEMORY_PATH + ".tmp";
    fs.writeFileSync(tmp, entries.map((e) => JSON.stringify(e)).join("\n") + (entries.length ? "\n" : ""), "utf8");
    fs.renameSync(tmp, MEMORY_PATH);
    return true;
  } catch (e) {
    console.warn("[dsh-voice-card-v2] memory 写入失败:", String(e && e.message || e).slice(0, 120));
    return false;
  }
}
const VOICES_FALLBACK = ["冰糖", "茉莉", "苏打", "白桦", "mimo_default"];
let voicesCache = null;
let voicesCacheAt = 0;
async function probeVoices() {
  const now = Date.now();
  if (voicesCache && now - voicesCacheAt < 5 * 60 * 1e3) return voicesCache;
  const apiKey = readMimoApiKey();
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 8e3);
    const resp = await fetch("https://api.xiaomimimo.com/v1/chat/completions", {
      method: "POST",
      headers: { "api-key": apiKey, "Content-Type": "application/json" },
      body: JSON.stringify({
        model: "mimo-v2.5-tts",
        messages: [{ role: "assistant", content: "好" }],
        audio: { format: "wav", voice: "__probe_invalid_voice__" },
        stream: false
      }),
      signal: ctrl.signal
    });
    clearTimeout(timer);
    const text = await resp.text();
    const m = /voices?\s*[:：]\s*\[([^\]]+)\]/i.exec(text) || /voices?\s*[:：]\s*([^\n"]{5,200})/i.exec(text);
    if (m) {
      const list = m[1].split(/[,，、"'\s]+/).map((s) => s.trim()).filter((s) => s && s.length <= 20);
      if (list.length) {
        voicesCache = { voices: list, source: "probed", checked_at: (/* @__PURE__ */ new Date()).toISOString() };
        voicesCacheAt = now;
        return voicesCache;
      }
    }
    voicesCache = { voices: VOICES_FALLBACK, source: "fallback-parse", checked_at: (/* @__PURE__ */ new Date()).toISOString() };
  } catch (e) {
    voicesCache = { voices: VOICES_FALLBACK, source: "fallback-error", detail: String(e && e.name || e).slice(0, 80), checked_at: (/* @__PURE__ */ new Date()).toISOString() };
  }
  voicesCacheAt = now;
  return voicesCache;
}
function readApiKey() {
  return account.read().keys?.deepseek || process.env.DEEPSEEK_API_KEY || "";
}
function readMimoApiKey() {
  return account.read().keys?.mimo || process.env.MIMO_API_KEY || "";
}
const MODEL_CANDIDATES = [
  { id: "deepseek-flash", label: "极速（deepseek-flash · 正式版）" }
];
let lastBotModel = null;
let modelsCache = null;
let modelsCacheAt = 0;
function validModelOrAuto(model) {
  if (typeof model !== "string") return null;
  const m = model.trim();
  if (m === "auto") return "auto";
  return MODEL_CANDIDATES.some((c) => c.id === m) ? m : null;
}
async function probeModel(id, apiKey) {
  const t0 = Date.now();
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 5e3);
    const resp = await fetch("https://api.deepseek.com/v1/chat/completions", {
      method: "POST",
      headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({ model: id, messages: [{ role: "user", content: "hi" }], max_tokens: 1, stream: false }),
      signal: ctrl.signal
    });
    clearTimeout(timer);
    if (resp.status !== 200) return { ok: false, note: `http-${resp.status}`, ms: Date.now() - t0 };
    const d = await resp.json().catch(() => ({}));
    const echoed = String(d.model || "").trim();
    if (echoed && echoed !== id) return { ok: true, note: `ok (echoed as ${echoed})`, ms: Date.now() - t0 };
    return { ok: true, note: "ok", ms: Date.now() - t0 };
  } catch (e) {
    return { ok: false, note: String(e && e.name || e).slice(0, 60), ms: Date.now() - t0 };
  }
}
async function getModels({ refresh = false } = {}) {
  const now = Date.now();
  if (!refresh && modelsCache && now - modelsCacheAt < 5 * 60 * 1e3) return modelsCache;
  const apiKey = readApiKey();
  const results = await Promise.all(MODEL_CANDIDATES.map((c) => probeModel(c.id, apiKey)));
  modelsCache = {
    current: lastBotModel,
    // bot 实际运行模型；null = 本宿主会话未起过 bot（显示层面如实标注）
    auto: true,
    models: MODEL_CANDIDATES.map((c, i) => ({
      id: c.id,
      label: c.label,
      note: c.note || null,
      available: results[i].ok,
      checked_at: (/* @__PURE__ */ new Date()).toISOString(),
      detail: results[i].note
    }))
  };
  modelsCacheAt = now;
  return modelsCache;
}
function isListening(port) {
  return new Promise((resolve) => {
    const s = net.connect({ host: "127.0.0.1", port }, () => {
      s.destroy();
      resolve(true);
    });
    s.on("error", () => resolve(false));
    s.setTimeout(1200, () => {
      s.destroy();
      resolve(false);
    });
  });
}
async function findFreePort() {
  for (let i = 0; i < MAX_PORT_TRIES; i++) {
    const p = BASE_PORT + i;
    if (!await isListening(p)) return p;
  }
  throw new Error(`端口 ${BASE_PORT}~${BASE_PORT + MAX_PORT_TRIES - 1} 全部被占`);
}
function startBot(opts) {
  opts = opts || {};
  return new Promise(async (resolve) => {
    if (starting) {
      resolve({ ok: false, reason: "start already in progress" });
      return;
    }
    starting = true;
    try {
      const requestedConfig = normalizeStartConfig(opts, process.env);
      const profile=account.read()
      if(!profile.chat?.enabled && !readApiKey())throw Error('请在模型与密钥中配置对话服务')
      if(!profile.speech?.enabled && (process.env.TTS_BACKEND||'mimo')==='mimo' && !readMimoApiKey())throw Error('请配置 MiMo Key 或自定义播报服务')
      if(!profile.speech?.enabled && process.env.TTS_BACKEND==='deepseek' && !readApiKey())throw Error('请配置 DeepSeek Key 或自定义播报服务')
      requestedConfig.providerRevision=profile.revision||""
      requestedConfig.model = validModelOrAuto(requestedConfig.model) || "auto";
      if (botProc && JSON.stringify(effectiveConfig) !== JSON.stringify(requestedConfig)) {
        const health = await botHealth();
        if (!health || health.active) throw new Error("通话仍在运行，请先挂断再更换构造设置");
        const stopped = await stopBot({ force: true });
        if (!stopped.ok) throw new Error(stopped.reason);
      }
      if (botProc) {
        if ((await botHealth())?.active) throw new Error("已有通话正在运行");
        if (await botHealth()) {
          resolve({ ok: true, already: true, port: currentPort, instanceId, effective: effectiveConfig });
          return;
        }
        console.warn(`[dsh-voice-card-v2] warm 进程端口 ${currentPort} 无监听，弃用引用重新 spawn`);
        const stopped = await stopBot({ force: true, dispose: true });
        if (!stopped.ok) throw new Error(stopped.reason);
      }
      instanceId = randomUUID();
      effectiveConfig = requestedConfig;
      try {
        currentPort = await findFreePort();
      } catch (e) {
        resolve({ ok: false, reason: String(e.message || e) });
        return;
      }
      const env = {
        ...process.env,
        ...process.env.HF_ENDPOINT ? { HF_ENDPOINT: process.env.HF_ENDPOINT } : {},
        HF_HUB_DISABLE_XET: "1",
        PYTHONIOENCODING: "utf-8",
        PYTHONUTF8: "1",
        VOICE_INSTANCE_ID: instanceId,
        DEEPSEEK_MODEL: requestedConfig.model,
        STT_PROVIDER: requestedConfig.stt_provider,
        STT_LANGUAGE: requestedConfig.stt_language,
        VAD_STOP_TIMEOUT: requestedConfig.vad_stop,
        MEMORY_ENABLED: requestedConfig.memory_enabled,
        WEBSEARCH_ENABLED: requestedConfig.websearch_enabled,
        DEEPSEEK_VISION_MODEL: process.env.DEEPSEEK_VISION_MODEL || "deepseek-v4-flash-vision-exp",
        DEEPSEEK_API_KEY: readApiKey(),
        MIMO_API_KEY: readMimoApiKey(),
        ...providerEnv(profile),
        // 批次 B：DSH 页面 origin → bot 侧 DSHConversationAdapter 的 transcript/sync 端点
        ...opts.origin ? { DSH_ORIGIN: opts.origin } : {},
        // U1（2026-09-12）：当前 DSH 会话 id 构造期通道（浏览器半身读 localStorage 下发）。
        // ⚠️ warm 复用进程不重跑 spawn——运行期真值靠 voice-settings 热更（bot 侧 provider 惰性读）
        ...opts.conversationId && typeof opts.conversationId === "string" && opts.conversationId.trim() ? { DSH_CONVERSATION_ID: opts.conversationId.trim() } : {}
      };
      try {
        botProc = spawn(VENV_PY, ["-u", "bot.py", "--host", "127.0.0.1", "--port", String(currentPort), "-t", "webrtc"], {
          env,
          cwd: BOT_DIR,
          windowsHide: true
        });
      } catch (e) {
        botProc = null;
        botPid = null;
        resolve({ ok: false, reason: `spawn failed: ${e && e.message || e}` });
        return;
      }
      const spawned = botProc;
      botPid = spawned.pid;
      spawned.once("error", (e) => {
        console.warn("[voice] spawn failed:", e.message);
        if (botProc === spawned) {
          botProc = null;
          botPid = null;
        }
      });
      const SEEN_CAP = 1024 * 1024;
      const seen = [];
      let seenLen = 0;
      const pushSeen = (d) => {
        seen.push(d);
        seenLen += d.length;
        while (seenLen > SEEN_CAP && seen.length > 1) {
          seenLen -= seen[0].length;
          seen.shift();
        }
        try {
          const m = /dsh-voice-card v2 ready, model=([^\s|]+)/.exec(d.toString("utf8"));
          if (m) lastBotModel = m[1];
        } catch {
        }
      };
      botProc.stdout.on("data", pushSeen);
      botProc.stderr.on("data", pushSeen);
      botProc.on("exit", (code, signal) => {
        const exitedPid = botPid;
        if (botProc === spawned) {
          botProc = null;
          botPid = null;
        }
        try {
          fs.mkdirSync(LOG_DIR, { recursive: true });
          fs.appendFileSync(LOG, `
--- spawn exit (code=${code}, signal=${signal}, pid=${exitedPid}) ---
` + Buffer.concat(seen).toString("utf8"));
        } catch {
        }
      });
      const flushLog = () => {
        try {
          fs.mkdirSync(LOG_DIR, { recursive: true });
          fs.appendFileSync(LOG, "\n--- spawn start (plugin) ---\n" + Buffer.concat(seen).toString("utf8"));
        } catch {
        }
      };
      for (let i = 0; i < 100; i++) {
        await new Promise((r) => setTimeout(r, 1e3));
        if (await botHealth()) {
          flushLog();
          resolve({ ok: true, pid: botPid, readyMs: (i + 1) * 1e3, port: currentPort, instanceId, effective: effectiveConfig });
          return;
        }
        if (!botProc) {
          flushLog();
          resolve({ ok: false, reason: "bot exited during startup" });
          return;
        }
      }
      flushLog();
      await stopBot({ force: true, dispose: true });
      resolve({ ok: false, reason: "startup timeout (100s)" });
    } catch (e) {
      resolve({ ok: false, reason: e.message });
    } finally {
      starting = false;
    }
  });
}
function warmKeepaliveEnabled() {
  const v = process.env.BOT_WARM_KEEPALIVE;
  return v === void 0 ? true : String(v) !== "0";
}
async function botHealth() {
  if (!botProc || !instanceId) return null;
  try {
    const r = await fetch(`http://127.0.0.1:${currentPort}/voice/health`, { signal: AbortSignal.timeout(1500) });
    const h = await r.json();
    return h.instanceId === instanceId ? h : null;
  } catch {
    return null;
  }
}
async function stopBot(opts = {}) {
  if (!botProc) return { ok: true, stopped: false };
  if (!opts.force && warmKeepaliveEnabled()) return { ok: true, warm: true, port: currentPort };
  const p = botProc;
  const health = await botHealth();
  if (health?.active && !opts.dispose) return { ok: false, reason: "通话收尾中，请稍后重试" };
  if (!await stopOwnedChild(p)) {
    console.warn("[dsh-voice-card-v2] owned voice process did not confirm exit; retaining its handle");
    return { ok: false, reason: "语音进程尚未停止，请稍后重试" };
  }
  if (botProc === p) {
    botProc = null;
    botPid = null;
  }
  return { ok: true, stopped: true };
}
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".json": "application/json"
};
function serveStatic(prefix, baseDir) {
  return (req, res) => {
    (async () => {
      const rel = decodeURIComponent(req.url.slice(prefix.length)).split("?")[0];
      const file = path.normalize(path.join(baseDir, rel === "/" ? "index.html" : rel));
      if (file !== baseDir && !file.startsWith(baseDir + path.sep)) {
        res.writeHead(403).end();
        return;
      }
      const data = await fs.promises.readFile(file);
      res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
      res.end(data);
    })().catch(() => {
      try {
        res.writeHead(404).end("not found");
      } catch {
      }
    });
  };
}
function normalizeAssetPath(p) {
  if (p.startsWith("http")) return p;
  if (p.startsWith("/dsh-voice-card/")) return p;
  const rel = p.startsWith("./") ? p.slice(1) : p;
  return "/dsh-voice-card" + (rel.startsWith("/") ? "" : "/") + rel;
}
export function readInjectTags() {
  const html = fs.readFileSync(path.join(DIST, "index.html"), "utf8");
  const tags = [];
  for (const m of html.matchAll(/<(link[^>]+href="([^"]+)"[^>]*|script[^>]+src="([^"]+)"[^>]*)>/g)) {
    const href = m[2];
    const src = m[3];
    if (href && href.endsWith(".css")) tags.push(`<link rel="stylesheet" href="${normalizeAssetPath(href)}">`);
    if (src && (src.endsWith(".js") || src.endsWith(".mjs"))) tags.push(`<script type="module" crossorigin src="${normalizeAssetPath(src)}"><\/script>`);
  }
  return tags;
}
const _lastActiveSession = { id: null, at: 0 };
function noteSessionEvent(session) {
  try {
    if (session && session.id) _lastActiveSession.id = session.id;
  } catch {
  }
}
function __resetSessionTrackingForTest() {
  syncLedger = void 0;
  _stepFallback.clear();
  _seenTurns.clear();
  _lastActiveSession.id = null;
  _lastActiveSession.at = 0;
}
function findActiveSession(sessions, preferredId) {
  if (!preferredId) return null;
  return sessions.get(preferredId) || null;
}
function stepFromTurnId(turn) {
  const m = /^turn-(\d+)$/.exec(String(turn && turn.turn_id || ""));
  return m ? parseInt(m[1], 10) : 0;
}
const _stepFallback = /* @__PURE__ */ new Map();
const _STEP_FALLBACK_CAP = 20;
function nextAssistantStep(sessionKey, turn) {
  const parsed = stepFromTurnId(turn);
  const last = _stepFallback.get(sessionKey) || 0;
  const next = Math.max(parsed, last + 1);
  if (_stepFallback.size >= _STEP_FALLBACK_CAP) {
    _stepFallback.delete(_stepFallback.keys().next().value);
  }
  _stepFallback.set(sessionKey, next);
  return next;
}
function voiceTurnToEvent(turn, model, step) {
  const text = String(turn.text || "").trim();
  if (!text) return null;
  if (turn.role === "user") {
    return {
      type: "user/message",
      data: {
        content: [{ type: "text", text }],
        // v0/v3 格式校验对 user 来源要求精确 {kind:'user'}（0.1.5 v0→v1 迁移器拒绝
        // 多余成员，实锤 "unexpected member \"channel\"" 拒整会话迁移）——语音归属
        // 信息不由 source 承载（assistant 侧走 provider/model）。2026-09-14 修正。
        source: { kind: "user" },
        role: "user",
        id: randomUUID()
      }
    };
  }
  return {
    type: "assistant/message",
    data: {
      turn: 0,
      // 非本轮 agent 会话的 turn 编号——0 表示"第三方语音通道"，与 agent 的 1..N 不冲突
      step: step || 1,
      // U5：单调递增的语音轮次序号（见 nextAssistantStep），绝不再恒定
      // 0.1.5 会话读取器对 assistant/message 做 settlement 校验（turn/step/stream 必填，
      // 缺失 → 整会话历史拒加载，2026-09-14 实锤）。语音转写是完整终文、无流式回放，
      // 故恒为空数组；终文以 message.content 为准。
      stream: [],
      message: {
        role: "assistant",
        content: [{ type: "text", text }],
        source: { kind: "model", provider: "dsh-voice-card-v2", model: model || "voice" },
        id: randomUUID()
      },
      ...turn.interrupted ? { interrupted: true } : {}
    }
  };
}
const _seenTurns = /* @__PURE__ */ new Map();
const _SEEN_SESSIONS_CAP = 20;
function seenTurnIds(sessionKey) {
  let set = _seenTurns.get(sessionKey);
  if (!set) {
    if (_seenTurns.size >= _SEEN_SESSIONS_CAP) {
      _seenTurns.delete(_seenTurns.keys().next().value);
    }
    set = /* @__PURE__ */ new Set();
    _seenTurns.set(sessionKey, set);
  }
  return set;
}
let syncLedger;
const syncQueues = /* @__PURE__ */ new Map();
function syncTranscriptToChat(ctx, body) {
  const target = body?.session?.conversation_id || "";
  const previous = syncQueues.get(target) || Promise.resolve();
  const next = previous.catch(() => {
  }).then(() => syncTranscriptSerial(ctx, body));
  syncQueues.set(target, next);
  next.finally(() => {
    if (syncQueues.get(target) === next) syncQueues.delete(target);
  }).catch(() => {
  });
  return next;
}
async function syncTranscriptSerial(ctx, body) {
  const sessions = ctx.sessions;
  if (!sessions || typeof sessions.list !== "function" || typeof sessions.get !== "function") {
    return { ok: true, appended: 0, skipped: "sessions-service-unavailable" };
  }
  const turns = body && body.turns || [];
  if (!turns.length) return { ok: true, appended: 0, skipped: "no-turns" };
  const session = findActiveSession(sessions, body.session && body.session.conversation_id);
  if (!session) return { ok: true, appended: 0, skipped: "no-target-session" };
  if (!syncLedger) syncLedger = new SyncLedger(process.env.VOICE_SYNC_LEDGER === "" ? null : process.env.VOICE_SYNC_LEDGER || path.join(LOG_DIR, "chat-sync-ledger.json"));
  const seen = seenTurnIds(String(session.id) + ":" + String(body.session && body.session.session_id || "unknown"));
  let appended = 0;
  let skippedDupes = 0;
  let failed = 0;
  for (const turn of turns) {
    if (!turn || !String(turn.text || "").trim()) continue;
    const tid = turn.turn_id;
    const digest = tid ? createHash("sha256").update(JSON.stringify([session.id, body.session?.session_id || "unknown", tid])).digest("hex") : null;
    const stableKey = digest ? `${digest.slice(0, 8)}-${digest.slice(8, 12)}-5${digest.slice(13, 16)}-8${digest.slice(17, 20)}-${digest.slice(20, 32)}` : null;
    if (tid && (seen.has(tid) || syncLedger.has(stableKey))) {
      skippedDupes++;
      continue;
    }
    const ev = voiceTurnToEvent(turn, body.session && body.session.model, turn.role === "assistant" ? syncLedger.nextStep(String(session.id), stepFromTurnId(turn)) : 0);
    if (!ev) continue;
    try {
      if (stableKey) {
        const message = ev.type === "user/message" ? ev.data : ev.data.message;
        message.id = stableKey;
        const existing = Array.isArray(session.events) && session.events.find((e) => (e.data?.message?.id || e.data?.id) === stableKey);
        if (existing) {
          syncLedger.commit(stableKey, String(session.id), existing.data?.step);
          skippedDupes++;
          continue;
        }
      }
      await session.append(ev.type, ev.data, { surfaceOp: "append" });
      syncLedger.commit(stableKey, String(session.id), ev.data.step);
      appended++;
      if (tid) seen.add(tid);
    } catch (e) {
      failed++;
      console.warn("[dsh-voice-card-v2] transcript append 失败（跳过该条）:", String(e && e.message || e).slice(0, 160));
    }
  }
  return { ok: failed === 0, appended, skipped_dupes: skippedDupes, failed, reason: failed ? "部分记录未同步，请重试" : void 0, session_id: session.id };
}
function apply(ctx) {
  if (!ctx || !ctx.webServer || typeof ctx.webServer.register !== "function") {
    try {
      console.warn("[dsh-voice-card-v2] DSH 接口不兼容（webServer.register 缺失）——本插件已禁用，宿主继续启动");
    } catch {
    }
    return;
  }
  if (typeof ctx.webServer.tapIndex !== "function") {
    compatState.webServer_tapIndex = false;
    try {
      console.warn("[dsh-voice-card-v2] 兼容自检缺失项：webServer.tapIndex——注入功能禁用，API 保留");
    } catch {
    }
  } else {
    compatState.webServer_tapIndex = true;
  }
  compatState.webServer_register = true;
  compatState.ctx_sessions = !!(ctx.sessions && typeof ctx.sessions.list === "function" && typeof ctx.sessions.get === "function");
  if (!compatState.ctx_sessions) {
    try {
      console.warn("[dsh-voice-card-v2] 兼容自检缺失项：ctx.sessions——挂断/实时 transcript 同步将 skipped（本机转录不受影响）");
    } catch {
    }
  }
  compatState.ctx_effect = typeof ctx.effect === "function";
  if (!compatState.ctx_effect) {
    try {
      console.warn("[dsh-voice-card-v2] 兼容自检缺失项：ctx.effect——宿主关闭时无法自动清理 bot 进程");
    } catch {
    }
  }
  try {
    const ver = ctx.version || ctx.host?.version || ctx.app?.version || "";
    console.log("[dsh-voice-card-v2] host version:", ver || "unknown");
  } catch {
  }
  try {
    if (typeof ctx.on === "function") {
      ctx.on("session/event", (session, _event) => noteSessionEvent(session));
      compatState.session_event = true;
    } else {
      compatState.session_event = false;
      console.warn("[dsh-voice-card-v2] 兼容自检缺失项：ctx.on(session/event)——会话兜底发现不可用，将依赖首选 id");
    }
  } catch (e) {
    compatState.session_event = false;
    console.warn("[dsh-voice-card-v2] session/event 订阅失败（忽略）:", String(e && e.message || e).slice(0, 120));
  }
  const disposers = [];
  const json = (res, code, obj) => {
    if (res.writableEnded || res.destroyed) return;
    res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
    res.end(JSON.stringify(obj));
  };
  const safeRegister = (spec) => {
    try {
      disposers.push(ctx.webServer.register(spec));
      return true;
    } catch (e) {
      try {
        console.warn("[dsh-voice-card-v2] 路由注册失败（已跳过）:", String(e && e.message || e).slice(0, 160));
      } catch {
      }
      return false;
    }
  };
  const readBody = (req) => new Promise((resolve) => {
    let body = "";
    req.on("data", (c) => {
      body += c;
      if (body.length > 8192) {
        try {
          req.destroy();
        } catch {
        }
        ;
        resolve({});
      }
    });
    req.on("end", () => {
      try {
        resolve(body ? JSON.parse(body) : {});
      } catch {
        resolve({});
      }
    });
    req.on("error", () => resolve({}));
  });
  safeRegister({kind:'exact',path:'/dsh-voice-card/providers',handler:async(req,res)=>{
    if(!localRequest(req))return json(res,403,{ok:false,reason:'请在本机 DSH 中设置'})
    try {
      const saving=req.method==='POST'
      const profile=saving?account.save(await readBody(req)):describe(account.read())
      if(saving){modelsCache=null;voicesCache=null}
      json(res,200,{ok:true,profile,dsReady:!!readApiKey(),mimoReady:!!readMimoApiKey()})
    }catch{
      json(res,400,{ok:false,reason:'请检查接口地址、模型和密钥。若已在其他窗口更改，请重新打开设置。'})
    }
  }})
  for (const entry of ["/dsh-voice-card/", "/dsh-voice-card/index.html"]) safeRegister({ kind: "exact", path: entry, handler: (_req, res) => {
    fs.promises.readFile(path.join(DIST, "index.html")).then((data) => {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(data);
    }).catch(() => json(res, 503, { ok: false, reason: "请先构建语音界面" }));
  } });
  safeRegister({ kind: "exact", path: "/dsh-voice-card/ui", handler: (_req, res) => {
    try {
      const tags = readInjectTags();
      const entry = tags.find((x) => x.includes("<script"))?.match(/src="([^"]+)"/)?.[1];
      const styles = tags.filter((x) => x.includes("<link")).map((x) => x.match(/href="([^"]+)"/)[1]);
      json(res, entry ? 200 : 503, { ok: !!entry, entry, styles });
    } catch {
      json(res, 503, { ok: false, reason: "请先构建语音界面" });
    }
  } });
  safeRegister({ kind: "exact", path: "/dsh-voice-card/asr/status", handler: (_req, res) => json(res, 200, speechStatus(ctx.get?.("speechToText"))) });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/start",
    handler: (req, res) => (async () => {
      const body = req.method === "POST" ? await readBody(req) : {};
      const host = req.headers && req.headers.host || "";
      if (body.stt_provider === "sensevoice" && !speechStatus(ctx.get?.("speechToText")).available) return json(res, 503, { ok: false, reason: "宿主 SenseVoice 不可用" });
      return startBot({
        vadStop: body && body.vad_stop,
        model: body && body.model,
        memoryEnabled: body && body.memory_enabled,
        websearchEnabled: body && body.websearch_enabled,
        conversationId: body && body.conversation_id,
        // U1：浏览器半身读到的当前 DSH 会话 id（构造期通道）
        sttProvider: body && body.stt_provider,
        // 2026-11-02：'funasr' | 'sensevoice'（DSH 内置语音服务）
        sttLanguage: body && body.stt_language,
        // 2026-11-02：auto/zh/yue/en/ja/ko（sensevoice 生效）
        origin: host ? "http://" + host : ""
      });
    })().then((r) => json(res, 200, r)).catch((e) => json(res, 500, { ok: false, reason: String(e && e.message || e) }))
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/stop",
    handler: (req, res) => {
      let force = false;
      try {
        force = new URL(req.url, "http://localhost").searchParams.get("force") === "1";
      } catch {
      }
      return stopBot({ force }).then((r) => json(res, 200, r)).catch((e) => json(res, 500, { ok: false, reason: String(e && e.message || e) }));
    }
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/status",
    handler: (req, res) => isListening(currentPort).then((l) => json(res, 200, { running: !!botProc, listening: l, port: currentPort, warm: warmKeepaliveEnabled(), compat: compatState, instanceId, effective: effectiveConfig })).catch(() => json(res, 200, { running: !!botProc, listening: false, port: currentPort, warm: warmKeepaliveEnabled(), compat: compatState, instanceId, effective: effectiveConfig }))
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/settings",
    handler: (req, res) => {
      const schema = readSettingsSchema();
      if (!schema) {
        json(res, 200, { ok: false, reason: "schema unreadable" });
        return;
      }
      json(res, 200, { ok: true, ...schema });
    }
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/voices",
    handler: (req, res) => probeVoices().then((r) => json(res, 200, { ok: true, ...r })).catch((e) => json(res, 200, { ok: false, voices: VOICES_FALLBACK, reason: String(e && e.message || e) }))
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/memory",
    handler: (req, res) => json(res, 200, { ok: true, entries: readMemoryEntries() })
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/memory/delete",
    handler: (req, res) => (async () => {
      const body = req.method === "POST" ? await readBody(req) : {};
      const idx = Number(body && body.index);
      const entries = readMemoryEntries();
      if (!Number.isInteger(idx) || idx < 0 || idx >= entries.length) {
        return { ok: false, reason: `index ${body && body.index} 越界（共 ${entries.length} 条）` };
      }
      entries.splice(idx, 1);
      return writeMemoryEntries(entries) ? { ok: true, remaining: entries.length } : { ok: false, reason: "write failed" };
    })().then((r) => json(res, 200, r)).catch((e) => json(res, 500, { ok: false, reason: String(e && e.message || e) }))
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/memory/clear",
    handler: (req, res) => {
      writeMemoryEntries([]);
      json(res, 200, { ok: true, cleared: true });
    }
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/models",
    handler: (req, res) => {
      let refresh = false;
      try {
        refresh = new URL(req.url, "http://localhost").searchParams.get("refresh") === "1";
      } catch {
      }
      getModels({ refresh }).then((r) => json(res, 200, r)).catch((e) => json(res, 500, { reason: String(e && e.message || e) }));
    }
  });
  safeRegister({
    kind: "exact",
    path: "/dsh-voice-card/transcript/sync",
    handler: (req, res) => (async () => {
      const body = req.method === "POST" ? await readBody(req) : null;
      if (!body || typeof body !== "object") return { ok: false, reason: "bad body" };
      return syncTranscriptToChat(ctx, body);
    })().then((r) => json(res, 200, r)).catch((e) => json(res, 200, { ok: false, reason: String(e && e.message || e) }))
  });
  safeRegister({ kind: "prefix", path: "/dsh-voice-card/assets", handler: serveStatic("/dsh-voice-card/assets", path.join(DIST, "assets")) });
  safeRegister({ kind: "exact", path: "/dsh-voice-card/", handler: serveStatic("/dsh-voice-card/", DIST) });
  if (typeof ctx.webServer.tapIndex === "function") {
    try {
      ctx.webServer.tapIndex((html) => {
        if (html.indexOf("/dsh-voice-card/assets/") !== -1) return html;
        try {
          const tags = readInjectTags().join("\n");
          if (html.indexOf("</body>") !== -1) return html.replace("</body>", tags + "</body>");
          return html + tags;
        } catch (e) {
          try {
            console.warn("[dsh-voice-card-v2] 注入失败（返回原页面）:", String(e && e.message || e).slice(0, 120));
          } catch {
          }
          return html;
        }
      });
    } catch (e) {
      try {
        console.warn("[dsh-voice-card-v2] tapIndex 注册失败（注入禁用）:", String(e && e.message || e).slice(0, 120));
      } catch {
      }
    }
  }
  try {
    ctx.inject(["speechToText"], (sctx) => {
      try {
        disposers.push(sctx.webServer.register({
          kind: "exact",
          path: "/dsh-voice-card/asr",
          handler: (req, res) => (async () => {
            if (req.method !== "POST") return json(res, 405, { ok: false, reason: "POST only" });
            const chunks = [];
            let total = 0;
            for await (const chunk of req) {
              total += chunk.length;
              if (total > 4 * 1024 * 1024) {
                try {
                  req.destroy();
                } catch {
                }
                return json(res, 413, { ok: false, reason: "audio too large" });
              }
              chunks.push(chunk);
            }
            const audio = Buffer.concat(chunks);
            if (audio.length <= 44) return json(res, 400, { ok: false, reason: "empty audio" });
            let language = "auto";
            try {
              language = new URL(req.url, "http://x").searchParams.get("language") || "auto";
            } catch {
            }
            const ac = new AbortController();
            res.on("close", () => {
              try {
                ac.abort();
              } catch {
              }
            });
            validateWave(audio);
            const spec = sctx.speechToText.resolve({ audio, language, providerId: "sensevoice-local" });
            const result = await sctx.speechToText.transcribe(spec, ac.signal);
            return json(res, 200, {
              ok: true,
              text: result.text,
              audioSeconds: result.audioSeconds,
              inferenceSeconds: result.inferenceSeconds
            });
          })().catch((e) => json(res, 200, { ok: false, reason: String(e && e.message || e).slice(0, 300) }))
        }));
      } catch (e) {
        try {
          console.warn("[dsh-voice-card-v2] ASR 路由注册失败:", String(e && e.message || e).slice(0, 160));
        } catch {
        }
      }
    });
  } catch (e) {
    try {
      console.warn("[dsh-voice-card-v2] speechToText 注入失败（ASR 桥跳过）:", String(e && e.message || e).slice(0, 160));
    } catch {
    }
  }
  try {
    ctx.effect(() => () => {
      for (const d of disposers) {
        try {
          d();
        } catch {
        }
      }
      stopBot({ force: true, dispose: true });
    });
  } catch (e) {
    try {
      console.warn("[dsh-voice-card-v2] effect 注册失败:", String(e && e.message || e).slice(0, 120));
    } catch {
    }
  }
}
export { name, inject, apply, isListening, findFreePort, __resetSessionTrackingForTest };
