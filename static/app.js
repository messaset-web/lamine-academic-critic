const textArea = document.getElementById("literaryText");
const count = document.getElementById("count");
const button = document.getElementById("analyze");
const errorBox = document.getElementById("error");
const loading = document.getElementById("loading");
const resultSection = document.getElementById("resultSection");
const report = document.getElementById("report");
const poetResult = document.getElementById("poetResult");
let lastReport = "";
let lastAnalyzedText = "";
let lastAnalysisKind = "تحديد النوع تلقائياً";
let lastAnalysisDepth = "شامل";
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
  const selectedKind = document.getElementById("kind").value;
  const selectedDepth = document.getElementById("depth").value;
  if (text.length < 20) { errorBox.textContent = "أدخل نصاً لا يقل عن 20 حرفاً."; return; }
  const analysisId = ++activeAnalysisId;
  button.disabled = true;
  loading.classList.remove("hidden");
  resultSection.classList.add("hidden");
  try {
    const res = await fetch("/api/critique", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({text,kind:selectedKind,depth:selectedDepth})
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
    lastAnalyzedText = text;
    lastAnalysisKind = selectedKind;
    lastAnalysisDepth = selectedDepth;
    document.getElementById("saveReport")?.removeAttribute("disabled");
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
  document.getElementById("saveReport")?.removeAttribute("disabled");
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

const dictionaryTextButton = document.getElementById("dictionaryTextButton");
if (dictionaryTextButton) {
  dictionaryTextButton.addEventListener("click", async () => {
    const sourceText = document.getElementById("literaryText").value.trim();
    const resultBox = document.getElementById("dictionaryTextResult");
    resultBox.textContent = "";
    if (sourceText.length < 20) {
      resultBox.textContent = "أدخل النص في خانة «النص المراد نقده» أولاً، على ألا يقل عن 20 حرفاً.";
      return;
    }
    dictionaryTextButton.disabled = true;
    const originalLabel = dictionaryTextButton.textContent;
    dictionaryTextButton.textContent = "يجري استخراج المفردات وشرحها...";
    resultBox.textContent = "تُفحص المفردات في سياقها، وتُستبعد الكلمات الشائعة قدر الإمكان.";
    try {
      const response = await fetch("/api/dictionary/analyze-text", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({text: sourceText})
      });
      const raw = await response.text();
      let data;
      try { data = JSON.parse(raw); }
      catch { throw new Error("وصل رد غير مفهوم من الخادم. أعد المحاولة."); }
      if (!response.ok) throw new Error(data.error || "تعذر تحليل مفردات النص.");
      resultBox.innerHTML = markdownLite(data.report || "");
      const note = document.createElement("p");
      note.className = "source-note";
      note.textContent = data.source_note || "الشرح السياقي مولّد آلياً ويحتاج إلى مراجعة.";
      resultBox.append(note);
    } catch (error) {
      resultBox.textContent = error.message || "حدث خطأ غير متوقع.";
    } finally {
      dictionaryTextButton.disabled = false;
      dictionaryTextButton.textContent = originalLabel;
    }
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
    const depthInput = document.getElementById("researchDepth");
    const depth = depthInput && depthInput.value === "deep" ? "deep" : "balanced";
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
        body: JSON.stringify({query, depth})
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
      const profileLabel = data.research_profile && data.research_profile.label ? data.research_profile.label : "منهج البحث العام";
      const depthLabel = data.research_depth === "deep" ? "بحث موسّع" : "بحث متوازن";
      metaBox.textContent = "مستوى البحث: " + depthLabel
        + " · منهج المرصد: " + profileLabel
        + " · " + (data.cached ? "نتيجة محفوظة من بحث سابق" : "بحث مباشر جديد")
        + " · جُمعت المصادر: " + retrievedLabel
        + " · حاول المرصد قراءة صفحات المصادر والعثور على نسخ بديلة عند تعذّر الأصل."
        + " · الوصول إلى الصفحة لا يعني التحقق المستقل من كل ادعاء أو إثبات التحكيم الأكاديمي.";
      const coverage = data.coverage_summary && typeof data.coverage_summary === "object" ? data.coverage_summary : {};
      if (Number.isFinite(coverage.sources_found)) {
        metaBox.textContent += " · تغطية الأدلة: " + (coverage.readable_sources || 0)
          + " صفحة مقروءة من " + coverage.sources_found
          + " · نطاقات مختلفة: " + (coverage.distinct_domains || 0)
          + " · DOI: " + (coverage.sources_with_doi || 0)
          + " · ISBN: " + (coverage.sources_with_isbn || 0);
      }

      const sources = Array.isArray(data.sources) ? data.sources : [];
      if (sources.length) {
        const readableSources = sources.filter(source => source.page_status === "accessible" || source.page_status === "recovered_alternative");
        const roleCounts = new Map();
        readableSources.forEach(source => {
          const role = String(source.evidence_role || "مادة غير مصنفة");
          roleCounts.set(role, (roleCounts.get(role) || 0) + 1);
        });
        const roleSummary = Array.from(roleCounts.entries()).map(([role, count]) => role + ": " + count).join(" · ");
        metaBox.textContent += " · تركيب الأدلة المقروءة: " + (roleSummary || "غير متاح");
        if (!roleCounts.has("نص أصلي أو طبعة محققة محتملة")) {
          metaBox.textContent += " · فجوة: لم يظهر نص أولي أو طبعة محققة ضمن المواد المقروءة.";
        }
        if (!roleCounts.has("دراسة أو مقالة بحثية محتملة") && !roleCounts.has("رسالة جامعية أو أطروحة محتملة")) {
          metaBox.textContent += " · فجوة: لم تظهر دراسة بحثية أو رسالة جامعية مصنفة ضمن المواد المقروءة.";
        }
      }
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
          const evidence = source.evidence_summary || {};
          if (evidence.access_label) fields.push("التحقق: " + evidence.access_label);
          else if (source.page_status === "accessible") fields.push("الحالة: أمكن قراءة الصفحة الأصلية");
          else if (source.page_status === "recovered_alternative") fields.push("الحالة: الأصل متعذر؛ عُثر على نسخة بديلة أمكن قراءتها");
          else fields.push("الحالة: تعذر الوصول إلى محتوى المصدر");
          if (Number.isFinite(Number(evidence.relevance_score))) fields.push("ملاءمة السؤال: " + Number(evidence.relevance_score) + "/100 (ليست درجة موثوقية)");
          if (evidence.interpretation_note) fields.push(evidence.interpretation_note);
          if (source.author) fields.push("المؤلف في فهرس البحث: " + source.author);
          if (source.domain) fields.push("النطاق: " + source.domain);
          if (source.document_type) fields.push("نوع المادة: " + source.document_type);
          if (source.document_type_basis) fields.push("أساس التصنيف: " + source.document_type_basis);
          if (source.evidence_role) fields.push("وظيفة المصدر: " + source.evidence_role);
          if (source.evidence_confidence) fields.push("أساس تقدير الوظيفة: " + source.evidence_confidence);
          if (source.peer_review_status) fields.push("التحكيم: " + source.peer_review_status);
          if (source.attribution_status) fields.push("نسبة المؤلف: " + source.attribution_status);
          if (source.evidence_use_note) fields.push("طريقة الاستفادة: " + source.evidence_use_note);
          fields.push("تاريخ النشر في نتيجة البحث: " + (source.published_date || "غير متاح"));
          if (source.doi) fields.push("DOI: " + source.doi);
          if (source.isbn) fields.push("ISBN: " + source.isbn);
          if (source.publisher) fields.push("الناشر: " + source.publisher);
          if (source.journal) fields.push("الدورية: " + source.journal);
          if (source.volume) fields.push("المجلد: " + source.volume);
          if (source.issue) fields.push("العدد: " + source.issue);
          if (source.pages) fields.push("الصفحات: " + source.pages);
          if (source.institution) fields.push("المؤسسة: " + source.institution);
          if (source.bibliographic_basis) fields.push("حدود البيانات الببليوغرافية: " + source.bibliographic_basis);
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
      const researcherMap = Array.isArray(data.researcher_map) ? data.researcher_map : [];
      if (researcherMap.length) {
        const mapHeading = document.createElement("h3");
        mapHeading.textContent = "خريطة الأسماء البحثية المرتبطة بالمصادر";
        const mapNote = document.createElement("p");
        mapNote.className = "research-source-meta";
        mapNote.textContent = "خريطة أولية لأسماء ظهرت في فهرس البحث؛ لا تثبت وحدها هوية الباحث أو نسبة العمل إليه.";
        const mapList = document.createElement("ul");
        mapList.className = "researcher-map-list";
        researcherMap.forEach(researcher => {
          const entry = document.createElement("li");
          const name = document.createElement("strong");
          name.textContent = String(researcher.name || "اسم غير متاح");
          entry.append(name);
          const works = Array.isArray(researcher.works) ? researcher.works : [];
          if (works.length) {
            const workList = document.createElement("ul");
            works.forEach(work => {
              const workItem = document.createElement("li");
              const workUrl = safeResearchUrl(work.url);
              if (workUrl) {
                const workLink = document.createElement("a");
                workLink.href = workUrl;
                workLink.target = "_self";
                workLink.rel = "noopener";
                workLink.textContent = String(work.title || workUrl);
                workItem.append(workLink);
              } else workItem.textContent = String(work.title || "");
              workList.append(workItem);
            });
            entry.append(workList);
          }
          mapList.append(entry);
        });
        sourcesBox.append(mapHeading, mapNote, mapList);
      }
      const graph = data.evidence_graph && typeof data.evidence_graph === "object" ? data.evidence_graph : {};
      const graphNodes = Array.isArray(graph.nodes) ? graph.nodes : [];
      const graphEdges = Array.isArray(graph.edges) ? graph.edges : [];
      if (graphNodes.length && graphEdges.length) {
        const graphHeading = document.createElement("h3");
        graphHeading.textContent = "خريطة علاقات الأدلة";
        const graphNote = document.createElement("p");
        graphNote.className = "research-source-meta";
        graphNote.textContent = String(graph.basis || "روابط وصفية من بيانات المصادر الظاهرة؛ لا تثبت التأثير أو الانتماء الفكري.");
        const graphSummary = document.createElement("p");
        graphSummary.className = "research-source-meta";
        graphSummary.textContent = "العناصر: " + graphNodes.length + " · العلاقات الوصفية: " + graphEdges.length
          + (graph.truncated ? " · عُرض جزء من المصادر" : "");
        const graphList = document.createElement("ul");
        graphList.className = "researcher-map-list";
        graphEdges.forEach(edge => {
          const from = graphNodes.find(node => node.id === edge.from);
          const to = graphNodes.find(node => node.id === edge.to);
          if (!from || !to) return;
          const item = document.createElement("li");
          const appendNode = (node) => {
            const nodeUrl = node.type === "source" ? safeResearchUrl(node.url) : null;
            if (nodeUrl) {
              const link = document.createElement("a");
              link.href = nodeUrl;
              link.target = "_self";
              link.rel = "noopener";
              link.textContent = String(node.label || "مصدر");
              link.setAttribute("aria-label", "فتح المصدر: " + String(node.label || ""));
              item.append(link);
            } else {
              const label = document.createElement("span");
              label.textContent = String(node.label || "");
              item.append(label);
            }
          };
          appendNode(from);
          const relation = document.createElement("span");
          relation.textContent = " — " + String(edge.relation || "مرتبط بـ") + " — ";
          item.append(relation);
          appendNode(to);
          const basis = document.createElement("p");
          basis.className = "research-source-meta";
          basis.textContent = String(edge.basis || "");
          item.append(basis);
          graphList.append(item);
        });
        sourcesBox.append(graphHeading, graphNote, graphSummary, graphList);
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


// ذاكرة نقدية محلية: تحفظ النص والتقرير على جهاز المستخدم عبر IndexedDB فقط.
(() => {
  const saveButton = document.getElementById("saveReport");
  const list = document.getElementById("memoryList");
  const status = document.getElementById("memoryStatus");
  const exportButton = document.getElementById("exportMemory");
  const importButton = document.getElementById("importMemory");
  const importFile = document.getElementById("importMemoryFile");
  const clearButton = document.getElementById("clearMemory");
  const compareFirst = document.getElementById("compareFirst");
  const compareSecond = document.getElementById("compareSecond");
  const compareButton = document.getElementById("compareSaved");
  const compareLoading = document.getElementById("compareLoading");
  const compareError = document.getElementById("compareError");
  const compareReport = document.getElementById("compareReport");
  const compareSaveButton = document.getElementById("saveComparison");
  let lastComparison = null;
  if (!saveButton || !list || !status) return;

  const DB_NAME = "lamine-academic-critic";
  const DB_VERSION = 1;
  const STORE_NAME = "reviews";
  let databasePromise;

  function openDatabase() {
    if (databasePromise) return databasePromise;
    databasePromise = new Promise((resolve, reject) => {
      if (!("indexedDB" in window)) {
        reject(new Error("هذا المتصفح لا يدعم التخزين المحلي الآمن."));
        return;
      }
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, {keyPath: "id"});
          store.createIndex("savedAt", "savedAt", {unique: false});
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error("تعذر فتح الذاكرة المحلية."));
      request.onblocked = () => reject(new Error("أغلق نسخة أخرى من التطبيق ثم أعد المحاولة."));
    }).catch(error => {
      databasePromise = null;
      throw error;
    });
    return databasePromise;
  }

  async function runStoreRequest(mode, operation) {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE_NAME, mode);
      const request = operation(transaction.objectStore(STORE_NAME));
      let result;
      request.onsuccess = () => { result = request.result; };
      request.onerror = () => reject(request.error || new Error("تعذر تنفيذ عملية الذاكرة."));
      transaction.oncomplete = () => resolve(result);
      transaction.onerror = () => reject(transaction.error || new Error("تعذر إتمام عملية الذاكرة."));
      transaction.onabort = () => reject(transaction.error || new Error("أُلغيت عملية الذاكرة."));
    });
  }

  async function getReviews() {
    const records = await runStoreRequest("readonly", store => store.getAll());
    return (records || []).sort((a, b) => String(b.savedAt).localeCompare(String(a.savedAt)));
  }

  async function saveReview(entry) {
    await runStoreRequest("readwrite", store => store.put(entry));
  }

  async function deleteReview(id) {
    await runStoreRequest("readwrite", store => store.delete(id));
  }

  async function deleteAllReviews() {
    await runStoreRequest("readwrite", store => store.clear());
  }

  async function importReviews(entries) {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE_NAME, "readwrite");
      const store = transaction.objectStore(STORE_NAME);
      let imported = 0;
      entries.forEach(entry => {
        const request = store.put(entry);
        request.onsuccess = () => { imported += 1; };
        request.onerror = () => reject(request.error || new Error("تعذر استيراد أحد السجلات."));
      });
      transaction.oncomplete = () => resolve(imported);
      transaction.onerror = () => reject(transaction.error || new Error("تعذر إتمام استيراد الأرشيف."));
      transaction.onabort = () => reject(transaction.error || new Error("أُلغِي استيراد الأرشيف."));
    });
  }

  function makeButton(label, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = label;
    button.addEventListener("click", action);
    return button;
  }

  function formatDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "تاريخ غير متاح";
    return new Intl.DateTimeFormat("ar-DZ", {dateStyle: "medium", timeStyle: "short"}).format(date);
  }

  function updateCompareButton() {
    if (compareButton) {
      compareButton.disabled = !compareFirst || !compareSecond ||
        !compareFirst.value || !compareSecond.value ||
        compareFirst.value === compareSecond.value;
    }
  }

  function populateCompareSelectors(records) {
    for (const [select, placeholder] of [
      [compareFirst, "اختر النص الأول"],
      [compareSecond, "اختر النص الثاني"],
    ]) {
      if (!select) continue;
      const previous = select.value;
      select.replaceChildren();
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = placeholder;
      select.append(empty);
      records.forEach(entry => {
        if (!entry.source || entry.recordType === "comparison") return;
        const option = document.createElement("option");
        option.value = entry.id;
        option.textContent = entry.title || "نص محفوظ";
        select.append(option);
      });
      if (records.some(entry => entry.id === previous && entry.source && entry.recordType !== "comparison")) select.value = previous;
    }
    updateCompareButton();
  }

  async function renderReviews() {
    list.replaceChildren();
    const records = await getReviews();
    populateCompareSelectors(records);
    if (!records.length) {
      const empty = document.createElement("p");
      empty.className = "memory-empty";
      empty.textContent = "لا توجد تقارير محفوظة بعد. بعد إنجاز أول قراءة نقدية، اضغط «حفظ في ذاكرتي».";
      list.append(empty);
      return;
    }

    records.forEach((entry) => {
      const card = document.createElement("article");
      card.className = "memory-item";

      const heading = document.createElement("h3");
      heading.textContent = entry.title || "قراءة نقدية محفوظة";

      const meta = document.createElement("p");
      meta.className = "memory-meta";
      meta.textContent = [formatDate(entry.savedAt), entry.kind, entry.depth].filter(Boolean).join(" · ");

      const excerpt = document.createElement("p");
      excerpt.className = "memory-excerpt";
      excerpt.textContent = entry.recordType === "comparison"
        ? `النص الأول: ${String(entry.source || "").slice(0, 100)} · النص الثاني: ${String(entry.secondSource || "").slice(0, 100)}`
        : String(entry.source || "").slice(0, 220) || "حُفظ التقرير دون النص الأصلي.";

      let originalTexts = null;
      if (entry.recordType === "comparison") {
        originalTexts = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "عرض النصين الأصليين";
        const firstText = document.createElement("p");
        firstText.textContent = `النص الأول: ${entry.source || ""}`;
        const secondText = document.createElement("p");
        secondText.textContent = `النص الثاني: ${entry.secondSource || ""}`;
        originalTexts.append(summary, firstText, secondText);
      }

      const actions = document.createElement("div");
      actions.className = "memory-item-actions";
      actions.append(
        makeButton("فتح التقرير", () => {
          textArea.value = entry.source || "";
          count.textContent = `${textArea.value.length.toLocaleString("ar")} حرف`;
          if (entry.kind) document.getElementById("kind").value = entry.kind;
          if (entry.depth) document.getElementById("depth").value = entry.depth;
          lastReport = String(entry.report || "");
          lastAnalyzedText = String(entry.source || "");
          lastAnalysisKind = entry.kind || lastAnalysisKind;
          lastAnalysisDepth = entry.depth || lastAnalysisDepth;
          report.innerHTML = markdownLite(lastReport);
          saveButton.disabled = entry.recordType === "comparison" || !lastReport;
          resultSection.classList.remove("hidden");
          resultSection.scrollIntoView({behavior: "smooth", block: "start"});
          status.textContent = entry.recordType === "comparison"
            ? "عُرض تقرير المقارنة المحفوظ؛ النصان الأصليان محفوظان معه في الأرشيف."
            : "عُرض التقرير المحفوظ دون إعادة إرساله إلى Gemini.";
        }),
        makeButton("حذف", async () => {
          try {
            await deleteReview(entry.id);
            status.textContent = "حُذف التقرير من ذاكرة هذا الجهاز.";
            await renderReviews();
          } catch (error) {
            status.textContent = error.message || "تعذر حذف التقرير.";
          }
        })
      );

      if (originalTexts) card.append(heading, meta, excerpt, originalTexts, actions);
      else card.append(heading, meta, excerpt, actions);
      list.append(card);
    });
  }

  saveButton.addEventListener("click", async () => {
    const source = String(lastAnalyzedText || "").trim();
    const savedReport = String(lastReport || "").trim();
    if (!savedReport) {
      status.textContent = "لا يوجد تقرير مكتمل لحفظه.";
      return;
    }
    const firstLine = source.split(/\r?\n/).map(line => line.trim()).find(Boolean) || "";
    const title = firstLine.slice(0, 72) || "قراءة نقدية";
    const entry = {
      id: (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`,
      title,
      source,
      report: savedReport,
      kind: lastAnalysisKind,
      depth: lastAnalysisDepth,
      savedAt: new Date().toISOString()
    };
    saveButton.disabled = true;
    try {
      await saveReview(entry);
      status.textContent = "حُفظ النص والتقرير على هذا الجهاز فقط.";
      await renderReviews();
    } catch (error) {
      status.textContent = error.message || "تعذر الحفظ. تحقق من مساحة التخزين المتاحة في المتصفح.";
    } finally {
      saveButton.disabled = false;
    }
  });

  if (exportButton) {
    exportButton.addEventListener("click", async () => {
      try {
        const records = await getReviews();
        if (!records.length) {
          status.textContent = "الأرشيف فارغ؛ لا توجد بيانات لتصديرها.";
          return;
        }
        const blob = new Blob([JSON.stringify(records, null, 2)], {type: "application/json;charset=utf-8"});
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "lamine-critical-memory.json";
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        status.textContent = "تم تجهيز نسخة JSON من الأرشيف على جهازك.";
      } catch (error) {
        status.textContent = error.message || "تعذر تصدير الأرشيف.";
      }
    });
  }

  if (importButton && importFile) {
    importButton.addEventListener("click", () => importFile.click());
    importFile.addEventListener("change", async () => {
      const file = importFile.files && importFile.files[0];
      if (!file) return;
      importButton.disabled = true;
      status.textContent = "يجري فحص ملف النسخة الاحتياطية...";
      try {
        if (file.size > 10 * 1024 * 1024) {
          throw new Error("حجم النسخة الاحتياطية يتجاوز 10 ميغابايت.");
        }
        const parsed = JSON.parse(await file.text());
        if (!Array.isArray(parsed) || parsed.length > 250) {
          throw new Error("صيغة الأرشيف غير صحيحة أو تحتوي على أكثر من 250 سجلاً.");
        }
        if (!parsed.length) {
          throw new Error("ملف النسخة الاحتياطية فارغ.");
        }
        const seenIds = new Set();
        const valid = parsed.map((entry, index) => {
          const validEntry = entry && typeof entry === "object" && !Array.isArray(entry) &&
            typeof entry.id === "string" && entry.id.trim().length > 0 && entry.id.length <= 120 &&
            typeof entry.report === "string" && entry.report.length > 0 && entry.report.length <= 200000 &&
            typeof entry.source === "string" && entry.source.length <= 450000 &&
            (entry.recordType === undefined || entry.recordType === "critique" || entry.recordType === "comparison") &&
            (entry.recordType !== "comparison" || (typeof entry.secondSource === "string" && entry.secondSource.length > 0 && entry.secondSource.length <= 450000)) &&
            typeof entry.savedAt === "string" && Number.isFinite(Date.parse(entry.savedAt));
          if (!validEntry) {
            throw new Error(`السجل رقم ${index + 1} غير صالح؛ لم يُستورد أي سجل. تحقق من سلامة النسخة الاحتياطية.`);
          }
          if (seenIds.has(entry.id)) {
            throw new Error(`معرّف السجل رقم ${index + 1} مكرر؛ لم يُستورد أي سجل.`);
          }
          seenIds.add(entry.id);
          return {
            id: entry.id,
            recordType: entry.recordType === "comparison" ? "comparison" : "critique",
            secondSource: entry.recordType === "comparison" ? entry.secondSource : "",
            title: typeof entry.title === "string" ? entry.title.slice(0, 160) : "قراءة نقدية محفوظة",
            source: entry.source,
            report: entry.report,
            kind: typeof entry.kind === "string" ? entry.kind.slice(0, 80) : "",
            depth: typeof entry.depth === "string" ? entry.depth.slice(0, 80) : "",
            savedAt: new Date(entry.savedAt).toISOString()
          };
        });
        const imported = await importReviews(valid);
        status.textContent = `تم استيراد ${imported.toLocaleString("ar")} سجلاً إلى ذاكرة هذا الجهاز. السجلات المتطابقة تم تحديثها.`;
        await renderReviews();
      } catch (error) {
        status.textContent = error.message || "تعذر استيراد النسخة الاحتياطية.";
      } finally {
        importButton.disabled = false;
        importFile.value = "";
      }
    });
  }

  if (clearButton) {
    clearButton.addEventListener("click", async () => {
      try {
        const records = await getReviews();
        if (!records.length) {
          status.textContent = "الأرشيف فارغ بالفعل.";
          return;
        }
        if (!window.confirm("سيُحذف كل الأرشيف النقدي المحفوظ على هذا الجهاز. هل تريد المتابعة؟")) return;
        await deleteAllReviews();
        status.textContent = "مُسح الأرشيف المحلي.";
        await renderReviews();
      } catch (error) {
        status.textContent = error.message || "تعذر مسح الأرشيف.";
      }
    });
  }

  if (compareFirst) compareFirst.addEventListener("change", updateCompareButton);
  if (compareSecond) compareSecond.addEventListener("change", updateCompareButton);

  if (compareSaveButton) {
    compareSaveButton.addEventListener("click", async () => {
      if (!lastComparison || !lastComparison.report) return;
      compareSaveButton.disabled = true;
      try {
        const {first, second, report: comparisonReport, model} = lastComparison;
        await saveReview({
          id: (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`,
          recordType: "comparison",
          title: `مقارنة: ${first.title || "النص الأول"} × ${second.title || "النص الثاني"}`.slice(0, 160),
          source: first.source,
          secondSource: second.source,
          report: comparisonReport,
          kind: "مقارنة أدبية",
          depth: model ? `Gemini · ${model}` : "مقارنة نقدية",
          savedAt: new Date().toISOString()
        });
        status.textContent = "حُفظ تقرير المقارنة والنصان الأصليان في الأرشيف المحلي.";
        await renderReviews();
      } catch (error) {
        compareSaveButton.disabled = false;
        status.textContent = error.message || "تعذر حفظ تقرير المقارنة.";
      }
    });
  }

  if (compareButton) {
    compareButton.addEventListener("click", async () => {
      if (!compareFirst.value || !compareSecond.value || compareFirst.value === compareSecond.value) return;
      compareError.textContent = "";
      lastComparison = null;
      if (compareSaveButton) compareSaveButton.disabled = true;
      compareReport.classList.add("hidden");
      compareLoading.classList.remove("hidden");
      compareButton.disabled = true;
      try {
        const records = await getReviews();
        const first = records.find(entry => entry.id === compareFirst.value);
        const second = records.find(entry => entry.id === compareSecond.value);
        if (!first || !second || !first.source || !second.source) {
          throw new Error("تعذر العثور على النصين؛ حدّث الأرشيف ثم أعد الاختيار.");
        }
        const response = await fetch("/api/compare", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            text_a: first.source,
            text_b: second.source,
            title_a: first.title || "النص الأول",
            title_b: second.title || "النص الثاني",
            kind_a: first.kind || "",
            kind_b: second.kind || ""
          })
        });
        const raw = await response.text();
        let data;
        try { data = JSON.parse(raw); }
        catch { throw new Error("تعذر قراءة رد خدمة المقارنة."); }
        if (!response.ok) throw new Error(data.error || `تعذرت المقارنة (HTTP ${response.status}).`);
        compareReport.innerHTML = markdownLite(data.comparison || "");
        lastComparison = {first, second, report: String(data.comparison || ""), model: String(data.model || "")};
        if (compareSaveButton) compareSaveButton.disabled = !lastComparison.report;
        compareReport.classList.remove("hidden");
        compareReport.scrollIntoView({behavior: "smooth", block: "start"});
        status.textContent = "اكتملت المقارنة. لم تُحفظ نتيجتها تلقائياً.";
      } catch (error) {
        compareError.textContent = error.message || "حدث خطأ أثناء المقارنة.";
      } finally {
        compareLoading.classList.add("hidden");
        updateCompareButton();
      }
    });
  }

  renderReviews().catch(error => {
    status.textContent = error.message || "تعذر تحميل الذاكرة المحلية.";
  });
})();


