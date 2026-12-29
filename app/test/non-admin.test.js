// npm test — non-admin helper launching, launcher fallback, read-only permissions, updater & packaging guards.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");

const { startHelper } = require("../src/main/helper-process");
const { GAME_DIR_DENIED, UPDATER_DIR_DENIED, gameDirError, isDirWritable } = require("../src/main/fs-errors");
const { NativeMods, canWriteGameDir, createWinDirWritable } = require("../src/main/native-mods");
const { ModSession, defaultSpawnLauncher } = require("../src/main/mod-session");
const { setCategory } = require("../src/main/marker-legend");
const updater = require("../src/main/updater");
const coffeeBot = require("../src/main/coffee-bot");
const combatBot = require("../src/main/combat-bot");
const hilbertBot = require("../src/main/hilbert-bot");
const gambitBot = require("../src/main/gambit-bot");

const APP_DIR = path.resolve(__dirname, "..");
const UIPI_PAUSE_REASON = "Silver Palace is running as administrator — restart the game without administrator rights for automation.";
const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");

test("startHelper spawns directly without PowerShell or RunAs, sets windowsHide/detached/cwd, and unrefs", async () => {
  const calls = [];
  let unrefCalled = false;
  const fakeSpawn = (exe, args, opts) => {
    calls.push({ exe, args, opts });
    const child = new EventEmitter();
    child.pid = 43210;
    child.unref = () => { unrefCalled = true; };
    process.nextTick(() => child.emit("spawn"));
    return child;
  };
  const logs = [];
  const pid = await startHelper("/opt/bureau/bot/helper.exe", ["combat", "--start-enabled"], (m) => logs.push(m), fakeSpawn);
  assert.equal(pid, 43210);
  assert.equal(unrefCalled, true);
  assert.equal(logs.length, 0);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].exe, "/opt/bureau/bot/helper.exe");
  assert.deepEqual(calls[0].args, ["combat", "--start-enabled"]);
  assert.equal(calls[0].opts.cwd, "/opt/bureau/bot");
  assert.equal(calls[0].opts.detached, true);
  assert.equal(calls[0].opts.stdio, "ignore");
  assert.equal(calls[0].opts.windowsHide, true);
});

test("startHelper handles synchronous throws, async error events, and real missing executables cleanly", async () => {
  const logs = [];
  const syncPid = await startHelper("/x/helper.exe", [], (m) => logs.push(m), () => {
    throw Object.assign(new Error("spawn denied"), { code: "EACCES" });
  });
  assert.equal(syncPid, 0);
  assert.match(logs.at(-1), /spawn denied/);

  const asyncPid = await startHelper("/x/helper.exe", [], (m) => logs.push(m), () => {
    const child = new EventEmitter();
    process.nextTick(() => child.emit("error", Object.assign(new Error("not found"), { code: "ENOENT" })));
    return child;
  });
  assert.equal(asyncPid, 0);
  assert.match(logs.at(-1), /not found/);

  const missingPid = await startHelper(path.join(os.tmpdir(), "no-such-bureau-helper-xyz.exe"), [], (m) => logs.push(m));
  assert.equal(missingPid, 0);

  const realPid = await startHelper(process.execPath, ["-e", "process.exit(0)"], (m) => logs.push(m));
  assert.ok(Number.isInteger(realPid) && realPid > 0);
});

test("all 4 helper bots accept injectable launcher, drop UAC errors, and surface uipiBlocked", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-bots-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const failLaunch = async () => 0;

  const coffee = coffeeBot(root, root, () => {}, failLaunch);
  const combat = combatBot(root, root, () => {}, failLaunch);
  const hilbert = hilbertBot(root, root, () => {}, failLaunch);
  const gambit = gambitBot(root, root, () => {}, failLaunch);

  for (const res of [await coffee.start(0), await combat.start({}), await hilbert.start({}), await gambit.start()]) {
    assert.ok(res.error);
    assert.doesNotMatch(res.error, /permission prompt|UAC|administrator/i);
  }

  // Verify uipiBlocked surfaces in state() for all 4 bots when written by helper.exe
  for (const [sub, payload] of [
    ["coffee", { uipiBlocked: true }],
    ["combat", { state: "paused", enabled: true, pauseReason: UIPI_PAUSE_REASON, uipiBlocked: true }],
    ["hilbert", { phase: "paused", detail: UIPI_PAUSE_REASON, uipiBlocked: true }],
    ["gambit", { phase: "paused", detail: UIPI_PAUSE_REASON, uipiBlocked: true }],
  ]) {
    const dir = path.join(root, sub);
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, "pid.txt"), String(process.pid));
    fs.writeFileSync(path.join(dir, "status.json"), JSON.stringify(payload));
  }
  assert.equal(coffee.state().uipiBlocked, true);
  assert.equal(combat.state().uipiBlocked, true);
  assert.equal(combat.state().pauseReason, UIPI_PAUSE_REASON);
  assert.equal(hilbert.state().uipiBlocked, true);
  assert.equal(hilbert.state().detail, UIPI_PAUSE_REASON);
  assert.equal(gambit.state().uipiBlocked, true);
  assert.equal(gambit.state().detail, UIPI_PAUSE_REASON);
});

