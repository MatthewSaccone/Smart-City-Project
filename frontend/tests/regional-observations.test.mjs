import {test} from 'node:test';
import assert from 'node:assert/strict';
import {presentResult} from '../src/lib/service-results.mjs';
test('live occupancy preserves known zero and suppresses stale counts',()=>{
 const r=presentResult('parking-analytics','live-occupancy',{items:[{name:'Full',is_live:true,available_spaces:0},{name:'Unknown',is_live:false,available_spaces:0}],coverage:'Regional feed'});
 assert.equal(r.cards[0].fields.find(x=>x.label==='Available spaces').value,'0 spaces');
 assert.equal(r.cards[1].fields.find(x=>x.label==='Available spaces').value,'Unknown');
});
test('public prices retain EUR and show age warning',()=>{
 const r=presentResult('gasoline-analytics','provider-prices',{items:[{name:'Station',prices:[{fuel_type:'SP95',price_per_litre:1.75,currency:'EUR',is_stale:true}]}],coverage:'France'});
 assert.ok(r.cards[0].fields.some(x=>x.value==='1.750 EUR/L (older report)'));
 assert.ok(!JSON.stringify(r).includes('CAD'));
});
