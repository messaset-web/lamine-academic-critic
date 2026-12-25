const assert = require("node:assert/strict");
const fs = require("node:fs");

const html = fs.readFileSync("templates/index.html", "utf8");
const app = fs.readFileSync("static/app.js", "utf8");
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
const idSet = new Set(ids);
const duplicates = ids.filter((id, index) => ids.indexOf(id) !== index);
assert.deepEqual([...new Set(duplicates)], [], "HTML IDs must be unique across all workspaces");

const workspaces = [
  ["arabicLibrary", "مكتبة علوم اللغة العربية"],
  ["researchLab", "researchLabTitle"],
  ["languageTools", "languageToolsTitle"],
  ["bookStudio", "bookStudioTitle"]
];
for (const [sectionId, labelId] of workspaces) {
  const section = html.match(new RegExp(\`<section\\b(?=[^>]*\\bid="\${sectionId}")[^>]*>\`));
  assert.ok(section, \`workspace section is missing: \${sectionId}\`);
  if (sectionId !== "arabicLibrary") {
    assert.ok(section[0].includes(\`aria-labelledby="\${labelId}"\`), \`\${sectionId} must expose its visible heading as its accessible name\`);
    assert.ok(idSet.has(labelId), \`\${sectionId} heading ID is missing: \${labelId}\`);
  } else {
    assert.ok(section[0].includes('aria-label="مكتبة علوم اللغة العربية"'), "Arabic curriculum workspace must have an accessible name");
  }
}

const labelTargets = [...html.matchAll(/<label\b[^>]*\bfor="([^"]+)"/g)].map(match => match[1]);
for (const target of labelTargets) {
  assert.ok(idSet.has(target), \`label points to a missing control: \${target}\`);
}

const quickAccessTargets = [...app.matchAll(/target:"([^"]+)"/g)].map(match => match[1]);
assert.ok(quickAccessTargets.length >= 8, "unified quick access must retain its core task shortcuts");
for (const target of quickAccessTargets) {
  assert.ok(idSet.has(target), \`quick access points to a missing workspace control: \${target}\`);
}
assert.equal((html.match(/<main\b/g) || []).length, 1, "page must retain one primary main landmark");
assert.equal((html.match(/<\/main>/g) || []).length, 1, "main landmark must be closed exactly once");

console.log("Workspace landmarks, accessible names, labels, and quick-access targets are valid.");
