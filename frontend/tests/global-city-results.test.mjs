import test from 'node:test';
import assert from 'node:assert/strict';
import {presentResult,dateTime} from '../src/lib/service-results.mjs';
test('global fuel lists never imply current price',()=>{const r=presentResult('gasoline-analytics','provider-search',{source:'TomTom Nearby Search API',items:[{name:'Fuel',country:'Japan',distance_m:42}],data_status:'mapped_locations',is_live:false});assert.equal(r.cards[0].fields[3].value,'Not provided');assert.match(r.notices.join(' '),/not live retail prices/);});
test('incident empty result does not guarantee safe roads',()=>{const r=presentResult('construction-incidents','provider-incidents',{items:[],source:'TomTom Traffic API'});assert.match(r.empty,/does not guarantee/);});
test('global timestamps use UTC and journey departure uses provider offset',()=>{assert.match(dateTime('2026-12-03T13:30:00Z'),/UTC/);const r=presentResult('traffic-predictor','route-forecast',{source:'TomTom Routing API',forecast_time:'2026-12-03T13:30:00Z',departure_time:'2026-12-03T22:30:00+09:00'});assert.match(r.metrics.at(-1).value,/22:30:00\+09:00/);});
