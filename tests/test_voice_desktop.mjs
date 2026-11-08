import assert from "node:assert/strict";
import { validateWave, speechStatus } from "../plugin/lib/speech.js";
import fs from "node:fs";
const wav = Buffer.alloc(44 + 32e3);
wav.write("RIFF", 0);
wav.writeUInt32LE(wav.length - 8, 4);
wav.write("WAVEfmt ", 8);
wav.writeUInt32LE(16, 16);
wav.writeUInt16LE(1, 20);
wav.writeUInt16LE(1, 22);
wav.writeUInt32LE(16e3, 24);
wav.writeUInt32LE(32e3, 28);
wav.writeUInt16LE(2, 32);
wav.writeUInt16LE(16, 34);
wav.write("data", 36);
wav.writeUInt32LE(32e3, 40);
validateWave(wav);
for (const mutate of [(b) => b.writeUInt32LE(44100, 24), (b) => b.writeUInt16LE(2, 22), (b) => b.writeUInt32LE(0, 40), (b) => b.writeUInt16LE(32, 34), (b) => b.write("NOPE", 0)]) {
  const bad = Buffer.from(wav);
  mutate(bad);
  assert.throws(() => validateWave(bad));
}
assert.throws(() => validateWave(Buffer.alloc(44 + 32e3 * 121)));
assert.equal(speechStatus(null).available, false);
assert.equal(speechStatus({ snapshot: () => ({ providers: [{ id: "other", languages: ["zh"] }] }) }).available, false);
assert.equal(speechStatus({ snapshot: () => ({ providers: [{ id: "sensevoice-local", languages: ["zh"], preparation: { phase: "ready" } }] }) }).preparation.phase, "ready");
console.log("Desktop bridge: WAV contracts and explicit provider readiness PASS");
