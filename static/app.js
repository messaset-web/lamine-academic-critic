const textArea = document.getElementById("literaryText");
const count = document.getElementById("count");
const button = document.getElementById("analyze");
const errorBox = document.getElementById("error");
const loading = document.getElementById("loading");
const resultSection = document.getElementById("resultSection");
const report = document.getElementById("report");
const poetResult = document.getElementById("poetResult");
let lastReport = "";
let activeAnalysisId = 0;


const documentFile = document.getElementById("documentFile");
const chooseDocument = document.getElementById("chooseDocument");
const fileStatus = document.getElementById("fileStatus");

if (documentFile && chooseDocument) {
  chooseDocument.addEventListener("click", () => documentFile.click());
  documentFile.addEventListener("change", async () => {
    const file = documentFile.files && documentFile.files[0];
    if (!file) return;
    errorBox.textContent = "";
    const originalLabel = chooseDocument.textContent;
    chooseDocument.disabled = true;
    chooseDocument.textContent = "جارٍ استخراج الكتاب...";
    fileStatus.textContent = file.name;
    try {
      const form = new FormData();
      form.append("file", file, file.name);
      const response = await fetch("/api/extract-document", {method: "POST", body: form});
      const raw = await response.text();
      let data;
      try { data = JSON.parse(raw); }
      catch { throw new Error("تعذر قراءة رد الخادم أثناء استخراج الملف."); }
      if (!response.ok) throw new Error(data.error || "تعذر استخراج نص الملف.");
      // Only replace the input after extraction has completed successfully.
      textArea.value = data.text;
      count.textContent = `${data.text.length.toLocaleString("ar")} حرف`;
      fileStatus.textContent = `تم استخراج ${data.characters.toLocaleString("ar")} حرفاً من الملف`;
      button.click();
    } catch (error) {
      errorBox.textContent = error.message || "تعذر استخراج الملف.";
      fileStatus.textContent = "لم يتغير النص الموجود في مربع الكتابة.";
    } finally {
      chooseDocument.disabled = false;
      chooseDocument.textContent = originalLabel;
      documentFile.value = "";
    }
  });
}

textArea.addEventListener("input", () => {
  count.textContent = `${textArea.value.length.toLocaleString("ar")} حرف`;
});

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function safeSourceUrl(value) {
  try {
    const url = new URL(String(value || ""));
    const allowedHosts = new Set([
      "ar.wiktionary.org",
      "aldiwan.net", "www.aldiwan.net",
      "api.qafiyah.com", "qafiyah.com", "www.qafiyah.com"
    ]);
    if (
      url.protocol !== "https:" ||
      url.username || url.password ||
      (url.port && url.port !== "443") ||
      !allowedHosts.has(url.hostname.toLowerCase())
    ) return null;
    return url.href;
  } catch {
    return null;
  }
}

