import {test} from 'node:test';
import assert from 'node:assert/strict';
import {flowConfig, selectCookies, csrfCookie, allowedSetCookie, providerSetCookie, allowedRequest, safeFlowRedirect, validPayload} from '../src/lib/auth-flow.mjs';
const auth='http://localhost:8088', app='http://localhost:3000', internal='http://authentik-server:9000';
test('only two configured flows; custom executor restricted to shared loopback host',()=>{
 assert.equal(flowConfig('login',auth,app,{}).path,'/api/v3/flows/executor/default-authentication-flow/');
 assert.equal(flowConfig('signup',auth,app,{}).fallback,auth+'/if/flow/default-enrollment-flow/');
 assert.equal(flowConfig('signup',auth,app,{AUTHENTIK_ENROLLMENT_FLOW:'city-register'}).path,'/api/v3/flows/executor/city-register/');
 assert.equal(flowConfig('admin',auth,app,{}),null);
 assert.equal(flowConfig('login',auth,app,{AUTHENTIK_LOGIN_FLOW:'../admin'}),null);
 assert.equal(flowConfig('login',auth,app,{}).supported,true);
 assert.equal(flowConfig('login',auth,'http://127.0.0.1:3000',{}).supported,false);
 assert.equal(flowConfig('login','https://city.example:8088','https://city.example',{}).supported,false);
});
test('forwards only provider cookies, never application access/refresh tokens',()=>{
 const cookies='sc_access=secret; authentik_session=session; authentik_csrf=csrf; sc_refresh=secret';
 assert.equal(selectCookies(cookies),'authentik_session=session; authentik_csrf=csrf');
 assert.equal(csrfCookie(cookies),'csrf');
 assert.equal(allowedSetCookie('sc_access=bad; Path=/'),false);
 assert.equal(allowedSetCookie('authentik_session=rotated; HttpOnly; Path=/'),true);
});
test('requires custom header and exact POST origin',()=>{
 const req=(headers,method='POST')=>new Request(app+'/api/auth/flow?mode=login',{method,headers});
 assert.equal(allowedRequest(req({'Origin':app,'X-Smart-City-Flow':'1'}),app),true);
 assert.equal(allowedRequest(req({'Origin':auth,'X-Smart-City-Flow':'1'}),app),false);
 assert.equal(allowedRequest(req({'Origin':app}),app),false);
 assert.equal(allowedRequest(req({'X-Smart-City-Flow':'1'}),app),false);
 assert.equal(allowedRequest(req({'X-Smart-City-Flow':'1'},'GET'),app),true);
});
test('only follows exact provider executor redirects',()=>{
 const path=flowConfig('login',auth,app,{}).path;
 assert.equal(safeFlowRedirect(path,path,auth,internal),true);
 assert.equal(safeFlowRedirect(internal+path+'?query=',path,auth,internal),true);
 assert.equal(safeFlowRedirect('https://other.example'+path,path,auth,internal),false);
 assert.equal(safeFlowRedirect('/api/v3/core/users/',path,auth,internal),false);
 assert.equal(safeFlowRedirect(path+'?query=next%3Devil',path,auth,internal),false);
});
test('only ordinary stage response fields; no roles, groups or arbitrary flow stages',()=>{
 assert.equal(validPayload({component:'ak-stage-identification',uid_field:'test'}),true);
 assert.equal(validPayload({component:'ak-stage-password',password:'example'}),true);
 assert.equal(validPayload({component:'ak-stage-prompt',username:'test',email:'example@example.com',password:'example',password_repeat:'example'}),true);
 assert.equal(validPayload({component:'ak-stage-prompt',username:'test',is_superuser:'true'}),false);
 assert.equal(validPayload({component:'ak-stage-prompt',groups:['sc-admins']}),false);
 assert.equal(validPayload({component:'ak-stage-user-write'}),false);
 assert.equal(validPayload({component:'ak-stage-password',password:'a'.repeat(4097)}),false);
 assert.equal(validPayload({component:'ak-stage-password',username:'test'}),false);
});

const cloud = 'https://smart-city.example';
const cloudEnv = { AUTHENTIK_EMBEDDED_HTTPS: '1', AUTHENTIK_INTERNAL_URL: cloud };
test('cloud executor requires explicit opt-in and exact trusted HTTPS origin',()=>{
 assert.equal(flowConfig('login',cloud,cloud,cloudEnv).supported,true);
 assert.equal(flowConfig('signup',cloud,cloud,cloudEnv).supported,true);
 assert.equal(flowConfig('login',cloud,cloud,{}).supported,false);
 assert.equal(flowConfig('login',cloud,'https://other.example',cloudEnv).supported,false);
 assert.equal(flowConfig('login',cloud,cloud+':8443',cloudEnv).supported,false);
 assert.equal(flowConfig('login','http://smart-city.example','http://smart-city.example',cloudEnv).supported,false);
 assert.equal(flowConfig('login',cloud,cloud,{...cloudEnv,AUTHENTIK_INTERNAL_URL:'http://authentik-server:9000'}).supported,false);
 assert.equal(flowConfig('login',cloud+'/other',cloud,cloudEnv).supported,false);
 assert.equal(flowConfig('login',cloud+'/?x=1',cloud,cloudEnv).supported,false);
});
test('cloud executor cookies are host-only secure and application tokens rejected',()=>{
 assert.equal(providerSetCookie('sc_access=bad; Path=/',true),null);
 assert.equal(providerSetCookie('authentik_session=abc; Domain=.example; Path=/other; Max-Age=30; SameSite=Lax',true),'authentik_session=abc; Max-Age=30; SameSite=Lax; HttpOnly; Path=/; Secure');
 assert.equal(providerSetCookie('authentik_csrf=abc; Path=/; Secure',true),'authentik_csrf=abc; Path=/; Secure');
 assert.equal(providerSetCookie('authentik_session=abc; Max-Age=0',true),'authentik_session=abc; Max-Age=0; HttpOnly; Path=/; Secure');
 assert.equal(providerSetCookie('authentik_session=abc; Path=/',false),'authentik_session=abc; Path=/');
});
test('cloud executor refuses cross-origin or cross-site posts',()=>{
 const req=(origin,site)=>new Request(cloud+'/api/auth/flow?mode=login',{method:'POST',headers:{Origin:origin,'X-Smart-City-Flow':'1','Sec-Fetch-Site':site}});
 assert.equal(allowedRequest(req(cloud,'same-origin'),cloud),true);
 assert.equal(allowedRequest(req('https://auth.example','same-site'),cloud),false);
 assert.equal(allowedRequest(req(cloud,'cross-site'),cloud),false);
});