test("defaultSpawnLauncher spawns directly and falls back to openPath only on EACCES / Win32 740", async () => {
  const spawned = [];
  const opened = [];
  let unrefCalled = false;

  // 1. Normal unprivileged direct spawn succeeds without openPath
  await defaultSpawnLauncher("/games/SilverPalace/Launcher.exe", {
    spawnFn: (exe, args, opts) => {
      spawned.push({ exe, args, opts });
      const child = new EventEmitter();
      child.unref = () => { unrefCalled = true; };
      process.nextTick(() => child.emit("spawn"));
      return child;
    },
    openPath: async (p) => { opened.push(p); return ""; },
  });
  assert.equal(spawned.length, 1);
  assert.equal(spawned[0].exe, "/games/SilverPalace/Launcher.exe");
  assert.equal(spawned[0].opts.detached, true);
  assert.equal(unrefCalled, true);
  assert.equal(opened.length, 0);

  // 2. Async EACCES falls back to openPath
  await defaultSpawnLauncher("/games/SilverPalace/Launcher.exe", {
    spawnFn: () => {
      const child = new EventEmitter();
      process.nextTick(() => child.emit("error", Object.assign(new Error("EACCES"), { code: "EACCES" })));
      return child;
    },
    openPath: async (p) => { opened.push(p); return ""; },
  });
  assert.deepEqual(opened, ["/games/SilverPalace/Launcher.exe"]);

  // 3. Sync errno 740 (ERROR_ELEVATION_REQUIRED) falls back to openPath
  await defaultSpawnLauncher("/games/SilverPalace/Launcher.exe", {
    spawnFn: () => { throw Object.assign(new Error("elevation required"), { errno: 740 }); },
    openPath: async (p) => { opened.push(p); return ""; },
  });
  assert.equal(opened.length, 2);

  // 4. openPath returning an error string rejects cleanly
  await assert.rejects(
    () => defaultSpawnLauncher("/games/SilverPalace/Launcher.exe", {
      spawnFn: () => { throw Object.assign(new Error("EACCES"), { code: "EACCES" }); },
      openPath: async () => "Shell failed",
    }),
    /Shell failed/
  );

  // 5. Non-elevation ENOENT rejects directly without calling openPath
  const openedBefore = opened.length;
  await assert.rejects(
    () => defaultSpawnLauncher("/games/missing/Launcher.exe", {
      spawnFn: () => {
        const child = new EventEmitter();
        process.nextTick(() => child.emit("error", Object.assign(new Error("missing"), { code: "ENOENT" })));
        return child;
      },
      openPath: async (p) => { opened.push(p); return ""; },
    }),
    /missing/
  );
  assert.equal(opened.length, openedBefore);
});

