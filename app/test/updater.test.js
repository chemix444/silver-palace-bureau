const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const updater = require("../src/main/updater");

const release = { tag_name: "v1.10.0", draft: false, prerelease: false };

test("only stable newer releases from this fork are offered as a GitHub link", () => {
  const res = updater.offer(release, "1.9.9");
  assert.deepEqual(res, {
    latest: "1.10.0",
    available: true,
    url: "https://github.com/chemix444/silver-palace-bureau/releases/tag/v1.10.0",
  });
  assert.equal("file" in res, false);
  for (const tag_name of ["v1.9.9", "v1.9.8", "v2.0.0-beta", "v2.0.0/other", ""]) {
    assert.equal(updater.offer({ tag_name }, "1.9.9"), null);
  }
  assert.equal(updater.offer({ ...release, prerelease: true }, "1.0.0"), null);
  assert.equal(updater.offer({ ...release, draft: true }, "1.0.0"), null);
  assert.equal(updater.offer(null, "1.0.0"), null);
});

test("no background update helper or PowerShell installer script is shipped", () => {
  assert.equal(updater.prepare, undefined);
  assert.equal(updater.download, undefined);
  assert.equal(updater.handoff, undefined);
  assert.equal(fs.existsSync(path.join(__dirname, "../src/main/install-update.ps1")), false);
});
