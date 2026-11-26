const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');

function loadTs(relative) {
  const filename = path.resolve(__dirname, '../../frontend', relative);
  const loaded = new Module(filename, module);
  loaded.filename = filename;
  loaded.paths = Module._nodeModulePaths(path.dirname(filename));
  const transpiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  loaded._compile(transpiled, filename);
  return loaded.exports;
}

const { analyzeGrayscaleMetrics, buildQualityWarnings } = loadTs('src/features/documentExtraction/imageQuality.ts');

test('buildQualityWarnings flags low resolution, blur, dark, and overexposed images', () => {
  const clean = buildQualityWarnings({ width: 1600, height: 2200, brightness: 190, sharpness: 240 });
  assert.deepEqual(clean, []);

  const lowResBlurryDark = buildQualityWarnings({ width: 640, height: 800, brightness: 45, sharpness: 12 });
  assert.equal(lowResBlurryDark.length, 3);
  assert.ok(lowResBlurryDark[0].includes('Low resolution'));
  assert.ok(lowResBlurryDark[1].includes('blurry'));
  assert.ok(lowResBlurryDark[2].includes('dark'));

  const washedOut = buildQualityWarnings({ width: 1800, height: 2400, brightness: 250, sharpness: 120 });
  assert.equal(washedOut.length, 1);
  assert.ok(washedOut[0].includes('overexposed'));
});

test('analyzeGrayscaleMetrics distinguishes uniform blurry image from crisp high-contrast edges', () => {
  const flat = new Uint8Array(64 * 64).fill(180);
  const flatMetrics = analyzeGrayscaleMetrics(flat, 64, 64);
  assert.equal(Math.round(flatMetrics.brightness), 180);
  assert.equal(flatMetrics.sharpness, 0);

  const crisp = new Uint8Array(64 * 64).fill(240);
  for (let y = 10; y < 54; y += 4) {
    for (let x = 10; x < 54; x++) crisp[y * 64 + x] = 20;
  }
  const crispMetrics = analyzeGrayscaleMetrics(crisp, 64, 64);
  assert.ok(crispMetrics.sharpness > 500, `expected high sharpness, got ${crispMetrics.sharpness}`);
});
