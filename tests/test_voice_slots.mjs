import fs from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import assert from "node:assert/strict";
const path = process.argv[2] || fileURLToPath(new URL("../plugin/lib/client.js", import.meta.url));
let plugin;
vm.runInNewContext(fs.readFileSync(path, "utf8"), { window: { __ModuleLoader__: { load: (d) => plugin = d.factory((name) => {
  if (name === "react") return {};
  if (name === "@deepseek-ai/dsh-client-ui-primitives") return { Button() {
  }, Tooltip() {
  }, Modal() {
  } };
  throw new Error("unexpected require " + name);
}) } }, console, document: { createElement: () => ({ dataset: {}, remove() {
} }), head: { appendChild() {
} } } });
for (const deferred of [false, true]) {
  const callbacks = [];
  const entries = [];
  const ctx = { slots: { inject: (name, fn) => {
    if (deferred) callbacks.push(fn);
    else fn();
  }, register: (options) => {
    assert.notEqual(options.name, "conversation.input.activity", "must never occupy the official single microphone seat");
    entries.push(options);
    return () => {
    };
  } } };
  plugin.apply(ctx);
  for (const f of callbacks) f();
  assert.deepEqual(entries.map((x) => x.name), ["conversation.input.right", "shell.overlay"]);
  assert.equal(entries[0].inject("session-test").callSessionId, "session-test");
  const broken = [];
  plugin.apply({ slots: { inject: (_n, f) => broken.push(f), register: () => {
    throw new Error("host contract changed");
  } } });
  for (const f of broken) assert.doesNotThrow(f, "deferred registration must not fail its declaring owner");
}
console.log("Client registration: list seat, session binding, synchronous and deferred failures PASS");
let unavailable;
vm.runInNewContext(fs.readFileSync(path, "utf8"), { window: { __ModuleLoader__: { load: (d) => unavailable = d.factory((name) => {
  if (name === "react") return {};
  throw new Error("missing host primitives");
}) } }, console });
assert.doesNotThrow(() => unavailable.apply({ slots: { inject() {
  throw new Error("must not register unavailable UI");
}, register() {
} } }));
console.log("Missing host UI dependency: contained without failing web boot PASS");
