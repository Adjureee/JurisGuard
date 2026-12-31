const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const Module=require('node:module');
const ts=require('../../frontend/node_modules/typescript');

function loadService(post){
  const load=(filename)=>{
    const loaded=new Module(filename,module);loaded.filename=filename;loaded.paths=Module._nodeModulePaths(path.dirname(filename));
    const compiled=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
    const original=loaded.require.bind(loaded);
    loaded.require=(name)=>{
      if(name.endsWith('api/client'))return {apiClient:{post}};
      return name.startsWith('.')?load(path.resolve(path.dirname(filename),`${name}.ts`)):original(name);
    };
    loaded._compile(compiled,filename);return loaded.exports;
  };
  return load(path.resolve(__dirname,'../../frontend/src/services/caseImportService.ts'));
}
const syntheticCases=(count)=>Array.from({length:count},(_,index)=>({import_key:`case-${index+1}`,control_no:`SYN-${index+1}`,title:'Synthetic case',status:'Pending',clients:[],errors:[]}));
const saved=(count,extra={})=>({data:{case_type:'Criminal',cases_imported:count,clients_created:count,existing_clients_linked:0,cases_held:0,failed_records:0,duplicate_cases_skipped:0,failures:[],...extra}});

test('a large import is split into requests the server accepts and reported as one result',async()=>{
  const schema=fs.readFileSync(path.resolve(__dirname,'../../backend/schemas.py'),'utf8');
  const limit=Number(/cases: list\[dict\[str, Any\]\] = Field\(max_length=(\d+)\)/.exec(schema)[1]);
  const requests=[];
  const {importCaseRecords}=loadService(async(url,body)=>{
    requests.push(body);
    return saved(body.cases.length,{cases_held:body.held_case_count,duplicate_cases_skipped:body.duplicate_case_count});
  });
  const result=await importCaseRecords('Criminal','synthetic.xlsx',syntheticCases(limit*2+3),4,2);
  assert.deepEqual(requests.map((body)=>body.cases.length),[limit,limit,3]);
  assert.equal(new Set(requests.flatMap((body)=>body.cases.map((entry)=>entry.control_no))).size,limit*2+3);
  assert.equal(result.cases_imported,limit*2+3);
  assert.equal(result.cases_held,4);
  assert.equal(result.duplicate_cases_skipped,2);
});

test('a failure after the first request keeps what was saved and lists the rest',async()=>{
  let calls=0;
  const {importCaseRecords}=loadService(async(url,body)=>{
    calls+=1;
    if(calls===2)throw new Error('Network Error');
    return saved(body.cases.length);
  });
  const result=await importCaseRecords('Criminal','synthetic.xlsx',syntheticCases(11000),0,0);
  assert.equal(calls,2);
  assert.equal(result.cases_imported,5000);
  assert.equal(result.failed_records,6000);
  assert.equal(result.cases_held,6000);
  assert.equal(result.failures.length,6000);
  assert.equal(result.failures[0].control_no,'SYN-5001');
  assert.match(result.failures[0].reason,/could not connect/i);
});

test('a failure in the first request is still reported as a failed import',async()=>{
  const {importCaseRecords}=loadService(async()=>{throw new Error('Network Error');});
  await assert.rejects(importCaseRecords('Criminal','synthetic.xlsx',syntheticCases(3),0,0),/Network Error/);
});
