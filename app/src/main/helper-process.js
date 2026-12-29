// Start helper.exe directly as the current user (no UAC elevation or PowerShell wrapper).
"use strict";

const { spawn } = require("node:child_process");
const path = require("node:path");

// Resolves to the new process id, or 0 when spawning fails (reason in log).
function startHelper(exe, args, log = () => {}, spawnFn = spawn) {
  return new Promise((resolve) => {
    let settled = false;
    const done = (pid) => {
      if (settled) return;
      settled = true;
      resolve(pid);
    };
    let child;
    try {
      child = spawnFn(exe, args, {
        cwd: path.dirname(exe),
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      });
    } catch (err) {
      log(`start failed: ${err && err.message ? err.message : String(err)}`);
      return done(0);
    }
    if (!child) {
      log("start failed: no process");
      return done(0);
    }
    const finish = () => {
      const pid = Number(child.pid) || 0;
      if (!pid) {
        log("start failed: no pid");
        return done(0);
      }
      try {
        if (typeof child.unref === "function") child.unref();
      } catch {}
      done(pid);
    };
    if (typeof child.once === "function") {
      child.once("error", (err) => {
        log(`start failed: ${err && err.message ? err.message : String(err)}`);
        done(0);
      });
      child.once("spawn", finish);
    } else {
      finish();
    }
  });
}

module.exports = { startHelper };
