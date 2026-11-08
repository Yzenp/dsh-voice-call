import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { stopOwnedChild } from "../plugin/lib/owned-child.js";
const fixture = () => Object.assign(new EventEmitter(), { pid: 12345, exitCode: null, signalCode: null });
const options = { platform: "win32", timeoutMs: 10 };
const failed = fixture();
assert.equal(await stopOwnedChild(failed, { ...options, execute: (_f, _a, _o, cb) => cb(new Error("denied")) }), false);
assert.equal(failed.listenerCount("exit"), 0);
assert.equal(await stopOwnedChild(fixture(), { ...options, execute() {
} }), false, "no exit confirmation cannot be reported as stopped");
const stopped = fixture();
assert.equal(await stopOwnedChild(stopped, { ...options, execute: (file, args, opts, cb) => {
  assert.equal(file, "taskkill");
  assert.deepEqual(args, ["/PID", "12345", "/T", "/F"]);
  assert.equal(opts.windowsHide, true);
  queueMicrotask(() => {
    stopped.exitCode = 0;
    stopped.emit("exit", 0);
    cb(null);
  });
} }), true);
assert.equal(stopped.listenerCount("exit"), 0);
assert.equal(await stopOwnedChild({ ...fixture(), pid: void 0 }, options), false);
assert.equal(await stopOwnedChild({ ...fixture(), exitCode: 0 }, options), true);
console.log("Owned process: confirmed exit, denied stop, timeout, invalid pid, listener cleanup PASS");