function markdownLite(md) {
  let s = escapeHtml(md);
  s = s.replace(/^### (.*)$/gm, "<h3>$1</h3>")
       .replace(/^## (.*)$/gm, "<h2>$1</h2>")
       .replace(/^# (.*)$/gm, "<h1>$1</h1>")
       .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
       .replace(/\*(.*?)\*/g, "<em>$1</em>")
       .replace(/^&gt; (.*)$/gm, "<blockquote>$1</blockquote>")
       .replace(/^- (.*)$/gm, "<li>$1</li>")
       .replace(/(?:<li>.*<\/li>\n?)+/gs, m => `<ul>${m}</ul>`)
       .replace(/\n{2,}/g, "</p><p>")
       .replace(/\n/g, "<br>");
  return `<p>${s}</p>`;
}
button.addEventListener("click", async () => {
  errorBox.textContent = "";
  const text = textArea.value.trim();
  if (text.length < 20) { errorBox.textContent = "أدخل نصاً لا يقل عن 20 حرفاً."; return; }
  const analysisId = ++activeAnalysisId;
  button.disabled = true;
  loading.classList.remove("hidden");
  resultSection.classList.add("hidden");
  try {
    const res = await fetch("/api/critique", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({text,kind:document.getElementById("kind").value,depth:document.getElementById("depth").value})
    });
    const responseText = await res.text();
    let data;
    try {
      data = JSON.parse(responseText);
    } catch {
      const serverMessage = responseText.replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim().slice(0, 220);
      throw new Error(
        res.status
          ? `تعذر قراءة رد الخادم (HTTP ${res.status}). لم يصل رد التحليل بصيغة صحيحة. احتُفظ بالنص؛ أعد المحاولة بعد لحظة. ${serverMessage}`
          : "تعذر قراءة رد الخادم. احتُفظ بالنص؛ أعد المحاولة بعد لحظة."
      );
    }
    if (!res.ok) throw new Error(data.error || `تعذر إكمال التحليل (HTTP ${res.status}).`);
    lastReport = updateTextCardPoetInMarkdown(data.report, null);
    report.innerHTML = markdownLite(lastReport);
    resultSection.classList.remove("hidden");
    resultSection.scrollIntoView({behavior:"smooth", block:"start"});
    lookupPoet(text, analysisId);
  } catch (e) {
    errorBox.textContent = e.message || "حدث خطأ غير متوقع.";
  } finally {
    loading.classList.add("hidden");
    button.disabled = false;
  }
});
function updateTextCardPoetInMarkdown(markdown, poetName) {
  const name = String(poetName || "").trim();
  let updated = String(markdown || "");
  const heading = /^([ \t]*(?:#{1,3}[ \t]*)?(?:\*\*)?(?:\d+\s*\/\s*)?بطاقة النص(?:\*\*)?[ \t]*:?[ \t]*)$/mi;
  const match = heading.exec(updated);

  if (!match) {
    return name ? updated + "\n\n### بطاقة النص\n- الشاعر: " + name : updated;
  }

  const sectionStart = match.index + match[0].length;
  const remaining = updated.slice(sectionStart);
  const nextHeading = remaining.search(/^#{1,3}[ \t]+/m);
  const sectionEnd = nextHeading >= 0 ? sectionStart + nextHeading : updated.length;
  let section = updated.slice(sectionStart, sectionEnd);
  const poetField = /^[ \t]*(?:[-*][ \t]*)?(?:\*\*)?(?:الشاعر|اسم الشاعر)(?:\*\*)?[ \t]*[:：].*$|^[ \t]*(?:[-*][ \t]*)?\*\*(?:الشاعر|اسم الشاعر)[:：]\*\*.*$/gmi;

  section = section.replace(poetField, "");
  if (name) section = "\n- الشاعر: " + name + section;
  updated = updated.slice(0, sectionStart) + section + updated.slice(sectionEnd);
  return updated;
}

function addVerifiedPoetToReport(poetName) {
  lastReport = updateTextCardPoetInMarkdown(lastReport, poetName);
  report.innerHTML = markdownLite(lastReport);
}

async function lookupPoet(text, analysisId) {
  if (!poetResult) return;
  poetResult.classList.remove("hidden");
  poetResult.textContent = "يجري البحث عن مصدر النص والتحقق من نسبته...";
  try {
    const response = await fetch("/api/poet-identification", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({text})
    });
    const data = await response.json();
    if (analysisId !== activeAnalysisId) return;
    if (!response.ok) throw new Error(data.error || "تعذر إكمال البحث.");
    if (data.status !== "verified") {
      poetResult.innerHTML = `<span class="tool-kicker">التعرّف على الشاعر</span><h3>لم تثبت نسبة النص</h3><p>${escapeHtml(data.message || "لا تتوفر نتيجة موثوقة.")}</p>`;
      return;
    }
    const poet = data.poet || {};
    if (!poet.name || !String(poet.name).trim()) {
      poetResult.innerHTML = `<span class="tool-kicker">التعرّف على الشاعر</span><h3>لم يكتمل إثبات النسبة</h3><p>لم يقدّم المصدر اسماً صالحاً للشاعر؛ لذلك لم يُدرج اسم في بطاقة النص.</p>`;
      return;
    }
    addVerifiedPoetToReport(poet.name);
    const profile = poet.profile || {};
    const poem = data.poem || {};
    const biography = profile.biography || profile.bio || profile.description || "";
    const facts = [];
    if (poet.era) facts.push(`<p><strong>العصر الأدبي:</strong> ${escapeHtml(String(poet.era))}</p>`);
    if (profile.birth || profile.birthDate) facts.push(`<p><strong>الميلاد:</strong> ${escapeHtml(String(profile.birth || profile.birthDate))}</p>`);
    if (profile.death || profile.deathDate) facts.push(`<p><strong>الوفاة:</strong> ${escapeHtml(String(profile.death || profile.deathDate))}</p>`);
    if (biography && typeof biography === "string") facts.push(`<p>${escapeHtml(biography)}</p>`);
    if (poem.title) facts.push(`<p><strong>النص المطابق:</strong> ${escapeHtml(String(poem.title))}</p>`);
    if (poem.meter) facts.push(`<p><strong>البحر:</strong> ${escapeHtml(String(poem.meter))}</p>`);
    const sources = [];
    const poetSourceUrl = safeSourceUrl(poet.source_url);
    const poemSourceUrl = safeSourceUrl(poem.source_url);
    if (poetSourceUrl) sources.push(`<a href="${escapeHtml(poetSourceUrl)}" target="_blank" rel="noopener noreferrer">مصدر بيانات الشاعر</a>`);
    if (poemSourceUrl) sources.push(`<a href="${escapeHtml(poemSourceUrl)}" target="_blank" rel="noopener noreferrer">مصدر مطابقة القصيدة</a>`);
    poetResult.innerHTML = `<span class="tool-kicker">بطاقة التعريف الأدبي · نسبة موثقة بمطابقة نصية</span><h3>${escapeHtml(String(poet.name || "اسم غير متاح"))}</h3>${facts.join("")}<p class="source-note">تم العثور على المقطع في قاعدة ${escapeHtml(String(data.catalog || "الشعر"))} والتحقق من مطابقته النصية. لا يعني ذلك أن جميع تفاصيل السيرة أو التصنيف متاحة في المصدر.</p><p class="source-note">${sources.join(" · ")}</p>`;
  } catch (error) {
    if (analysisId !== activeAnalysisId) return;
    poetResult.textContent = error.message || "تعذر البحث عن الشاعر حالياً؛ لم يتأثر التقرير النقدي.";
  }
}

document.getElementById("copy").addEventListener("click", async () => {
  if (!lastReport) return;
  try {
    await navigator.clipboard.writeText(lastReport);
    document.getElementById("copy").textContent = "تم النسخ";
    setTimeout(() => document.getElementById("copy").textContent = "نسخ التقرير", 1800);
  } catch { document.getElementById("copy").textContent = "تعذر النسخ"; }
});


// أدوات اللغة العربية المستقلة: لا تغيّر مسار التحليل النقدي.
async function postLanguageTool(url, payload, button, resultBox, defaultLabel) {
  button.disabled = true;
  button.textContent = "جارٍ الفحص...";
  resultBox.textContent = "";
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    });
    const raw = await response.text();
    let data;
    try { data = JSON.parse(raw); }
    catch { throw new Error("وصل رد غير مفهوم من الخادم. أعد المحاولة بعد لحظة."); }
    if (!response.ok) throw new Error(data.error || "تعذر إكمال العملية.");
    resultBox.innerHTML = markdownLite(data.report || "");
    if (url === "/api/dictionary") {
      const sourceLine = document.createElement("p");
      sourceLine.className = "source-note";
      const dictionarySourceUrl = safeSourceUrl(data.source_url);
      if (data.source_found && dictionarySourceUrl) {
        sourceLine.append("المادة المعجمية: ");
        const link = document.createElement("a");
        link.href = dictionarySourceUrl;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = data.source_title || "ويكاموس العربي";
        sourceLine.append(link);
      } else {
        sourceLine.textContent = "تنبيه: لم تُعثر على مادة مطابقة في ويكاموس؛ الشرح اللغوي مولّد ويحتاج إلى مراجعة.";
      }
      resultBox.append(sourceLine);
    }
    if (url === "/api/grammar" && data.reviewed) {
      const reviewLine = document.createElement("p");
      reviewLine.className = "source-note";
      reviewLine.textContent = "اجتاز التقرير مرحلة مراجعة نحوية ثانية. هذا لا يعني ضمان خلوّه من الخطأ.";
      resultBox.append(reviewLine);
    }
    if (url === "/api/prosody" && data.reviewed) {
      const reviewLine = document.createElement("p");
      reviewLine.className = "source-note";
      reviewLine.textContent = "خضع التقطيع لمراجعة عروضية ثانية مستقلة. راجع مواضع التشكيل أو التشطير التي وصفها التقرير بأنها غير محسومة.";
      resultBox.append(reviewLine);
    }
    if (url === "/api/prosody" && data.preflight) {
      const auditLine = document.createElement("p");
      auditLine.className = "source-note";
      const audit = data.preflight;
      const coverage = audit.all_fully_vocalized
        ? "التشكيل ظاهر على الحروف وفق الفحص الأولي."
        : "النص غير مشكول بالكامل؛ التقطيع الصوتي يحتاج إلى مراجعة الضبط.";
      auditLine.textContent = "الفحص البنيوي: " + String(audit.bayt_count) + " بيتاً. " + coverage;
      if (Array.isArray(audit.warnings) && audit.warnings.length) {
        auditLine.textContent += " تنبيهات: " + audit.warnings.join(" ");
      }
      resultBox.append(auditLine);
      if (audit.pattern_consistency) {
        const consistency = document.createElement("p");
        consistency.className = "source-note";
        const sides = ["sadr", "ajuz"].map((side) => {
          const item = audit.pattern_consistency[side] || {};
          const label = side === "sadr" ? "الصدور" : "الأعجاز";
          return label + ": " + (item.comparable_count || 0) + " نمطاً قابلاً للمقارنة، "
            + (item.distinct_patterns || 0) + " صورة مختلفة، انتظام الصورة الغالبة "
            + (item.regularity_ratio == null ? "غير محسوب" : Math.round(item.regularity_ratio * 100) + "%")
            + (Array.isArray(item.irregular_bayts) && item.irregular_bayts.length
              ? "؛ أبيات تحتاج مراجعة: " + item.irregular_bayts.join("، ") : "");
        });
        consistency.textContent = "مقارنة انتظام الأشطر: " + sides.join(" | ") + ". "
          + String(audit.pattern_consistency.interpretation || "");
        resultBox.append(consistency);
      }
      if (Array.isArray(audit.audit) && audit.audit.length) {
        const patterns = document.createElement("p");
        patterns.className = "source-note";
        patterns.textContent = "المقاطع الصوتية بحسب الحركات المكتوبة (⏑ قصير، – طويل؛ الوقف يحتاج فحصاً منفصلاً): "
          + audit.audit.map((item) => {
            const sadr = item.sadr && item.sadr.syllable_pattern
              ? item.sadr.syllable_pattern : "الصدر غير محسوم";
            const ajuz = item.ajuz && item.ajuz.syllable_pattern
              ? item.ajuz.syllable_pattern : "العجز غير محسوم";
            return "البيت " + String(item.bayt) + ": " + sadr + " / " + ajuz;
          }).join("؛ ");
        resultBox.append(patterns);

        const unresolved = audit.audit.map((item) => {
          const sides = ["sadr", "ajuz"].map((side) => {
            const part = item[side] || {};
            const letters = Array.isArray(part.unresolved_unmarked_letters)
              ? part.unresolved_unmarked_letters : [];
            if (!letters.length) return "";
            const label = side === "sadr" ? "الصدر" : "العجز";
            return label + " بلا ضبط صريح: " + letters.map((entry) =>
              String(entry.letter) + " (حرف " + String(entry.index) + ")"
            ).join("، ");
          }).filter(Boolean);
          return sides.length ? "البيت " + String(item.bayt) + ": " + sides.join("؛ ") : "";
        }).filter(Boolean);
        if (unresolved.length) {
          const gaps = document.createElement("p");
          gaps.className = "source-note";
          gaps.textContent = "مواضع تحتاج إلى ضبط لغوي قبل اعتماد التقطيع: " + unresolved.join(" | ");
          resultBox.append(gaps);
        }
      }
    }
  } catch (error) {
    resultBox.textContent = error.message || "حدث خطأ غير متوقع.";
  } finally {
    button.disabled = false;
    button.textContent = defaultLabel;
  }
}

const dictionaryButton = document.getElementById("dictionaryButton");
if (dictionaryButton) {
  dictionaryButton.addEventListener("click", () => {
    const word = document.getElementById("dictionaryWord").value.trim();
    const context = document.getElementById("dictionaryContext").value.trim();
    const resultBox = document.getElementById("dictionaryResult");
    if (!word) { resultBox.textContent = "اكتب الكلمة أولاً."; return; }
    postLanguageTool("/api/dictionary", {word, context}, dictionaryButton, resultBox, "اشرح الكلمة");
  });
}

const grammarButton = document.getElementById("grammarButton");
if (grammarButton) {
  grammarButton.addEventListener("click", () => {
    const text = document.getElementById("grammarText").value.trim();
    const resultBox = document.getElementById("grammarResult");
    if (text.length < 5) { resultBox.textContent = "أدخل جملة أو نصاً لا يقل عن خمسة أحرف."; return; }
    postLanguageTool("/api/grammar", {text}, grammarButton, resultBox, "ابدأ الإعراب والمراجعة");
  });
}




const prosodyButton = document.getElementById("prosodyButton");
if (prosodyButton) {
  prosodyButton.addEventListener("click", () => {
    const text = document.getElementById("prosodyText").value.trim();
    const resultBox = document.getElementById("prosodyResult");
    if (text.length < 20) {
      resultBox.textContent = "أدخل قصيدة أو مقطعاً لا يقل عن عشرين حرفاً.";
      return;
    }
    postLanguageTool("/api/prosody", {text}, prosodyButton, resultBox, "قطّع القصيدة وحدّد البحر");
  });
}


// المرصد الأدبي والفكري: بحث ويب مستقل عن مسار النقد وأدوات اللغة.
(() => {
  const form = document.getElementById("researchForm");
  if (!form) return;
  const queryInput = document.getElementById("researchQuery");
  const searchButton = document.getElementById("researchButton");
  const loadingBox = document.getElementById("researchLoading");
  const errorBox = document.getElementById("researchError");
  const resultBox = document.getElementById("researchResult");
  const answerBox = document.getElementById("researchAnswer");
  const sourcesBox = document.getElementById("researchSources");
  const queriesBox = document.getElementById("researchQueries");
  const metaBox = document.getElementById("researchMeta");
  let lastResearchText = "";

  function safeResearchUrl(value) {
    try {
      const url = new URL(String(value || ""));
      if (url.protocol !== "https:" || url.username || url.password || (url.port && url.port !== "443")) return null;
      return url.href;
    } catch { return null; }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = queryInput.value.trim();
    errorBox.textContent = "";
    if (query.length < 4) {
      errorBox.textContent = "اكتب سؤالاً أو موضوعاً واضحاً للبحث.";
      return;
    }
    searchButton.disabled = true;
    searchButton.textContent = "جارٍ البحث...";
    loadingBox.classList.remove("hidden");
    resultBox.classList.add("hidden");
    sourcesBox.replaceChildren();
    queriesBox.textContent = "";
    metaBox.textContent = "";
    try {
      const response = await fetch("/api/literary-research", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({query})
      });
      const raw = await response.text();
      let data;
      try { data = JSON.parse(raw); }
      catch { throw new Error("وصل رد غير مفهوم من خدمة البحث."); }
      if (!response.ok) throw new Error(data.error || "تعذر إكمال البحث.");
      if (!data.searched || !data.answer) throw new Error("لم يثبت تنفيذ بحث مباشر؛ لم نعرض نتيجة غير موثقة.");
      lastResearchText = String(data.answer);
      answerBox.innerHTML = markdownLite(lastResearchText);
      const retrievedAt = data.retrieved_at ? new Date(data.retrieved_at) : null;
      const retrievedLabel = retrievedAt && !Number.isNaN(retrievedAt.getTime())
        ? retrievedAt.toLocaleString("ar-DZ", {dateStyle: "medium", timeStyle: "short"})
        : "وقت الجمع غير متاح";
      metaBox.textContent = (data.cached ? "نتيجة محفوظة من بحث سابق" : "بحث مباشر جديد")
        + " · جُمعت المصادر: " + retrievedLabel
        + " · حاول المرصد قراءة صفحات المصادر والعثور على نسخ بديلة عند تعذّر الأصل."
        + " · الوصول إلى الصفحة لا يعني التحقق المستقل من كل ادعاء أو إثبات التحكيم الأكاديمي.";

      const sources = Array.isArray(data.sources) ? data.sources : [];
      if (sources.length) {
        const heading = document.createElement("h3");
        heading.textContent = "المصادر والإحالات";
        sourcesBox.append(heading);
        const list = document.createElement("ol");
        sources.forEach((source, index) => {
          const url = safeResearchUrl(source.url);
          const alternateUrl = safeResearchUrl(source.alternate_url);
          if (!url) return;
          const item = document.createElement("li");
          item.className = "research-source-item";
          const reference = document.createElement("span");
          reference.className = "research-source-reference";
          reference.textContent = source.citation_number ? "[" + source.citation_number + "] " : "[غير مستشهد به] ";
          const link = document.createElement("a");
          link.href = url;
          // Open source links in the current webview/tab. Android WebViews commonly
          // do not handle target="_blank" unless a separate-window handler is installed.
          link.target = "_self";
          link.rel = "noopener";
          link.textContent = String(source.title || url);
          const details = document.createElement("p");
          details.className = "research-source-meta";
          const fields = [];
          if (source.page_status === "accessible") fields.push("الحالة: أمكن قراءة الصفحة الأصلية");
          else if (source.page_status === "recovered_alternative") fields.push("الحالة: الأصل متعذر؛ عُثر على نسخة بديلة أمكن قراءتها");
          else fields.push("الحالة: تعذر الوصول إلى محتوى المصدر");
          if (source.author) fields.push("المؤلف في فهرس البحث: " + source.author);
          if (source.domain) fields.push("النطاق: " + source.domain);
          fields.push("تاريخ النشر في نتيجة البحث: " + (source.published_date || "غير متاح"));
          details.textContent = fields.join(" · ");
          item.append(reference, link, details);
          if (alternateUrl) {
            const alternate = document.createElement("p");
            alternate.className = "research-source-meta";
            const alternateLink = document.createElement("a");
            alternateLink.href = alternateUrl;
            alternateLink.target = "_self";
            alternateLink.rel = "noopener";
            alternateLink.textContent = "فتح النسخة البديلة التي أمكن قراءتها";
            alternate.append(alternateLink);
            item.append(alternate);
          } else if (source.verification_note) {
            const note = document.createElement("p");
            note.className = "research-source-meta";
            note.textContent = source.verification_note;
            item.append(note);
          }
          list.append(item);
        });
        sourcesBox.append(list);
      } else {
        const note = document.createElement("p");
        note.className = "source-note";
        note.textContent = "نفّذ البحث، لكن لم تُرفق الخدمة إحالات مصدرية قابلة للعرض في هذه الإجابة. تعامل مع التفاصيل بحذر.";
        sourcesBox.append(note);
      }
      const queries = Array.isArray(data.search_queries) ? data.search_queries : [];
      if (queries.length) queriesBox.textContent = "استعلامات البحث: " + queries.join(" · ");
      resultBox.classList.remove("hidden");
      resultBox.scrollIntoView({behavior: "smooth", block: "start"});
    } catch (error) {
      errorBox.textContent = error.message || "حدث خطأ أثناء البحث.";
    } finally {
      loadingBox.classList.add("hidden");
      searchButton.disabled = false;
      searchButton.textContent = "ابدأ البحث المعرفي ←";
    }
  });

  const copyButton = document.getElementById("copyResearch");
  if (copyButton) {
    copyButton.addEventListener("click", async () => {
      if (!lastResearchText) return;
      try {
        const sourceText = Array.from(sourcesBox.querySelectorAll("a"))
          .map(link => link.textContent + " — " + link.href).join("\n");
        await navigator.clipboard.writeText(lastResearchText + (sourceText ? "\n\nالمصادر:\n" + sourceText : ""));
        copyButton.textContent = "تم النسخ";
        setTimeout(() => copyButton.textContent = "نسخ النتيجة", 1600);
      } catch { copyButton.textContent = "تعذر النسخ"; }
    });
  }
})();


