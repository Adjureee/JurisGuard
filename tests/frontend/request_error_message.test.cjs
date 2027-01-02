const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');
const source = path.resolve(__dirname, '../../frontend/src/api/errorMessage.ts');
const loaded = new Module(source, module);
loaded._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText, source);
const {requestErrorMessage} = loaded.exports;

test("the server's own explanation is kept, whatever the status", () => {
  for (const status of [400, 409, 422, 503]) assert.equal(requestErrorMessage(status, 'Already submitted.'), 'Already submitted.');
});
test('every failure gets a plain sentence without codes', () => {
  const details = [undefined, null, '', '  ', {}, [{msg: 'Field required'}], 'Internal Server Error'];
  for (const status of [undefined, 400, 401, 403, 404, 409, 413, 422, 429, 500, 502, 503, 504]) for (const detail of details) {
    const message = requestErrorMessage(status, detail);
    assert.match(message, /^[A-Z].+\.$/);
    assert.doesNotMatch(message, /\d|status code|Network Error|Internal Server|undefined|object/);
  }
});
test('no answer from the server reads as a connection problem', () => assert.match(requestErrorMessage(undefined, undefined), /connection/));
test('a slow answer is not reported as a lost connection', () => {
  assert.match(requestErrorMessage(undefined, undefined, 'ECONNABORTED'), /too long/);
  assert.match(requestErrorMessage(undefined, undefined, 'ERR_NETWORK'), /connection/);
});
