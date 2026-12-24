const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const file = "static/arabic-learning-library.js";
let source = fs.readFileSync(file, "utf8");
const anchor = '  const root=document.getElementById("arabicLibrary");';
assert.ok(source.includes(anchor), "library bootstrap anchor must exist");
source = source.replace(anchor, "  globalThis.__LESSONS__ = lessons;\n  globalThis.__SIMPLE_GUIDES__ = simpleGuides;\n" + anchor);
const context = { document: { getElementById: () => null } };
vm.runInNewContext(source, context, { filename: file });
const lessons = context.__LESSONS__;
assert.ok(Array.isArray(lessons), "lessons must be an array");
assert.ok(lessons.length >= 100, "curriculum must contain at least 100 substantive lessons");

const ids = new Set();
const fields = new Set();
const simpleGuides = context.__SIMPLE_GUIDES__;
assert.ok(simpleGuides && Object.keys(simpleGuides).length >= 15, "core lessons need dedicated simplified walkthroughs");
for (const [id, guide] of Object.entries(simpleGuides)) {
  assert.ok(lessons.some(lesson => lesson.id === id), `simplified walkthrough references unknown lesson: ${id}`);
  assert.ok(guide.simple && guide.example && guide.mistake && guide.summary, `${id} needs a plain explanation, worked example, common mistake and summary`);
  assert.ok(Array.isArray(guide.steps) && guide.steps.length >= 3, `${id} needs step-by-step teaching`);
}
for (const [index, lesson] of lessons.entries()) {
  assert.ok(lesson.id && typeof lesson.id === "string", `lesson ${index} needs an id`);
  assert.ok(!ids.has(lesson.id), `duplicate lesson id: ${lesson.id}`);
  ids.add(lesson.id);
  assert.ok(lesson.field && typeof lesson.field === "string", `${lesson.id} needs a field`);
  fields.add(lesson.field);
  assert.ok(lesson.title && lesson.goal && lesson.refs, `${lesson.id} needs title, goal and references`);
  assert.ok(Array.isArray(lesson.body) && lesson.body.length >= 3, `${lesson.id} needs at least three explanatory sections`);
  for (const section of lesson.body) {
    assert.ok(Array.isArray(section) && section.length === 2 && section.every(Boolean), `${lesson.id} has an incomplete explanation section`);
  }
  assert.ok(lesson.quiz && lesson.quiz.q && Array.isArray(lesson.quiz.choices), `${lesson.id} needs a quiz`);
  assert.ok(Number.isInteger(lesson.quiz.answer) && lesson.quiz.answer >= 0 && lesson.quiz.answer < lesson.quiz.choices.length, `${lesson.id} has an invalid quiz answer`);
  assert.ok(lesson.quiz.why, `${lesson.id} needs an explanatory answer`);
}
for (const required of ["النحو", "الصرف", "البلاغة", "البلاغة والبيان", "البديع", "الإملاء والكتابة", "الأصوات وفقه اللغة", "اللسانيات وعلم اللغة", "المعجم وفقه اللغة", "العروض والقافية", "علم الكلام", "مناهج البحث اللغوي"]) {
  assert.ok(fields.has(required), `missing curriculum path: ${required}`);
}
process.stdout.write(`Validated ${lessons.length} lessons across ${fields.size} learning paths.\\n`);
