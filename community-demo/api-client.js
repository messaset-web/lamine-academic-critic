/**
 * Isolated browser API client for the Literary Community backend.
 *
 * Security boundary:
 * - Bearer tokens remain in this instance's memory only (never localStorage/sessionStorage).
 * - Credentials are never sent cross-origin by cookies.
 * - The API origin must be HTTPS, except localhost during development.
 * - This module does not enable signup or connect the demo automatically.
 */
export class LiteraryCommunityApi {
  constructor({ baseUrl, fetchImpl = globalThis.fetch?.bind(globalThis), timeoutMs = 12000 } = {}) {
    if (!baseUrl || typeof baseUrl !== "string") throw new TypeError("baseUrl is required");
    const parsed = new URL(baseUrl, globalThis.location?.origin || "http://localhost");
    const local = ["localhost", "127.0.0.1", "::1"].includes(parsed.hostname);
    if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) {
      throw new TypeError("The community API must use HTTPS outside localhost");
    }
    if (parsed.username || parsed.password || parsed.search || parsed.hash) {
      throw new TypeError("baseUrl must be an origin/path without credentials, query, or fragment");
    }
    if (typeof fetchImpl !== "function") throw new TypeError("fetch is unavailable");
    if (!Number.isInteger(timeoutMs) || timeoutMs < 1000 || timeoutMs > 60000) {
      throw new TypeError("timeoutMs must be an integer between 1000 and 60000");
    }
    this.baseUrl = parsed.href.replace(/\/$/, "");
    this.fetchImpl = fetchImpl;
    this.timeoutMs = timeoutMs;
    this.token = null;
  }

  get authenticated() { return Boolean(this.token); }

  setToken(token) {
    if (token !== null && (typeof token !== "string" || token.length < 20 || token.length > 8192)) {
      throw new TypeError("Invalid bearer token");
    }
    this.token = token;
  }

  clearSession() { this.token = null; }

  async request(path, { method = "GET", body, query, auth = true } = {}) {
    if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//")) {
      throw new TypeError("API path must be an absolute local path");
    }
    const url = new URL(this.baseUrl + path);
    if (query && typeof query === "object") {
      for (const [key, value] of Object.entries(query)) {
        if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
      }
    }
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth && this.token) headers.Authorization = `Bearer ${this.token}`;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      const response = await this.fetchImpl(url.href, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit", cache: "no-store", redirect: "error", signal: controller.signal
      });
      if (response.status === 204) return null;
      const type = response.headers?.get?.("content-type") || "";
      let payload = null;
      if (type.includes("application/json")) {
        try { payload = await response.json(); } catch { throw new Error("The server returned invalid JSON"); }
      } else {
        const raw = await response.text();
        if (raw) throw new Error("The server returned an unexpected response format");
      }
      if (!response.ok) {
        const detail = payload && typeof payload.detail === "string" ? payload.detail : "Community API request failed";
        const error = new Error(detail);
        error.status = response.status;
        error.code = payload?.code || null;
        if (response.status === 401) this.clearSession();
        throw error;
      }
      return payload;
    } catch (error) {
      if (error?.name === "AbortError") throw new Error("Community API request timed out");
      throw error;
    } finally {
      clearTimeout(timer);
    }
  }

  async login(email, password) {
    const data = await this.request("/v1/auth/login", { method: "POST", auth: false, body: { email, password } });
    if (!data || typeof data.access_token !== "string") throw new Error("Login response did not contain an access token");
    this.setToken(data.access_token);
    return data;
  }

  async register(email, username, password, displayName = username) {
    return this.request("/v1/auth/register", {
      method: "POST", auth: false,
      body: { email, username, password, display_name: displayName }
    });
  }

  verifyEmail(token) {
    return this.request("/v1/auth/verify-email", {
      method: "POST", auth: false, body: { token }
    });
  }
  requestEmailVerification(email) {
    return this.request("/v1/auth/verify-email/request", {
      method: "POST", auth: false, body: { email }
    });
  }
  requestPasswordReset(email) {
    return this.request("/v1/auth/password-reset/request", {
      method: "POST", auth: false, body: { email }
    });
  }
  confirmPasswordReset(token, newPassword) {
    return this.request("/v1/auth/password-reset/confirm", {
      method: "POST", auth: false, body: { token, new_password: newPassword }
    });
  }

  me() { return this.request("/v1/me"); }
  async logout() {
    try { return await this.request("/v1/auth/logout", { method: "POST" }); }
    finally { this.clearSession(); }
  }
  exportMyData() { return this.request("/v1/me/export"); }
  updateMe(patch) { return this.request("/v1/me", { method: "PATCH", body: patch }); }
  async deleteMyAccount(currentPassword) {
    try {
      const result = await this.request("/v1/me", {
        method: "DELETE", body: { current_password: currentPassword }
      });
      this.clearSession();
      return result;
    } catch (error) {
      // A transport/server failure may occur after the transaction committed.
      // Keep the token only for a definite password-validation response.
      if (!Number.isInteger(error?.status) || error.status >= 500 || error.status === 401) {
        this.clearSession();
      }
      throw error;
    }
  }
  async changePassword(currentPassword, newPassword) {
    try {
      return await this.request("/v1/me/password", {
        method: "POST", body: {
          current_password: currentPassword,
          new_password: newPassword
        }
      });
    } finally {
      // The API revokes every session; discard this token even if the
      // response is interrupted after the server commits the password change.
      this.clearSession();
    }
  }
  profile(username) { return this.request(`/v1/users/${encodeURIComponent(username)}`); }
  feed({ limit = 30, offset = 0 } = {}) { return this.request("/v1/feed", { query: { limit, offset } }); }
  recommendedFeed({ limit = 30 } = {}) { return this.request("/v1/feed/recommended", { query: { limit } }); }
  createPost(post) { return this.request("/v1/posts", { method: "POST", body: post }); }
  updatePost(id, patch) { return this.request(`/v1/posts/${encodeURIComponent(id)}`, { method: "PATCH", body: patch }); }
  deletePost(id) { return this.request(`/v1/posts/${encodeURIComponent(id)}`, { method: "DELETE" }); }
  comments(postId, { limit = 30, offset = 0 } = {}) { return this.request(`/v1/posts/${encodeURIComponent(postId)}/comments`, { query: { limit, offset } }); }
  addComment(postId, body) { return this.request(`/v1/posts/${encodeURIComponent(postId)}/comments`, { method: "POST", body: { body } }); }
  updateComment(id, body) { return this.request(`/v1/comments/${encodeURIComponent(id)}`, { method: "PATCH", body: { body } }); }
  deleteComment(id) { return this.request(`/v1/comments/${encodeURIComponent(id)}`, { method: "DELETE" }); }
  like(postId) { return this.request(`/v1/posts/${encodeURIComponent(postId)}/like`, { method: "POST" }); }
  unlike(postId) { return this.request(`/v1/posts/${encodeURIComponent(postId)}/like`, { method: "DELETE" }); }
  follow(userId) { return this.request(`/v1/users/${encodeURIComponent(userId)}/follow`, { method: "POST" }); }
  unfollow(userId) { return this.request(`/v1/users/${encodeURIComponent(userId)}/follow`, { method: "DELETE" }); }
  discoverWriters({ limit = 20 } = {}) { return this.request("/v1/discover/writers", { query: { limit } }); }
  socialGraph({ limit = 100 } = {}) { return this.request("/v1/graph/me", { query: { limit } }); }
  incomingFriendRequests() { return this.request("/v1/friend-requests/incoming"); }
  sendFriendRequest(userId) { return this.request(`/v1/friend-requests/${encodeURIComponent(userId)}`, { method: "POST" }); }
  acceptFriendRequest(id) { return this.request(`/v1/friend-requests/${encodeURIComponent(id)}/accept`, { method: "POST" }); }
  rejectFriendRequest(id) { return this.request(`/v1/friend-requests/${encodeURIComponent(id)}/reject`, { method: "POST" }); }
  messageThreads() { return this.request("/v1/messages/threads"); }
  messages(peerId, { limit = 50, offset = 0 } = {}) { return this.request(`/v1/messages/${encodeURIComponent(peerId)}`, { query: { limit, offset } }); }
  sendMessage(peerId, body) { return this.request(`/v1/messages/${encodeURIComponent(peerId)}`, { method: "POST", body: { body } }); }
  notifications({ limit = 30, offset = 0 } = {}) { return this.request("/v1/notifications", { query: { limit, offset } }); }
  markNotificationRead(id) { return this.request(`/v1/notifications/${encodeURIComponent(id)}/read`, { method: "POST" }); }
  markAllNotificationsRead() { return this.request("/v1/notifications/read-all", { method: "POST" }); }
  block(userId) { return this.request(`/v1/users/${encodeURIComponent(userId)}/block`, { method: "POST" }); }
  unblock(userId) { return this.request(`/v1/users/${encodeURIComponent(userId)}/block`, { method: "DELETE" }); }
  blocks() { return this.request("/v1/me/blocks"); }
  report(report) { return this.request("/v1/reports", { method: "POST", body: report }); }
  moderationReports({ status, limit = 50, offset = 0 } = {}) { return this.request("/v1/moderation/reports", { query: { status, limit, offset } }); }
  reviewReport(id, review) { return this.request(`/v1/moderation/reports/${encodeURIComponent(id)}`, { method: "PATCH", body: review }); }
  reportAudit(id, { limit = 50, offset = 0 } = {}) { return this.request(`/v1/moderation/reports/${encodeURIComponent(id)}/audit`, { query: { limit, offset } }); }
}
