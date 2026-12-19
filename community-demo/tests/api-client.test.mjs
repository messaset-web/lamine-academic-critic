import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../api-client.js", import.meta.url), "utf8");
const moduleUrl = "data:text/javascript;base64," + Buffer.from(source).toString("base64");
const { LiteraryCommunityApi } = await import(moduleUrl);

function response(status, payload, type = "application/json") {
  return {
    status,
    ok: status >= 200 && status < 300,
    headers: { get: name => name.toLowerCase() === "content-type" ? type : null },
    json: async () => payload,
    text: async () => typeof payload === "string" ? payload : JSON.stringify(payload)
  };
}

test("rejects insecure non-local API origins and malformed configuration", () => {
  assert.throws(() => new LiteraryCommunityApi({ baseUrl: "http://api.example.com" }), /HTTPS/);
  assert.throws(() => new LiteraryCommunityApi({ baseUrl: "https://user:pass@example.com" }), /credentials/);
  assert.throws(() => new LiteraryCommunityApi({ baseUrl: "https://example.com?token=x" }), /query/);
});

test("login stores token only in instance memory and authenticated requests omit cookies", async () => {
  const calls = [];
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      if (url.endsWith("/v1/auth/login")) return response(200, { access_token: "x".repeat(48), token_type: "bearer" });
      return response(200, { items: [] });
    }
  });
  await api.login("writer@example.test", "not-a-real-password");
  assert.equal(api.authenticated, true);
  await api.feed({ limit: 5, offset: 10 });
  assert.equal(calls[0].options.headers.Authorization, undefined);
  assert.equal(calls[1].options.headers.Authorization, "Bearer " + "x".repeat(48));
  assert.equal(calls[1].options.credentials, "omit");
  assert.equal(calls[1].options.cache, "no-store");
  assert.equal(calls[1].options.redirect, "error");
  assert.match(calls[1].url, /limit=5/);
  assert.match(calls[1].url, /offset=10/);
});

test("clears the in-memory session after an unauthorized response", async () => {
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async () => response(401, { detail: "Not authenticated" })
  });
  api.setToken("y".repeat(48));
  await assert.rejects(api.me(), error => error.status === 401);
  assert.equal(api.authenticated, false);
});

test("returns null for 204 and rejects unexpected non-JSON response bodies", async () => {
  const api = new LiteraryCommunityApi({
    baseUrl: "http://localhost:8000",
    fetchImpl: async (_url, options) => options.method === "DELETE"
      ? response(204, null, "")
      : response(200, "plain text", "text/plain")
  });
  assert.equal(await api.deletePost(7), null);
  await assert.rejects(api.me(), /unexpected response format/);
});

test("encodes identifiers and message text as JSON rather than URL fragments", async () => {
  let call;
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => { call = { url, options }; return response(201, { id: 1 }); }
  });
  await api.sendMessage("person/with space", "مرحبا");
  assert.match(call.url, /person%2Fwith%20space/);
  assert.equal(JSON.parse(call.options.body).body, "مرحبا");
});

test("moderation client methods send filtered queue, review payload and audit requests", async () => {
  const calls = [];
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return response(200, { items: [] });
    }
  });
  api.setToken("z".repeat(48));
  await api.moderationReports({ status: "pending", limit: 12, offset: 24 });
  await api.reviewReport(19, { status: "dismissed", note: "Not a violation" });
  await api.reportAudit(19);
  assert.match(calls[0].url, /status=pending/);
  assert.match(calls[0].url, /limit=12/);
  assert.match(calls[0].url, /offset=24/);
  assert.equal(calls[1].options.method, "PATCH");
  assert.equal(JSON.parse(calls[1].options.body).status, "dismissed");
  assert.equal(JSON.parse(calls[1].options.body).note, "Not a violation");
  assert.match(calls[1].url, /\/v1\/moderation\/reports\/19$/);
  assert.equal(calls[2].options.method, "GET");
  assert.match(calls[2].url, /\/v1\/moderation\/reports\/19\/audit\?limit=50&offset=0$/);
  assert.equal(calls.every(call => call.options.headers.Authorization === "Bearer " + "z".repeat(48)), true);
});

