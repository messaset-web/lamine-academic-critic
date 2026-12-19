const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/i)?.[1];
if (!script) throw new Error('Could not find the application script.');
const start = script.indexOf('function isRecord(v)');
const end = script.indexOf('function addNotice(');
if (start < 0 || end <= start) throw new Error('Could not isolate data recovery helpers.');
const helpers = script.slice(start, end);

const seed = {
  me: { name: 'Demo', username: 'demo_user', bio: '' },
  people: [{ id: 'p1', name: 'Writer', following: false }],
  posts: [{ id: 's1', author: 'p1', title: 'Seed', body: 'Seed body', public: true, likes: 1, comments: [] }],
  messages: []
};

function makeHarness(storage, initialState = null) {
  const alerts = [];
  const api = new Function(
    'seed', 'structuredClone', 'friendshipKey', 'KEY', 'localStorage', 'initialState', 'alert',
    'let state = initialState || {}; let lastSavedSnapshot = JSON.stringify(state);' +
    helpers + '; return { normalizeState, load, save, eraseDemoAccountData, buildDemoExportPayload, cleanupPostReferences, cleanupCommentReports, getState: () => state };'
  )(
    seed,
    structuredClone,
    (a, b) => [a, b].sort().join('|'),
    'demo-key',
    storage,
    initialState,
    message => alerts.push(message)
  );
  return { ...api, alerts };
}

test('normalizes an older saved state without losing its existing work', () => {
  const saved = {
    me: { name: 'Writer A', username: 'writer_a' },
    people: [{ id: 'p1', name: 'Writer B' }],
    posts: [{ id: 'u1', author: 'me', title: 'Kept title', body: 'Kept poem', public: false, comments: null }],
    messages: []
  };
  const h = makeHarness({ getItem: () => JSON.stringify(saved), setItem: () => {} });
  const loaded = h.load();
  assert.equal(loaded.posts[0].body, 'Kept poem');
  assert.equal(loaded.posts[0].visibility, 'private');
  assert.deepEqual(loaded.posts[0].comments, []);
  assert.equal(loaded.schemaVersion, 2);
  assert.ok(Array.isArray(loaded.friendRequests));
  assert.ok(Array.isArray(loaded.trash));
});

test('repairs malformed records while retaining valid posts', () => {
  const h = makeHarness({ getItem: () => JSON.stringify({
    me: null, people: [null, { id: 'p2' }],
    posts: [null, { id: 'p9', author: 'me', body: 'Important text', likes: 'bad', comments: 'bad', visibility: 'unknown' }],
    messages: [{ items: 'bad' }]
  }), setItem: () => {} });
  const loaded = h.load();
  assert.equal(loaded.posts.length, 1);
  assert.equal(loaded.posts[0].body, 'Important text');
  assert.equal(loaded.posts[0].likes, 0);
  assert.equal(loaded.posts[0].visibility, 'private');
  assert.deepEqual(loaded.posts[0].comments, []);
  assert.equal(loaded.messages.length, 0, 'a chat without a valid participant is discarded safely');
});

test('backs up invalid JSON before returning a clean demo state', () => {
  const values = new Map([['demo-key', '{broken json']]);
  const storage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
  const h = makeHarness(storage);
  const loaded = h.load();
  assert.equal(values.get('demo-key.recovery'), '{broken json');
  assert.equal(loaded.me.username, 'demo_user');
  assert.equal(loaded.posts[0].id, 's1');
});

test('falls back safely when browser storage cannot be read', () => {
  const storage = { getItem: () => { throw new Error('storage blocked'); }, setItem: () => { throw new Error('storage blocked'); } };
  const h = makeHarness(storage);
  assert.equal(h.load().posts[0].id, 's1');
});

test('reports a save failure instead of claiming the write succeeded', () => {
  const storage = { getItem: () => null, setItem: () => { throw new Error('quota exceeded'); } };
  const h = makeHarness(storage, { me: { name: 'Test' } });
  assert.equal(h.save(), false);
  assert.equal(h.alerts.length, 1);
});


