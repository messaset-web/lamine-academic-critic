import { LiteraryCommunityApi } from "./api-client.js";

if (new URLSearchParams(location.search).get("mode") === "api") {

const root = document.body;
const state = { api: null, profile: null, busy: false };

root.innerHTML = `
  <main class="api-shell" dir="rtl">
    <section class="api-card">
      <header class="api-brand"><span class="api-seal">م</span><div><strong>LAMINE ACADEMIC CRITIC</strong><small>مساحة الكاتب التجريبية · اتصال مباشر بالخادم</small></div></header>
      <div class="api-rule"></div>
      <h1>الدخول إلى الملتقى الأدبي</h1>
      <p class="api-intro">هذا وضع تجريبي مستقل. لا تُحفظ كلمة المرور أو جلسة الدخول في التخزين المحلي؛ تنتهي الجلسة عند تحديث الصفحة أو إغلاقها.</p>
      <form id="api-connect-form">
        <label for="api-base">عنوان خادم المجتمع (API)</label>
        <input id="api-base" name="apiBase" type="url" inputmode="url" placeholder="https://your-api.example.com" autocomplete="url" required>
        <button class="api-button secondary" type="submit">الاتصال بالخادم</button>
      </form>
      <p id="api-connection" class="api-status" role="status">لم يتم الاتصال بأي خادم بعد.</p>
      <section id="api-login-panel" hidden>
        <div class="api-rule"></div>
        <h2>بيانات الدخول</h2>
        <form id="api-login-form">
          <label for="api-email">البريد الإلكتروني</label>
          <input id="api-email" name="email" type="email" autocomplete="username" required maxlength="320">
          <label for="api-password">كلمة المرور</label>
          <input id="api-password" name="password" type="password" autocomplete="current-password" required maxlength="128">
          <button class="api-button" type="submit">دخول آمن</button>
        </form>
      </section>
      <section id="api-profile-panel" hidden>
        <div class="api-rule"></div>
        <div class="api-profile-head"><div><h2>ملفي الشخصي</h2><p id="api-identity" class="api-status"></p></div><button id="api-logout" class="api-button secondary" type="button">تسجيل الخروج</button></div>
        <form id="api-profile-form">
          <label for="api-display-name">الاسم الظاهر</label>
          <input id="api-display-name" name="displayName" required minlength="2" maxlength="80">
          <label for="api-bio">نبذة الكاتب</label>
          <textarea id="api-bio" name="bio" rows="4" maxlength="500"></textarea>
          <label for="api-visibility">خصوصية الملف الشخصي</label>
          <select id="api-visibility" name="visibility">
            <option value="public">عام</option>
            <option value="followers">المتابعون فقط</option>
            <option value="friends">الأصدقاء فقط</option>
            <option value="private">خاص</option>
          </select>
          <button class="api-button" type="submit">حفظ الملف الشخصي</button>
        </form>
      </section>
      <p id="api-message" class="api-message" role="status" aria-live="polite"></p>
      <footer>هذه النسخة لا تتصل تلقائيًا بالخدمة الإنتاجية ولا تغيّر بياناتها إلا عبر عنوان API الذي تدخله بنفسك.</footer>
    </section>
  </main>`;

const $ = (id) => document.getElementById(id);
function message(text, isError = false) {
  $("api-message").textContent = text;
  $("api-message").classList.toggle("error", isError);
}
function setBusy(value) {
  state.busy = value;
  root.querySelectorAll("button").forEach((button) => { button.disabled = value; });
}
function showProfile(profile) {
  state.profile = profile;
  $("api-identity").textContent = "@" + profile.username + " · الحساب متصل بالخادم";
  $("api-display-name").value = profile.display_name || "";
  $("api-bio").value = profile.bio || "";
  $("api-visibility").value = profile.profile_visibility || "public";
  $("api-login-panel").hidden = true;
  $("api-profile-panel").hidden = false;
}
$("api-connect-form").addEventListener("submit", (event) => {
  event.preventDefault();
  try {
    const baseUrl = $("api-base").value.trim();
    state.api = new LiteraryCommunityApi({ baseUrl });
    $("api-connection").textContent = "تم التحقق من صيغة العنوان. أدخل بيانات الدخول للمتابعة.";
    $("api-login-panel").hidden = false;
    $("api-profile-panel").hidden = true;
    message("");
  } catch (error) {
    state.api = null;
    $("api-login-panel").hidden = true;
    message(error.message || "عنوان الخادم غير صالح.", true);
  }
});
$("api-login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.api || state.busy) return;
  setBusy(true);
  message("جارٍ التحقق من بيانات الدخول…");
  try {
    await state.api.login($("api-email").value.trim(), $("api-password").value);
    const profile = await state.api.me();
    $("api-password").value = "";
    showProfile(profile);
    message("تم تسجيل الدخول وتحميل الملف الشخصي من الخادم.");
  } catch (error) {
    state.api?.clearSession();
    message(error.message || "تعذر تسجيل الدخول. تحقق من الاتصال والبيانات.", true);
  } finally { setBusy(false); }
});
$("api-profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.api?.authenticated || state.busy) return;
  setBusy(true);
  message("جارٍ حفظ التعديلات…");
  try {
    const profile = await state.api.updateMe({
      display_name: $("api-display-name").value.trim(),
      bio: $("api-bio").value.trim(),
      profile_visibility: $("api-visibility").value
    });
    showProfile(profile);
    message("حُفظ الملف الشخصي في الخادم بنجاح.");
  } catch (error) {
    message(error.message || "تعذر حفظ الملف الشخصي.", true);
  } finally { setBusy(false); }
});
$("api-logout").addEventListener("click", () => {
  state.api?.clearSession();
  state.profile = null;
  $("api-password").value = "";
  $("api-profile-panel").hidden = true;
  $("api-login-panel").hidden = true;
  $("api-connection").textContent = "انتهت الجلسة. يمكنك الاتصال مجددًا.";
  message("تم مسح رمز الجلسة من ذاكرة الصفحة.");
});

}