// قراءة النتائج عند الضغط على صورة صاحب المختبر، باستخدام محرك النطق الموجود في المتصفح.
(() => {
  const portrait = document.getElementById("voicePortrait");
  const hint = document.getElementById("voiceHint");
  if (!portrait || !("speechSynthesis" in window)) {
    if (hint) hint.textContent = "ميزة القراءة الصوتية غير مدعومة في هذا المتصفح.";
    return;
  }

  let speaking = false;
  let utteranceQueue = [];
  let queueIndex = 0;

  function collectReadableResults() {
    // اقرأ تقرير النقد الرئيسي فقط؛ لا تقرأ بطاقة الشاعر أو نتائج الأدوات أو عناوين الأزرار والخانات.
    return String(lastReport || "").trim();
  }

  function splitForSpeech(text) {
    const chunks = [];
    let remaining = text.replace(/\s+/g, " ").trim();
    while (remaining.length > 0) {
      if (remaining.length <= 850) {
        chunks.push(remaining);
        break;
      }
      let cut = remaining.lastIndexOf("。", 850);
      if (cut < 350) cut = remaining.lastIndexOf(".", 850);
      if (cut < 350) cut = remaining.lastIndexOf("؛", 850);
      if (cut < 350) cut = remaining.lastIndexOf("،", 850);
      if (cut < 350) cut = remaining.lastIndexOf(" ", 850);
      if (cut < 1) cut = 850;
      chunks.push(remaining.slice(0, cut + 1).trim());
      remaining = remaining.slice(cut + 1).trim();
    }
    return chunks;
  }

  function stopReading() {
    window.speechSynthesis.cancel();
    speaking = false;
    utteranceQueue = [];
    queueIndex = 0;
    portrait.setAttribute("aria-pressed", "false");
    if (hint) hint.textContent = "توقفت القراءة. اضغط على الصورة للاستئناف من البداية.";
  }

  function speakNext() {
    if (!speaking || queueIndex >= utteranceQueue.length) {
      speaking = false;
      portrait.setAttribute("aria-pressed", "false");
      if (hint) hint.textContent = "انتهت قراءة النتيجة. اضغط على الصورة لإعادتها.";
      return;
    }
    const utterance = new SpeechSynthesisUtterance(utteranceQueue[queueIndex++]);
    utterance.lang = "ar";
    utterance.rate = 0.92;
    utterance.pitch = 1;
    const voices = window.speechSynthesis.getVoices();
    const arabicVoice = voices.find((voice) => /^ar([_-]|$)/i.test(voice.lang));
    if (arabicVoice) utterance.voice = arabicVoice;
    utterance.onend = speakNext;
    utterance.onerror = () => {
      speaking = false;
      portrait.setAttribute("aria-pressed", "false");
      if (hint) hint.textContent = "تعذرت متابعة القراءة الصوتية في هذا المتصفح.";
    };
    window.speechSynthesis.speak(utterance);
  }

  function toggleReading() {
    if (speaking) {
      stopReading();
      return;
    }
    const text = collectReadableResults();
    if (!text) {
      if (hint) hint.textContent = "اعرض تقريرًا أو نتيجة أولًا، ثم اضغط على الصورة.";
      return;
    }
    window.speechSynthesis.cancel();
    utteranceQueue = splitForSpeech(text);
    queueIndex = 0;
    speaking = true;
    portrait.setAttribute("aria-pressed", "true");
    if (hint) hint.textContent = "يجري قراءة النتيجة… اضغط على الصورة للإيقاف.";
    speakNext();
  }

  portrait.addEventListener("click", toggleReading);
  portrait.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      toggleReading();
    }
  });
  window.addEventListener("beforeunload", () => window.speechSynthesis.cancel());
})();