test('normalized reset state initializes every feature collection', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} });
  const resetState = h.normalizeState(seed);
  for (const key of ['friendRequests', 'friendships', 'notifications', 'reports', 'trash']) {
    assert.ok(Array.isArray(resetState[key]), key + ' must be initialized after reset');
  }
  assert.equal(resetState.schemaVersion, 2);
});


test('save and reload preserves messages, reports, notifications, trash and revisions', () => {
  const values = new Map();
  const storage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value)
  };
  const initial = {
    me: { name: 'Writer', username: 'writer_01', bio: 'Bio' },
    people: [{ id: 'p1', name: 'Reader', username: 'reader_01', following: true }],
    posts: [{ id: 'u1', author: 'me', title: 'Work', body: 'Poem', public: false,
      visibility: 'private', likes: 0, comments: [{ by: 'Reader', author: 'p1', text: 'Comment' }],
      revisions: [{ title: 'Old title', body: 'Old body', savedAt: '2026-12-19T10:00:00Z' }] }],
    messages: [{ with: 'p1', items: [{ from: 'me', text: 'Private message' }] }],
    notifications: [{ id: 'n1', to: 'me', type: 'comment', text: 'New comment', read: false }],
    reports: [{ id: 'r1', reporter: 'me', postId: 'u1', reason: 'Abuse', details: 'Details', status: 'pending' }],
    trash: [{ id: 'd1', author: 'me', title: 'Deleted', body: 'Archived text' }],
    friendRequests: [{ id: 'f1', from: 'me', to: 'p1', status: 'pending' }],
    friendships: []
  };
  const h = makeHarness(storage, initial);
  assert.equal(h.save(), true);
  const loaded = h.load();
  assert.equal(loaded.messages[0].items[0].text, 'Private message');
  assert.equal(loaded.notifications[0].text, 'New comment');
  assert.equal(loaded.reports[0].details, 'Details');
  assert.equal(loaded.trash[0].body, 'Archived text');
  assert.equal(loaded.posts[0].revisions[0].body, 'Old body');
  assert.equal(loaded.posts[0].comments[0].text, 'Comment');
  assert.equal(loaded.friendRequests[0].status, 'pending');
});


test('reset restores the previous in-memory state when storage write fails', () => {
  const script = html.match(/<script>([\s\S]*?)<\/script>/i)?.[1];
  const start = script.indexOf('function resetDemoState(){');
  const end = script.indexOf('\ndocument.getElementById(\'resetBtn\')', start);
  assert.ok(start >= 0 && end > start);
  const previous = { posts: [{ id: 'important', body: 'Keep me' }] };
  const reset = new Function(
    'state', 'seed', 'normalizeState', 'save', 'render', 'view',
    script.slice(start, end) + '; return { resetDemoState, getState: () => state };'
  )(
    previous, seed, raw => ({ ...raw, posts: [] }), () => false, () => {},
    'library'
  );
  assert.equal(reset.resetDemoState(), false);
  assert.equal(reset.getState(), previous);
  assert.deepEqual(reset.getState().posts, [{ id: 'important', body: 'Keep me' }]);
});


test('failed save restores the last committed in-memory snapshot', () => {
  const values = new Map();
  let failWrites = false;
  const storage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => {
      if (failWrites) throw new Error('quota exceeded');
      values.set(key, value);
    }
  };
  const initial = {
    me: { name: 'Writer', username: 'writer_01', bio: '' },
    people: [], posts: [{ id: 'u1', author: 'me', title: 'Original', body: 'Original poem', visibility: 'private', public: false }],
    messages: []
  };
  const h = makeHarness(storage, initial);
  assert.equal(h.save(), true);
  const committed = values.get('demo-key');
  h.getState().posts[0].body = 'Uncommitted destructive change';
  failWrites = true;
  assert.equal(h.save(), false);
  assert.equal(values.get('demo-key'), committed);
  assert.equal(h.getState().posts[0].body, 'Original poem');
  assert.equal(h.alerts.length, 1);
});


test('all direct save call sites guard subsequent success UI and navigation', () => {
  const script = html.match(/<script>([\s\S]*?)<\/script>/i)?.[1];
  assert.ok(script);
  const unchecked = script.match(/(?<![!])save\(\);/g) || [];
  assert.equal(unchecked.length, 0, 'every mutation path must stop when persistence fails');
  assert.ok((script.match(/if\(!save\(\)\)return;/g) || []).length >= 21);
});


