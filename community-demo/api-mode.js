import { LiteraryCommunityApi } from "./api-client.js";

if (new URLSearchParams(location.search).get("mode") === "api") {
  const root = document.body;
  const state = { api: null, profile: null, busy: false, posts: [] };
  root.innerHTML = `
    <main class="api-shell" dir="rtl">
      <section class="api-card">
        <header class="api-brand"><span class="api-seal">م</span><div><strong>LAMINE ACADEMIC CRITIC</strong><small>مساحة الكاتب التجريبية · اتصال مباشر بالخادم</small></div></header>
        <div class="api-rule"></div>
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
        </section>
        <section id="api-community-panel" hidden>
          <div class="api-rule"></div><h2>ساحة الكتاب</h2>
          <form id="api-post-form">
            <label for="api-post-title">عنوان النص (اختياري)</label><input id="api-post-title" maxlength="180" placeholder="عنوان النص">
            <label for="api-post-body">اكتب نصك</label><textarea id="api-post-body" rows="5" maxlength="20000" required placeholder="شارك قصيدة أو قراءة أو فكرة أدبية..."></textarea>
            <div class="api-post-options">
              <label for="api-post-category">التصنيف</label><select id="api-post-category"><option value="poetry">شعر</option><option value="criticism">نقد</option><option value="prose">نثر</option><option value="thought">فكرة</option><option value="other">أخرى</option></select>
              <label for="api-post-visibility">من يستطيع القراءة؟</label><select id="api-post-visibility"><option value="public">عام</option><option value="followers">المتابعون</option><option value="friends">الأصدقاء</option><option value="private">خاص</option></select>
            </div>
            <button class="api-button" type="submit">نشر النص</button>
          </form>
          <div class="api-profile-head"><h2>المنشورات</h2><button id="api-refresh-feed" class="api-button secondary" type="button">تحديث الساحة</button></div>
          <div id="api-feed" aria-live="polite"></div>
        </section>
        <p id="api-message" class="api-message" role="status" aria-live="polite"></p>
        <footer>لا يتصل هذا الوضع تلقائيًا بخدمة الإنتاج. كل منشور يُرسل إلى عنوان API الذي أدخلته، وفق صلاحيات الحساب وإعدادات الخصوصية.</footer>
      </section>
    </main>`;
  const $ = id => document.getElementById(id);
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
    $("api-profile-panel").hidden = false;
    $("api-community-panel").hidden = false;
  }
  function renderFeed() {
    const feed = $("api-feed");
    feed.replaceChildren();
    if (!state.posts.length) {
      const empty = document.createElement("p");
      empty.className = "api-status";
      empty.textContent = "لا توجد منشورات ظاهرة في هذه الساحة بعد.";
      feed.append(empty);
      return;
    }
    for (const post of state.posts) {
      const article = document.createElement("article");
      article.className = "api-post";
      const heading = document.createElement("h3");
      heading.textContent = post.title || "نص بلا عنوان";
      const author = document.createElement("p");
      author.className = "api-status";
      author.textContent = post.author?.display_name || post.author?.username || "كاتب";
      const body = document.createElement("p");
      body.className = "api-post-body";
      body.textContent = post.body || "";
      const actions = document.createElement("div");
      actions.className = "api-post-actions";
      const like = document.createElement("button");
      like.type = "button"; like.className = "api-button secondary"; like.textContent = "إعجاب";
      like.addEventListener("click", async () => {
        if (state.busy) return;
        setBusy(true);
        try { await state.api.like(post.id); like.textContent = "أُعجبك"; like.disabled = true; message("تم تسجيل إعجابك."); }
        catch (error) { message(error.message || "تعذر تسجيل الإعجاب.", true); }
        finally { setBusy(false); }
      });
      const commentsButton = document.createElement("button");
      commentsButton.type = "button"; commentsButton.className = "api-button secondary"; commentsButton.textContent = "عرض التعليقات";
      const comments = document.createElement("div");
      comments.className = "api-comments";
      const commentForm = document.createElement("form");
      commentForm.className = "api-comment-form";
      const commentInput = document.createElement("input");
      commentInput.type = "text";
      commentInput.maxLength = 1000;
      commentInput.required = true;
      commentInput.setAttribute("aria-label", "اكتب تعليقًا");
      commentInput.placeholder = "أضف تعليقًا أدبيًا…";
      const commentSubmit = document.createElement("button");
      commentSubmit.type = "submit";
      commentSubmit.className = "api-button secondary";
      commentSubmit.textContent = "إرسال التعليق";
      commentForm.append(commentInput, commentSubmit);
      commentForm.addEventListener("submit", async event => {
        event.preventDefault();
        const body = commentInput.value.trim();
        if (!body || state.busy) return;
        setBusy(true);
        try {
          const created = await state.api.addComment(post.id, body);
          const line = document.createElement("p");
          line.textContent = (created.author?.display_name || created.author?.username || "كاتب") + ": " + created.body;
          comments.append(line);
          commentInput.value = "";
          message("أُضيف تعليقك إلى المنشور.");
        } catch (error) { message(error.message || "تعذر إرسال التعليق.", true); }
        finally { setBusy(false); }
      });
      commentsButton.addEventListener("click", async () => {
        if (state.busy) return;
        setBusy(true);
        try {
          const result = await state.api.comments(post.id);
          comments.replaceChildren();
          for (const item of result.items || []) {
            const line = document.createElement("p");
            line.textContent = (item.author?.display_name || item.author?.username || "كاتب") + ": " + item.body;
            comments.append(line);
          }
          if (!comments.childNodes.length) comments.textContent = "لا توجد تعليقات بعد.";
        } catch (error) { message(error.message || "تعذر تحميل التعليقات.", true); }
        finally { setBusy(false); }
      });
      actions.append(like, commentsButton);
      article.append(author, heading, body, actions, comments, commentForm);
      feed.append(article);
    }
  }
  async function loadFeed() {
    const result = await state.api.recommendedFeed({ limit: 30 });
    if (!result || !Array.isArray(result.items)) throw new Error("The API returned an invalid feed");
    state.posts = result.items;
    renderFeed();
  }
  $("api-connect-form").addEventListener("submit", event => {
    event.preventDefault();
    try {
      const baseUrl = $("api-base").value.trim();
      state.api = new LiteraryCommunityApi({ baseUrl });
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
      message("تم الدخول وتحميل الملف الشخصي ومنشورات الساحة من الخادم.");
    } catch (error) {
      state.api?.clearSession();
      state.profile = null;
      $("api-profile-panel").hidden = true;
      $("api-community-panel").hidden = true;
      message(error.message || "تعذر تسجيل الدخول أو تحميل الساحة.", true);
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
      showProfile(profile); message("حُفظ الملف الشخصي في الخادم.");
    } catch (error) { message(error.message || "تعذر حفظ الملف الشخصي.", true); }
    finally { setBusy(false); }
  });
  $("api-post-form").addEventListener("submit", async event => {
    event.preventDefault();
    const body = $("api-post-body").value.trim();
    if (!state.api?.authenticated || state.busy || !body) return;
    setBusy(true); message("جارٍ نشر النص…");
    try {
      await state.api.createPost({
        title: $("api-post-title").value.trim(),
        body,
        category: $("api-post-category").value,
        visibility: $("api-post-visibility").value
      });
      $("api-post-form").reset();
      await loadFeed();
      message("نُشر النص في الخادم وتم تحديث الساحة.");
    } catch (error) { message(error.message || "تعذر نشر النص.", true); }
    finally { setBusy(false); }
  });
  $("api-refresh-feed").addEventListener("click", async () => {
    if (state.busy) return;
    setBusy(true);
    try { await loadFeed(); message("تم تحديث الساحة."); }
    catch (error) { message(error.message || "تعذر تحديث الساحة.", true); }
    finally { setBusy(false); }
  });
  $("api-logout").addEventListener("click", () => {
    state.api?.clearSession(); state.profile = null; state.posts = [];
    $("api-password").value = ""; $("api-profile-panel").hidden = true;
    $("api-community-panel").hidden = true; $("api-login-panel").hidden = true;
    $("api-connection").textContent = "انتهت الجلسة. يمكنك الاتصال مجددًا.";
    $("api-feed").replaceChildren(); message("تم مسح رمز الجلسة من ذاكرة الصفحة.");
  });
}