// Unified quick access: jump directly to a tool or task without scanning the page.
(() => {
  const trigger = document.getElementById("quickAccessTrigger");
  const panel = document.getElementById("quickAccessPanel");
  const input = document.getElementById("quickAccessInput");
  const results = document.getElementById("quickAccessResults");
  if (!trigger || !panel || !input || !results) return;
  const actions = [
    {title:"نقد نص أو قصيدة",detail:"افتح مختبر القراءة والتحليل النقدي",target:"literaryText",section:"literaryText",terms:"نقد نقدي قصيدة شعر نص تحليل تشريح قراءة"},
    {title:"البحث عن موضوع أو معلومة",detail:"ابحث في الأدب والفلسفة والفكر والثقافة",target:"researchQuery",section:"researchLab",terms:"بحث موضوع معلومة مرصد مصدر دراسة كتاب رواية شاعر فيلسوف"},
    {title:"شرح كلمة أو مفردة",detail:"افتح المعجم العربي مع السياق",target:"dictionaryWord",section:"languageTools",terms:"معجم كلمة مفردة معنى شرح جذر مرادف"},
    {title:"إعراب جملة أو نص",detail:"افتح المختبر النحوي",target:"grammarText",section:"languageTools",terms:"اعراب نحو جملة قواعد نحوية"},
    {title:"استخراج مفردات النص الصعبة",detail:"حلّل مفردات النص الموجود في مختبر النقد",target:"dictionaryTextButton",section:"languageTools",terms:"مفردات صعبة كلمات النص شرح معاني"},
    {title:"مقارنة نصين نقدياً",detail:"انتقل إلى ذاكرة النصوص والمقارنة",target:"compareFirst",section:"criticalMemory",terms:"مقارنة نصين قصيدتين شعر عملين"},
    {title:"تنسيق كتاب وإخراجه للطباعة",detail:"افتح استوديو الكتب",target:"bookTitle",section:"bookStudio",terms:"كتاب تنسيق pdf طباعة مخطوط غلاف صفحات نشر"},
    {title:"فتح ذاكرتي النقدية",detail:"اعرض النصوص والتقارير المحفوظة على جهازك",target:"memoryList",section:"criticalMemory",terms:"ذاكرة أرشيف محفوظات تقارير نصوص"},
    {title:"استيراد ملف Word أو PDF للنقد",detail:"اختر ملفاً لاستخراج نصه في مختبر النقد",target:"chooseDocument",section:"literaryText",terms:"استيراد تحميل ملف وورد pdf وثيقة"},
    {title:"استيراد مخطوط إلى استوديو الكتب",detail:"أضف ملف Word أو PDF إلى مشروع كتاب",target:"bookChooseFile",section:"bookStudio",terms:"استيراد مخطوط وورد pdf كتاب ملف"}
  ];
  const normalize = value => String(value || "").toLocaleLowerCase("ar").normalize("NFD").replace(/[\u064B-\u065F\u0670\u0640]/g,"").replace(/[أإآٱ]/g,"ا").replace(/ى/g,"ي").replace(/ة/g,"ه").trim();
  const close = () => { panel.classList.add("hidden"); panel.setAttribute("aria-hidden","true"); trigger.setAttribute("aria-expanded","false"); };
  const searchTopic = () => {
    const query = input.value.trim();
    if (query.length < 2) return;
    const field = document.getElementById("researchQuery");
    const form = document.getElementById("researchForm");
    const section = document.getElementById("researchLab");
    close();
    if (field) field.value = query;
    if (section) section.scrollIntoView({behavior:"smooth",block:"start"});
    if (form) window.setTimeout(() => { if (typeof form.requestSubmit === "function") form.requestSubmit(); }, 220);
  };
  const render = () => {
    const query = normalize(input.value);
    const tokens = query.split(/\s+/).filter(Boolean);
    const matches = actions.filter(item => {
      const haystack = normalize([item.title, item.detail, item.terms].join(" "));
      return !tokens.length || tokens.every(token => haystack.includes(token));
    });
    results.replaceChildren();
    if (query.length >= 2) {
      const topic = document.createElement("button");
      topic.type = "button";
      topic.className = "quick-access-result quick-access-topic";
      topic.setAttribute("role","option");
      const number = document.createElement("span"); number.className = "quick-access-index"; number.textContent = "⌕";
      const copy = document.createElement("span"); copy.className = "quick-access-copy";
      const title = document.createElement("strong"); title.textContent = `ابحث عن «${input.value.trim()}» في المرصد`;
      const detail = document.createElement("small"); detail.textContent = "بحث مباشر في الأدب والفلسفة والفكر والثقافة مع إحالات للمصادر";
      copy.append(title,detail);
      const arrow = document.createElement("span"); arrow.className = "quick-access-arrow"; arrow.setAttribute("aria-hidden","true"); arrow.textContent = "←";
      topic.append(number,copy,arrow);
      topic.addEventListener("click",searchTopic);
      results.append(topic);
    }
    if (!matches.length && query.length < 2) {
      const empty=document.createElement("p"); empty.className="quick-access-empty";
      empty.textContent="لم نعثر على أداة مطابقة. اكتب موضوعك للبحث عنه في المرصد."; results.append(empty); return;
    }
    matches.forEach((item,index) => {
      const button=document.createElement("button"); button.type="button"; button.className="quick-access-result"; button.setAttribute("role","option");
      const number=document.createElement("span"); number.className="quick-access-index"; number.textContent=String(index+1).padStart(2,"0");
      const copy=document.createElement("span"); copy.className="quick-access-copy";
      const title=document.createElement("strong"); title.textContent=item.title;
      const detail=document.createElement("small"); detail.textContent=item.detail; copy.append(title,detail);
      const arrow=document.createElement("span"); arrow.className="quick-access-arrow"; arrow.setAttribute("aria-hidden","true"); arrow.textContent="←";
      button.append(number,copy,arrow);
      button.addEventListener("click",()=>{ close(); const section=document.getElementById(item.section); const target=document.getElementById(item.target); if(section) section.scrollIntoView({behavior:"smooth",block:"start"}); if(target&&target.focus) window.setTimeout(()=>target.focus({preventScroll:true}),180); });
      results.append(button);
    });
  };
  const open = () => { panel.classList.remove("hidden"); panel.setAttribute("aria-hidden","false"); trigger.setAttribute("aria-expanded","true"); input.value=""; render(); input.focus(); };
  trigger.addEventListener("click",()=>panel.classList.contains("hidden")?open():close());
  input.addEventListener("input",render);
  input.addEventListener("keydown",event=>{
    if(event.key==="ArrowDown"){const first=results.querySelector("button");if(first){event.preventDefault();first.focus();}}
    else if(event.key==="Enter"&&!event.shiftKey&&input.value.trim().length>=2){event.preventDefault();searchTopic();}
  });
  results.addEventListener("keydown",event=>{
    if(event.key!=="ArrowDown"&&event.key!=="ArrowUp") return;
    const items=[...results.querySelectorAll("button")];
    const index=items.indexOf(document.activeElement);
    const next=event.key==="ArrowDown"?Math.min(items.length-1,index+1):Math.max(0,index-1);
    if(items[next]){event.preventDefault();items[next].focus();}
  });
  document.addEventListener("keydown",event=>{ if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();panel.classList.contains("hidden")?open():close();} else if(event.key==="Escape"&&!panel.classList.contains("hidden")){close();trigger.focus();} });
  document.addEventListener("pointerdown",event=>{if(!panel.classList.contains("hidden")&&!panel.contains(event.target)&&!trigger.contains(event.target))close();});
})();


