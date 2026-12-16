const textArea = document.getElementById("literaryText");
const count = document.getElementById("count");
const button = document.getElementById("analyze");
const errorBox = document.getElementById("error");
const loading = document.getElementById("loading");
const resultSection = document.getElementById("resultSection");
const report = document.getElementById("report");
let lastReport = "";

textArea.addEventListener("input", () => {
  count.textContent = `${textArea.value.length.toLocaleString("ar")} حرف`;
});

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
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
    lastReport = data.report;
    report.innerHTML = markdownLite(data.report);
    resultSection.classList.remove("hidden");
    resultSection.scrollIntoView({behavior:"smooth", block:"start"});
  } catch (e) {
    errorBox.textContent = e.message || "حدث خطأ غير متوقع.";
  } finally {
    loading.classList.add("hidden");
    button.disabled = false;
  }
});
document.getElementById("copy").addEventListener("click", async () => {
  if (!lastReport) return;
  try {
    await navigator.clipboard.writeText(lastReport);
    document.getElementById("copy").textContent = "تم النسخ";
    setTimeout(() => document.getElementById("copy").textContent = "نسخ التقرير", 1800);
  } catch { document.getElementById("copy").textContent = "تعذر النسخ"; }
});
