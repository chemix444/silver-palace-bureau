// Non-admin filesystem permission helpers and directory writability checks.
"use strict";

const fs = require("node:fs");
const path = require("node:path");

const GAME_DIR_DENIED =
  "Cannot write to the game folder (it may be read-only or in Program Files). Move Silver Palace to a user-writable folder (e.g. C:\\Games), or grant your Windows account Write permission on the folder.";

const UPDATER_DIR_DENIED =
  "Cannot update in place because the Bureau install folder is not writable. Reinstall to a user-writable folder (such as %LOCALAPPDATA%\\Programs) or run the new installer manually.";

function isPermissionError(err) {
  return !!err && (err.code === "EPERM" || err.code === "EACCES");
}

function gameDirError(err) {
  return isPermissionError(err) ? new Error(GAME_DIR_DENIED) : err;
}

/** Non-destructive write check on a Bureau-owned directory (probes real ACLs on Windows and POSIX). */
function isDirWritable(dir) {
  if (!dir) return false;
  try {
    if (!fs.existsSync(dir)) return false;
    const probe = path.join(
      dir,
      `.bureau-write-test-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}.tmp`
    );
    const fd = fs.openSync(probe, "wx");
    try {
      fs.closeSync(fd);
    } finally {
      fs.rmSync(probe, { force: true });
    }
    return true;
  } catch {
    return false;
  }
}

module.exports = { GAME_DIR_DENIED, UPDATER_DIR_DENIED, isPermissionError, gameDirError, isDirWritable };