test('normalization removes orphaned and duplicate social relationships without losing valid records', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} });
  const loaded = h.normalizeState({
    me: { name: 'Writer', username: 'writer_01' },
    people: [{ id: 'p1', name: 'Reader', username: 'reader_01' }],
    posts: [{ id: 'u1', author: 'me', title: 'Work', body: 'Poem', public: false,
      comments: [{ by: 'Reader', author: 'p1', text: 'Valid comment' }, null],
      revisions: [{ title: 'Old', body: 'Old text' }] }],
    friendRequests: [
      { id: 'f1', from: 'p1', to: 'me', status: 'pending' },
      { id: 'f2', from: 'ghost', to: 'me', status: 'pending' },
      { id: 'f3', from: 'me', to: 'me', status: 'pending' },
      { id: 'f4', from: 'p1', to: 'me', status: 'pending' }
    ],
    friendships: [
      { a: 'me', b: 'p1' },
      { a: 'p1', b: 'me' },
      { a: 'me', b: 'ghost' },
      { a: 'me', b: 'me' }
    ],
    messages: [
      { with: 'p1', items: [{ from: 'me', text: 'Valid' }, { from: 'ghost', text: 'Orphan sender' }] },
      { with: 'ghost', items: [{ from: 'me', text: 'Orphan conversation' }] }
    ],
    notifications: [
      { id: 'n1', to: 'me', actor: 'p1', text: 'Valid notice' },
      { id: 'n2', to: 'ghost', actor: 'p1', text: 'Orphan recipient' }
    ],
    reports: [
      { id: 'r1', reporter: 'me', targetType: 'post', postId: 'u1', reason: 'Valid', status: 'pending' },
      { id: 'r2', reporter: 'ghost', targetType: 'post', postId: 'u1', reason: 'Orphan reporter' }
    ],
    trash: [
      { id: 't1', author: 'me', title: 'Deleted', body: 'Keep' },
      { id: 't2', author: 'ghost', title: 'Foreign', body: 'Remove' }
    ]
  });
  assert.equal(loaded.friendRequests.length, 1);
  assert.equal(loaded.friendships.length, 1);
  assert.equal(loaded.friendships[0].key, 'me|p1');
  assert.equal(loaded.messages.length, 1);
  assert.deepEqual(loaded.messages[0].items.map(x => x.text), ['Valid']);
  assert.equal(loaded.notifications.length, 1);
  assert.equal(loaded.reports.length, 1);
  assert.equal(loaded.trash.length, 1);
  assert.equal(loaded.posts[0].comments.length, 1);
  assert.equal(loaded.posts[0].revisions[0].body, 'Old text');
});


test('reports remain attached to a post while it is in trash and survive restoration', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} });
  const loaded = h.normalizeState({
    me: { name: 'Writer', username: 'writer_01' }, people: [],
    posts: [],
    trash: [{ id: 'u1', author: 'me', title: 'Archived work', body: 'Poem' }],
    reports: [{ id: 'r1', reporter: 'me', targetType: 'post', targetId: 'u1', postId: 'u1', reason: 'Review', status: 'pending' }]
  });
  assert.equal(loaded.reports.length, 1);
  assert.equal(loaded.reports[0].postId, 'u1');
  assert.equal(loaded.trash[0].body, 'Poem');
});

test('permanent post purge removes only that post reports and related notifications', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} }, {
    me: { name: 'Writer', username: 'writer_01' }, people: [],
    posts: [], trash: [{ id: 'u1', author: 'me' }, { id: 'u2', author: 'me' }],
    reports: [
      { id: 'r1', reporter: 'me', postId: 'u1', reason: 'A' },
      { id: 'r2', reporter: 'me', postId: 'u2', reason: 'B' }
    ],
    notifications: [
      { id: 'n1', to: 'me', ref: 'u1', text: 'A' },
      { id: 'n2', to: 'me', ref: 'u2', text: 'B' }
    ]
  });
  h.cleanupPostReferences('u1');
  assert.deepEqual(h.getState().reports.map(x => x.id), ['r2']);
  assert.deepEqual(h.getState().notifications.map(x => x.id), ['n2']);
});

