import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { SyncLedger } from "../plugin/lib/sync-ledger.js";
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "voice-ledger-"));
const file = path.join(dir, "sync.json");
try {
  const first = new SyncLedger(file);
  assert.equal(first.has("session:call:turn"), false);
  first.commit("session:call:turn", "session", 4);
  const restarted = new SyncLedger(file);
  assert.equal(restarted.has("session:call:turn"), true);
  assert.equal(restarted.nextStep("session", 2), 5);
  assert.equal(restarted.nextStep("other", 2), 2);
  console.log("Durable turn deduplication and step recovery PASS");
} finally {
  fs.unlinkSync(file);
  fs.rmdirSync(dir);
}
