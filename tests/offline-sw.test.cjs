const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function harness(fetchImpl) {
  const listeners = {};
  const store = new Map();
  const cache = {
    async addAll(urls) {
      for (const url of urls) {
        const response = await fetchImpl(url);
        if (!response.ok) throw new Error('precache failed');
        store.set(String(url), response.clone());
      }
    },
    async put(key, response) { store.set(typeof key === 'string' ? key : key.url, response.clone()); },
    async match(key) { const value = store.get(typeof key === 'string' ? key : key.url); return value && value.clone(); }
  };
  const cachesApi = {
    async open() { return cache; },
    async match(key) { return cache.match(key); },
    async keys() { return ['downloads-pwa-v1']; },
    async delete() { return true; }
  };
  const self = {
    registration: { scope: 'https://example.test/downloads/' },
    location: { origin: 'https://example.test' },
    clients: { async claim() {} },
    async skipWaiting() {},
    addEventListener(name, fn) { listeners[name] = fn; }
  };
  const context = { self, caches: cachesApi, fetch: fetchImpl, URL, Headers, Request, Response, Date, Promise };
  vm.runInNewContext(fs.readFileSync('sw.js', 'utf8'), context, { filename: 'sw.js' });
  return { listeners, store, cachesApi };
}
function request(url, mode = 'cors') { return { url, method: 'GET', mode }; }
async function responseFor(handler, req) {
  let promise;
  handler({ request: req, respondWith(value) { promise = value; } });
  assert.ok(promise, 'fetch handler should respond to same-scope GET');
  return promise;
}

test('releases metadata uses network-first and caches successful response with timestamp', async () => {
  const h = harness(async () => new Response('[{"tag_name":"app-v1"}]', { status: 200 }));
  const res = await responseFor(h.listeners.fetch, request('https://example.test/downloads/releases.json'));
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('X-Offline-Source'), 'network');
  assert.ok(Number(res.headers.get('X-Offline-Cached-At')) > 0);
  assert.equal(await (await h.cachesApi.match('https://example.test/downloads/releases.json')).text(), '[{"tag_name":"app-v1"}]');
});

test('cached metadata is used only when the network throws', async () => {
  let online = true;
  const h = harness(async () => {
    if (!online) throw new TypeError('offline');
    return new Response('[{"tag_name":"app-v1"}]', { status: 200 });
  });
  const url = 'https://example.test/downloads/releases.json';
  await responseFor(h.listeners.fetch, request(url));
  online = false;
  const res = await responseFor(h.listeners.fetch, request(url));
  assert.equal(res.headers.get('X-Offline-Source'), 'cache');
  assert.ok(Number(res.headers.get('X-Offline-Cached-At')) > 0);
  assert.equal(await res.text(), '[{"tag_name":"app-v1"}]');
});

test('HTTP errors do not silently serve stale metadata', async () => {
  let status = 200;
  const h = harness(async () => new Response(status === 200 ? '[{"tag_name":"app-v1"}]' : 'server error', { status }));
  const url = 'https://example.test/downloads/releases.json';
  await responseFor(h.listeners.fetch, request(url));
  status = 503;
  const res = await responseFor(h.listeners.fetch, request(url));
  assert.equal(res.status, 503);
  assert.equal(res.headers.get('X-Offline-Source'), null);
});

test('navigation falls back to the cached app shell when offline', async () => {
  let online = true;
  const h = harness(async url => {
    if (!online) throw new TypeError('offline');
    return new Response('shell', { status: 200 });
  });
  let installPromise;
  h.listeners.install({ waitUntil(p) { installPromise = p; } });
  await installPromise;
  online = false;
  const res = await responseFor(h.listeners.fetch, request('https://example.test/downloads/', 'navigate'));
  assert.equal(await res.text(), 'shell');
});
