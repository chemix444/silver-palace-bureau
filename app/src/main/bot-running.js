"use strict";
const fs = require("node:fs");
const path = require("node:path");

// Helpers write pid.txt right after spawning. A later process reusing the same
// numeric ID cannot be that helper. Query only process times with minimal access
// rights (PROCESS_QUERY_LIMITED_INFORMATION), requiring no elevated privileges.
function windowsStartTime() {
  const kernel = require("koffi").load("kernel32.dll");
  const open = kernel.func("void * __stdcall OpenProcess(uint32_t, int, uint32_t)");
  const times = kernel.func("int __stdcall GetProcessTimes(void *, _Out_ uint64_t *, _Out_ uint64_t *, _Out_ uint64_t *, _Out_ uint64_t *)");
  const close = kernel.func("int __stdcall CloseHandle(void *)");
  return pid => {
    const handle = open(0x1000, 0, pid); // PROCESS_QUERY_LIMITED_INFORMATION
    if (!handle) return null;
    try {
      const created = [null];
      if (!times(handle, created, [null], [null], [null])) return null;
      return Number(created[0]) / 10000 - 11644473600000;
    } finally { close(handle); }
  };
}

let started;
if (process.platform === "win32") {
  try { started = windowsStartTime(); } catch { /* Native bindings unavailable. */ }
}

module.exports = function botRunning(dir) {
  const file = path.join(dir, "pid.txt");
  return () => {
    try {
      const pid = Number(fs.readFileSync(file, "utf8"));
      if (!Number.isSafeInteger(pid) || pid <= 0 || pid > 0xffffffff) return false;
      try { process.kill(pid, 0); } catch (e) { if (e.code !== "EPERM") return false; }
      const created = started?.(pid);
      return created == null || created <= fs.statSync(file).mtimeMs + 20;
    } catch { return false; }
  };
};