// Subtle water-ring response on interaction; visual only and non-blocking.
document.addEventListener("pointerdown", (event) => {
  if (event.button !== 0) return;
  const control = event.target.closest("button, select, input, textarea, [role='button']");
  if (!control || control.disabled || control.getAttribute("aria-disabled") === "true") return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const ring = document.createElement("span");
  ring.className = "water-touch-ripple";
  ring.setAttribute("aria-hidden", "true");
  ring.style.left = event.clientX + "px";
  ring.style.top = event.clientY + "px";
  document.body.appendChild(ring);
  ring.addEventListener("animationend", () => ring.remove(), {once:true});
  window.setTimeout(() => ring.remove(), 950);
}, {passive:true});


/* Accessible 3D select presentation for touch devices and desktop. */
(() => {
  const selectNodes = document.querySelectorAll("select");
  const closeAll = (except) => {
    document.querySelectorAll(".custom-select-wrap.is-open").forEach((wrap) => {
      if (wrap === except) return;
      wrap.classList.remove("is-open","is-above");
      const trigger = wrap.querySelector(".custom-select-trigger");
      const menu = wrap.__customSelectMenu;
      trigger?.setAttribute("aria-expanded","false");
      if (menu) {
        menu.hidden = true;
        menu.removeAttribute("style");
        wrap.appendChild(menu);
      }
    });
  };
  const enhance = (select) => {
    // Book Studio uses this same accessible portal menu; native OS popups cannot be themed consistently.
    if (select.dataset.customSelectReady === "true") return;
    select.dataset.customSelectReady = "true";
    const wrap = document.createElement("div");
    wrap.className = "custom-select-wrap";
    select.parentNode.insertBefore(wrap,select);
    wrap.appendChild(select);
    select.classList.add("custom-select-source");
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "custom-select-trigger";
    trigger.id = "custom-select-" + (select.id || "field");
    const sourceLabel = select.id ? document.querySelector('label[for="' + select.id + '"]') : null;
    if (sourceLabel) { trigger.setAttribute("aria-label",sourceLabel.textContent.trim()); sourceLabel.htmlFor = trigger.id; }
    trigger.setAttribute("role","combobox");
    trigger.setAttribute("aria-haspopup","listbox");
    trigger.setAttribute("aria-expanded","false");
    const menu = document.createElement("div");
    menu.className = "custom-select-menu";
    menu.setAttribute("role","listbox");
    menu.hidden = true;
    wrap.append(trigger,menu);
    wrap.__customSelectMenu = menu;
    const selectedText = () => {
      const option = select.options[select.selectedIndex];
      return option ? option.textContent.trim() : "اختر قيمة";
    };
    const rebuild = () => {
      trigger.textContent = selectedText();
      menu.replaceChildren();
      Array.from(select.options).forEach((option,index) => {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "custom-select-option";
        item.setAttribute("role","option");
        item.setAttribute("aria-selected",String(index === select.selectedIndex));
        item.textContent = option.textContent.trim();
        item.disabled = option.disabled;
        item.addEventListener("click",() => {
          select.selectedIndex = index;
          select.dispatchEvent(new Event("change",{bubbles:true}));
          rebuild();
          closeAll();
          trigger.focus();
        });
        menu.appendChild(item);
      });
    };
    const open = () => {
      closeAll(wrap);
      rebuild();
      menu.hidden = false;
      wrap.classList.add("is-open");
      wrap.classList.remove("is-above");
      trigger.setAttribute("aria-expanded","true");
      const rect = trigger.getBoundingClientRect();
      const gap = 8;
      const roomBelow = Math.max(0, window.innerHeight - rect.bottom - gap - 8);
      const roomAbove = Math.max(0, rect.top - gap - 8);
      const placeAbove = roomBelow < Math.min(menu.scrollHeight, 260) && roomAbove > roomBelow;
      const available = Math.max(120, placeAbove ? roomAbove : roomBelow);
      menu.style.position = "fixed";
      menu.style.left = Math.max(8, rect.left) + "px";
      menu.style.width = Math.min(rect.width, window.innerWidth - 16) + "px";
      menu.style.maxHeight = Math.min(available, 360) + "px";
      menu.style.top = (placeAbove ? Math.max(8, rect.top - Math.min(menu.scrollHeight, available) - gap) : rect.bottom + gap) + "px";
      menu.style.bottom = "auto";
      document.body.appendChild(menu);
      const active = menu.querySelector('[aria-selected="true"]');
      active?.scrollIntoView({block:"nearest"});
    };
    trigger.addEventListener("click",() => {
      if (wrap.classList.contains("is-open")) closeAll();
      else open();
    });
    trigger.addEventListener("keydown",(event) => {
      if (event.key === "Escape") {closeAll();return;}
      if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();open();
        menu.querySelector('[aria-selected="true"]')?.focus();
      }
    });
    menu.addEventListener("keydown",(event) => {
      const items = Array.from(menu.querySelectorAll(".custom-select-option:not(:disabled)"));
      const current = items.indexOf(document.activeElement);
      if (event.key === "Escape") {closeAll();trigger.focus();return;}
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const next = event.key === "ArrowDown" ? Math.min(items.length-1,current+1) : Math.max(0,current-1);
        items[next]?.focus();
      }
    });
    select.addEventListener("change",rebuild);
    new MutationObserver(rebuild).observe(select,{childList:true,subtree:true,characterData:true});
    rebuild();
  };
  selectNodes.forEach(enhance);
  document.addEventListener("pointerdown",(event) => {
    if (!event.target.closest(".custom-select-wrap") && !event.target.closest(".custom-select-menu")) closeAll();
  });
  document.addEventListener("keydown",(event) => {
    if (event.key === "Escape") closeAll();
  });
  // Close fixed menus before their trigger moves, avoiding detached-looking overlays.
  window.addEventListener("scroll", () => closeAll(), {passive:true});
  window.addEventListener("resize", () => closeAll(), {passive:true});
})();
