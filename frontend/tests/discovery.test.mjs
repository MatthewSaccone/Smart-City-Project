import {test} from 'node:test';
import assert from 'node:assert/strict';
import {invokeDiscovered, discover, DiscoveryError} from '../src/lib/discovery.mjs';
const item = (id, suffix, extra={}) => ({service_id:id, instance_id:`${id}-${suffix}`, endpoint:`http://10.0.0.${suffix}:8080/`, status:'healthy', lease_expires_at:'2099-01-01T00:00:00Z', ...extra});
function harness(id, instances, handle = () => new Response('{}')) {
  const calls=[];
  const fetcher=async (url,opts)=>{const u=new URL(url);calls.push([u,opts]);if(u.pathname.startsWith('/v1/services/'))return Response.json({service_id:id,instances});return handle(u,opts);};
  return {calls,fetcher};
}
test('uses returned URL, distributes across instances, forwards bearer only to service',async()=>{
 const id='service-a'; const h=harness(id,[item(id,1),item(id,2)]);
 const opts={headers:{Authorization:'Bearer test'}};
 const a=await invokeDiscovered(id,'/health',opts,h.fetcher),b=await invokeDiscovered(id,'/health',opts,h.fetcher);
 assert.notEqual(a.instanceId,b.instanceId); assert.equal(h.calls[1][0].hostname,'10.0.0.1');assert.equal(h.calls[3][0].hostname,'10.0.0.2');
 assert.equal(h.calls[0][1].headers,undefined);assert.equal(h.calls[1][1].headers.Authorization,'Bearer test');
});
test('filters stale instances and rejects unavailable service',async()=>{
 const id='service-b';const h=harness(id,[item(id,1,{lease_expires_at:'2000-01-01T00:00:00Z'})]);
 await assert.rejects(discover(id,h.fetcher),DiscoveryError);
});
test('GET retries a distinct instance, POST never retries',async()=>{
 const id='service-c';const h=harness(id,[item(id,1),item(id,2)],(u)=>{if(u.hostname==='10.0.0.1')throw Error('offline');return new Response('{}');});
 assert.equal((await invokeDiscovered(id,'/health',{method:'GET'},h.fetcher)).instanceId,id+'-2');
 const p='service-d';const hp=harness(p,[item(p,1),item(p,2)],()=>{throw Error('offline');});
 await assert.rejects(invokeDiscovered(p,'/action',{method:'POST'},hp.fetcher));assert.equal(hp.calls.length,2);
});
test('rejects credential URLs and untrusted response service ids',async()=>{
 const id='service-e';const h=harness(id,[item(id,1,{endpoint:'http://user:pass@10.0.0.1:8080/'}),item('different',2)]);
 await assert.rejects(discover(id,h.fetcher),DiscoveryError);
});
