import fs from "node:fs";
import path from "node:path";
export class SyncLedger {
  constructor(file) {
    this.file = file;
    this.state = { seen: [], steps: {} };
    if (file) {
      try {
        this.state = JSON.parse(fs.readFileSync(file, "utf8"));
      } catch (e) {
        if (e.code !== "ENOENT") throw e;
      }
    }
    this.seen = new Set(this.state.seen);
  }
  has(key) {
    return this.seen.has(key);
  }
  nextStep(target, parsed) {
    return Math.max(parsed || 0, (this.state.steps[target] || 0) + 1);
  }
  commit(key, target, step) {
    const next = { seen: key ? [...this.seen, key] : [...this.seen], steps: { ...this.state.steps, ...step ? { [target]: step } : {} } };
    if (this.file) {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = this.file + ".tmp";
      fs.writeFileSync(tmp, JSON.stringify(next));
      fs.renameSync(tmp, this.file);
    }
    this.state = next;
    if (key) this.seen.add(key);
  }
}
