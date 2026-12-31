const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require(path.resolve(__dirname, '../../frontend/node_modules/typescript'));

const repoRoot = path.resolve(__dirname, '../..');

function loadExportService() {
  const file = path.resolve(repoRoot, 'frontend/src/services/exportService.ts');
  const source = fs.readFileSync(file, 'utf8');
  const transpiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  const fakeRequire = (id) => {
    if (id.includes('criminalCases/schemas')) {
      return { criminalCaseExportFilterSchema: { parse: (value) => value } };
    }
    if (id === 'zod' || id === 'exceljs') {
      return require(path.resolve(repoRoot, 'frontend/node_modules', id));
    }
    throw new Error(`Unexpected import: ${id}`);
  };
  new Function('require', 'module', 'exports', transpiled)(fakeRequire, mod, mod.exports);
  return mod.exports;
}

const exportService = loadExportService();

function sampleRow(overrides = {}) {
  return {
    clientName: overrides.clientName ?? 'Synthetic Client',
    client: {
      client_id: 1,
      client: {
        name: overrides.clientName ?? 'Synthetic Client',
        age: 32,
        sex: 'Female',
        civil_status: 'Single',
        religion: 'Catholic',
        educational_attainment: 'College',
        citizenship: 'Filipino',
        language_dialect: 'Cebuano',
      },
      client_details: {
        address: overrides.address ?? 'Gredu, Panabo City',
        contact_no: '09171234567',
        email: '',
        individual_monthly_income: '',
        spouse: '',
        address_of_spouse: '',
        contact_no_of_spouse: '',
        representative_name: '',
        representative_age: null,
        representative_sex: '',
        representative_civil_status: '',
        representative_address: '',
        representative_contact_no: '',
        representative_relationship: '',
        representative_email: '',
        detained: false,
        detained_since: '',
        place_of_detention: '',
      },
      client_classification: {
        flags_reviewed: true,
        flag_urban: true,
        flag_rural: false,
        flag_drugs: false,
        flag_female: true,
        flag_senior: false,
        flag_cicl: false,
      },
    },
    record: {
      case_id: 10,
      case_type: 'Criminal',
      client_id: 1,
      client_ids: [1],
      participants: [],
      created_by_user_id: 1,
      last_updated: '2026-05-12',
      intake_record: {
        control_no: overrides.controlNo ?? 'CTRL-10',
        form_date: overrides.formDate ?? '05/12/2026',
        region: 'XI',
        district_office: 'Panabo',
        party_represented: 'Accused',
        applicant_role: 'Accused',
        applicant_role_other: '',
        nature_of_request: 'Legal Representation',
        nature_of_case: 'Criminal',
      },
      representative: { relationship_to_applicant: '' },
      adverse_party: {},
      cases: {
        title_of_case: overrides.title ?? 'People v. Synthetic',
        case_no: 'CR-10',
        court_body: 'RTC Branch 4',
        status_of_case: 'Pending',
        location_type: 'Urban',
        incident_barangay: 'Gredu',
        cause_of_action: overrides.causeOfAction ?? 'Theft',
        last_action_taken: '',
        cause_of_termination: '',
        date_of_termination: '',
        date_of_confinement: '',
        place_of_detention: '',
        is_terminated: false,
      },
    },
  };
}

test('CSV and Excel HTML exports neutralize spreadsheet formula prefixes', () => {
  const row = sampleRow({
    title: '=HYPERLINK("http://example.invalid","Click")',
    causeOfAction: '+cmd|\'/C calc\'!A0',
    address: '@SUM(A1:A2)',
    controlNo: '-2+3',
  });
  const filters = { status: 'All', date_from: '', date_to: '' };
  const csv = exportService.buildCriminalCasesCsv([row], filters);
  assert.match(csv, /"'=HYPERLINK\(""http:\/\/example\.invalid"",""Click""\)"/);
  assert.match(csv, /"'\+cmd\|'\/C calc'!A0"/);
  assert.match(csv, /"'@SUM\(A1:A2\)"/);
  assert.match(csv, /"'-2\+3"/);

  const html = exportService.buildCriminalCasesExcelHtml([row], filters);
  assert.match(html, /'=HYPERLINK/);
  assert.match(html, /'\+cmd/);
  assert.match(html, /'@SUM/);
});

test('filterCriminalCaseRows compares MM/DD/YYYY backend dates accurately against ISO date filters', () => {
  const mayRow = sampleRow({ formDate: '05/12/2026' });
  const decRow = sampleRow({ formDate: '12/01/2025' });
  const matched = exportService.filterCriminalCaseRows([mayRow, decRow], {
    status: 'All',
    date_from: '2026-01-01',
    date_to: '2026-12-31',
  });
  assert.equal(matched.length, 1);
  assert.equal(matched[0].record.intake_record.form_date, '05/12/2026');
});

test('frontend security and reliability contracts remain enforced', () => {
  const read = (rel) => fs.readFileSync(path.resolve(repoRoot, rel), 'utf8');

  const reportModal = read('frontend/src/components/modals/ReportExportModal.tsx');
  assert.match(reportModal, /function escapeHtml/);
  assert.match(reportModal, /function neutralizeFormula/);
  assert.match(reportModal, /<h2>\$\{escapeHtml\(title\)\}<\/h2>/);

  for (const adminFile of [
    'frontend/src/pages/admin/ApplicantDetailsPage.tsx',
    'frontend/src/pages/admin/VerificationPage.tsx',
  ]) {
    const content = read(adminFile);
    assert.doesNotMatch(content, /raw\.startsWith\(["']http/);
    assert.match(content, /data:image\/png;base64,/);
  }

  const terminatedPage = read('frontend/src/pages/TerminatedCases.tsx');
  assert.match(terminatedPage, /listCaseRecords\("All"\)/);

  const criminalCasesPage = read('frontend/src/pages/CriminalCases.tsx');
  assert.match(criminalCasesPage, /visibleClients\.length > 0 \? Promise\.resolve\(visibleClients\) : listClientRecords\(\)/);

  const importService = read('frontend/src/services/caseImportService.ts');
  assert.match(importService, /"place_of_detention"/);

  const modalPortal = read('frontend/src/components/modals/ModalPortal.tsx');
  assert.match(modalPortal, /event\.key !== "Tab"/);
});
