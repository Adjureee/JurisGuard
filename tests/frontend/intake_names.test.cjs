const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('../../frontend/node_modules/typescript');
const root = path.resolve(__dirname, '../../frontend/src/features/criminalCases');
function load(name) {
  const source = path.join(root, name);
  const loaded = new Module(source, module);
  loaded.filename = source;
  loaded.paths = Module._nodeModulePaths(root);
  loaded._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS, esModuleInterop: true}}).outputText, source);
  return loaded.exports;
}
const {nameMatchMessage} = load('nameCheck.ts');
const {criminalAddCaseFormSchema} = load('schemas.ts');
const match = (kind, yours, handled_by) => nameMatchMessage({kind, name: 'Synthetic Name', yours, handled_by});

test('a warning says who to ask', () => {
  assert.equal(match('duplicate_client', false, ['Synthetic Ben']), 'A client named "Synthetic Name" may already be on record, handled by Synthetic Ben. Ask Synthetic Ben whether this is the same person.');
  assert.equal(match('duplicate_client', true, []), 'You already have a client named "Synthetic Name". If this is the same person, use that record instead of adding a new one.');
  assert.equal(match('client_is_opposing', true, []), '"Synthetic Name" may be the opposing party in another case, handled by you. Check your record about a conflict of interest.');
  assert.equal(match('opposing_is_client', true, ['Ana', 'Ben']), '"Synthetic Name" may be a client of this office, handled by you, Ana and Ben. Ask them about a conflict of interest.');
  assert.equal(match('opposing_is_client', false, []), '"Synthetic Name" may be a client of this office. Ask an administrator about a conflict of interest.');
});

test('a case can be saved before it has a case number or a court', () => {
  const representative = {rep_name: '', rep_age: '', rep_sex: '', civil_status: '', rep_address: '', rep_contact_no: '', relationship_to_applicant: '', rep_email: ''};
  const values = {client_id: 'SYN-1', case_type: 'Criminal', representative, client_representatives: [], adverse_party: {role: '', name: 'Synthetic Opponent', address: ''},
    intake_record: {control_no: '1', form_date: '2027-01-03', region: '', district_office: 'Synthetic office', applicant_role: 'Accused', applicant_role_other: ''},
    cases: {title_of_case: '', case_no: '', court_body: '', status_of_case: 'Pending', incident_barangay: '', incident_city: '', last_action_taken: 'Synthetic', date_of_confinement: '', place_of_detention: '', location_type: '', cause_of_action: 'Synthetic'}};
  const result = criminalAddCaseFormSchema.safeParse(values);
  assert.equal(result.success, true, JSON.stringify(result.error?.issues));
  assert.equal(result.data.adverse_party.name, 'Synthetic Opponent');
  const missing = criminalAddCaseFormSchema.safeParse({...values, intake_record: {...values.intake_record, control_no: ''}});
  assert.equal(missing.success, false);
});
