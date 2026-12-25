const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const file = "static/arabic-learning-library.js";
let source = fs.readFileSync(file, "utf8");
const anchor = '  const root=document.getElementById("arabicLibrary");';
assert.ok(source.includes(anchor), "library bootstrap anchor must exist");
source = source.replace(anchor, "  globalThis.__LESSONS__ = lessons;\n  globalThis.__SIMPLE_GUIDES__ = simpleGuides;\n  globalThis.__DEEP_LESSONS__ = deepLessons;\n" + anchor);
const context = { document: { getElementById: () => null } };
vm.runInNewContext(source, context, { filename: file });
const lessons = context.__LESSONS__;
assert.ok(Array.isArray(lessons), "lessons must be an array");
assert.ok(lessons.length >= 100, "curriculum must contain at least 100 substantive lessons");
const titleKeys = lessons.map(item => `${item.field}|${item.title.trim()}`);
assert.equal(new Set(titleKeys).size, titleKeys.length, "lesson titles must be unique within each learning field; specialize overlapping lessons instead of duplicating them");

assert.equal(lessons.filter(x => x.field === "النحو").length, 55, "grammar track must remain independently selectable");
assert.equal(lessons.filter(x => x.field === "الصرف").length, 40, "morphology track must remain independently selectable");
assert.ok(!/id="arabicLibraryLesson"/.test(fs.readFileSync("templates/index.html","utf8")), "old mixed lesson selector must be removed");
const markup = fs.readFileSync("templates/index.html","utf8");
for (const id of ["nahwLessonSelect","sarfLessonSelect","nahwLessonView","sarfLessonView","otherArabicLessonSelect"]) {
  assert.ok(markup.includes(id), `separate learning track control missing: ${id}`);
}
const librarySource = fs.readFileSync(file,"utf8");
assert.ok(librarySource.includes('field: "النحو"') && librarySource.includes('field: "الصرف"'), "separate track filters must be present");

const ids = new Set();
const fields = new Set();
const simpleGuides = context.__SIMPLE_GUIDES__;
const deepLessons = context.__DEEP_LESSONS__;
assert.ok(deepLessons && Object.keys(deepLessons).length >= 116, "expanded curriculum needs at least 116 full deep-dive treatments");
for (const id of ["nahw-22","nahw-26","sarf-18","sarf-21","balagha-11","badi-08","imla-05","phon-02","ling-02","lex-02","prosody-02","research-02","kalam-05","nahw-23","nahw-24","nahw-25","nahw-27","nahw-28","sarf-15","sarf-16","sarf-17","sarf-19","sarf-20","nahw-16","nahw-19","nahw-20","nahw-29","nahw-30","sarf-10","sarf-12","sarf-14","sarf-22","sarf-23"]) {
  assert.ok(deepLessons[id], `priority curriculum lesson needs a deep treatment: ${id}`);
}
for (const [id, lesson] of Object.entries(deepLessons)) {
  assert.ok(lessons.some(item => item.id === id), `deep lesson references unknown curriculum item: ${id}`);
  assert.ok(Array.isArray(lesson.sections) && lesson.sections.length >= 3, `${id} needs conceptual sections`);
  assert.ok(Array.isArray(lesson.worked) && lesson.worked.length >= 2, `${id} needs at least two worked analyses`);
  assert.ok(lesson.practice && lesson.answer && lesson.takeaway, `${id} needs applied practice, explained answer and methodological takeaway`);
  if (lesson.analysisSteps) {
    assert.ok(lesson.analysisSteps.length >= 3, `${id} needs a practical analysis sequence`);
    assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 2, `${id} needs common conceptual pitfalls`);
    assert.ok(lesson.extension && lesson.extension.length >= 80, `${id} needs an extension that deepens transfer`);
  }
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1000, `${id} is too brief to count as a deep lesson`);
}


for (const id of ["nahw-23","nahw-24","nahw-25","nahw-27","nahw-28","sarf-15","sarf-16","sarf-17","sarf-19","sarf-20"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson.analysisSteps && lesson.analysisSteps.length >= 4, `${id} needs a complete analysis sequence`);
  assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 2, `${id} needs explicit error warnings`);
  assert.ok(lesson.extension && lesson.extension.length >= 80, `${id} needs a transfer task`);
}


