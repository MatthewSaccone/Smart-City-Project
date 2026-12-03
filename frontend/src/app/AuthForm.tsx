// Render supported identity challenges locally; defer unsupported authentication stages to the trusted provider.
'use client';
import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';

type Field = { field_key: string; label: string; type: string; required?: boolean };
type Challenge = { component: string; password_fields?: boolean; fields?: Field[]; device_challenges?: {device_class?:string}[]; response_errors?: Record<string, {string?: string}[]>; fallback?: string; message?: string };
const promptKeys = new Set(['username','email','name','first_name','last_name','password','password_repeat']);
const promptTypes = new Set(['text','username','email','password','password_viewable']);
function fieldsFor(c: Challenge): Field[] | null {
  if (c.component === 'ak-stage-identification') return [{field_key:'uid_field',label:'Username or email',type:'text',required:true}, ...(c.password_fields ? [{field_key:'password',label:'Password',type:'password',required:true}] : [])];
  if (c.component === 'ak-stage-password') return [{field_key:'password',label:'Password',type:'password',required:true}];
  if (c.component === 'ak-stage-prompt' && c.fields?.length && c.fields.every(f => promptKeys.has(f.field_key) && promptTypes.has(f.type))) return c.fields;
  // Only implement ordinary TOTP. All other MFA, passkeys and consent remain provider-owned.
  if (c.component === 'ak-stage-authenticator-validate' && c.device_challenges?.some(d => d.device_class === 'totp')) return [{field_key:'code',label:'Authenticator code',type:'text',required:true}];
  return null;
}
export default function AuthForm({ mode }: { mode: 'login'|'signup' }) {
  const signup = mode === 'signup';
  const [challenge,setChallenge] = useState<Challenge|null>(null);
  const [busy,setBusy] = useState(true);
  const [error,setError] = useState('');
  const [revision,setRevision] = useState(0);
  const running = useRef(false);
  const endpoint = `/api/auth/flow?mode=${mode}`;
  useEffect(() => {
    const controller = new AbortController();
    if (new URLSearchParams(window.location.search).has("error")) {
      setError("Authorization could not be completed. Check your Smart City group membership and try again.");
      setBusy(false);
      return;
    }
    async function start() {
      if (running.current) return;
      running.current = true;
      try { await advance(); } finally { running.current = false; }
    }
    async function advance() {
      try {
        let result: Challenge;
        for (let i=0;i<5;i++) {
          const res=await fetch(endpoint,{headers:{'X-Smart-City-Flow':'1'},cache:'no-store',signal:controller.signal});
          result=await res.json(); if(!res.ok) throw new Error(result.message || 'Could not start authentication.');
          if(result.component === 'sc-next') continue;
          if(result.component === 'sc-complete') { window.location.assign('/api/auth/login'); return; }
          setChallenge(result); return;
        }
        throw new Error('Too many authentication steps. Please try again.');
      } catch(e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Could not start authentication.'); }
      finally { if (!controller.signal.aborted) setBusy(false); }
    }
    // Avoid two GETs in React Strict Mode: defer until the effect survives cleanup.
    const timer = window.setTimeout(()=>{void start();},0);
    return ()=>{window.clearTimeout(timer); controller.abort();};
  },[endpoint]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if(!challenge || busy || running.current) return;
    running.current=true; setBusy(true); setError('');
    const form=event.currentTarget;
    const values=Object.fromEntries(new FormData(form));
    form.reset();
    try {
      let body: string|undefined=JSON.stringify({...values,component:challenge.component});
      for(let i=0;i<5;i++) {
        const res=await fetch(endpoint,{method:body?'POST':'GET',headers:{'X-Smart-City-Flow':'1',...(body?{'Content-Type':'application/json'}:{})},body,cache:'no-store'});
        const result:Challenge=await res.json(); body=undefined;
        if(!res.ok) throw new Error(result.message||'Authentication failed.');
        if(result.component==='sc-next') continue;
        if(result.component==='sc-complete'){window.location.assign('/api/auth/login');return;}
        setChallenge(result);setRevision(v=>v+1);return;
      }
      throw new Error('Too many authentication steps. Please try again.');
    }catch(e){setError(e instanceof Error?e.message:'Authentication failed.');}
    finally{running.current=false;setBusy(false);}
  }
  const fields=challenge?fieldsFor(challenge):null;
  const validation=challenge?.response_errors && Object.keys(challenge.response_errors).length > 0;
  return <main className="sc-auth-page"><header className="sc-auth-header"><Link className="city-brand" href="/">Smart City<span>London, Ontario</span></Link><Link href="/">Back to dashboard</Link></header>
    <div className="sc-auth-layout"><section className="sc-auth-intro"><p>SMART CITY SERVICES</p><h1>Your city, connected.</h1><p>Discover local services, plan your journey and stay informed.</p></section>
    <section className="sc-auth-card"><p className="sc-auth-eyebrow">YOUR ACCOUNT</p><h2>{signup?'Create your account':'Welcome back'}</h2><p>{signup?'Register to use Smart City services.':'Sign in to access Smart City services.'}</p>
    {busy&&!challenge&&<p role="status">Connecting securely…</p>}
    {error&&<p role="alert" className="sc-auth-error">{error}</p>}
    {validation&&<p role="alert" className="sc-auth-error">{challenge?.component==='ak-stage-password'?'Your password was not accepted. Try again.':'Some information was not accepted. Check the fields and try again.'}</p>}
    {fields&&<form key={revision} onSubmit={submit} autoComplete="on">{fields.map(f=>{const isPassword=f.type.startsWith('password');return <label key={f.field_key}>{f.label}<input name={f.field_key} type={isPassword?'password':f.type==='email'?'email':'text'} required={f.required!==false} maxLength={4096} autoComplete={isPassword?(signup?'new-password':'current-password'):f.field_key==='code'?'one-time-code':f.field_key==='uid_field'||f.field_key==='username'?'username':f.field_key==='email'?'email':f.field_key==='name'?'name':'off'} disabled={busy}/>{challenge?.response_errors?.[f.field_key]?.length?<small className="sc-auth-field-error">Check this field.</small>:null}</label>;})}<button type="submit" disabled={busy}>{busy?'Please wait…':challenge?.component==='ak-stage-identification'&&!challenge.password_fields?'Continue':signup?'Continue registration':'Sign in'}</button></form>}
    {challenge&&!fields&&<p role="status" className="sc-auth-error">{challenge.message||'This step requires the identity provider.'}</p>}
    {(challenge?.fallback||!signup)&&<a className="sc-auth-fallback" href={challenge?.fallback||'/api/auth/login'}>{fields?'Use another secure sign-in method':'Continue with Authentik'}</a>}
    {error&&!challenge&&<button className="sc-auth-retry" onClick={()=>window.location.assign(signup?"/sign-up":"/sign-in")}>Try again</button>}
    <div className="sc-auth-switch">{signup?<>Already have an account? <Link href="/sign-in">Sign in</Link></>:<>New to Smart City? <Link href="/sign-up">Create an account</Link></>}</div>
    <p className="sc-auth-foot">Authentication is managed securely by Authentik.</p></section></div></main>;
}
