'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('manufacturer branding preserves dashboard view, filters and fragment', () => {
  const initial = new URL('http://localhost/?view=settings&search=fixture#profile');
  let result;
  const context = {URL, location:initial,
    document:{body:{classList:{toggle(){},remove(){}}},
      documentElement:{style:{setProperty(){}}},querySelectorAll(){return [];},querySelector(){return null;}},
    history:{replaceState(_state,_title,url){result = new URL(String(url),initial);}}};
  context.window = context;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/platform/brand.js'),'utf8'),context);
  context.applyManufacturerBrand({name:'Fixture',slug:'fixture',primary_color:'#1467a0'});
  assert.equal(result.searchParams.get('manufacturer'),'fixture');
  assert.equal(result.searchParams.get('view'),'settings');
  assert.equal(result.searchParams.get('search'),'fixture');
  assert.equal(result.hash,'#profile');
});