for (const id of ["nahw-16","nahw-19","nahw-20","nahw-29","nahw-30","sarf-10","sarf-12","sarf-14","sarf-22","sarf-23"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson.analysisSteps && lesson.analysisSteps.length >= 4, `${id} needs a complete analysis sequence`);
  assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 2, `${id} needs explicit error warnings`);
  assert.ok(lesson.extension && lesson.extension.length >= 80, `${id} needs a transfer task`);
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1000, `${id} is too brief to count as a deep lesson`);
}


for (const id of ["kalam-03","kalam-04","kalam-06","kalam-07","imla-03","imla-04","imla-06","imla-07","phon-03","phon-04"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson, `new cross-disciplinary lesson needs a deep treatment: ${id}`);
  assert.ok(lesson.analysisSteps && lesson.analysisSteps.length >= 4, `${id} needs a complete analysis sequence`);
  assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 2, `${id} needs explicit error warnings`);
  assert.ok(lesson.extension && lesson.extension.length >= 80, `${id} needs a transfer task`);
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1000, `${id} is too brief to count as a deep lesson`);
}

for (const id of ["balagha-08","balagha-09","balagha-12","balagha-14","badi-04","badi-09","badi-10","bayan-03","ling-04","ling-07"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson.analysisSteps && lesson.analysisSteps.length >= 4, `${id} needs a complete analysis sequence`);
  assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 2, `${id} needs explicit error warnings`);
  assert.ok(lesson.extension && lesson.extension.length >= 80, `${id} needs a transfer task`);
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1000, `${id} is too brief to count as a deep lesson`);
}


for (const id of ["lex-01","lex-02","lex-03","lex-04","research-01","research-02","research-03","ling-01","ling-02","ling-03"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson, `new lexicography and research lesson needs a deep treatment: ${id}`);
  assert.ok(lesson.sections && lesson.sections.length >= 4, `${id} needs conceptual coverage`);
  assert.ok(lesson.worked && lesson.worked.length >= 2, `${id} needs worked examples`);
  assert.ok(lesson.analysisSteps && lesson.analysisSteps.length >= 5, `${id} needs a complete analysis sequence`);
  assert.ok(lesson.pitfalls && lesson.pitfalls.length >= 3, `${id} needs explicit pitfalls`);
  assert.ok(lesson.extension && lesson.extension.length >= 100, `${id} needs a transfer task`);
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1200, `${id} needs substantive depth`);
}


for (const id of ["ling-05","ling-06","phon-01","phon-02"]) {
  const lesson = deepLessons[id];
  assert.ok(lesson && lesson.sections.length >= 4 && lesson.worked.length >= 2, `${id} needs full conceptual and worked coverage`);
  assert.ok(lesson.analysisSteps.length >= 5 && lesson.pitfalls.length >= 3, `${id} needs guided analysis and pitfalls`);
  assert.ok(lesson.extension.length >= 100, `${id} needs a substantial transfer task`);
  const depth = lesson.sections.map(x => x.join(" ")).join(" ") + lesson.worked.map(x => x.join(" ")).join(" ") + lesson.practice + lesson.answer + lesson.takeaway + lesson.extension;
  assert.ok(depth.length >= 1200, `${id} needs substantive depth`);
}

assert.ok(simpleGuides && Object.keys(simpleGuides).length >= 58, "core lessons need dedicated simplified walkthroughs");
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
for (const id of ["nahw-46","nahw-47","nahw-48","nahw-49","nahw-50","sarf-31","sarf-32","sarf-33","sarf-34","sarf-35","nahw-51","nahw-52","nahw-53","nahw-54","nahw-55","sarf-36","sarf-37","sarf-38","sarf-39","sarf-40"]) {
  assert.ok(lessons.some(item => item.id === id && item.body.length >= 5 && item.quiz?.why), `new classified lesson is incomplete: ${id}`);
}
for (const required of ["النحو", "الصرف", "البلاغة", "البلاغة والبيان", "البديع", "الإملاء والكتابة", "الأصوات وفقه اللغة", "اللسانيات وعلم اللغة", "المعجم وفقه اللغة", "العروض والقافية", "علم الكلام", "مناهج البحث اللغوي"]) {
  assert.ok(fields.has(required), `missing curriculum path: ${required}`);
}
process.stdout.write(`Validated ${lessons.length} lessons across ${fields.size} learning paths.\\n`);
