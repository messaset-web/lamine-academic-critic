const assert = require("node:assert/strict");
const fs = require("node:fs");

const html = fs.readFileSync("templates/index.html", "utf8");
const app = fs.readFileSync("static/app.js", "utf8");
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
const idSet = new Set(ids);
const duplicates = [...new Set(ids.filter((id, index) => ids.indexOf(id) !== index))];
assert.deepEqual(duplicates, [], "HTML IDs must be unique across all workspaces");

const workspaces = [
  ["arabicLibrary", "مكتبة علوم اللغة العربية"],
  ["researchLab", "researchLabTitle"],
  ["languageTools", "languageToolsTitle"],
  ["bookStudio", "bookStudioTitle"]
];
for (const [sectionId, labelId] of workspaces) {
  const section = html.match(new RegExp('<section\\b(?=[^>]*\\bid="' + sectionId + '")[^>]*>'));
  assert.ok(section, "workspace section is missing: " + sectionId);
  if (sectionId !== "arabicLibrary") {
    assert.ok(section[0].includes('aria-labelledby="' + labelId + '"'), sectionId + " must expose its visible heading as its accessible name");
    assert.ok(idSet.has(labelId), sectionId + " heading ID is missing: " + labelId);
  } else {
    assert.ok(section[0].includes('aria-label="مكتبة علوم اللغة العربية"'), "Arabic curriculum workspace must have an accessible name");
  }
}

const labelTargets = [...html.matchAll(/<label\b[^>]*\bfor="([^"]+)"/g)].map(match => match[1]);
for (const target of labelTargets) {
  assert.ok(idSet.has(target), "label points to a missing control: " + target);
}

const quickAccessTargets = [...app.matchAll(/target:"([^"]+)"/g)].map(match => match[1]);
assert.ok(quickAccessTargets.length >= 8, "unified quick access must retain its core task shortcuts");
for (const target of quickAccessTargets) {
  assert.ok(idSet.has(target), "quick access points to a missing workspace control: " + target);
}
assert.equal((html.match(/<main\b/g) || []).length, 1, "page must retain one primary main landmark");
assert.equal((html.match(/<\/main>/g) || []).length, 1, "main landmark must be closed exactly once");

// The observatory must ignore repeated submissions while one search is pending.
assert.ok(app.includes("let researchInFlight = false;"), "research handler must track an in-flight request");
assert.ok(app.includes("if (researchInFlight) return;"), "research handler must block duplicate submissions");
assert.ok(app.includes("researchInFlight = true;"), "research handler must lock before starting the request");
assert.ok(app.includes("researchInFlight = false;"), "research handler must release the lock in finally");

console.log("Workspace landmarks, accessible names, labels, and quick-access targets are valid.");

const mainStart = html.indexOf("<main");
const mainEnd = html.indexOf("</main>");
assert.ok(mainStart >= 0 && mainEnd > mainStart, "primary main landmark must wrap its content");
for (const workspaceId of ["literaryWorkspace", "arabicLibrary", "researchLab", "languageTools", "bookStudio"]) {
  const workspacePosition = html.indexOf('id="' + workspaceId + '"');
  assert.ok(workspacePosition > mainStart && workspacePosition < mainEnd, workspaceId + " must be inside the primary main landmark");
}
assert.ok(html.indexOf('id="literaryWorkspace"') < html.indexOf('id="arabicLibrary"'), "literary workspace must precede the learning library");
assert.ok(html.indexOf('id="arabicLibrary"') < html.indexOf('id="researchLab"'), "learning library must precede the observatory");
assert.ok(html.indexOf('id="researchLab"') < html.indexOf('id="languageTools"'), "observatory must precede language tools");
assert.ok(html.indexOf('id="languageTools"') < html.indexOf('id="bookStudio"'), "language tools must precede Book Studio");
assert.ok(html.includes('id="literaryWorkspaceTitle"'), "literary workspace must have a visible heading");
assert.ok(app.includes('target:"literaryText",section:"literaryWorkspace"'), "quick access must reveal the complete literary workspace before focusing its input");
assert.ok(app.includes('target:"chooseDocument",section:"literaryWorkspace"'), "quick file import must reveal the complete literary workspace");

const explicitLabels = new Set([...html.matchAll(/<label\b[^>]*\bfor="([^"]+)"/g)].map(match => match[1]));
const visibleFields = [...html.matchAll(/<(input|textarea|select)\b([^>]*)>/g)].filter(match => {
  const attrs = match[2];
  return !/\btype="hidden"/.test(attrs) && !/\bhidden(?:[ =]|$)/.test(attrs);
});
for (const field of visibleFields) {
  const attrs = field[2];
  const id = attrs.match(/\bid="([^"]+)"/)?.[1];
  if (!id) continue;
  const hasExplicitName = explicitLabels.has(id) || /\baria-label=/.test(attrs) || /\baria-labelledby=/.test(attrs);
  const before = html.slice(0, field.index);
  const wrappedCheckbox = /type="checkbox"/.test(attrs) && before.lastIndexOf("<label") > before.lastIndexOf("</label>");
  assert.ok(hasExplicitName || wrappedCheckbox, "visible form control must have a programmatic label: " + id);
}
\nassert.ok(app.includes("research-source-details"), "source bibliographic metadata must be collapsible");\nassert.ok(app.includes("research-source-summary"), "source cards must show a concise verification summary");\n