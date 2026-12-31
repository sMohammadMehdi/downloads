'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const vm = require('node:vm');

const workerSource = fs.readFileSync(
  path.join(__dirname, '..', 'sha256-worker.js'),
  'utf8'
);

function createWorkerHarness() {
  let onMessage;
  const messages = [];
  const self = {
    addEventListener(type, callback) {
      if (type === 'message') onMessage = callback;
    },
    postMessage(message) {
      messages.push(message);
    }
  };

  vm.runInNewContext(workerSource, {
    self,
    Uint8Array,
    Uint32Array,
    Math,
    Number,
    Array,
    String,
    Error
  });

  return {
    messages,
    send(data) {
      assert.equal(typeof onMessage, 'function');
      onMessage({ data });
    }
  };
}

function hashInChunks(input, chunkSizes) {
  const bytes = new Uint8Array(input);
  const worker = createWorkerHarness();
  const id = 41;
  worker.send({ type: 'start', id, totalBytes: bytes.length });

  let offset = 0;
  let index = 0;
  while (offset < bytes.length) {
    const size = chunkSizes[index % chunkSizes.length];
    const chunk = bytes.slice(offset, Math.min(offset + size, bytes.length));
    worker.send({ type: 'chunk', id, buffer: chunk.buffer });
    offset += chunk.length;
    index++;
  }

  worker.send({ type: 'finish', id });
  const result = worker.messages.find(message => message.type === 'done');
  assert.ok(result, 'worker should return a digest');
  return result.digest;
}

test('NIST SHA-256 known-answer vectors', () => {
  assert.equal(
    hashInChunks(new Uint8Array(0), [1]),
    'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
  );

  assert.equal(
    hashInChunks(Buffer.from('abc', 'utf8'), [1, 2]),
    'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
  );

  assert.equal(
    hashInChunks(
      Buffer.from('abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq', 'ascii'),
      [7, 13, 1, 64]
    ),
    '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1'
  );
});

test('one million a characters across many chunks', () => {
  const bytes = Buffer.alloc(1000000, 0x61);
  assert.equal(
    hashInChunks(bytes, [65536, 3, 127, 4096]),
    'cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0'
  );
});

test('large random file matches the system sha256sum utility', t => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'downloads-sha256-'));
  const filename = path.join(directory, 'random.bin');

  try {
    const bytes = crypto.randomBytes(2 * 1024 * 1024 + 333);
    fs.writeFileSync(filename, bytes);
    const expected = execFileSync('sha256sum', [filename], { encoding: 'utf8' })
      .trim().split(/\s+/)[0];

    assert.equal(hashInChunks(bytes, [1024 * 1024, 65537, 17]), expected);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('cancel discards the active hash without returning a digest', () => {
  const worker = createWorkerHarness();
  worker.send({ type: 'start', id: 9, totalBytes: 3 });
  worker.send({ type: 'chunk', id: 9, buffer: Uint8Array.from([1, 2, 3]).buffer });
  worker.send({ type: 'cancel', id: 9 });

  assert.ok(worker.messages.some(message => message.type === 'cancelled'));
  assert.equal(worker.messages.some(message => message.type === 'done'), false);
});
