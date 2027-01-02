const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');
const source = path.resolve(__dirname, '../../frontend/src/components/dashboard/describeAnalytics.ts');
const loaded = new Module(source, module);
loaded._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText, source);
const {describeAnalytics} = loaded.exports;

test('puts recorded counts into sentences', () => {
  assert.deepEqual(describeAnalytics({
    monthlyTrends: [{month: '2026-10', total_cases: 7}, {month: '2026-11', total_cases: 3}],
    intakeLoad: {weekly: [{day: 'Friday', total_cases: 4}, {day: 'Monday', total_cases: 6}], hourly: []},
    caseCategories: [{category: 'Civil', total_cases: 3}, {category: 'Criminal', total_cases: 7}],
    barangays: [
      {barangay: 'Address not provided', total_cases: 9, active_cases: 9},
      {barangay: 'Gredu', total_cases: 4, active_cases: 1},
      {barangay: 'Cagangohan', total_cases: 2, active_cases: 3},
    ],
    terminatedStats: {total: 1, by_reason: [{reason: 'Dismissed', total_cases: 1}], monthly: []},
  }), [
    '10 applications were received. The busiest day was Monday, with 6.',
    'The most common case category was Criminal: 7 of 10 (70%).',
    'The address with the most clients was Gredu, with 4 clients.',
    'The address with the most active cases was Cagangohan, with 3 active cases.',
    '1 case was closed. The most common recorded reason was Dismissed.',
  ]);
});

test('says so plainly when nothing was recorded', () => {
  assert.deepEqual(describeAnalytics({monthlyTrends: [], intakeLoad: null, caseCategories: [], barangays: [], terminatedStats: null}), [
    'No applications were recorded in this period.',
    'No cases were closed in this period.',
  ]);
});

test('names no leader when the top rows are tied', () => {
  assert.deepEqual(describeAnalytics({
    monthlyTrends: [{month: '2026-10', total_cases: 2}],
    intakeLoad: {weekly: [{day: 'Monday', total_cases: 1}, {day: 'Friday', total_cases: 1}], hourly: []},
    caseCategories: [{category: 'Civil', total_cases: 1}, {category: 'Criminal', total_cases: 1}],
    barangays: [{barangay: 'Gredu', total_cases: 1, active_cases: 1}, {barangay: 'Cagangohan', total_cases: 1, active_cases: 1}],
    terminatedStats: {total: 2, by_reason: [{reason: 'A', total_cases: 1}, {reason: 'B', total_cases: 1}], monthly: []},
  }), ['2 applications were received.', '2 cases were closed.']);
});
