const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/i)?.[1];
if (!script) throw new Error('Could not find the application script.');
const start = script.indexOf('function postCard(p){');
const end = script.indexOf('\nfunction render(){', start);
if (start < 0 || end <= start) throw new Error('Could not isolate postCard.');

const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[ch]));

function renderCard(post) {
  const factory = new Function(
    'person', 'esc', 'initials', 'visibilityLabel', 'canCommentAs', 'postVisibility',
    script.slice(start, end) + '; return postCard;'
  );
  const postCard = factory(
    () => ({ name: 'Writer', following: false }),
    esc,
    value => value,
    () => 'عام',
    () => false,
    () => 'public'
  );
  return postCard(post);
}

test('post and author identifiers cannot break out of HTML attributes', () => {
  const attack = 'x"><img src=x onerror=alert(1)>';
  const rendered = renderCard({
    id: attack, author: attack, title: 'Safe title', body: 'Safe body',
    time: 'now', category: 'شعر', liked: false, likes: 0, comments: [],
    visibility: 'public', public: true, commentPolicy: 'everyone'
  });
  assert.equal(rendered.includes('<img'), false);
  assert.ok(rendered.includes('&lt;img'));
  assert.ok(rendered.includes('data-like="x&quot;&gt;&lt;img'));
});

test('untrusted title and body remain text rather than markup', () => {
  const rendered = renderCard({
    id: 'p1', author: 'p1', title: '<svg onload=alert(1)>',
    body: '<script>alert(1)</script>', time: 'now', category: 'شعر',
    liked: false, likes: 0, comments: [], visibility: 'public',
    public: true, commentPolicy: 'everyone'
  });
  assert.equal(rendered.includes('<svg'), false);
  assert.equal(rendered.includes('<script>'), false);
  assert.ok(rendered.includes('&lt;script&gt;'));
});


function extractFunction(startMarker, endMarker) {
  const start = script.indexOf(startMarker);
  const end = script.indexOf(endMarker, start);
  if (start < 0 || end <= start) throw new Error('Could not isolate ' + startMarker);
  return script.slice(start, end);
}

test('message text and writer names stay escaped in chat rendering', () => {
  const render = new Function('state', 'activeChat', 'person', 'esc', 'canMessage',
    extractFunction('function chatArea(){', '\nfunction bindMessages()') + '; return chatArea;'
  )(
    { messages: [{ with: 'p1', items: [{ from: 'p1', text: '<img src=x onerror=alert(1)>' }] }] },
    'p1',
    () => ({ name: 'Writer <svg onload=alert(1)>' }),
    esc,
    id => id === 'p1'
  )();
  assert.equal(render.includes('<img'), false);
  assert.equal(render.includes('<svg'), false);
  assert.ok(render.includes('&lt;img'));
  assert.ok(render.includes('&lt;svg'));
});

test('trash titles, bodies and identifiers stay escaped', () => {
  const attack = 'x"><img src=x onerror=alert(1)>';
  const render = new Function('state', 'esc',
    extractFunction('function trashView(){', '\nfunction bindTrash()') + '; return trashView;'
  )(
    { trash: [{ author: 'me', id: attack, title: attack, body: attack, deletedAt: '2026-12-19T10:00:00Z' }] },
    esc
  )();
  assert.equal(render.includes('<img'), false);
  assert.ok(render.includes('data-restore-post="x&quot;&gt;&lt;img'));
  assert.ok(render.includes('&lt;img'));
});

test('report target, reason, details and identifiers stay escaped', () => {
  const attack = 'x"><img src=x onerror=alert(1)>';
  const render = new Function('state', 'esc', 'postVisibility',
    extractFunction('function reportView(){', '\nfunction openReport(') + '; return reportView;'
  )(
    {
      reports: [{ reporter: 'me', id: attack, postId: 'p1', targetType: 'post',
        reason: attack, details: attack, status: 'pending' }],
      posts: [{ id: 'p1', title: attack, visibility: 'public', public: true }]
    },
    esc,
    p => p.visibility
  )();
  assert.equal(render.includes('<img'), false);
  assert.ok(render.includes('&lt;img'));
  assert.ok(render.includes('data-id="x&quot;&gt;&lt;img'));
});

test('revision titles and bodies stay escaped in history modal', () => {
  const attack = '<svg onload=alert(1)>';
  let captured = '';
  const show = new Function('state', 'esc', 'modal', 'document',
    extractFunction('function showHistory(id){', '\nfunction reportView()') + '; return showHistory;'
  )(
    { posts: [{ id: 'p1', author: 'me', title: 'Current', body: 'Current body',
      revisions: [{ title: attack, body: attack, savedAt: '2026-12-19T10:00:00Z' }] }] },
    esc,
    html => { captured = html; },
    { querySelectorAll: () => [] }
  );
  show('p1');
  assert.equal(captured.includes('<svg'), false);
  assert.ok(captured.includes('&lt;svg'));
});
