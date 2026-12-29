// Start/stop the Scarlet Gambit player (`helper.exe gambit`, automation/tasks/gambit.py) without elevation
// (helper-process.js). Stops through a flag file.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { startHelper } = require("./helper-process");

// launch: helper-process.startHelper, replaceable in tests.
module.exports = function gambitBot(botDir, stateDir, log = () => {}, launch = startHelper) {
  const dir = path.join(stateDir, "gambit");
  const exe = path.join(botDir, "helper.exe");
  const pidFile = path.join(dir, "pid.txt");
  const stopFile = path.join(dir, "stop");
  const statusFile = path.join(dir, "status.json");
  let starting = false; // from the click until the process spawns and pid.txt is written

  const running = require("./bot-running")(dir);

  function state() {
    const on = running();
    let st = {};
    try { st = JSON.parse(fs.readFileSync(statusFile, "utf8")); } catch {}
    return {
      available: fs.existsSync(exe),
      running: on,
      starting: starting && !on,
      stopping: on && fs.existsSync(stopFile),
      phase: on ? st.phase || "starting" : "off",
      detail: st.detail || "",
      uipiBlocked: !!st.uipiBlocked,
      level: st.level || 0,
      wins: st.wins || 0,
      losses: st.losses || 0,
      logDir: dir,
    };
  }

  async function start() {
    if (running() || starting) return state();
    fs.mkdirSync(dir, { recursive: true });
    for (const f of [stopFile, statusFile]) fs.rmSync(f, { force: true });
    const args = ["gambit", "--live-dir", dir];
    starting = true;
    const pid = await launch(exe, args, (m) => log(`gambit player ${m}`));
    starting = false;
    if (!pid) return { ...state(), error: "Could not start Scarlet Gambit." };
    fs.writeFileSync(pidFile, String(pid));
    log(`gambit player started (pid=${pid})`);
    return state();
  }

  function stop() {
    if (running() && !fs.existsSync(stopFile)) {
      fs.writeFileSync(stopFile, "stop");
      log("gambit player stop requested");
    }
    return state();
  }

  return { state, start, stop, busy: () => running() || starting };
};
