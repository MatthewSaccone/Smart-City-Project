import {test} from 'node:test';
import assert from 'node:assert/strict';
import {flowConfig, selectCookies, csrfCookie, allowedSetCookie, allowedRequest, safeFlowRedirect, validPayload} from '../src/lib/auth-flow.mjs';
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