test("registration adapter sends the required display_name field", async () => {
  let call;
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      call = { url, options };
      return response(201, { user: { username: "writer" }, access_token: "r".repeat(48) });
    }
  });
  await api.register("writer@example.test", "writer", "a-long-test-password", "Writer Name");
  assert.ok(call.url.endsWith("/v1/auth/register"));
  assert.equal(call.options.method, "POST");
  assert.equal(call.options.headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(call.options.body), {
    email: "writer@example.test",
    username: "writer",
    password: "a-long-test-password",
    display_name: "Writer Name"
  });
});

test("password change sends credentials only in the request body and clears the session", async () => {
  let call;
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      call = { url, options };
      return response(200, { message: "Password changed. Please sign in again." });
    }
  });
  api.setToken("p".repeat(48));
  await api.changePassword("current-secret", "new-secret-that-is-long-enough");
  assert.equal(call.url, "https://community.example.test/v1/me/password");
  assert.equal(call.options.method, "POST");
  assert.equal(call.options.headers.Authorization, "Bearer " + "p".repeat(48));
  assert.deepEqual(JSON.parse(call.options.body), {
    current_password: "current-secret",
    new_password: "new-secret-that-is-long-enough"
  });
  assert.equal(api.authenticated, false);
});

test("password change clears the local session if the response is lost", async () => {
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async () => { throw new Error("connection lost"); }
  });
  api.setToken("q".repeat(48));
  await assert.rejects(api.changePassword("current-secret", "new-secret-that-is-long-enough"), /connection lost/);
  assert.equal(api.authenticated, false);
});

test("email verification and password recovery adapters use one-time token request bodies", async () => {
  const calls = [];
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return response(202, { message: "If eligible, instructions will be sent." });
    }
  });
  await api.verifyEmail("v".repeat(48));
  await api.requestPasswordReset("writer@example.com");
  await api.confirmPasswordReset("r".repeat(48), "a-new-password-long-enough");
  assert.equal(calls[0].url.endsWith("/v1/auth/verify-email"), true);
  assert.deepEqual(JSON.parse(calls[0].options.body), { token: "v".repeat(48) });
  assert.equal(calls[1].url.endsWith("/v1/auth/password-reset/request"), true);
  assert.deepEqual(JSON.parse(calls[1].options.body), { email: "writer@example.com" });
  assert.equal(calls[2].url.endsWith("/v1/auth/password-reset/confirm"), true);
  assert.deepEqual(JSON.parse(calls[2].options.body), {
    token: "r".repeat(48), new_password: "a-new-password-long-enough"
  });
  assert.ok(calls.every(call => call.options.headers.Authorization === undefined));
});

test("email verification resend adapter uses the generic request endpoint", async () => {
  let call;
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      call = { url, options };
      return response(202, { message: "If eligible, a verification link will be sent." });
    }
  });
  await api.requestEmailVerification("writer@example.com");
  assert.equal(call.url.endsWith("/v1/auth/verify-email/request"), true);
  assert.equal(call.options.method, "POST");
  assert.equal(call.options.headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(call.options.body), { email: "writer@example.com" });
});


test("account deletion requires current password and clears session after commit", async () => {
  let call;
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async (url, options) => {
      call = { url, options };
      return response(204, null, "");
    }
  });
  api.setToken("d".repeat(48));
  assert.equal(await api.deleteMyAccount("current-password"), null);
  assert.equal(call.url, "https://community.example.test/v1/me");
  assert.equal(call.options.method, "DELETE");
  assert.deepEqual(JSON.parse(call.options.body), { current_password: "current-password" });
  assert.equal(call.options.headers.Authorization, "Bearer " + "d".repeat(48));
  assert.equal(api.authenticated, false);
});

test("account deletion keeps the session only for a definite password error", async () => {
  const api = new LiteraryCommunityApi({
    baseUrl: "https://community.example.test",
    fetchImpl: async () => response(400, { detail: "Current password is incorrect" })
  });
  api.setToken("e".repeat(48));
  await assert.rejects(api.deleteMyAccount("wrong-password"), error => error.status === 400);
  assert.equal(api.authenticated, true);
});