test('deleting a comment clears only reports targeting that comment', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} }, {
    me: { name: 'Writer', username: 'writer_01' }, people: [],
    posts: [], reports: [
      { id: 'r1', reporter: 'me', postId: 'u1', targetType: 'comment', targetId: 'u1:c1' },
      { id: 'r2', reporter: 'me', postId: 'u1', targetType: 'comment', targetId: 'u1:c2' },
      { id: 'r3', reporter: 'me', postId: 'u1', targetType: 'post', targetId: 'u1' }
    ]
  });
  h.cleanupCommentReports('u1', { id: 'c1' }, 0);
  assert.deepEqual(h.getState().reports.map(x => x.id), ['r2', 'r3']);
});


test('recovery drops reports for comments that no longer exist but keeps valid comment and post reports', () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} });
  const loaded = h.normalizeState({
    me: { name: 'Writer', username: 'writer_01' }, people: [],
    posts: [{ id: 'u1', author: 'me', title: 'Poem', body: 'Text',
      comments: [{ id: 'c1', author: 'p1', by: 'Reader', text: 'Valid comment' }] }],
    reports: [
      { id: 'r1', reporter: 'me', postId: 'u1', targetType: 'comment', targetId: 'u1:c1', commentId: 'c1', reason: 'Valid' },
      { id: 'r2', reporter: 'me', postId: 'u1', targetType: 'comment', targetId: 'u1:missing', commentId: 'missing', reason: 'Orphan' },
      { id: 'r3', reporter: 'me', postId: 'u1', targetType: 'post', targetId: 'u1', reason: 'Post report' }
    ]
  });
  assert.deepEqual(loaded.reports.map(r => r.id), ['r1', 'r3']);
});


test("account erasure removes only the demo user data and preserves unrelated community records", () => {
  const values = new Map();
  const storage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
  const initial = {
    me: { name: 'Writer', username: 'writer_01', bio: 'Bio' },
    people: [{ id: 'p1', name: 'Reader', following: true, followsMe: true }],
    posts: [
      { id: 'mine', author: 'me', title: 'Mine', body: 'My poem', visibility: 'public', likes: 4, liked: false, comments: [] },
      { id: 'theirs', author: 'p1', title: 'Theirs', body: 'Their poem', visibility: 'public', likes: 3, liked: true,
        comments: [{ id: 'c1', author: 'me', by: 'Writer', text: 'My comment' }, { id: 'c2', author: 'p1', by: 'Reader', text: 'Their comment' }] }
    ],
    trash: [{ id: 'old-mine', author: 'me', title: 'Old', body: 'Deleted work' }],
    messages: [{ with: 'p1', items: [{ from: 'me', text: 'Private' }] }],
    notifications: [
      { id: 'n1', to: 'me', actor: 'p1', ref: 'theirs', text: 'For me' },
      { id: 'n2', to: 'p1', actor: 'me', ref: 'theirs', text: 'By me' },
      { id: 'n3', to: 'p1', actor: 'p1', ref: 'theirs', text: 'Unrelated' },
      { id: 'n4', to: 'p1', actor: 'p1', ref: 'mine', text: 'About my work' }
    ],
    reports: [
      { id: 'r1', reporter: 'me', postId: 'theirs', reason: 'Mine' },
      { id: 'r2', reporter: 'p1', postId: 'mine', reason: 'About my work' },
      { id: 'r3', reporter: 'p1', postId: 'theirs', reason: 'Unrelated' },
      { id: 'r4', reporter: 'p1', targetType: 'comment', targetId: 'theirs:c1', commentId: 'c1', postId: 'theirs', reason: 'Report about erased comment' }
    ],
    friendRequests: [{ id: 'f1', from: 'p1', to: 'me', status: 'pending' }],
    friendships: [{ a: 'me', b: 'p1' }]
  };
  const h = makeHarness(storage, initial);
  assert.equal(h.eraseDemoAccountData(), true);
  const result = h.getState();
  assert.deepEqual(result.posts.map(p => p.id), ['theirs']);
  assert.deepEqual(result.posts[0].comments.map(x => x.id), ['c2']);
  assert.equal(result.posts[0].likes, 2, "the erased user like is removed without touching other likes");
  assert.deepEqual(result.trash, []);
  assert.deepEqual(result.messages, []);
  assert.deepEqual(result.notifications.map(x => x.id), ['n3']);
  assert.deepEqual(result.reports.map(x => x.id), ['r3']);
  assert.deepEqual(result.friendRequests, []);
  assert.deepEqual(result.friendships, []);
  assert.equal(result.me.username, 'demo_user');
});

