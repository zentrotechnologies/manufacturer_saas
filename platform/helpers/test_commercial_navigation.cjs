const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const root=path.join(__dirname,'../static/platform');
const commercial=fs.readFileSync(path.join(root,'commercial.js'),'utf8');
for(const section of ['enquiry','quotation','sales_order','unknown','']){
  test('commercial register initial selection: '+(section||'legacy URL'),()=>{
    const elements=new Map();
    const document={getElementById(id){if(!elements.has(id))elements.set(id,{value:'',add(){}});return elements.get(id);}};
    const context={document,location:{search:'?manufacturer=fixture&section='+section},URLSearchParams,
      window:{addEventListener(){}},Option:function(){},
      jQuery(){return {on(){}};},fetch(){return new Promise(()=>{});}};
    vm.runInNewContext(commercial,context);
    assert.equal(document.getElementById('kind').value,['enquiry','quotation','sales_order'].includes(section)?section:'');
  });
}
const navigation=fs.readFileSync(path.join(root,'navigation.js'),'utf8');
const active=navigation.slice(navigation.indexOf('  function activeMenu()'),navigation.indexOf('  async function loadMenu('));
for(const section of ['enquiry','quotation','sales_order','']){
  test('only one commercial sidebar item is active: '+(section||'legacy URL'),()=>{
    const links=['enquiry','quotation','sales_order'].map(value=>({href:'http://localhost/commercial/?manufacturer=fixture&section='+value,
      classList:{toggle(_name,value){this.active=value;}},setAttribute(){},removeAttribute(){}}));
    vm.runInNewContext(active+';activeMenu();',{
      location:{pathname:'/commercial/',search:section?'?section='+section:'',origin:'http://localhost'},
      URL,URLSearchParams,globalMenu:{querySelectorAll(){return links;}},renderHeader(){}});
    assert.deepEqual(links.map(link=>link.classList.active),['enquiry','quotation','sales_order'].map(value=>value===(section||'enquiry')));
  });
}

