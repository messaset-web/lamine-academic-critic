import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const html = await readFile(new URL("../index.html", import.meta.url), "utf8");
const mode = await readFile(new URL("../api-mode.js", import.meta.url), "utf8");

test("API mode is opt-in and the existing local demo remains the default", () => {
  assert.match(html, /get\("mode"\)\s*!==\s*"api"/);
  assert.match(mode, /get\("mode"\)\s*===\s*"api"/);
  assert.match(html, /type="module" src="\.\/api-mode\.js"/);
});

test("API mode uses the isolated client and never persists the bearer token", () => {
  assert.match(mode, /new LiteraryCommunityApi\(\{ baseUrl,\s*timeoutMs: 60000 \}\)/);
  assert.match(mode, /state\.api\.login\(/);
  assert.match(mode, /state\.api\.me\(\)/);
  assert.match(mode, /state\.api\.updateMe\(/);
  assert.match(mode, /clearSession\(\)/);
  assert.doesNotMatch(mode, /localStorage|sessionStorage/);
});

test("profile updates send only fields accepted by the backend schema", () => {
  assert.match(mode, /display_name:\s*\$\("api-display-name"\)\.value\.trim\(\)/);
  assert.match(mode, /bio:\s*\$\("api-bio"\)\.value\.trim\(\)/);
  assert.match(mode, /profile_visibility:\s*\$\("api-visibility"\)\.value/);
});

test("API mode loads recommended posts and renders user content as text, not HTML", () => {
  assert.match(mode, /recommendedFeed\(\{ limit: 30 \}\)/);
  assert.match(mode, /createElement\("article"\)/);
  assert.match(mode, /body\.textContent\s*=\s*post\.body/);
  assert.match(mode, /replaceChildren\(\)/);
});

test("API mode publishes simple public posts with an automatically derived title", () => {
  assert.match(mode, /state\.api\.createPost\(\{/);
  assert.match(mode, /const firstLine = body\.split\(\/\\r\?\\n\/\)\.map\(line => line\.trim\(\)\)\.find\(Boolean\)/);
  assert.match(mode, /title: firstLine\.slice\(0, 180\)/);
  assert.match(mode, /body,\s*visibility: "public"/);
  assert.doesNotMatch(mode, /api-post-category|api-post-visibility/);
  assert.match(mode, /await loadFeed\(\)/);
});

test("post privacy, editing and deletion remain available from the author's overflow menu", () => {
  assert.match(mode, /privacyPost\.textContent = post\.visibility === "private" \? "جعله عاماً" : "جعله خاصاً"/);
  assert.match(mode, /state\.api\.updatePost\(post\.id, \{ visibility: nextVisibility \}\)/);
  assert.match(mode, /menuItems\.append\(privacyPost, editPost, deletePost\)/);
});

test("successful likes play an optional water-drop sound without blocking the like action", () => {
  assert.match(mode, /function playWaterDrop\(\)/);
  assert.match(mode, /await state\.api\.like\(post\.id\);[\s\S]*playWaterDrop\(\)/);
  assert.match(mode, /catch \{ \/\* Audio is an optional enhancement/);
});

test("private-message input matches the backend 4000-character limit", () => {
  assert.match(mode, /id="api-message-body" type="text" maxlength="4000"/);
});

test("API mode exposes server-backed like and comment retrieval actions", () => {
  assert.match(mode, /state\.api\.like\(post\.id\)/);
  assert.match(mode, /state\.api\.comments\(post\.id\)/);
});

test("API mode submits comments through the authenticated backend", () => {
  assert.match(mode, /state\.api\.addComment\(post\.id, body\)/);
  assert.match(mode, /aria-label", "اكتب تعليقًا"/);
  assert.match(mode, /commentInput\.maxLength = 1000/);
  assert.match(mode, /renderComment\(created, post\)/);
});

test("API client exposes writer discovery and existing relationship and notification endpoints", async () => {
  assert.match(await readFile(new URL("../api-client.js", import.meta.url), "utf8"), /discoverWriters\(/);
  assert.match(mode, /state\.api\.follow\(user\.id\)/);
  assert.match(mode, /state\.api\.sendFriendRequest\(user\.id\)/);
  assert.match(mode, /state\.api\.acceptFriendRequest\(item\.id\)/);
  assert.match(mode, /state\.api\.rejectFriendRequest\(item\.id\)/);
  assert.match(mode, /state\.api\.notifications\(\{ limit: 30 \}\)/);
  assert.match(mode, /state\.api\.markNotificationRead\(item\.id\)/);
  assert.match(mode, /state\.api\.markAllNotificationsRead\(\)/);
});

test("API client exposes active and deleted read-only conversation threads", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /messageThreads\(\)\s*\{\s*return this\.request\("\/v1\/messages\/threads"\);\s*\}/);
  assert.match(client, /messages\(peerId, \{ limit = 50, offset = 0 \} = \{\}\)/);
  assert.match(client, /sendMessage\(peerId, body\)/);
  assert.match(mode, /state\.api\.messageThreads\(\)/);
  assert.match(mode, /state\.api\.messages\(peerId, \{ limit: 50 \}\)/);
  assert.match(mode, /state\.api\.sendMessage\(peerId, body\)/);
  assert.match(mode, /item\.read_only \? " · للقراءة فقط" : ""/);
  assert.match(mode, /composer\.disabled = result\.read_only === true/);
  assert.match(mode, /حُذف الحساب الآخر\. يمكنك قراءة المراسلات السابقة فقط/);
});

test("API mode supports user reporting, blocking, and reversible block management", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /block\(userId\)/);
  assert.match(client, /unblock\(userId\)/);
  assert.match(client, /blocks\(\)/);
  assert.match(client, /report\(report\)/);
  assert.match(mode, /state\.api\.block\(user\.id\)/);
  assert.match(mode, /state\.api\.unblock\(user\.id\)/);
  assert.match(mode, /state\.api\.blocks\(\)/);
  assert.match(mode, /async function refreshRelationshipViews\(\)/);
  assert.match(mode, /loadFeed\(\), loadWriters\(\), loadFriendRequests\(\), loadNotifications\(\),\s*loadFriends\(\), loadBlocks\(\)/);
  assert.match(mode, /const refreshed = await refreshRelationshipViews\(\)/);
  assert.match(mode, /state\.api\.report\(\{ target_type: "user", target_id: user\.id/);
  assert.match(mode, /لا يعني ذلك اتخاذ إجراء تلقائيًا/);
  assert.match(mode, /لا تعود العلاقات السابقة تلقائيًا/);
});

test("API mode can view writer profiles through the privacy-aware profile endpoint", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /profile\(username\)/);
  assert.match(mode, /api-writer-detail/);
  assert.match(mode, /عرض الملف الشخصي/);
  assert.match(mode, /profile_visibility/);
});

test("API mode exposes author-only post editing and deletion controls", () => {
  assert.match(mode, /Number\(post\.author\?\.id\) === Number\(state\.profile\.id\)/);
  assert.match(mode, /state\.api\.updatePost\(post\.id, \{ title: nextTitle\.trim\(\), body: nextBody\.trim\(\) \}\)/);
  assert.match(mode, /state\.api\.deletePost\(post\.id\)/);
  assert.match(mode, /window\.confirm\("هل تريد حذف هذا المنشور نهائيًا؟"\)/);
});

test("API mode exposes author-only comment editing and deletion controls", () => {
  assert.match(mode, /Number\(item\.author\?\.id\) === Number\(state\.profile\.id\)/);
  assert.match(mode, /state\.api\.updateComment\(item\.id, next\.trim\(\)\)/);
  assert.match(mode, /state\.api\.deleteComment\(item\.id\)/);
  assert.match(mode, /window\.confirm\("هل تريد حذف تعليقك؟"\)/);
  assert.match(mode, /comments\.append\(renderComment\(item, post\)\)/);
});

test("optional social panels cannot invalidate a successful login and feed load", () => {
  assert.match(mode, /await loadFeed\(\);\s*const optionalResults = await Promise\.allSettled/);
  assert.match(mode, /تعذر تحميل بعض الأقسام الثانوية/);
});

test("feed authors open the same privacy-aware writer profile panel", () => {
  assert.match(mode, /async function showWriterProfile\(username\)/);
  assert.match(mode, /author\.addEventListener\("click", \(\) => showWriterProfile\(post\.author\?\.username\)\)/);
  assert.match(mode, /state\.api\.profile\(username\)/);
  assert.match(mode, /api-writer-detail/);
  assert.match(mode, /جارٍ تحميل الملف الشخصي/);
});

test("writer profile navigation is shared and the detail panel can be closed safely", () => {
  assert.match(mode, /view\.addEventListener\("click", \(\) => showWriterProfile\(user\.username\)\)/);
  assert.match(mode, /close\.textContent = "إغلاق الملف"/);
  assert.match(mode, /detail\.hidden = true; detail\.replaceChildren\(\)/);
  assert.match(mode, /api-writer-detail"\)\.replaceChildren\(\)/);
});

test("comment authors open privacy-aware profiles without treating comment text as markup", () => {
  assert.match(mode, /authorLink\.addEventListener\("click", \(\) => showWriterProfile\(item\.author\?\.username\)\)/);
  assert.match(mode, /const bodyText = document\.createTextNode\(": " \+ \(item\.body \|\| ""\)\)/);
  assert.match(mode, /bodyText\.textContent = ": " \+ updated\.body/);
});

test("API mode allows reporting visible posts and comments for moderator review", async () => {
  assert.match(mode, /buildReportForm\(targetType, targetId\)/);
  assert.match(mode, /state\.api\.report\(\{ target_type: targetType, target_id: targetId, reason: reason\.value, details: explanation \}\)/);
  assert.match(mode, /buildReportForm\("post", post\.id\)/);
  assert.match(mode, /buildReportForm\("comment", item\.id\)/);
  assert.match(mode, /لا يعني ذلك اتخاذ إجراء تلقائيًا/);
});

test("API client exposes moderator report review and audit endpoints", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /moderationReports\(\{ status, limit = 50, offset = 0 \} = \{\}\)/);
  assert.match(client, /reviewReport\(id, review\)/);
  assert.match(client, /reportAudit\(id, \{ limit = 50, offset = 0 \} = \{\}\)/);
  assert.match(mode, /api-moderation-panel/);
  assert.match(mode, /loadModerationReports\(\)/);
  assert.match(mode, /reviewModerationReport\(item\.id, "reviewed", note\.value\)/);
  assert.match(mode, /reviewModerationReport\(item\.id, "dismissed", note\.value\)/);
  assert.match(mode, /reviewModerationReport\(item\.id, "actioned", note\.value\)/);
  assert.match(mode, /item\.target_exists === false/);
  assert.match(mode, /action\.disabled = item\.target_exists === false/);
  assert.match(mode, /error\.status === 403/);
  assert.match(mode, /state\.api\.reportAudit\(item\.id\)/);
});

test("conversation selector includes only server-authorized thread peers", () => {
  assert.ok(mode.includes("const result = await state.api.messageThreads();"));
  assert.ok(mode.includes("if (!person || !Number.isSafeInteger(Number(person.id))) continue;"));
  assert.ok(mode.includes("option.value = String(person.id);"));
  assert.ok(mode.includes('placeholder.textContent = "اختر محادثة"'));
});

test("API mode keeps messaging contacts current after accepting a friend request", async () => {
  assert.match(mode, /acceptFriendRequest\(item\.id\); card\.remove\(\); await loadFriends\(\)/);
});

test("notification actors link to their privacy-aware writer profiles", async () => {
  assert.match(mode, /if \(item\.actor\?\.username\)/);
  assert.match(mode, /showWriterProfile\(item\.actor\.username\)/);
});

test("API client exposes server-side logout and the UI reports whether revocation succeeded", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /async logout\(\)[\s\S]*request\("\/v1\/auth\/logout", \{ method: "POST" \}\)[\s\S]*finally \{ this\.clearSession\(\); \}/);
  assert.match(mode, /await state\.api\.logout\(\)/);
  assert.match(mode, /remoteRevoked/);
  assert.match(mode, /تم إبطال جميع جلسات هذا الحساب/);
  assert.match(mode, /قد يظل صالحًا حتى انتهاء مدته/);
});

