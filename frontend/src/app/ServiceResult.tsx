// Render normalized service results; preserve source, timestamp and unavailable-value distinctions.
import { presentResult, type ResultField } from "../lib/service-results.mjs";

function Fields({ fields }: {fields: ResultField[]}) {
  return <dl className="grid grid-cols-2 gap-2">{fields.map((f,i)=><div key={i} className="min-w-0 rounded-md bg-slate-50 p-2"><dt className="text-xs text-slate-600">{f.label}</dt><dd className="mt-1 break-words text-sm font-semibold text-slate-900">{f.value}</dd></div>)}</dl>;
}
export default function ServiceResult({serviceId,operation,data,instance,dataMode,onChoose}:{serviceId:string;operation:string;data:unknown;instance:string;dataMode:string;onChoose?:(row:Record<string,unknown>)=>void}) {
  const r=presentResult(serviceId,operation,data,dataMode);
  const items=data&&typeof data==="object"&&"items" in data&&Array.isArray(data.items)?data.items:[];
  return <section aria-label="Service result" aria-live="polite" className="min-w-0 grid gap-3 border-t border-slate-200 pt-4">
    <div><p className="text-xs font-semibold tracking-wider text-teal-700">SEARCH RESULTS</p><h2 className="mt-1 text-lg font-semibold text-slate-900">{r.title}</h2>{r.summary&&<p className="mt-1 text-sm text-slate-600">{r.summary}</p>}</div>
    {r.empty&&<div className="rounded-lg border border-teal-200 bg-teal-50 p-3 text-sm text-teal-950">{r.empty}</div>}
    {r.metrics.length>0&&<Fields fields={r.metrics}/>}
    {r.notices.length>0&&<div className="rounded-md border border-slate-200 bg-white p-3 text-xs text-slate-600">{r.notices.map((n,i)=><p key={i} className={i?'mt-1':''}>{n}</p>)}</div>}
    {r.cards.map((c,i)=><article key={i} className="min-w-0 rounded-lg border border-slate-200 bg-white p-3"><h3 className="mb-2 break-words text-sm font-semibold text-teal-800">{c.title}</h3><Fields fields={c.fields}/>{c.note&&<p className="mt-2 text-xs text-slate-600">{c.note}</p>}{onChoose&&items[i]&&<button type="button" className="mt-3 rounded-md border border-teal-700 px-3 py-2 text-sm font-semibold text-teal-700" onClick={()=>onChoose(items[i])}>{serviceId==="transit-analytics"?"See upcoming times":serviceId==="construction-incidents"?"View report":"Report a price"}</button>}</article>)}
    {r.timestamp!=='Not available'&&<p className="text-xs text-slate-600">Result as of {r.timestamp}</p>}
    <details className="rounded-md border border-slate-200 p-3 text-xs text-slate-600"><summary className="cursor-pointer font-semibold text-teal-700">Technical details</summary>{instance&&<p className="mt-2 break-all">Served by instance: {instance}</p>}{dataMode&&<p className="mt-2">Data mode: {dataMode}</p>}<pre className="mt-2 max-h-72 overflow-auto rounded-md bg-slate-100 p-2 text-xs">{JSON.stringify(data,null,2)}</pre></details>
  </section>;
}