test("permission errors in fs-errors, native-mods, marker-legend, and mod-session give non-admin guidance", async (t) => {
  for (const code of ["EACCES", "EPERM"]) {
    const mapped = gameDirError(Object.assign(new Error("denied"), { code }));
    assert.equal(mapped.message, GAME_DIR_DENIED);
    assert.doesNotMatch(mapped.message, /run.*as administrator/i);
  }

  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-ro-"));
  const game = path.join(root, "Silver Palace");
  const bin = path.join(game, "SilverPalace", "Binaries", "Win64");
  const savedBureau = path.join(game, "SilverPalace", "Saved", "Bureau");
  const paks = path.join(game, "SilverPalace", "Content", "Paks");
  fs.mkdirSync(bin, { recursive: true });
  fs.mkdirSync(savedBureau, { recursive: true });
  fs.mkdirSync(paks, { recursive: true });
  fs.writeFileSync(path.join(bin, "SilverPalaceClient-Win64-Shipping.exe"), "exe");
  fs.writeFileSync(path.join(root, "Launcher.exe"), "launcher");
  const offFlag = path.join(savedBureau, "chestMarkers.off");
  fs.writeFileSync(offFlag, "");

  const modsDir = path.join(root, "mods");
  const buildDir = path.join(modsDir, "chest-markers", "build");
  fs.mkdirSync(buildDir, { recursive: true });
  fs.writeFileSync(path.join(buildDir, "m.pak"), "markers");
  fs.writeFileSync(path.join(buildDir, "SHA256SUMS.json"), JSON.stringify({ files: { "m.pak": { sha256: sha("markers") } } }));

  t.after(() => {
    for (const p of [savedBureau, paks, bin, game]) {
      try { fs.chmodSync(p, 0o755); } catch {}
    }
    fs.rmSync(root, { recursive: true, force: true });
  });

  const nm = new NativeMods(modsDir, () => {}, { gameDir: game, stateDir: path.join(root, "state"), checkGameRunning: async () => false });
  assert.equal(canWriteGameDir(game), true);
  assert.equal((await nm.getState()).gameDirWritable, true);

  // Make game dirs read-only (only effective when running non-root, which is true for antigravity)
  if (typeof process.getuid === "function" && process.getuid() !== 0) {
    fs.chmodSync(savedBureau, 0o555);
    fs.chmodSync(paks, 0o555);
    fs.chmodSync(game, 0o555);

    assert.equal(canWriteGameDir(game), false);
    assert.equal((await nm.getState()).gameDirWritable, false);

    // clearLiveFlags must never throw unhandled on read-only Saved/Bureau
    assert.doesNotThrow(() => nm.clearLiveFlags());

    // marker-legend.setCategory maps EACCES to GAME_DIR_DENIED
    assert.throws(() => setCategory(savedBureau, "chests", false), (err) => err.message === GAME_DIR_DENIED);

    // native-mods auroraMode sync maps EACCES to GAME_DIR_DENIED
    nm.auroraMode = true;
    const res = await nm.setDesired("chestMarkers", true);
    assert.equal(res.ok, false);
    assert.equal(res.error, GAME_DIR_DENIED);
    nm.auroraMode = false;

    // mod-session deploy maps EACCES to GAME_DIR_DENIED
    const fake = {
      "Everlight.asi": "asi",
      "Configurations/Everlight.sig": "[Everlight]\nFolder = AuroraMods\n",
      "Wrappers/dbghelp.dll": "dll",
      "Wrappers/winhttp.dll": "dll2",
      "Wrappers/winmm.dll": "dll3",
    };
    const pin = { source: "test", commit: "a".repeat(40), files: Object.fromEntries(Object.entries(fake).map(([k, v]) => [k, sha(v)])) };
    await nm.setDesired("chestMarkers", true);
    const ms = new ModSession(path.join(root, "state"), nm, () => {}, {
      everlight: pin,
      trustedExe: sha("exe"),
      download: async (url) => Buffer.from(fake[url.split("/Bin/sp/")[1]]),
      checkGameRunning: async () => false,
      spawnLauncher: async () => {},
      retryDelayMs: 1,
    });
    const launchRes = await ms.launchModded();
    assert.equal(launchRes.ok, false);
    assert.equal(launchRes.error, GAME_DIR_DENIED);

    // stale cleanup on read-only game dir maps EACCES to GAME_DIR_DENIED
    fs.chmodSync(game, 0o755);
    const staleFile = path.join(game, "dbghelp.dll");
    fs.writeFileSync(staleFile, "dll");
    fs.chmodSync(game, 0o555);
    fs.writeFileSync(ms.stateFile, JSON.stringify({
      active: true,
      gameDir: game,
      deployedFiles: [{ path: staleFile, sha256: sha("dll") }],
    }));
    const cleanRes = await ms.recoverStale();
    assert.equal(cleanRes.ok, false);
    assert.equal(cleanRes.error, GAME_DIR_DENIED);
  }
});

test("createWinDirWritable checks real Windows NTFS FILE_ADD_FILE permission and closes valid handles", (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-winprobe-"));
  const game = path.join(root, "Silver Palace");
  const bin = path.join(game, "SilverPalace", "Binaries", "Win64");
  fs.mkdirSync(bin, { recursive: true });
  fs.writeFileSync(path.join(bin, "SilverPalaceClient-Win64-Shipping.exe"), "exe");
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));

  const createCalls = [];
  const closed = [];
  let nextHandle = 42;
  const probe = createWinDirWritable({
    CreateFileW: (...args) => { createCalls.push(args); return nextHandle; },
    CloseHandle: (h) => { closed.push(h); return true; },
  });

  // Valid handle -> returns true and closes handle, with exact FILE_ADD_FILE + FILE_FLAG_BACKUP_SEMANTICS flags
  assert.equal(canWriteGameDir(game, probe), true);
  assert.deepEqual(createCalls[0], [game, 0x0002, 0x0007, null, 3, 0x02000000, null]);
  assert.deepEqual(closed, [42]);

  // INVALID_HANDLE_VALUE (-1, -1n) and NULL (0) -> returns false and never calls CloseHandle
  for (const bad of [-1, -1n, 0, 0n]) {
    nextHandle = bad;
    assert.equal(canWriteGameDir(game, probe), false);
  }
  assert.deepEqual(closed, [42]);
});

