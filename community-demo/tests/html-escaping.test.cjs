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
