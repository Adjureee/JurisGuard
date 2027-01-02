const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');
const source = path.resolve(__dirname, '../../frontend/src/features/criminalCases/schemas.ts');
const loaded = new Module(source, module);
loaded.paths = Module._nodeModulePaths(path.dirname(source));
loaded._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText, source);
const {addCaseFormSchema, criminalAddCaseFormSchema, caseFormSchema} = loaded.exports;
const messagesFor = (schema, field, value) => schema.safeParse({case_type: 'Civil', intake_record: {[field]: value}, cases: {}})
  .error.issues.filter(issue => issue.path.join('.') === `intake_record.${field}`).map(issue => issue.message);

// react-hook-form reports a radio group with nothing chosen as null, not as an empty string.
test('a required choice left empty is named in plain words', () => {
  for (const schema of [addCaseFormSchema, criminalAddCaseFormSchema, caseFormSchema]) {
    for (const empty of [null, '']) assert.deepEqual(messagesFor(schema, 'applicant_role', empty), ['Applicant case involvement is required']);
  }
  assert.deepEqual(messagesFor(addCaseFormSchema, 'nature_of_case', null), ['Nature of case is required']);
});