test("updater.prepare refuses in-place update when install directory is not writable", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "bureau-upd-"));
  t.after(() => {
    try { fs.chmodSync(root, 0o755); } catch {}
    fs.rmSync(root, { recursive: true, force: true });
  });

  const file = { name: "Silver-Palace-Bureau-Setup.exe", size: 4, hash: sha("test"), url: "https://example.invalid/setup.exe" };
  const details = { exe: path.join(root, "Silver Palace Bureau.exe"), latest: "2.0.0", language: "en", logFile: path.join(root, "bureau.log") };

  assert.equal(isDirWritable(root), true);

  // Injected non-writable check aborts immediately before any download
  let progressCalled = false;
  await assert.rejects(
    () => updater.prepare(file, details, () => { progressCalled = true; }, async () => false, { checkWritable: () => false }),
    (err) => err.message === UPDATER_DIR_DENIED
  );
  assert.equal(progressCalled, false);

  if (typeof process.getuid === "function" && process.getuid() !== 0) {
    fs.chmodSync(root, 0o555);
    assert.equal(isDirWritable(root), false);
    await assert.rejects(
      () => updater.prepare(file, details, () => { progressCalled = true; }, async () => false),
      (err) => err.message === UPDATER_DIR_DENIED
    );
    assert.equal(progressCalled, false);
  }
});

test("static regression: package.json, app/src/, and i18n enforce zero elevation and translate all non-admin strings", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(APP_DIR, "package.json"), "utf8"));
  assert.equal(pkg.build.win.requestedExecutionLevel, "asInvoker");
  assert.equal(pkg.build.nsis.perMachine, false);
  assert.equal(pkg.build.nsis.allowElevation, false);
  assert.equal(pkg.homepage, "https://github.com/chemix444/silver-palace-bureau");
  assert.equal(pkg.repository, "github:chemix444/silver-palace-bureau");

  const mainSrc = fs.readFileSync(path.join(APP_DIR, "src", "main", "main.js"), "utf8");
  const updaterSrc = fs.readFileSync(path.join(APP_DIR, "src", "main", "updater.js"), "utf8");
  assert.match(mainSrc, /const REPO = "chemix444\/silver-palace-bureau";/);
  assert.match(updaterSrc, /const repo = "chemix444\/silver-palace-bureau";/);

  // elevated.js must be removed
  assert.equal(fs.existsSync(path.join(APP_DIR, "src", "main", "elevated.js")), false);
  assert.equal(fs.existsSync(path.join(APP_DIR, "src", "main", "helper-process.js")), true);

  // Scan all files under app/src for forbidden elevation or upstream-updater patterns
  const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    return e.isDirectory() ? walk(full) : [full];
  });
  const forbidden = [
    /-Verb\s+RunAs/i,
    /\bstartElevated\b/,
    /elevated\.js/,
    /requireAdministrator/,
    /highestAvailable/,
    /Windows permission prompt declined/i,
    /run (?:it|the Bureau) as administrator/i,
    /MurasakiYou\/silver-palace-bureau/i,
  ];
  for (const file of walk(path.join(APP_DIR, "src"))) {
    if (!/\.(js|ps1|html|json)$/i.test(file)) continue;
    const text = fs.readFileSync(file, "utf8");
    for (const re of forbidden) {
      assert.doesNotMatch(text, re, `${path.relative(APP_DIR, file)} matched forbidden pattern ${re}`);
    }
  }

  // Verify every canonical non-admin & UIPI string has a Simplified Chinese entry in i18n.js
  const i18nSrc = fs.readFileSync(path.join(APP_DIR, "src", "renderer", "js", "i18n.js"), "utf8");
  const zh = vm.runInNewContext(i18nSrc + ";ZH");
  for (const key of [
    "Could not start the bot.",
    "Could not start Combat Assist.",
    "Could not start Hilbert's Hotel.",
    "Could not start Scarlet Gambit.",
    GAME_DIR_DENIED,
    UPDATER_DIR_DENIED,
    UIPI_PAUSE_REASON,
  ]) {
    assert.ok(typeof zh[key] === "string" && zh[key].length > 0, `Missing ZH translation for: ${key}`);
  }
});
