const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'../../frontend');

async function serverSettings(lan){
  const {loadConfigFromFile}=await import(pathToFileURL(path.join(root,'node_modules/vite/dist/node/index.js')));
  const previous=process.env.DEV_SERVER_LAN;
  if(lan===undefined)delete process.env.DEV_SERVER_LAN;else process.env.DEV_SERVER_LAN=lan;
  try{
    const {config}=await loadConfigFromFile({command:'serve',mode:'development'},path.join(root,'vite.config.ts'),root,'silent');
    return config.server;
  }finally{
    if(previous===undefined)delete process.env.DEV_SERVER_LAN;else process.env.DEV_SERVER_LAN=previous;
  }
}

test('the dev server stays on this computer unless network access is asked for',async()=>{
  for(const value of [undefined,'','0','false']){
    const server=await serverSettings(value);
    assert.equal(server.host,'127.0.0.1',`DEV_SERVER_LAN=${value}`);
    assert.equal(server.allowedHosts,undefined,`DEV_SERVER_LAN=${value}`);
    assert.equal(server.port,5173);
  }
  const open=await serverSettings('1');
  assert.equal(open.host,true);
  assert.deepEqual(open.allowedHosts,['.devtunnels.ms']);
});
