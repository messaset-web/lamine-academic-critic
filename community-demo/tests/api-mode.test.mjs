import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const html = await readFile(new URL("../index.html", import.meta.url), "utf8");
const mode = await readFile(new URL("../api-mode.js", import.meta.url), "utf8");

test("API mode is opt-in and the existing local demo remains the default", () => {
  assert.match(html, /get\("mode"\)\s*!==\s*"api"/);
  assert.match(mode, /get\("mode"\)\s*===\s*"api"/);
  assert.match(html, /type="module" src="\.\/api-mode\.js"/);
});

test("API mode uses the isolated client and never persists the bearer token", () => {
  assert.match(mode, /new LiteraryCommunityApi\(\{ baseUrl \}\)/);
  assert.match(mode, /state\.api\.login\(/);
  assert.match(mode, /state\.api\.me\(\)/);
  assert.match(mode, /state\.api\.updateMe\(/);
  assert.match(mode, /clearSession\(\)/);
  assert.doesNotMatch(mode, /localStorage|sessionStorage/);
});

test("profile updates send only fields accepted by the backend schema", () => {
  assert.match(mode, /display_name:\s*\$\("api-display-name"\)\.value\.trim\(\)/);
  assert.match(mode, /bio:\s*\$\("api-bio"\)\.value\.trim\(\)/);
  assert.match(mode, /profile_visibility:\s*\$\("api-visibility"\)\.value/);
});
