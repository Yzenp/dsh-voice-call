import { execFile } from "node:child_process";
export function stopOwnedChild(child, { platform = process.platform, execute = execFile, timeoutMs = 3e3 } = {}) {
  if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve(true);
  if (!Number.isInteger(child.pid) || child.pid <= 0) return Promise.resolve(false);
  return new Promise((resolve) => {
    let finished = false;
    const finish = (ok) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      child.removeListener("exit", onExit);
      resolve(ok);
    };
    const onExit = () => finish(true);
    const timer = setTimeout(() => finish(child.exitCode !== null || child.signalCode !== null), timeoutMs);
    child.once("exit", onExit);
    try {
      if (platform === "win32") {
        execute("taskkill", ["/PID", String(child.pid), "/T", "/F"], { windowsHide: true }, (error) => {
          if (error) finish(false);
        });
      } else if (!child.kill()) finish(false);
    } catch {
      finish(false);
    }
  });
}
