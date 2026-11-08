import assert from "node:assert/strict";
import { normalizeStartConfig as normalize } from "../plugin/lib/start-config.js";
assert.equal(normalize({}).stt_provider, "funasr");
assert.equal(normalize({}, { STT_PROVIDER: "sensevoice", STT_LANGUAGE: "yue" }).stt_language, "yue");
assert.equal(normalize({ sttProvider: "funasr" }, { STT_PROVIDER: "sensevoice" }).stt_provider, "funasr");
assert.equal(normalize({ memoryEnabled: true }).memory_enabled, "1");
assert.deepEqual(normalize({ vadStop: ".80" }), normalize({ vadStop: 0.8 }));
for (const opts of [{ sttProvider: "unknown" }, { sttLanguage: "invalid" }, { vadStop: "garbage" }, { vadStop: 0 }, { memoryEnabled: "maybe" }]) assert.throws(() => normalize(opts));
console.log("Startup normalization: defaults, effective flags, language and timeout validation PASS");
