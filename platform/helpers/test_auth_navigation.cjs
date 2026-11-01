const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/platform/auth-navigation.js'),'utf8');
function link(slug,pathname='/reports/',search='?manufacturer=aircare&report=reorder',hash='#saved'){
  const context={window:{},location:{pathname,search,hash},encodeURIComponent};
  vm.runInNewContext(source,context);
  return context.window.manufacturerSignInURL(slug);
}
test('manufacturer link preserves the complete local page selection',()=>{
  const result=new URL(link('aircare'),'http://localhost');
  assert.equal(result.pathname,'/m/aircare/login/');
  assert.equal(result.searchParams.get('next'),'/reports/?manufacturer=aircare&report=reorder#saved');
});
test('platform and unknown accounts use the global sign-in page',()=>{
  for(const slug of [null,undefined,'',{},'bad/slug','x'.repeat(51),'//external.test']){
    const result=new URL(link(slug),'http://localhost');
    assert.equal(result.pathname,'/accounts/login/');
    assert.equal(result.origin,'http://localhost');
  }
});
test('saved journal print links preserve the selected immutable revision',()=>{
  const result=new URL(link('barge-cranes','/journal-print/','?manufacturer=barge-cranes&journal=12&version=0',''),'http://localhost');
  assert.equal(result.searchParams.get('next'),'/journal-print/?manufacturer=barge-cranes&journal=12&version=0');
});
test('long return URLs fall back without sending oversized OTP input',()=>{
  assert.equal(link('aircare','/reports/','?search='+'x'.repeat(2048),''),'/m/aircare/login/');
});
test('query contents remain encoded data within a local link',()=>{
  const query='?search=a&next=https://external.test/path?x=1#value';
  const result=new URL(link('aircare','/reports/',query,''),'http://localhost');
  assert.equal(result.origin,'http://localhost');
  assert.equal(result.searchParams.get('next'),'/reports/'+query);
});
test('each module using shared navigation loads its helper before its own script',()=>{
  const root=path.join(__dirname,'..');
  const html=[];
  function walk(directory){for(const entry of fs.readdirSync(directory,{withFileTypes:true})){
    const filename=path.join(directory,entry.name);
    if(entry.isDirectory())walk(filename);else if(filename.endsWith('.html'))html.push([filename,fs.readFileSync(filename,'utf8')]);
  }}
  walk(path.join(root,'templates'));
  for(const name of fs.readdirSync(path.join(root,'static/platform')).filter(name=>name.endsWith('.js')&&name!=='auth-navigation.js')){
    if(!fs.readFileSync(path.join(root,'static/platform',name),'utf8').includes('manufacturerSignInURL('))continue;
    const pages=html.filter(([,source])=>source.includes('/static/platform/'+name));
    assert.ok(pages.length,'No frontend page loads '+name);
    for(const [filename,source] of pages){
      const helper=source.indexOf('/static/platform/auth-navigation.js');
      assert.ok(helper>=0&&helper<source.indexOf('/static/platform/'+name),filename+' must load shared navigation first');
    }
  }
});
