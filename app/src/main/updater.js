"use strict";

const repo = "chemix444/silver-palace-bureau";
const home = "https://github.com/" + repo + "/releases";

function offer(json, current) {
  const tag = json && json.tag_name;
  if (!tag || json.draft || json.prerelease || !/^v\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(tag)) return null;
  const latest = tag.slice(1);
  const local = current.split(".").map(Number);
  if (!(latest.split(".").reduce((d, n, i) => d || Number(n) - local[i], 0) > 0)) return null;
  return { latest, available: true, url: home + "/tag/" + tag };
}

module.exports = { offer, repo, home };
