process.env.TZ = 'Asia/Manila';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');
const root = path.resolve(__dirname, '../../frontend/src');
const source = path.join(root, 'utils/dateFilters.ts');
const loaded = new Module(source, module);
loaded._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText, source);
const {localDateInputValue, recordDateInputValue} = loaded.exports;

test('today is the office day at any hour, not the UTC day', () => {
  for (const time of ['00:00', '07:59', '08:00', '23:59']) {
    assert.equal(localDateInputValue(new Date(`2027-01-01T${time}:00+08:00`)), '2027-01-01', time);
  }
});

test('an imported date keeps its written day', () => {
  for (const value of ['2026-01-05T00:00:00', '2026-01-05', '01/05/2026', 'January 5, 2026']) {
    assert.equal(recordDateInputValue(value), '2026-01-05', value);
  }
  for (const value of ['', 'NA', 'not a date', '2026-13-40']) assert.equal(recordDateInputValue(value), '');
});

test('no screen takes the day from a UTC time', () => {
  const files = fs.readdirSync(root, {recursive: true}).filter((name) => /\.tsx?$/.test(name));
  assert.ok(files.length > 50);
  const wrong = files.filter((name) => /toISOString\(\)\s*\.(slice|split|substring)/.test(fs.readFileSync(path.join(root, name), 'utf8')));
  assert.deepEqual(wrong, []);
});
