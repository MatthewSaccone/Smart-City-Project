// Presentation only: never infer availability, price, or live status from missing fields.
const obj = v => v && typeof v === 'object' && !Array.isArray(v) ? v : {};
const rows = v => Array.isArray(v) ? v.map(obj) : [];
const num = v => typeof v === 'number' && Number.isFinite(v);
const text = v => typeof v === 'string' && v.trim() ? v : 'Not available';
const human = v => typeof v === 'string' && v.trim() ? v.replace(/_/g,' ').replace(/^./,c=>c.toUpperCase()) : 'Not available';
const format = (v, unit='', digits=1) => num(v) ? `${v.toLocaleString('en-CA',{maximumFractionDigits:digits})}${unit}` : 'Not available';
const distance = v => num(v) ? v >= 1000 ? format(v/1000,' km') : format(v,' m',0) : 'Not available';
const duration = v => num(v) ? format(v/60,' min') : 'Not available';
const price = v => (num(v) || (typeof v === 'string' && /^\d+(\.\d+)?$/.test(v))) ? `$${Number(v).toFixed(3)} CAD/L` : 'Not available';
const money = v => (num(v) || (typeof v === 'string' && /^\d+(\.\d+)?$/.test(v))) ? `$${Number(v).toFixed(2)} CAD` : 'Not available';
export function dateTime(v) { return typeof v === 'string' && Number.isFinite(Date.parse(v)) ? new Intl.DateTimeFormat('en-CA',{dateStyle:'medium',timeStyle:'short',timeZone:'America/Toronto'}).format(new Date(v))+' ET' : 'Not available'; }
const field = (label,value) => ({label,value});
const card = (title,fields,note) => ({title,fields,note});
const freshness = v => [v.is_stale === true ? 'Older data — may no longer be current.' : '', v.data_status ? `Data: ${human(v.data_status)}.` : '', v.is_live === false ? 'Not live data.' : ''].filter(Boolean).join(' ');
const quote = q => [field('Fuel',human(q.fuel_type)),field('Reported price',price(q.price_per_litre)),field('Reported at',dateTime(q.submitted_at)),field('Report status',q.is_stale === true ? 'Older, unverified report' : 'Unverified user report')];
export function presentResult(serviceId, operation, payload, dataMode='') {
  const d=obj(payload), p=obj(d.pagination), provenance=obj(d.provenance), items=rows(d.items);
  const out={title:'Service results', summary:'', empty:'', metrics:[], cards:[], notices:[], timestamp: dateTime(d.as_of ?? d.calculated_at ?? d.submitted_at), recognized:true};
  const collection=(title,empty,make)=>{
    out.title=title;
    if (!Array.isArray(d.items)) {out.recognized=false;return;}
    out.summary=`${items.length} ${items.length===1?'result':'results'} shown${num(p.total)?` of ${p.total}`:''}`;
    if (!items.length) out.empty=empty;
    out.cards=items.map(make);
    if(p.has_more===true) out.notices.push('More results exist; only the returned page is shown.');
  };
  const note=freshness({...d,...provenance}); if(note) out.notices.push(note);
  if(dataMode==='synthetic-demo') out.notices.push('Synthetic demonstration data — not real traffic measurements.');
  switch(serviceId) {
    case 'construction-incidents':
      collection('Reported incidents','No reported incidents found. Try increasing your search radius. Unreported incidents may still exist.', i=>card(human(i.incident_type),[field('Status',human(i.status)),field('Distance',distance(i.distance_from_center_m)),field('Reported',dateTime(i.submitted_at)),field('Last updated',dateTime(i.updated_at))],i.is_stale===true?'Older user report — not verified live information.':'User report — not verified live information.'));
      if(Array.isArray(d.items)) out.metrics=[field('Incidents found',num(p.total)?String(p.total):`${items.length} shown`)];
      break;
    case 'live-traffic':
      out.title='Route traffic';out.recognized='congestion_level' in d && 'estimated_travel_seconds' in d;
      out.summary=d.data_status==='no_data'?'No recent traffic observations for this route. Estimates are not based on live observations.':`Congestion: ${human(d.congestion_level)}`;
      out.metrics=[field('Distance',distance(d.distance_m)),field('Estimated journey',duration(d.estimated_travel_seconds)),field('Estimated delay',duration(d.estimated_delay_seconds)),field('Average speed',format(d.average_speed_kmh,' km/h'))];
      if(num(d.segments_without_data)&&d.segments_without_data>0)out.notices.push(`${d.segments_without_data} route segments have no observations.`);
      out.cards=rows(d.segments).map(i=>card(`Segment ${format(i.segment_number,'',0)}`,[field('Congestion',human(i.congestion_level)),field('Length',distance(i.length_m)),field('Estimated delay',duration(i.delay_seconds)),field('Observations',format(i.users_counted,'',0))]));break;
    case 'traffic-predictor':
      if(operation==='history') {collection('Historical traffic patterns','No historical observations matched this search.',i=>card(`${human(i.day_of_week)} · ${num(i.local_hour)?String(i.local_hour).padStart(2,'0')+':00':'Time unavailable'}`,[field('Congestion',human(i.congestion_level)),field('Average score',format(num(i.average_congestion_score)?i.average_congestion_score*100:null,'%')),field('Observations',format(i.observation_count,'',0))]));out.notices.push(`Historical data, not a live forecast. Time zone: ${text(d.timezone)}.`);}
      else {const x=obj(d.prediction);out.title='Traffic forecast';out.recognized='congestion_level' in x;out.summary='Estimated conditions — not a live measurement.';out.metrics=[field('Predicted congestion',human(x.congestion_level)),field('Congestion score',format(num(x.estimated_congestion_score)?x.estimated_congestion_score*100:null,'%')),field('Forecast time',dateTime(x.forecast_time))];}break;
    case 'parking-analytics':
      collection('Parking facilities','No parking facilities found in these search bounds. Try a larger search area.',i=>{const o=obj(i.occupancy),r=obj(i.pricing);return card(text(i.name),[field('Facility status',human(i.facility_status)),field('Availability',human(i.availability_status)),field('Estimated spaces available',format(o.estimated_available_spaces,'',0)),field('Total capacity',format(i.capacity,'',0)),field('Starting rate',r.starting_rate_amount==null?'Not available':`${money(r.starting_rate_amount)}${r.starting_rate_unit?' / '+r.starting_rate_unit:''}`)], [freshness(o),r.is_stale===true?'Pricing may be out of date.':''].filter(Boolean).join(' '));});break;
    case 'transit-analytics':
      collection('Upcoming arrivals','No arrivals returned for this stop. Check the stop ID or try again later.',i=>{const a=obj(i.arrival),b=obj(i.departure);return card(`Route ${text(i.route_id)}`,[field('Destination',text(i.destination)),field('Arrival',dateTime(a.display_at)),field('Arrival basis',human(a.basis)),field('Departure',dateTime(b.display_at)),field('Departure basis',human(b.basis))]);});break;
    case 'weather-analytics': {
      const w=obj(d.weather);out.title='Current weather';out.recognized='condition_code' in w;out.summary=human(w.condition_code);out.metrics=[field('Temperature',format(w.temperature_c,' °C')),field('Feels like',format(w.feels_like_c,' °C')),field('Humidity',format(w.relative_humidity_pct,'%')),field('Wind speed',format(num(w.wind_speed_m_s)?w.wind_speed_m_s*3.6:null,' km/h')),field('Precipitation',format(w.precipitation_rate_mm_h,' mm/h')),field('Visibility',distance(w.visibility_m))];break;}
    case 'gasoline-analytics':
      if(operation==='report'){out.title='Price report submitted';out.recognized='price_report_id' in d;out.summary='Your price report was accepted. It is an unverified user report.';out.metrics=quote(d);break;}
      if(operation==='compare'){const s=obj(d.summary);collection('Reported fuel price comparison','No eligible price reports found for this search.',i=>card(text(i.name),[field('Distance',distance(i.distance_m)),...quote(obj(i.quote))]));out.metrics=[field('Eligible stations',format(s.eligible_station_count,'',0)),field('Lowest reported price',price(s.min_price_per_litre)),field('Highest reported price',price(s.max_price_per_litre)),field('Average reported price',price(s.mean_price_per_litre))];if(s.comparison_status==='insufficient_data')out.notices.push('At least two eligible station prices are required for a comparison.');}
      else collection('Nearby fuel stations','No catalogued fuel stations found. Try a larger search radius.',i=>card(text(i.name),[field('Address',text(i.address)),field('Distance',distance(i.distance_m)),field('Station ID (for reports)',text(i.station_id)),...(rows(i.prices).length?rows(i.prices).flatMap(quote):[field('Reported prices','No price reports available')])]));
      out.notices.push('Prices are unverified user reports, not live retail prices.');if(d.catalog_source==='synthetic_demo_catalogue_not_real_stations')out.notices.push('Demo station catalogue — these are not real stations.');break;
    default:out.recognized=false;
  }
  if(!out.recognized){out.title='Result received';out.summary='This response format is not recognized. Open technical details to inspect the original result.';out.empty='';out.metrics=[];out.cards=[];}
  return out;
}
