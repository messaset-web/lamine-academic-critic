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


// القراءة الصوتية: تستخدم محرك Android الأصلي داخل APK، وتعود إلى SpeechSynthesis في المتصفح.
(() => {
  const portrait = document.getElementById("voicePortrait");
  const hint = document.getElementById("voiceHint");
  if (!portrait) return;
  const nativeTTS = !!(window.AndroidTTS && typeof window.AndroidTTS.speak === "function");
  const browserTTS = "speechSynthesis" in window;
  if (!nativeTTS && !browserTTS) {
    if (hint) hint.textContent = "ميزة القراءة الصوتية غير متاحة على هذا الجهاز.";
    return;
  }
  let speaking = false;
  let queue = [];
  let queueIndex = 0;

  function collectReadableResults() {
    return String(lastReport || "").trim();
  }
  function splitForSpeech(text) {
    const chunks = [];
    let remaining = text.replace(/\\s+/g, " ").trim();
    while (remaining.length) {
      if (remaining.length <= 700) { chunks.push(remaining); break; }
      let cut = Math.max(remaining.lastIndexOf("。", 700), remaining.lastIndexOf(".", 700),
        remaining.lastIndexOf("؛", 700), remaining.lastIndexOf("،", 700));
      if (cut < 250) cut = remaining.lastIndexOf(" ", 700);
      if (cut < 1) cut = 700;
      chunks.push(remaining.slice(0, cut + 1).trim());
      remaining = remaining.slice(cut + 1).trim();
    }
    return chunks;
  }
  function setState(active, message) {
    speaking = active;
    portrait.setAttribute("aria-pressed", active ? "true" : "false");
    if (hint) hint.textContent = message;
  }
  function stopReading() {
    if (nativeTTS) window.AndroidTTS.stop();
    else window.speechSynthesis.cancel();
    queue = [];
    queueIndex = 0;
    setState(false, "توقفت القراءة. اضغط على الصورة لإعادة القراءة.");
  }
  function speakNext() {
    if (!speaking || queueIndex >= queue.length) {
      setState(false, "انتهت قراءة التقرير. اضغط على الصورة لإعادتها.");
      return;
    }
    const chunk = queue[queueIndex++];
    if (nativeTTS) {
      if (!window.AndroidTTS.isReady()) {
        setState(false, "محرك الصوت العربي غير جاهز. تحقق من تثبيت صوت عربي في إعدادات الهاتف.");
        return;
      }
      if (!window.AndroidTTS.speak(chunk)) {
        setState(false, "تعذر تشغيل محرك الصوت. تحقق من إعدادات تحويل النص إلى كلام.");
      }
      return;
    }
    const utterance = new SpeechSynthesisUtterance(chunk);
    utterance.lang = "ar";
    utterance.rate = 0.92;
    const voice = window.speechSynthesis.getVoices().find(v => /^ar([_-]|$)/i.test(v.lang));
    if (voice) utterance.voice = voice;
    utterance.onend = speakNext;
    utterance.onerror = () => setState(false, "تعذرت متابعة القراءة الصوتية.");
    window.speechSynthesis.speak(utterance);
  }
  window.onNativeTtsDone = () => { if (speaking) speakNext(); };
  window.onNativeTtsError = () => setState(false, "تعذر النطق. تحقق من توفر صوت عربي على الهاتف.");
  function toggleReading() {
    if (speaking) { stopReading(); return; }
    const text = collectReadableResults();
    if (!text) {
      if (hint) hint.textContent = "اعرض تقريرًا نقديًا أولًا، ثم اضغط على الصورة.";
      return;
    }
    if (nativeTTS && !window.AndroidTTS.isReady()) {
      if (hint) hint.textContent = "الصوت العربي غير جاهز. افتح إعدادات الهاتف ثم تحويل النص إلى كلام وثبّت صوتًا عربيًا.";
      return;
    }
    if (!nativeTTS) window.speechSynthesis.cancel();
    queue = splitForSpeech(text);
    queueIndex = 0;
    setState(true, "يجري قراءة التقرير… اضغط على الصورة للإيقاف.");
    speakNext();
  }
  portrait.addEventListener("click", toggleReading);
  portrait.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggleReading(); }
  });
  window.addEventListener("beforeunload", () => {
    if (nativeTTS) window.AndroidTTS.stop();
    else window.speechSynthesis.cancel();
  });
})();