test("account erasure rolls back all in-memory changes when persistence fails", () => {
  const initial = {
    me: { name: 'Writer', username: 'writer_01' }, people: [],
    posts: [{ id: 'mine', author: 'me', title: 'Mine', body: 'Keep this', visibility: 'private' }],
    trash: [], messages: [], notifications: [], reports: [], friendRequests: [], friendships: []
  };
  const h = makeHarness({ getItem: () => null, setItem: () => { throw new Error('quota exceeded'); } }, initial);
  const before = JSON.stringify(h.getState());
  assert.equal(h.eraseDemoAccountData(), false);
  assert.equal(JSON.stringify(h.getState()), before);
});


test("demo export includes the user's own data and excludes other authors private content", () => {
  const h = makeHarness({ getItem: () => null, setItem: () => {} }, {
    me: { name: 'Writer', username: 'writer_01', bio: 'My bio', profileVisibility: 'private' },
    people: [{ id: 'p1', name: 'Reader', following: true, followsMe: false }],
    posts: [
      { id: 'mine', author: 'me', title: 'My poem', body: 'My text', visibility: 'private',
        revisions: [{ title: 'Earlier', body: 'Earlier text' }], comments: [{ id: 'c2', author: 'p1', text: 'Their comment' }] },
      { id: 'theirs', author: 'p1', title: 'Their poem', body: 'Their private text', visibility: 'private',
        liked: true, comments: [{ id: 'c1', author: 'me', text: 'My response', createdAt: '2026-12-19T10:00:00Z' }] }
    ],
    trash: [{ id: 'archived', author: 'me', title: 'Archived', body: 'Archived poem',
      revisions: [{ title: 'Old archived', body: 'Old archived text' }],
      comments: [{ id: 'c3', author: 'me', text: 'My note on archived work', createdAt: '2026-12-19T11:00:00Z' }] },
      { id: 'foreign-trash', author: 'p1', title: 'Other archive', body: 'Not mine' }],
    messages: [{ with: 'p1', items: [{ from: 'me', text: 'My message' }, { from: 'p1', text: 'Their reply' }] }],
    notifications: [{ id: 'n1', to: 'me', text: 'For me' }, { id: 'n2', to: 'p1', text: 'Not mine' }],
    reports: [{ id: 'r1', reporter: 'me', postId: 'theirs', reason: 'My report' },
      { id: 'r2', reporter: 'p1', postId: 'mine', reason: 'Other report' }],
    friendRequests: [{ id: 'f1', from: 'me', to: 'p1', status: 'pending' }],
    friendships: [{ a: 'me', b: 'p1', key: 'me|p1' }]
  });
  const payload = h.buildDemoExportPayload('2026-12-19T12:00:00.000Z');
  assert.equal(payload.schemaVersion, 1);
  assert.equal(payload.exportedAt, '2026-12-19T12:00:00.000Z');
  assert.deepEqual(payload.works.map(p => p.id), ['mine']);
  assert.deepEqual(payload.trash.map(p => p.id), ['archived']);
  assert.equal(payload.revisions.length, 2, 'revisions from active and archived owned works are exported');
  assert.deepEqual(payload.comments.map(c => c.text), ['My response', 'My note on archived work']);
  assert.equal(payload.comments[1].postArchived, true, 'authored comments remain exportable after a work is archived');
  assert.deepEqual(payload.likes.map(p => p.postId), ['theirs']);
  assert.deepEqual(payload.notifications.map(n => n.id), ['n1']);
  assert.deepEqual(payload.reports.map(r => r.id), ['r1']);
  assert.equal(payload.conversations[0].items.length, 2, 'conversation participants can export their local conversation history');
  assert.equal(JSON.stringify(payload).includes('Not mine'), false);
  assert.equal(JSON.stringify(payload).includes('Other report'), false);
});
