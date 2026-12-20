import { LiteraryCommunityApi } from "./api-client.js";

if (new URLSearchParams(location.search).get("mode") === "api") {
  const root = document.body;
  const state = { api: null, profile: null, busy: false, posts: [] };
  root.innerHTML = `
    <main class="api-shell" dir="rtl">
      <section class="api-card">
        <header class="api-brand"><span class="api-seal">م</span><div><strong>LAMINE ACADEMIC CRITIC</strong><small>مساحة الكاتب التجريبية · اتصال مباشر بالخادم</small></div></header>
        <div class="api-rule"></div>
        <nav class="api-main-nav" id="api-main-nav" aria-label="التنقل الرئيسي" hidden>
          <button type="button" class="active" data-api-main-view="community">الساحة الأدبية</button>
          <button type="button" data-api-main-view="profile">ملفي الشخصي</button>
        </nav>
        <h1>الدخول إلى الملتقى الأدبي</h1>
        <p class="api-intro">وضع تجريبي مستقل. لا تُحفظ كلمة المرور أو جلسة الدخول في التخزين المحلي؛ تنتهي الجلسة عند تحديث الصفحة أو إغلاقها.</p>
        <form id="api-connect-form">
          <label for="api-base">عنوان خادم المجتمع (API)</label>
          <input id="api-base" name="apiBase" type="url" inputmode="url" placeholder="https://your-api.example.com" autocomplete="url" required>
          <button class="api-button secondary" type="submit">الاتصال بالخادم</button>
        </form>
        <p id="api-connection" class="api-status" role="status">لم يتم الاتصال بأي خادم بعد.</p>
        <section id="api-login-panel" hidden>
          <div class="api-rule"></div><h2>بيانات الدخول</h2>
          <form id="api-login-form">
            <label for="api-email">البريد الإلكتروني</label><input id="api-email" name="email" type="email" autocomplete="username" required maxlength="320">
            <label for="api-password">كلمة المرور</label><input id="api-password" name="password" type="password" autocomplete="current-password" required maxlength="128">
            <button class="api-button" type="submit">دخول آمن</button>
          </form>
          <details class="api-auth-extra">
            <summary>إنشاء حساب جديد</summary>
            <form id="api-register-form">
              <label for="api-register-name">الاسم الظاهر</label><input id="api-register-name" maxlength="80" required>
              <label for="api-register-username">اسم المستخدم</label><input id="api-register-username" maxlength="30" required autocomplete="username">
              <label for="api-register-email">البريد الإلكتروني</label><input id="api-register-email" type="email" maxlength="320" required>
              <label for="api-register-password">كلمة المرور (12–128 حرفاً)</label><input id="api-register-password" type="password" minlength="12" maxlength="128" required autocomplete="new-password">
              <button class="api-button secondary" type="submit">إنشاء الحساب وإرسال رابط التحقق</button>
            </form>
          </details>
          <details class="api-auth-extra">
            <summary>لم يصلك رابط تأكيد البريد؟</summary>
            <form id="api-resend-verification-form">
              <label for="api-resend-email">البريد الإلكتروني للحساب</label><input id="api-resend-email" type="email" maxlength="320" required>
              <button class="api-button secondary" type="submit">إعادة إرسال رابط التحقق</button>
            </form>
          </details>
          <details class="api-auth-extra">
            <summary>نسيت كلمة المرور؟</summary>
            <form id="api-reset-request-form">
              <label for="api-reset-email">البريد الإلكتروني للحساب</label><input id="api-reset-email" type="email" maxlength="320" required>
              <button class="api-button secondary" type="submit">طلب رابط الاستعادة</button>
            </form>
          </details>
          <section id="api-token-panel" hidden>
            <div class="api-rule"></div><h2 id="api-token-heading">تأكيد الحساب</h2>
            <form id="api-verify-form">
              <label for="api-verify-token">رمز التحقق</label><input id="api-verify-token" required autocomplete="off">
              <button class="api-button" type="submit">تأكيد البريد الإلكتروني</button>
            </form>
            <form id="api-reset-confirm-form" hidden>
              <label for="api-reset-token">رمز الاستعادة</label><input id="api-reset-token" required autocomplete="off">
              <label for="api-reset-new-password">كلمة المرور الجديدة</label><input id="api-reset-new-password" type="password" minlength="12" maxlength="128" required autocomplete="new-password">
              <label for="api-reset-confirm-password">تأكيد كلمة المرور</label><input id="api-reset-confirm-password" type="password" minlength="12" maxlength="128" required autocomplete="new-password">
              <button class="api-button" type="submit">حفظ كلمة المرور الجديدة</button>
            </form>
          </section>
        </section>
        <section id="api-profile-panel" hidden>
          <div class="api-rule"></div>
          <div class="api-profile-head"><div><h2>ملفي الشخصي</h2><p id="api-identity" class="api-status"></p></div><button id="api-logout" class="api-button secondary" type="button">تسجيل الخروج</button></div>
          <form id="api-profile-form">
            <label for="api-display-name">الاسم الظاهر</label><input id="api-display-name" name="displayName" required minlength="2" maxlength="80">
            <label for="api-bio">نبذة الكاتب</label><textarea id="api-bio" name="bio" rows="3" maxlength="500"></textarea>
            <label for="api-visibility">خصوصية الملف الشخصي</label><select id="api-visibility" name="visibility"><option value="public">عام</option><option value="followers">المتابعون فقط</option><option value="friends">الأصدقاء فقط</option><option value="private">خاص</option></select>
            <button class="api-button" type="submit">حفظ الملف الشخصي</button>
          </form>
          <div class="api-rule"></div>
          <h3>أمان الحساب</h3>
          <p class="api-status">تغيير كلمة المرور يُنهي جميع الجلسات المفتوحة لهذا الحساب، وستحتاج إلى تسجيل الدخول مجدداً.</p>
          <form id="api-password-form">
            <label for="api-current-password">كلمة المرور الحالية</label>
            <input id="api-current-password" name="currentPassword" type="password" autocomplete="current-password" minlength="1" maxlength="128" required>
            <label for="api-new-password">كلمة المرور الجديدة</label>
            <input id="api-new-password" name="newPassword" type="password" autocomplete="new-password" minlength="12" maxlength="128" required>
            <label for="api-confirm-password">تأكيد كلمة المرور الجديدة</label>
            <input id="api-confirm-password" name="confirmPassword" type="password" autocomplete="new-password" minlength="12" maxlength="128" required>
            <button class="api-button secondary" type="submit">تغيير كلمة المرور وإنهاء الجلسات</button>
          </form>
          <div class="api-profile-head"><div><h3>بيانات حسابي</h3><p class="api-status">نزّل نسخة JSON من بياناتك المسجلة في هذه الخدمة.</p></div><button id="api-export-data" class="api-button secondary" type="button">تصدير بياناتي</button></div>
          <div class="api-rule"></div>
          <details class="api-auth-extra">
            <summary>حذف الحساب من الملتقى</summary>
            <p class="api-status">سيُزال ملفك ومنشوراتك وتعليقاتك وعلاقاتك، وتُحذف نصوص رسائلك من المحادثات. تبقى رسائل الآخرين وبلاغات المراجعة وسجلات المشرفين وفق سياسة الاحتفاظ. لا يمكن التراجع عن العملية.</p>
            <form id="api-delete-account-form">
              <label for="api-delete-current-password">أدخل كلمة المرور الحالية لتأكيد الحذف</label>
              <input id="api-delete-current-password" type="password" autocomplete="current-password" minlength="1" maxlength="128" required>
              <button class="api-button secondary" type="submit">تأكيد حذف الحساب</button>
            </form>
          </details>
        </section>
        <section id="api-community-panel" hidden>
          <div class="api-rule"></div><h2>ساحة الكتاب</h2>
          <form id="api-post-form" class="api-glass-composer">
            <label class="api-composer-label" for="api-post-body">مساحة الكتابة</label>
            <textarea id="api-post-body" rows="5" maxlength="20000" required placeholder="اكتب أو ألصق نصك هنا…"></textarea>
            <div class="api-composer-footer"><span>سيكون منشورك عاماً افتراضياً</span><button class="api-button" type="submit">نشر</button></div>
          </form>
          <div class="api-profile-head"><h2>المنشورات</h2><button id="api-refresh-feed" class="api-button secondary" type="button">تحديث الساحة</button></div>
          <div id="api-feed" aria-live="polite"></div>
          <div class="api-rule"></div>
          <section class="api-social-tools">
            <div class="api-profile-head"><h2>اكتشاف الكتّاب</h2><button id="api-discover-refresh" class="api-button secondary" type="button">تحديث</button></div>
            <div id="api-writers" aria-live="polite"></div>
            <div id="api-writer-detail" class="api-comments" aria-live="polite" hidden></div>
            <div class="api-profile-head"><h2>الحسابات المحظورة</h2><button id="api-blocks-refresh" class="api-button secondary" type="button">تحديث القائمة</button></div>
            <div id="api-blocks" aria-live="polite"></div>
            <div class="api-profile-head"><h2>طلبات الصداقة الواردة</h2><button id="api-friends-refresh" class="api-button secondary" type="button">تحديث الطلبات</button></div>
            <div id="api-friend-requests" aria-live="polite"></div>
            <div class="api-profile-head"><h2>المراسلات الخاصة</h2><button id="api-messages-refresh" class="api-button secondary" type="button">تحديث المحادثة</button></div>
            <label for="api-message-peer">اختر صديقًا لإظهار المحادثة</label><select id="api-message-peer"><option value="">اختر صديقًا</option></select>
            <div id="api-message-thread" class="api-comments" aria-live="polite"></div>
            <form id="api-message-form" class="api-comment-form"><input id="api-message-body" type="text" maxlength="4000" required aria-label="اكتب رسالة خاصة" placeholder="اكتب رسالة…"><button class="api-button secondary" type="submit">إرسال</button></form>
            <div class="api-profile-head"><h2>الإشعارات</h2><button id="api-notifications-refresh" class="api-button secondary" type="button">تحديث الإشعارات</button></div>
            <div id="api-notifications" aria-live="polite"></div>
            <button id="api-notifications-read-all" class="api-button secondary" type="button">تعليم الكل كمقروء</button>
            <section id="api-moderation-panel" hidden>
              <div class="api-rule"></div>
              <div class="api-profile-head"><h2>إدارة البلاغات</h2><button id="api-moderation-refresh" class="api-button secondary" type="button">تحديث البلاغات</button></div>
              <label for="api-moderation-filter">حالة البلاغ</label>
              <select id="api-moderation-filter"><option value="pending">قيد المراجعة</option><option value="reviewed">تمت المراجعة</option><option value="dismissed">مرفوض</option><option value="actioned">تم اتخاذ إجراء</option><option value="">كل الحالات</option></select>
              <div id="api-moderation-reports" aria-live="polite"></div>
            </section>
          </section>
        </section>
        <p id="api-message" class="api-message" role="status" aria-live="polite"></p>
        <footer>لا يتصل هذا الوضع تلقائيًا بخدمة الإنتاج. كل منشور يُرسل إلى عنوان API الذي أدخلته، وفق صلاحيات الحساب وإعدادات الخصوصية.</footer>
      </section>
    </main>`;
  const $ = id => document.getElementById(id);
  const mainNav = $("api-main-nav");
  const topbar = document.createElement("header");
  topbar.className = "api-topbar";
  const brand = root.querySelector(".api-brand");
  const globalSearch = document.createElement("input");
  globalSearch.id = "api-global-search";
  globalSearch.type = "search";
  globalSearch.className = "api-global-search";
  globalSearch.placeholder = "ابحث في المنشورات...";
  globalSearch.setAttribute("aria-label", "ابحث في المنشورات");
  topbar.append(brand, globalSearch, mainNav);
  const apiCard = root.querySelector(".api-card");
  apiCard.prepend(topbar);
  apiCard.querySelector(":scope > .api-rule")?.remove();
  const communityPanel = $("api-community-panel");
  const communityTabs = document.createElement("nav");
  communityTabs.className = "api-community-tabs";
  communityTabs.setAttribute("aria-label", "خدمات الملتقى");
  const communityStack = document.createElement("div");
  communityStack.className = "api-view-stack";
  const communitySide = document.createElement("aside");
  communitySide.className = "api-side-rail";
  const sideCard = document.createElement("section");
  sideCard.className = "api-side-card";
  sideCard.innerHTML = '<span class="side-kicker">LAMINE · LITERARY SPACE</span><h3>مساحة تتّسع للكلمة</h3><p>هنا تلتقي النصوص بأصحابها. اختر الخدمة التي تحتاجها، واترك للقراءة مساحتها.</p><div class="api-side-ornament"></div><p>الملتقى فضاء للحوار الأدبي، واحترام الكاتب، وحرية النص.</p>';
  communitySide.append(sideCard);

  function makeCommunityView(id, label, nodes) {
    const panel = document.createElement("section");
    panel.className = "api-view-panel";
    panel.dataset.apiView = id;
    panel.hidden = true;
    nodes.filter(Boolean).forEach(node => panel.append(node));
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.dataset.apiCommunityView = id;
    communityTabs.append(button);
    communityStack.append(panel);
    return panel;
  }

  function buildCommunityNavigation() {
    const heading = communityPanel.querySelector(":scope > h2");
    const postForm = $("api-post-form");
    const feedHeading = postForm?.nextElementSibling;
    const feed = $("api-feed");
    const social = communityPanel.querySelector(".api-social-tools");
    if (!heading || !postForm || !feedHeading || !feed || !social) return;
    const nodes = Array.from(social.children);
    if (nodes.length < 16) return;
    makeCommunityView("feed", "الساحة", [postForm, feedHeading, feed]);
    makeCommunityView("writers", "اكتشاف الكتّاب", [nodes[0], nodes[1], nodes[2]]);
    makeCommunityView("relations", "الأصدقاء والحظر", [nodes[3], nodes[4], nodes[5], nodes[6]]);
    makeCommunityView("messages", "الرسائل", [nodes[7], nodes[8], nodes[9], nodes[10], nodes[11]]);
    makeCommunityView("notifications", "الإشعارات", [nodes[12], nodes[13], nodes[14], nodes[15]]);
    social.remove();
    communityPanel.replaceChildren(heading, communityTabs, communityStack, communitySide);
    setCommunityView("feed");
  }

  function setCommunityView(view) {
    communityStack.querySelectorAll(".api-view-panel").forEach(panel => {
      panel.hidden = panel.dataset.apiView !== view;
    });
    communityTabs.querySelectorAll("button[data-api-community-view]").forEach(button => {
      const active = button.dataset.apiCommunityView === view;
      button.classList.toggle("active", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
  }

  function setMainView(view) {
    const showProfile = view === "profile";
    $("api-profile-panel").hidden = !showProfile;
    $("api-community-panel").hidden = showProfile;
    mainNav.querySelectorAll("button[data-api-main-view]").forEach(button => {
      const active = button.dataset.apiMainView === view;
      button.classList.toggle("active", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
  }

  buildCommunityNavigation();
  globalSearch.addEventListener("input", () => {
    if (!communityPanel.hidden) {
      const activeFeed = communityStack.querySelector('[data-api-view="feed"]');
      if (activeFeed && !activeFeed.hidden) renderFeed();
    }
  });
  mainNav.addEventListener("click", event => {
    const button = event.target.closest("button[data-api-main-view]");
    if (button) setMainView(button.dataset.apiMainView);
  });
  communityTabs.addEventListener("click", event => {
    const button = event.target.closest("button[data-api-community-view]");
    if (button) setCommunityView(button.dataset.apiCommunityView);
  });
  communitySide.addEventListener("click", event => {
    const button = event.target.closest("button[data-api-community-view]");
    if (button) setCommunityView(button.dataset.apiCommunityView);
  });
  const fragment = new URLSearchParams(location.hash.slice(1));
  const fragmentPurpose = fragment.get("purpose");
  const fragmentToken = fragment.get("token");
  if (fragmentToken && ["verify_email", "reset_password"].includes(fragmentPurpose)) {
    $("api-token-panel").hidden = false;
    if (fragmentPurpose === "verify_email") {
      $("api-verify-token").value = fragmentToken;
      $("api-reset-confirm-form").hidden = true;
      $("api-token-heading").textContent = "تأكيد البريد الإلكتروني";
    } else {
      $("api-reset-token").value = fragmentToken;
      $("api-verify-form").hidden = true;
      $("api-reset-confirm-form").hidden = false;
      $("api-token-heading").textContent = "استعادة كلمة المرور";
    }
    // Keep the secret in memory only; remove it from the visible address bar.
    history.replaceState(null, "", location.pathname + location.search);
  }
  function message(value, isError = false) {
    $("api-message").textContent = value;
    $("api-message").classList.toggle("error", isError);
  }
  function setBusy(value) {
    state.busy = value;
    root.querySelectorAll("button").forEach(button => { button.disabled = value; });
  }
  function showProfile(profile) {
    if (!profile || typeof profile.username !== "string") throw new Error("The API returned an invalid profile");
    state.profile = profile;
    $("api-identity").textContent = "@" + profile.username + " · الحساب متصل بالخادم";
    $("api-display-name").value = profile.display_name || "";
    $("api-bio").value = profile.bio || "";
    $("api-visibility").value = profile.profile_visibility || "public";
    $("api-login-panel").hidden = true;
    root.querySelector(".api-card")?.classList.add("is-authenticated");
    mainNav.hidden = false;
    setMainView("community");
  }
  function buildReportForm(targetType, targetId) {
    const form = document.createElement("form");
    form.className = "api-comment-form";
    const reason = document.createElement("select");
    reason.setAttribute("aria-label", "سبب الإبلاغ");
    for (const [value, label] of [["harassment", "مضايقة"], ["hate", "خطاب كراهية"], ["spam", "رسائل مزعجة"], ["privacy", "انتهاك الخصوصية"], ["impersonation", "انتحال شخصية"], ["other", "سبب آخر"]]) {
      const option = document.createElement("option"); option.value = value; option.textContent = label; reason.append(option);
    }
    const details = document.createElement("textarea");
    details.rows = 2; details.maxLength = 1000; details.required = true;
    details.placeholder = "اشرح سبب الإبلاغ بإيجاز…";
    details.setAttribute("aria-label", "تفاصيل الإبلاغ");
    const submit = document.createElement("button");
    submit.type = "submit"; submit.className = "api-button secondary"; submit.textContent = "إبلاغ للمراجعة";
    form.append(reason, details, submit);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const explanation = details.value.trim();
      if (!explanation || state.busy) return;
      setBusy(true);
      try {
        await state.api.report({ target_type: targetType, target_id: targetId, reason: reason.value, details: explanation });
        form.replaceChildren();
        const sent = document.createElement("p");
        sent.textContent = "وصل البلاغ إلى قائمة المراجعة.";
        form.append(sent);
        message("أُرسل البلاغ للمراجعة. لا يعني ذلك اتخاذ إجراء تلقائيًا.");
      } catch (error) { message(error.message || "تعذر إرسال البلاغ.", true); }
      finally { setBusy(false); }
    });
    return form;
  }
  function renderComment(item, post) {
    const line = document.createElement("div");
    line.className = "api-comment-line";
    const content = document.createElement("p");
    const author = item.author?.display_name || item.author?.username || "كاتب";
    const authorLink = document.createElement("button");
    authorLink.type = "button";
    authorLink.className = "api-button secondary api-author-link";
    authorLink.textContent = author;
    authorLink.disabled = !item.author?.username;
    authorLink.addEventListener("click", () => showWriterProfile(item.author?.username));
    const bodyText = document.createTextNode(": " + (item.body || ""));
    content.append(authorLink, bodyText);
    line.append(content);
    if (Number(item.author?.id) !== Number(state.profile.id)) {
      line.append(buildReportForm("comment", item.id));
    }
    if (Number(item.author?.id) === Number(state.profile.id)) {
      const edit = document.createElement("button");
      edit.type = "button"; edit.className = "api-button secondary"; edit.textContent = "تعديل التعليق";
      edit.addEventListener("click", async () => {
        if (state.busy) return;
        const next = window.prompt("تعديل تعليقك:", item.body || "");
        if (next === null) return;
        if (!next.trim()) { message("لا يمكن حفظ تعليق فارغ.", true); return; }
        setBusy(true);
        try {
          const updated = await state.api.updateComment(item.id, next.trim());
          item.body = updated.body;
          bodyText.textContent = ": " + updated.body;
          message("تم تعديل تعليقك.");
        } catch (error) { message(error.message || "تعذر تعديل التعليق.", true); }
        finally { setBusy(false); }
      });
      const remove = document.createElement("button");
      remove.type = "button"; remove.className = "api-button secondary"; remove.textContent = "حذف التعليق";
      remove.addEventListener("click", async () => {
        if (state.busy || !window.confirm("هل تريد حذف تعليقك؟")) return;
        setBusy(true);
        try {
          await state.api.deleteComment(item.id);
          line.remove();
          message("تم حذف التعليق.");
        } catch (error) { message(error.message || "تعذر حذف التعليق.", true); }
        finally { setBusy(false); }
      });
      line.append(edit, remove);
    }
    return line;
  }
  async function showWriterProfile(username) {
    if (!username || state.busy) return;
    const detail = $("api-writer-detail");
    if (!detail) return;
    setMainView("community");
    setCommunityView("writers");
    setBusy(true);
    detail.replaceChildren();
    const loading = document.createElement("p");
    loading.textContent = "جارٍ تحميل الملف الشخصي…";
    detail.append(loading);
    detail.hidden = false;
    try {
      const profile = await state.api.profile(username);
      detail.replaceChildren();
      const title = document.createElement("h3"); title.textContent = profile.display_name || profile.username || "كاتب";
      const handle = document.createElement("p"); handle.textContent = "@" + profile.username;
      const about = document.createElement("p"); about.textContent = profile.bio || "لم يضف الكاتب نبذة بعد.";
      const visibility = document.createElement("p"); visibility.textContent = "خصوصية الملف: " + (profile.profile_visibility || "غير محددة");
      const close = document.createElement("button");
      close.type = "button"; close.className = "api-button secondary"; close.textContent = "إغلاق الملف";
      close.addEventListener("click", () => { detail.hidden = true; detail.replaceChildren(); });
      detail.append(title, handle, about, visibility, close);
    } catch (error) {
      detail.replaceChildren();
      const notice = document.createElement("p");
      notice.textContent = error.message || "تعذر عرض الملف الشخصي؛ قد تمنع إعدادات الخصوصية ذلك.";
      const close = document.createElement("button");
      close.type = "button"; close.className = "api-button secondary"; close.textContent = "إغلاق";
      close.addEventListener("click", () => { detail.hidden = true; detail.replaceChildren(); });
      detail.append(notice, close);
    } finally { setBusy(false); }
  }
  function playWaterDrop() {
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) return;
      const context = new AudioContextClass();
      const now = context.currentTime;
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(1050, now);
      oscillator.frequency.exponentialRampToValueAtTime(520, now + 0.11);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(0.045, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.19);
      oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(now); oscillator.stop(now + 0.2);
      oscillator.addEventListener("ended", () => context.close(), { once: true });
    } catch { /* Audio is an optional enhancement; liking must still work silently. */ }
  }

  function renderFeed() {
    const feed = $("api-feed");
    feed.replaceChildren();
    const query = $("api-global-search")?.value.trim().toLocaleLowerCase() || "";
    const visiblePosts = state.posts.filter(post => {
      if (!query) return true;
      const searchable = [post.title, post.body, post.author?.display_name, post.author?.username]
        .filter(Boolean).join(" ").toLocaleLowerCase();
      return searchable.includes(query);
    });
    if (!visiblePosts.length) {
      const empty = document.createElement("p");
      empty.className = "api-status";
      empty.textContent = query ? "لا توجد منشورات تطابق البحث." : "لا توجد منشورات ظاهرة في هذه الساحة بعد.";
      feed.append(empty);
      return;
    }
    for (const post of visiblePosts) {
      const article = document.createElement("article");
      article.className = "api-post";
      const heading = document.createElement("h3");
      heading.textContent = post.title || "";
      heading.hidden = !post.title;
      const author = document.createElement("button");
      author.type = "button";
      author.className = "api-author-link";
      author.textContent = post.author?.display_name || post.author?.username || "كاتب";
      author.disabled = !post.author?.username;
      author.addEventListener("click", () => showWriterProfile(post.author?.username));
      const body = document.createElement("p");
      body.className = "api-post-body";
      body.textContent = post.body || "";
      const actions = document.createElement("div");
      actions.className = "api-post-actions";
      const postHead = document.createElement("div");
      postHead.className = "api-post-head";
      postHead.append(author);
      if (Number(post.author?.id) === Number(state.profile.id)) {
        const menu = document.createElement("details");
        menu.className = "api-post-menu";
        const trigger = document.createElement("summary");
        trigger.textContent = "⋯";
        trigger.setAttribute("aria-label", "خيارات المنشور");
        trigger.title = "خيارات المنشور";
        const menuItems = document.createElement("div");
        menuItems.className = "api-post-menu-items";
        const privacyPost = document.createElement("button");
        privacyPost.type = "button";
        privacyPost.textContent = post.visibility === "private" ? "جعله عاماً" : "جعله خاصاً";
        privacyPost.addEventListener("click", async () => {
          menu.open = false;
          if (state.busy) return;
          const nextVisibility = post.visibility === "private" ? "public" : "private";
          setBusy(true);
          try {
            await state.api.updatePost(post.id, { visibility: nextVisibility });
            await loadFeed();
            message(nextVisibility === "private" ? "أصبح المنشور خاصاً." : "أصبح المنشور عاماً.");
          } catch (error) { message(error.message || "تعذر تغيير خصوصية المنشور.", true); }
          finally { setBusy(false); }
        });
        const editPost = document.createElement("button");
        editPost.type = "button"; editPost.textContent = "تعديل المنشور";
        editPost.addEventListener("click", async () => {
          menu.open = false;
          if (state.busy) return;
          const nextTitle = window.prompt("عنوان المنشور:", post.title || "");
          if (nextTitle === null) return;
          const nextBody = window.prompt("نص المنشور:", post.body || "");
          if (nextBody === null || !nextBody.trim()) { message("لا يمكن حفظ منشور فارغ.", true); return; }
          setBusy(true);
          try {
            await state.api.updatePost(post.id, { title: nextTitle.trim(), body: nextBody.trim() });
            await loadFeed(); message("تم تحديث منشورك.");
          } catch (error) { message(error.message || "تعذر تعديل المنشور.", true); }
          finally { setBusy(false); }
        });
        const deletePost = document.createElement("button");
        deletePost.type = "button"; deletePost.className = "danger"; deletePost.textContent = "حذف المنشور";
        deletePost.addEventListener("click", async () => {
          menu.open = false;
          if (state.busy || !window.confirm("هل تريد حذف هذا المنشور نهائيًا؟")) return;
          setBusy(true);
          try { await state.api.deletePost(post.id); await loadFeed(); message("تم حذف المنشور."); }
          catch (error) { message(error.message || "تعذر حذف المنشور.", true); }
          finally { setBusy(false); }
        });
        menuItems.append(privacyPost, editPost, deletePost);
        menu.append(trigger, menuItems);
        postHead.append(menu);
      }

      const like = document.createElement("button");
      like.type = "button"; like.className = "api-post-action-button"; like.textContent = "👍 إعجاب";
      like.addEventListener("click", async () => {
        if (state.busy) return;
        setBusy(true);
        try { await state.api.like(post.id); like.textContent = "أُعجبك"; like.classList.add("is-liked"); playWaterDrop(); message("تم تسجيل إعجابك."); }
        catch (error) { message(error.message || "تعذر تسجيل الإعجاب.", true); }
        finally { setBusy(false); }
      });
      const commentsButton = document.createElement("button");
      commentsButton.type = "button"; commentsButton.className = "api-post-action-button"; commentsButton.textContent = "💬 التعليقات";
      const comments = document.createElement("div");
      comments.className = "api-comments";
      comments.hidden = true;
      const commentForm = document.createElement("form");
      commentForm.className = "api-comment-form";
      commentForm.hidden = true;
      const commentInput = document.createElement("input");
      commentInput.type = "text";
      commentInput.maxLength = 1000;
      commentInput.required = true;
      commentInput.setAttribute("aria-label", "اكتب تعليقًا");
      commentInput.placeholder = "أضف تعليقًا أدبيًا…";
      const commentSubmit = document.createElement("button");
      commentSubmit.type = "submit";
      commentSubmit.className = "api-button secondary";
      commentSubmit.textContent = "إرسال";
      commentForm.append(commentInput, commentSubmit);
      commentForm.addEventListener("submit", async event => {
        event.preventDefault();
        const body = commentInput.value.trim();
        if (!body || state.busy) return;
        setBusy(true);
        try {
          const created = await state.api.addComment(post.id, body);
          comments.append(renderComment(created, post));
          commentInput.value = "";
          message("أُضيف تعليقك إلى المنشور.");
        } catch (error) { message(error.message || "تعذر إرسال التعليق.", true); }
        finally { setBusy(false); }
      });
      commentsButton.addEventListener("click", async () => {
        if (state.busy) return;
        const opening = comments.hidden;
        comments.hidden = !opening;
        commentForm.hidden = !opening;
        if (!opening) return;
        setBusy(true);
        try {
          const result = await state.api.comments(post.id);
          comments.replaceChildren();
          for (const item of result.items || []) {
            comments.append(renderComment(item, post));
          }
          if (!comments.childNodes.length) comments.textContent = "لا توجد تعليقات بعد.";
        } catch (error) { message(error.message || "تعذر تحميل التعليقات.", true); }
        finally { setBusy(false); }
      });
      actions.append(like, commentsButton);
      if (Number(post.author?.id) !== Number(state.profile.id)) {
        const reportMenu = document.createElement("details");
        reportMenu.className = "api-post-menu api-report-menu";
        const reportTrigger = document.createElement("summary");
        reportTrigger.textContent = "⋯";
        reportTrigger.setAttribute("aria-label", "خيارات المنشور");
        reportTrigger.title = "خيارات المنشور";
        const reportItems = document.createElement("div");
        reportItems.className = "api-post-menu-items";
        const reportLabel = document.createElement("strong");
        reportLabel.className = "api-report-label";
        reportLabel.textContent = "الإبلاغ عن المنشور";
        reportItems.append(reportLabel, buildReportForm("post", post.id));
        reportMenu.append(reportTrigger, reportItems);
        postHead.append(reportMenu);
      }
      article.append(postHead, heading, body, actions, comments, commentForm);
      feed.append(article);
    }
  }
  async function loadFeed() {
    const result = await state.api.recommendedFeed({ limit: 30 });
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned an invalid feed");
    state.posts = result.items;
    renderFeed();
  }
  async function refreshRelationshipViews() {
    // A block/unblock changes several server-filtered surfaces at once:
    // feed visibility, discovery, friend contacts, requests, notifications.
    const results = await Promise.allSettled([
      loadFeed(), loadWriters(), loadFriendRequests(), loadNotifications(),
      loadFriends(), loadBlocks()
    ]);
    const failed = results.filter(result => result.status === "rejected").length;
    return failed === 0;
  }
  async function loadWriters() {
    const result = await state.api.discoverWriters({ limit: 20 });
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned an invalid writer list");
    const host = $("api-writers"); host.replaceChildren();
    if (!result.items.length) { host.textContent = "لا توجد اقتراحات جديدة في الوقت الحالي."; return; }
    for (const item of result.items) {
      const user = item.user; if (!user) continue;
      const card = document.createElement("article"); card.className = "api-post";
      const name = document.createElement("strong"); name.textContent = user.display_name || user.username || "كاتب";
      const view = document.createElement("button"); view.type = "button"; view.className = "api-button secondary"; view.textContent = "عرض الملف الشخصي";
      view.addEventListener("click", () => showWriterProfile(user.username));
      const bio = document.createElement("p"); bio.className = "api-status"; bio.textContent = user.bio || "لم يضف الكاتب نبذة بعد.";
      const follow = document.createElement("button"); follow.type = "button"; follow.className = "api-button secondary"; follow.textContent = "متابعة";
      follow.addEventListener("click", async () => {
        if (state.busy) return; setBusy(true);
        try { await state.api.follow(user.id); follow.textContent = "تتابعه"; follow.disabled = true; message("أصبحت تتابع هذا الكاتب."); }
        catch (error) { message(error.message || "تعذرت المتابعة.", true); }
        finally { setBusy(false); }
      });
      const block = document.createElement("button"); block.type = "button"; block.className = "api-button secondary"; block.textContent = "حظر الكاتب";
      block.addEventListener("click", async () => {
        if (state.busy || !window.confirm("هل تريد حظر هذا الحساب؟ سيُمنع التواصل المتبادل وتختفي العلاقة والمنشورات المتبادلة.")) return;
        setBusy(true);
        try {
          await state.api.block(user.id);
          card.remove();
          if (String($("api-message-peer").value) === String(user.id)) {
            $("api-message-peer").value = "";
            $("api-message-thread").textContent = "تعذر استمرار المحادثة بعد الحظر.";
          }
          const refreshed = await refreshRelationshipViews();
          message(refreshed
            ? "تم حظر الحساب وتحديث الأقسام المرتبطة."
            : "تم الحظر، لكن تعذّر تحديث بعض الأقسام. استخدم أزرار التحديث لإعادة المحاولة.",
            !refreshed);
        } catch (error) { message(error.message || "تعذر حظر الحساب.", true); }
        finally { setBusy(false); }
      });
      const reportForm = document.createElement("form"); reportForm.className = "api-comment-form";
      const reason = document.createElement("select"); reason.setAttribute("aria-label", "سبب الإبلاغ");
      for (const [value,label] of [["harassment","مضايقة"],["hate","خطاب كراهية"],["spam","رسائل مزعجة"],["privacy","انتهاك الخصوصية"],["impersonation","انتحال شخصية"],["other","سبب آخر"]]) {
        const option = document.createElement("option"); option.value = value; option.textContent = label; reason.append(option);
      }
      const details = document.createElement("textarea"); details.rows = 2; details.maxLength = 1000;
      details.required = true; details.placeholder = "اشرح سبب الإبلاغ بإيجاز…"; details.setAttribute("aria-label", "تفاصيل الإبلاغ");
      const reportSubmit = document.createElement("button"); reportSubmit.type = "submit"; reportSubmit.className = "api-button secondary"; reportSubmit.textContent = "إرسال بلاغ للمراجعة";
      reportForm.append(reason, details, reportSubmit);
      reportForm.addEventListener("submit", async event => {
        event.preventDefault();
        const explanation = details.value.trim();
        if (!explanation || state.busy) return;
        setBusy(true);
        try {
          await state.api.report({ target_type: "user", target_id: user.id, reason: reason.value, details: explanation });
          reportForm.replaceChildren();
          const sent = document.createElement("p"); sent.textContent = "وصل البلاغ إلى قائمة المراجعة."; reportForm.append(sent);
          message("أُرسل البلاغ للمراجعة. لا يعني ذلك اتخاذ إجراء تلقائيًا.");
        } catch (error) { message(error.message || "تعذر إرسال البلاغ.", true); }
        finally { setBusy(false); }
      });
      const friend = document.createElement("button"); friend.type = "button"; friend.className = "api-button secondary"; friend.textContent = "طلب صداقة";
      friend.addEventListener("click", async () => {
        if (state.busy) return; setBusy(true);
        try { await state.api.sendFriendRequest(user.id); friend.textContent = "أُرسل الطلب"; friend.disabled = true; message("أُرسل طلب الصداقة."); }
        catch (error) { message(error.message || "تعذر إرسال طلب الصداقة.", true); }
        finally { setBusy(false); }
      });
      card.append(name, bio, view, follow, friend, block, reportForm); host.append(card);
    }
  }
  async function loadBlocks() {
    const result = await state.api.blocks();
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned an invalid block list");
    const host = $("api-blocks"); host.replaceChildren();
    if (!result.items.length) { host.textContent = "لا توجد حسابات محظورة."; return; }
    for (const user of result.items) {
      const row = document.createElement("article"); row.className = "api-post";
      const name = document.createElement("strong"); name.textContent = user.display_name || user.username || "كاتب";
      const unblock = document.createElement("button"); unblock.type = "button"; unblock.className = "api-button secondary"; unblock.textContent = "إلغاء الحظر";
      unblock.addEventListener("click", async () => {
        if (state.busy) return; setBusy(true);
        try {
          await state.api.unblock(user.id);
          row.remove();
          const refreshed = await refreshRelationshipViews();
          message(refreshed
            ? "أُلغي الحظر. لا تعود العلاقات السابقة تلقائيًا."
            : "أُلغي الحظر، لكن تعذّر تحديث بعض الأقسام. استخدم أزرار التحديث لإعادة المحاولة.",
            !refreshed);
        }
        catch (error) { message(error.message || "تعذر إلغاء الحظر.", true); }
        finally { setBusy(false); }
      });
      row.append(name, unblock); host.append(row);
    }
  }
  async function loadFriendRequests() {
    const result = await state.api.incomingFriendRequests();
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned invalid friend requests");
    const host = $("api-friend-requests"); host.replaceChildren();
    if (!result.items.length) { host.textContent = "لا توجد طلبات صداقة معلّقة."; return; }
    for (const item of result.items) {
      const card = document.createElement("article"); card.className = "api-post";
      const name = document.createElement("strong"); name.textContent = item.sender?.display_name || item.sender?.username || "كاتب";
      const accept = document.createElement("button"); accept.type = "button"; accept.className = "api-button"; accept.textContent = "قبول";
      accept.addEventListener("click", async () => {
        if (state.busy) return; setBusy(true);
        try { await state.api.acceptFriendRequest(item.id); card.remove(); await loadFriends(); message("قُبل طلب الصداقة وتم تحديث قائمة المراسلات."); }
        catch (error) { message(error.message || "تعذر قبول الطلب.", true); }
        finally { setBusy(false); }
      });
      const reject = document.createElement("button"); reject.type = "button"; reject.className = "api-button secondary"; reject.textContent = "رفض";
      reject.addEventListener("click", async () => {
        if (state.busy) return; setBusy(true);
        try { await state.api.rejectFriendRequest(item.id); card.remove(); message("رُفض طلب الصداقة."); }
        catch (error) { message(error.message || "تعذر رفض الطلب.", true); }
        finally { setBusy(false); }
      });
      card.append(name, accept, reject); host.append(card);
    }
  }
  async function loadFriends() {
    const result = await state.api.messageThreads();
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned invalid conversation threads");
    const select = $("api-message-peer");
    const selected = select.value;
    select.replaceChildren();
    const placeholder = document.createElement("option"); placeholder.value = ""; placeholder.textContent = "اختر محادثة"; select.append(placeholder);
    for (const item of result.items) {
      const person = item.peer;
      if (!person || !Number.isSafeInteger(Number(person.id))) continue;
      const option = document.createElement("option"); option.value = String(person.id);
      option.textContent = (person.display_name || person.username || ("كاتب #" + person.id)) + (item.read_only ? " · للقراءة فقط" : "");
      select.append(option);
    }
    if ([...select.options].some(option => option.value === selected)) select.value = selected;
    else $("api-message-thread").textContent = "اختر محادثة لعرض المراسلات.";
  }
  async function loadMessages() {
    const peerId = $("api-message-peer").value;
    const host = $("api-message-thread"); host.replaceChildren();
    if (!peerId) { $("api-message-body").disabled = false; $("api-message-form").querySelector("button").disabled = false; host.textContent = "اختر محادثة لعرض المراسلات."; return; }
    const result = await state.api.messages(peerId, { limit: 50 });
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned invalid messages");
    const composer = $("api-message-body");
    const sendButton = $("api-message-form").querySelector("button");
    composer.disabled = result.read_only === true;
    sendButton.disabled = result.read_only === true;
    composer.placeholder = result.read_only === true ? "هذه محادثة محفوظة للقراءة فقط" : "اكتب رسالة…";
    if (result.read_only === true) {
      const note = document.createElement("p");
      note.textContent = "حُذف الحساب الآخر. يمكنك قراءة المراسلات السابقة فقط؛ لا يمكن إرسال رسائل جديدة.";
      host.append(note);
    }
    if (!result.items.length) { host.textContent = "لا توجد رسائل بعد."; return; }
    for (const item of result.items) {
      const line = document.createElement("p");
      line.textContent = (Number(item.sender_id) === Number(state.profile.id) ? "أنت: " : "الطرف الآخر: ") + item.body;
      host.append(line);
    }
  }
  async function loadModerationReports() {
    const panel = $("api-moderation-panel");
    try {
      const result = await state.api.moderationReports({ status: $("api-moderation-filter").value || undefined, limit: 50 });
      if (!result || !Array.isArray(result.items)) throw new Error("The API returned invalid moderation reports");
      panel.hidden = false;
      const host = $("api-moderation-reports"); host.replaceChildren();
      if (!result.items.length) { host.textContent = "لا توجد بلاغات ضمن هذا التصنيف."; return; }
      const reasons = { harassment: "مضايقة", hate: "خطاب كراهية", spam: "رسائل مزعجة", privacy: "انتهاك الخصوصية", impersonation: "انتحال شخصية", other: "سبب آخر" };
      const targets = { user: "حساب", post: "منشور", comment: "تعليق" };
      const statuses = { pending: "قيد المراجعة", reviewed: "تمت المراجعة", dismissed: "مرفوض", actioned: "تم اتخاذ إجراء" };
      for (const item of result.items) {
        const card = document.createElement("article"); card.className = "api-post";
        const heading = document.createElement("strong");
        heading.textContent = "بلاغ #" + item.id + " · " + (targets[item.target_type] || "عنصر") + " #" + item.target_id;
        const reporter = document.createElement("p");
        reporter.textContent = "المبلّغ: " + (item.reporter?.display_name || item.reporter?.username || "حساب غير متاح");
        const reason = document.createElement("p"); reason.textContent = "السبب: " + (reasons[item.reason] || item.reason);
        const details = document.createElement("p"); details.textContent = "التفاصيل: " + (item.details || "لم تُرفق تفاصيل.");
        const status = document.createElement("p"); status.textContent = "الحالة: " + (statuses[item.status] || item.status);
        const targetState = document.createElement("p");
        targetState.textContent = item.target_exists === false
          ? "حالة الهدف: محذوف — لا يمكن تطبيق إجراء على محتوى غير موجود."
          : item.target_exists === true ? "حالة الهدف: موجود" : "حالة الهدف: غير محددة";
        card.append(heading, reporter, reason, details, status, targetState);
        if (item.status === "pending") {
          const note = document.createElement("textarea"); note.rows = 2; note.maxLength = 1000;
          note.placeholder = "ملاحظة المراجع (اختيارية)"; note.setAttribute("aria-label", "ملاحظة المراجع للبلاغ " + item.id);
          const reviewed = document.createElement("button"); reviewed.type = "button"; reviewed.className = "api-button secondary"; reviewed.textContent = "تسجيل المراجعة";
          reviewed.addEventListener("click", () => reviewModerationReport(item.id, "reviewed", note.value));
          const dismiss = document.createElement("button"); dismiss.type = "button"; dismiss.className = "api-button secondary"; dismiss.textContent = "رفض البلاغ";
          dismiss.addEventListener("click", () => reviewModerationReport(item.id, "dismissed", note.value));
          const action = document.createElement("button"); action.type = "button"; action.className = "api-button"; action.textContent = "اتخاذ إجراء وإخفاء المحتوى/تعطيل الحساب";
          action.disabled = item.target_exists === false;
          if (action.disabled) action.title = "لا يمكن اتخاذ إجراء لأن الهدف حُذف.";
          action.addEventListener("click", () => {
            if (window.confirm("تنبيه: سيؤدي هذا الإجراء إلى إخفاء المنشور أو التعليق، أو تعطيل الحساب المبلّغ عنه. هل تؤكد؟")) {
              reviewModerationReport(item.id, "actioned", note.value);
            }
          });
          card.append(note, reviewed, dismiss, action);
        }
        const audit = document.createElement("button"); audit.type = "button"; audit.className = "api-button secondary"; audit.textContent = "سجل المراجعة";
        audit.addEventListener("click", async () => {
          if (state.busy) return; setBusy(true);
          try {
            const result = await state.api.reportAudit(item.id);
            const log = document.createElement("div"); log.className = "api-comments";
            if (!Array.isArray(result.items) || !result.items.length) log.textContent = "لا توجد عمليات مراجعة مسجلة.";
            else for (const entry of result.items) {
              const line = document.createElement("p");
              line.textContent = (entry.moderator?.display_name || entry.moderator?.username || "مشرف") + ": " +
                (statuses[entry.previous_status] || entry.previous_status) + " ← " +
                (statuses[entry.new_status] || entry.new_status) + (entry.note ? " · " + entry.note : "");
              log.append(line);
            }
            card.append(log);
            audit.disabled = true;
          } catch (error) { message(error.message || "تعذر تحميل سجل المراجعة.", true); }
          finally { setBusy(false); }
        });
        card.append(audit); host.append(card);
      }
    } catch (error) {
      if (error.status === 403) { panel.hidden = true; return; }
      throw error;
    }
  }
  async function reviewModerationReport(reportId, status, note) {
    if (state.busy) return;
    setBusy(true);
    try {
      await state.api.reviewReport(reportId, { status, note: note.trim() });
      await loadModerationReports();
      message("تم تحديث حالة البلاغ وتسجيل المراجعة.");
    } catch (error) { message(error.message || "تعذر تحديث البلاغ.", true); }
    finally { setBusy(false); }
  }
  async function loadNotifications() {
    const result = await state.api.notifications({ limit: 30 });
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned invalid notifications");
    const host = $("api-notifications"); host.replaceChildren();
    if (!result.items.length) { host.textContent = "لا توجد إشعارات جديدة."; return; }
    const labels = { follow: "بدأ بمتابعتك", comment: "علّق على منشورك", like: "أُعجب بمنشورك", friend_request: "أرسل طلب صداقة", friend_accept: "قبل طلب صداقتك", message: "أرسل إليك رسالة" };
    for (const item of result.items) {
      const line = document.createElement("div"); line.className = "api-post";
      const actor = item.actor?.display_name || item.actor?.username || "النظام";
      const label = document.createElement("span"); label.textContent = " " + (labels[item.kind] || "لديك إشعار");
      if (item.actor?.username) {
        const actorLink = document.createElement("button");
        actorLink.type = "button"; actorLink.className = "api-button secondary api-author-link";
        actorLink.textContent = actor;
        actorLink.addEventListener("click", () => showWriterProfile(item.actor.username));
        line.append(actorLink, label);
      } else {
        label.textContent = actor + label.textContent;
        line.append(label);
      }
      if (!item.is_read) {
        const read = document.createElement("button"); read.type = "button"; read.className = "api-button secondary"; read.textContent = "تعليم كمقروء";
        read.addEventListener("click", async () => {
          if (state.busy) return; setBusy(true);
          try { await state.api.markNotificationRead(item.id); read.remove(); message("تم تعليم الإشعار كمقروء."); }
          catch (error) { message(error.message || "تعذر تحديث الإشعار.", true); }
          finally { setBusy(false); }
        });
        line.append(read);
      }
      host.append(line);
    }
  }
  $("api-connect-form").addEventListener("submit", event => {
    event.preventDefault();
    try {
      const baseUrl = $("api-base").value.trim();
      state.api = new LiteraryCommunityApi({ baseUrl, timeoutMs: 60000 });
      $("api-connection").textContent = "تم التحقق من صيغة العنوان فقط. أدخل بيانات الدخول لاختبار الاتصال الفعلي.";
      $("api-login-panel").hidden = false;
      $("api-profile-panel").hidden = true;
      $("api-community-panel").hidden = true;
      message("");
    } catch (error) {
      state.api = null;
      $("api-login-panel").hidden = true;
      message(error.message || "عنوان الخادم غير صالح.", true);
    }
  });

  // The private Render preview is paired with the dedicated community API.
  // Keep the endpoint public but never persist account credentials or tokens.
  const configuredApiBase = new URLSearchParams(location.search).get("api")
    || "https://lamine-literary-community-api.onrender.com";
  $("api-base").value = configuredApiBase;
  $("api-connect-form").requestSubmit();
  $("api-register-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    const password = $("api-register-password").value;
    if (password.length < 12 || password.length > 128) {
      message("يجب أن تتراوح كلمة المرور بين 12 و128 حرفاً.", true); return;
    }
    setBusy(true); message("جارٍ إنشاء الحساب وإرسال رابط التحقق…");
    try {
      const result = await state.api.register(
        $("api-register-email").value.trim(),
        $("api-register-username").value.trim(),
        password,
        $("api-register-name").value.trim()
      );
      $("api-register-form").reset();
      message(result.message || "أُنشئ الحساب. تحقق من بريدك قبل تسجيل الدخول.");
    } catch (error) { message(error.message || "تعذر إنشاء الحساب.", true); }
    finally { setBusy(false); }
  });
  $("api-resend-verification-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    setBusy(true); message("جارٍ معالجة طلب إعادة إرسال رابط التحقق…");
    try {
      const result = await state.api.requestEmailVerification($("api-resend-email").value.trim());
      $("api-resend-verification-form").reset();
      message(result.message || "إذا كان الحساب مؤهلاً فسيُرسل رابط التحقق.");
    } catch (error) { message(error.message || "تعذر طلب إعادة إرسال رابط التحقق.", true); }
    finally { setBusy(false); }
  });
  $("api-reset-request-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    setBusy(true); message("جارٍ إرسال طلب الاستعادة…");
    try {
      const result = await state.api.requestPasswordReset($("api-reset-email").value.trim());
      message(result.message || "إذا كان الحساب مؤهلاً فستصلك تعليمات الاستعادة.");
    } catch (error) { message(error.message || "تعذر طلب الاستعادة.", true); }
    finally { setBusy(false); }
  });
  $("api-verify-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    setBusy(true); message("جارٍ تأكيد البريد الإلكتروني…");
    try {
      const result = await state.api.verifyEmail($("api-verify-token").value.trim());
      $("api-verify-form").reset(); $("api-token-panel").hidden = true;
      message(result.message || "تم تأكيد البريد. يمكنك تسجيل الدخول.");
    } catch (error) { message(error.message || "تعذر تأكيد البريد.", true); }
    finally { setBusy(false); }
  });
  $("api-reset-confirm-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    const password = $("api-reset-new-password").value;
    if (password !== $("api-reset-confirm-password").value) {
      message("تأكيد كلمة المرور غير مطابق.", true); return;
    }
    if (password.length < 12 || password.length > 128) {
      message("يجب أن تتراوح كلمة المرور بين 12 و128 حرفاً.", true); return;
    }
    setBusy(true); message("جارٍ تغيير كلمة المرور…");
    try {
      const result = await state.api.confirmPasswordReset($("api-reset-token").value.trim(), password);
      $("api-reset-confirm-form").reset(); $("api-token-panel").hidden = true;
      message(result.message || "تم تغيير كلمة المرور. سجّل الدخول.");
    } catch (error) { message(error.message || "تعذر تغيير كلمة المرور.", true); }
    finally { setBusy(false); }
  });
  $("api-login-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api || state.busy) return;
    setBusy(true); message("جارٍ التحقق من بيانات الدخول…");
    try {
      await state.api.login($("api-email").value.trim(), $("api-password").value);
      const profile = await state.api.me();
      showProfile(profile);
      $("api-password").value = "";
      await loadFeed();
      const optionalResults = await Promise.allSettled([loadWriters(), loadFriendRequests(), loadNotifications(), loadFriends(), loadBlocks(), loadModerationReports()]);
      const failedOptional = optionalResults.filter(result => result.status === "rejected").length;
      message(failedOptional
        ? "تم الدخول وتحميل الساحة. تعذر تحميل بعض الأقسام الثانوية؛ يمكنك تحديثها منفردة."
        : "تم الدخول وتحميل الساحة والكتّاب والطلبات والإشعارات من الخادم.");
    } catch (error) {
      state.api?.clearSession();
      state.profile = null;
      $("api-profile-panel").hidden = true;
      $("api-community-panel").hidden = true;
      message(error.message || "تعذر تسجيل الدخول أو تحميل الساحة.", true);
    } finally { setBusy(false); }
  });
  $("api-export-data").addEventListener("click", async () => {
    if (!state.api?.authenticated || state.busy) return;
    setBusy(true); message("جارٍ تجهيز نسخة بيانات الحساب…");
    try {
      const data = await state.api.exportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "literary-community-account-export.json";
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      message("تم تجهيز ملف بيانات حسابك. احفظه في مكان آمن لأنه يحتوي على معلومات خاصة.");
    } catch (error) {
      message(error.message || "تعذر تصدير بيانات الحساب.", true);
    } finally { setBusy(false); }
  });
  $("api-delete-account-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api?.authenticated || state.busy) return;
    const currentPassword = $("api-delete-current-password").value;
    if (!currentPassword) return;
    if (!window.confirm("هل أنت متأكد من حذف حسابك من الملتقى؟ لا يمكن التراجع عن هذه العملية.")) return;
    setBusy(true); message("جارٍ تنفيذ حذف الحساب بأمان…");
    try {
      await state.api.deleteMyAccount(currentPassword);
      state.profile = null; state.posts = [];
      $("api-delete-current-password").value = "";
      $("api-profile-panel").hidden = true;
      $("api-community-panel").hidden = true;
      $("api-login-panel").hidden = true;
      message("اكتملت عملية حذف الحساب. أُغلقت جلستك وأزيلت بيانات الملف والمحتوى وفق سياسة الحذف.");
    } catch (error) {
      if (!state.api.authenticated) {
        state.profile = null; state.posts = [];
        $("api-profile-panel").hidden = true;
        $("api-community-panel").hidden = true;
        $("api-login-panel").hidden = false;
        message("تعذر تأكيد نتيجة العملية، لذلك أُغلقت الجلسة احتياطياً. يمكنك تسجيل الدخول للتحقق من حالة الحساب.", true);
      } else {
        message(error.message || "تعذر حذف الحساب.", true);
      }
    } finally { setBusy(false); }
  });
  $("api-profile-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api?.authenticated || state.busy) return;
    setBusy(true); message("جارٍ حفظ التعديلات…");
    try {
      const profile = await state.api.updateMe({
        display_name: $("api-display-name").value.trim(),
        bio: $("api-bio").value.trim(),
        profile_visibility: $("api-visibility").value
      });
      showProfile(profile);
      setMainView("profile");
      message("حُفظ الملف الشخصي في الخادم.");
    } catch (error) { message(error.message || "تعذر حفظ الملف الشخصي.", true); }
    finally { setBusy(false); }
  });
  $("api-password-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.api?.authenticated || state.busy) return;
    const currentPassword = $("api-current-password").value;
    const newPassword = $("api-new-password").value;
    if (newPassword !== $("api-confirm-password").value) {
      message("تأكيد كلمة المرور الجديدة غير مطابق.", true);
      return;
    }
    if (newPassword.length < 12 || newPassword.length > 128) {
      message("يجب أن تتراوح كلمة المرور الجديدة بين 12 و128 حرفاً.", true);
      return;
    }
    setBusy(true); message("جارٍ تغيير كلمة المرور وإبطال الجلسات…");
    try {
      await state.api.changePassword(currentPassword, newPassword);
      state.profile = null; state.posts = [];
      $("api-current-password").value = "";
      $("api-new-password").value = "";
      $("api-confirm-password").value = "";
      $("api-profile-panel").hidden = true;
      $("api-community-panel").hidden = true;
      $("api-login-panel").hidden = false;
      $("api-password").value = "";
      $("api-login-form").reset();
      message("تغيرت كلمة المرور وأُبطلت جميع الجلسات. سجّل الدخول الآن بكلمة المرور الجديدة.");
    } catch (error) {
      message(error.message || "تعذر تغيير كلمة المرور.", true);
    } finally { setBusy(false); }
  });
  $("api-post-form").addEventListener("submit", async event => {
    event.preventDefault();
    const body = $("api-post-body").value.trim();
    if (!state.api?.authenticated || state.busy || !body) return;
    setBusy(true); message("جارٍ نشر النص…");
    try {
      const firstLine = body.split(/\\r?\\n/).map(line => line.trim()).find(Boolean) || "";
      await state.api.createPost({
        title: firstLine.slice(0, 180),
        body,
        visibility: "public"
      });
      $("api-post-form").reset();
      await loadFeed();
      message("نُشر النص في الخادم وتم تحديث الساحة.");
    } catch (error) { message(error.message || "تعذر نشر النص.", true); }
    finally { setBusy(false); }
  });
  $("api-discover-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadWriters(); message("تم تحديث اقتراحات الكتّاب."); }
    catch (error) { message(error.message || "تعذر تحديث الكتّاب.", true); }
    finally { setBusy(false); }
  });
  $("api-blocks-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadBlocks(); message("تم تحديث قائمة الحظر."); }
    catch (error) { message(error.message || "تعذر تحديث قائمة الحظر.", true); }
    finally { setBusy(false); }
  });
  $("api-friends-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadFriendRequests(); message("تم تحديث طلبات الصداقة."); }
    catch (error) { message(error.message || "تعذر تحديث الطلبات.", true); }
    finally { setBusy(false); }
  });
  $("api-message-peer").addEventListener("change", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadMessages(); }
    catch (error) { message(error.message || "تعذر تحميل المحادثة.", true); }
    finally { setBusy(false); }
  });
  $("api-messages-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadMessages(); message("تم تحديث المحادثة."); }
    catch (error) { message(error.message || "تعذر تحديث المحادثة.", true); }
    finally { setBusy(false); }
  });
  $("api-message-form").addEventListener("submit", async event => {
    event.preventDefault();
    const peerId = $("api-message-peer").value;
    const body = $("api-message-body").value.trim();
    if (!peerId || !body || $("api-message-body").disabled || state.busy) return;
    setBusy(true);
    try {
      await state.api.sendMessage(peerId, body);
      $("api-message-body").value = "";
      await loadMessages();
      message("أُرسلت الرسالة إلى صديقك.");
    } catch (error) { message(error.message || "تعذر إرسال الرسالة.", true); }
    finally { setBusy(false); }
  });
  $("api-moderation-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadModerationReports(); message("تم تحديث قائمة البلاغات."); }
    catch (error) { message(error.message || "تعذر تحديث البلاغات.", true); }
    finally { setBusy(false); }
  });
  $("api-moderation-filter").addEventListener("change", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadModerationReports(); }
    catch (error) { message(error.message || "تعذر تصفية البلاغات.", true); }
    finally { setBusy(false); }
  });
  $("api-notifications-refresh").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await loadNotifications(); message("تم تحديث الإشعارات."); }
    catch (error) { message(error.message || "تعذر تحديث الإشعارات.", true); }
    finally { setBusy(false); }
  });
  $("api-notifications-read-all").addEventListener("click", async () => {
    if (state.busy) return; setBusy(true);
    try { await state.api.markAllNotificationsRead(); await loadNotifications(); message("تم تعليم الإشعارات كمقروءة."); }
    catch (error) { message(error.message || "تعذر تحديث الإشعارات.", true); }
    finally { setBusy(false); }
  });
  $("api-refresh-feed").addEventListener("click", async () => {
    if (state.busy) return;
    setBusy(true);
    try { await loadFeed(); message("تم تحديث الساحة."); }
    catch (error) { message(error.message || "تعذر تحديث الساحة.", true); }
    finally { setBusy(false); }
  });
  $("api-logout").addEventListener("click", async () => {
    if (state.busy) return;
    setBusy(true);
    let remoteRevoked = false;
    try { if (state.api?.authenticated) { await state.api.logout(); remoteRevoked = true; } }
    catch (error) { message("تعذر إبطال الجلسة على الخادم؛ مُسح الرمز محليًا فقط، وقد يظل صالحًا حتى انتهاء مدته.", true); }
    finally { state.api?.clearSession(); setBusy(false); }
    state.profile = null; state.posts = [];
    $("api-password").value = ""; $("api-profile-panel").hidden = true;
    $("api-community-panel").hidden = true; $("api-login-panel").hidden = true;
    $("api-connection").textContent = "انتهت الجلسة. يمكنك الاتصال مجددًا.";
    $("api-feed").replaceChildren(); $("api-writer-detail").replaceChildren(); $("api-writer-detail").hidden = true;
    if (remoteRevoked) message("تم إبطال جميع جلسات هذا الحساب على الخادم، ثم مسح الرمز من الصفحة.");
    else if (!state.api?.authenticated) message("انتهت الجلسة المحلية. لم يتأكد إبطال الجلسة على الخادم.");
  });
}
