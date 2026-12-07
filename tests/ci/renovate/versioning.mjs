// Copyright (c) 2026 Contributors to the Eclipse Foundation
// SPDX-License-Identifier: Apache-2.0
//
// Evaluate tags with Renovate's own versioning implementation.
// test_extract.py runs this inside the Renovate image, so the
// versioning string is compiled by the same regex engine as in production.
//
// Input (first argument, JSON):
//   {"versioning": "regex:...", "checks": [{"tag": "...", "current": "..."}]}
// Output (stdout, JSON): one result per check, in the same order:
//   {"isVersion": bool, "isCompatible": bool, "major": n, "minor": n, "patch": n}

const { get } = await import('/usr/local/renovate/dist/modules/versioning/index.js');

const { versioning, checks } = JSON.parse(process.argv[2]);
const api = get(versioning);

const results = checks.map(({ tag, current }) => {
  const isVersion = api.isVersion(tag);
  return {
    isVersion,
    // Renovate only offers a tag as update when it is compatible with the
    // current version; for this config, compatible means the same component.
    isCompatible: api.isCompatible(tag, current),
    major: isVersion ? api.getMajor(tag) : null,
    minor: isVersion ? api.getMinor(tag) : null,
    patch: isVersion ? api.getPatch(tag) : null,
  };
});

console.log(JSON.stringify(results));