// Pull to refresh: refresh the app from the top without leaving the installed app.
(() => {
  let startY = 0;
  let startX = 0;
  let tracking = false;
  let shouldRefresh = false;
  const threshold = 95;
  const ignored = "input, textarea, select, button, a, [contenteditable='true']";

  document.addEventListener("touchstart", (event) => {
    if (event.touches.length !== 1 || window.scrollY > 0 || event.target.closest(ignored)) {
      tracking = false;
      return;
    }
    startY = event.touches[0].clientY;
    startX = event.touches[0].clientX;
    tracking = true;
    shouldRefresh = false;
  }, {passive: true});

  document.addEventListener("touchmove", (event) => {
    if (!tracking || event.touches.length !== 1) return;
    const dy = event.touches[0].clientY - startY;
    const dx = event.touches[0].clientX - startX;
    if (Math.abs(dx) > Math.abs(dy) || dy < 0 || window.scrollY > 0) {
      tracking = false;
      return;
    }
    shouldRefresh = dy >= threshold;
  }, {passive: true});

  document.addEventListener("touchend", () => {
    if (tracking && shouldRefresh && window.scrollY <= 0) {
      tracking = false;
      window.location.reload();
      return;
    }
    tracking = false;
    shouldRefresh = false;
  }, {passive: true});
  document.addEventListener("touchcancel", () => {
    tracking = false;
    shouldRefresh = false;
  }, {passive: true});
})();