test("API client exposes an authenticated requester-scoped account export", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(client, /exportMyData\(\)\s*\{\s*return this\.request\("\/v1\/me\/export"\);\s*\}/);
});

test("API demo lets an authenticated writer download their own account export", () => {
  assert.match(mode, /id="api-export-data"/);
  assert.match(mode, /state\.api\.exportMyData\(\)/);
  assert.match(mode, /new Blob\(\[JSON\.stringify\(data, null, 2\)\]/);
  assert.match(mode, /literary-community-account-export\.json/);
  assert.match(mode, /احفظه في مكان آمن/);
});

test("API mode exposes authenticated password change and forces reauthentication", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(mode, /id="api-password-form"/);
  assert.match(mode, /id="api-current-password"[^>]*autocomplete="current-password"/);
  assert.match(mode, /id="api-new-password"[^>]*minlength="12"[^>]*maxlength="128"/);
  assert.match(mode, /newPassword !== \$\("api-confirm-password"\)\.value/);
  assert.match(mode, /state\.api\.changePassword\(currentPassword, newPassword\)/);
  assert.ok(mode.includes('$("api-login-panel").hidden = false'));
  assert.match(mode, /سجّل الدخول الآن بكلمة المرور الجديدة/);
  assert.match(client, /async changePassword\(currentPassword, newPassword\)/);
});

