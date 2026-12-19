const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync(require('node:path').join(__dirname, '..', 'index.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/i)?.[1];
if (!script) throw new Error('Could not find the demo application script.');

const start = script.indexOf('function person(id)');
const end = script.indexOf('function relationStatus(id)');
if (start < 0 || end < 0 || end <= start) {
  throw new Error('Could not isolate the privacy helper functions.');
}
const helpers = script.slice(start, end);

function makeContext() {
  const state = {
    me: { id: 'me', name: 'Owner', following: false, followsMe: false },
    people: [
      { id: 'p1', name: 'Writer One', following: true, followsMe: false },
      { id: 'p2', name: 'Writer Two', following: false, followsMe: false }
    ],
    friendships: [],
    messages: [{ with: 'p1', items: [{ from: 'me', text: 'Existing private chat' }] }]
  };
  const context = { state };
  vm.createContext(context);
  vm.runInContext(helpers, context);
  return context;
}

test('a private post cannot be commented on even when its comment policy is everyone', () => {
  const c = makeContext();
  const post = { author: 'p1', visibility: 'private', commentPolicy: 'everyone' };
  assert.equal(c.canViewPost(post, 'me'), false);
  assert.equal(c.canCommentAs(post, 'me'), false);
});

test('a follower can comment only when both visibility and comment policy allow it', () => {
  const c = makeContext();
  const post = { author: 'p1', visibility: 'followers', commentPolicy: 'followers' };
  assert.equal(c.canViewPost(post, 'me'), true);
  assert.equal(c.canCommentAs(post, 'me'), true);
  assert.equal(c.canCommentAs(post, 'p2'), false);
});

test('a visible public post still respects a closed comment policy', () => {
  const c = makeContext();
  const post = { author: 'p1', visibility: 'public', commentPolicy: 'nobody' };
  assert.equal(c.canViewPost(post, 'p2'), true);
  assert.equal(c.canCommentAs(post, 'p2'), false);
});

test('the author cannot comment on their own post through the public comment helper', () => {
  const c = makeContext();
  const post = { author: 'me', visibility: 'public', commentPolicy: 'everyone' };
  assert.equal(c.canCommentAs(post, 'me'), false);
});

test('a non-friend cannot comment on a friends-only post', () => {
  const c = makeContext();
  const post = { author: 'p1', visibility: 'friends', commentPolicy: 'everyone' };
  assert.equal(c.canViewPost(post, 'me'), false);
  assert.equal(c.canCommentAs(post, 'me'), false);
});


test('unknown profile owners and unknown viewers are denied by default', () => {
  const c = makeContext();
  assert.equal(c.canViewProfile('ghost', 'me'), false);
  assert.equal(c.canViewProfile('p1', 'ghost'), false);
  assert.equal(c.canViewProfile('p1', 'me'), true);
});

test('unknown actors cannot view even public posts', () => {
  const c = makeContext();
  const publicPost = { author: 'p1', visibility: 'public' };
  assert.equal(c.canViewPost(publicPost, 'ghost'), false);
  assert.equal(c.canViewPost({ author: 'ghost', visibility: 'public' }, 'me'), false);
  assert.equal(c.canCommentAs(publicPost, 'ghost'), false);
});

test('friend request policy rejects unknown targets and actors', () => {
  const c = makeContext();
  assert.equal(c.canReceiveFriendRequest('ghost', 'me'), false);
  assert.equal(c.canReceiveFriendRequest('p1', 'ghost'), false);
});

test('new private conversations are limited to friends while existing chats remain available', () => {
  const c = makeContext();
  assert.equal(c.canMessage('p1'), true, 'an existing conversation remains accessible');
  assert.equal(c.canMessage('p2'), false, 'a non-friend cannot start a new conversation');
  c.state.friendships.push({ key: 'me|p2', a: 'me', b: 'p2' });
  assert.equal(c.canMessage('p2'), true, 'a friend may start a conversation');
  assert.equal(c.canMessage('ghost'), false);
});
