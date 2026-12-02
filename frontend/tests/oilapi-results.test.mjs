import {test} from 'node:test';
import assert from 'node:assert/strict';
import {presentResult} from '../src/lib/service-results.mjs';
test('OilAPI country uses original unit and currency',()=>{const r=presentResult('gasoline-analytics','oil-country',{source:'OilAPI',country:'US',is_live:false,items:[{fuel:'diesel',price:3.4,currency:'USD',unit:'gallon'}]});assert.equal(r.cards[0].fields[0].value,'3.400 USD/gallon');assert.ok(r.notices.some(x=>x.includes('delayed')));});
test('OilAPI missing station prices do not imply zero',()=>{const r=presentResult('gasoline-analytics','oil-stations',{source:'OilAPI',items:[]});assert.match(r.empty,/No station prices/);});