test("API mode exposes verified registration, email confirmation and password recovery forms", () => {
  assert.match(mode, /id="api-register-form"/);
  assert.match(mode, /id="api-reset-request-form"/);
  assert.match(mode, /id="api-verify-form"/);
  assert.match(mode, /id="api-reset-confirm-form"/);
  assert.match(mode, /state\.api\.register\(/);
  assert.match(mode, /state\.api\.verifyEmail\(/);
  assert.match(mode, /state\.api\.requestPasswordReset\(/);
  assert.match(mode, /state\.api\.confirmPasswordReset\(/);
  assert.match(mode, /history\.replaceState\(null, "", location\.pathname \+ location\.search\)/);
  assert.doesNotMatch(mode, /localStorage|sessionStorage/);
});

test("mail links open API mode and keep one-time token only in the URL fragment", async () => {
  const mail = await readFile(new URL("../../community-api/mail_delivery.py", import.meta.url), "utf8");
  assert.match(mail, /\?mode=api/);
  assert.match(mail, /#purpose=/);
  assert.match(mail, /&token=\{quote\(raw_token, safe=''\)\}/);
  assert.doesNotMatch(mail, /\?token=/);
});

test("API mode exposes a resend-verification form backed by the generic API request", () => {
  assert.match(mode, /id="api-resend-verification-form"/);
  assert.match(mode, /state\.api\.requestEmailVerification\(/);
  assert.match(mode, /إعادة إرسال رابط التحقق/);
});


test("API mode exposes a password-confirmed account deletion flow with clear retention warning", async () => {
  const client = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
  assert.match(mode, /id="api-delete-account-form"/);
  assert.match(mode, /id="api-delete-current-password"[^>]*autocomplete="current-password"/);
  assert.ok(mode.includes('window.confirm("هل أنت متأكد من حذف حسابك من الملتقى؟'));
  assert.ok(mode.includes("state.api.deleteMyAccount(currentPassword)"));
  assert.match(mode, /تبقى رسائل الآخرين وبلاغات المراجعة وسجلات المشرفين/);
  assert.ok(mode.includes('$("api-login-panel").hidden = false'));
  assert.ok(client.includes("async deleteMyAccount(currentPassword)"));
});
