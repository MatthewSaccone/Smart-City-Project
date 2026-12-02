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
  const source=d.catalog_source??provenance.source??d.facility_source??d.source;
  if(typeof source==='string')out.notices.push(`Source: ${source.replace(/_/g,' ')}.`);
  if(typeof source==='string'&&/simulated|synthetic/i.test(source))out.notices.push('Demonstration data — not actual city conditions.');
  if(typeof source==='string'&&source.includes('OpenStreetMap'))out.notices.push('Map data © OpenStreetMap contributors (ODbL).');
  if(d.source==='TomTom Routing API') {out.title=operation==='route-forecast'?'Estimated future journey':'Estimated journey';out.summary='Traffic-aware driving estimate from TomTom, not a guaranteed travel time.';out.metrics=[field('Driving distance',distance(d.distance_m)),field('Estimated travel time',duration(d.estimated_travel_seconds)),field('Estimated traffic delay',duration(d.estimated_delay_seconds)),field('Average journey speed',format(d.average_speed_kmh,' km/h'))];if(d.forecast_time)out.metrics.push(field('Planned departure',dateTime(d.forecast_time)));return out;}
  if(serviceId==='construction-incidents'&&operation==='municipal'){collection('Official road restrictions','No matching restrictions were returned by the city feed. This does not guarantee that every road is clear.',i=>card(text(i.name),[field('Restriction',text(i.restriction_type)),field('Distance',distance(i.distance_m)),field('Between',[i.from_road,i.to_road].filter(Boolean).join(' and ')||text(i.cross_street)),field('Last updated',dateTime(i.updated_at)),field('Expected end',dateTime(i.ends_at))],text(i.description)));out.notices.push('Contains information from the City of Toronto road restrictions feed. Coverage is not exhaustive.');return out;}
  if(serviceId==='construction-incidents'&&operation==='incident-detail'){out.title=human(d.incident_type);out.summary=text(d.description);out.metrics=[field('Status',human(d.status)),field('Reported',dateTime(d.submitted_at)),field('Last updated',dateTime(d.updated_at))];out.notices.push('Unverified community report.');return out;}
  if(serviceId==='construction-incidents'&&operation==='report'){out.title='Incident report submitted';out.summary='Your community report was accepted. It has not been independently verified.';out.metrics=[field('Type',human(d.incident_type)),field('Status',human(d.status)),field('Reported',dateTime(d.submitted_at))];return out;}
  if(serviceId==='parking-analytics'&&d.data_status==='mapped_locations'){collection('Nearby mapped parking','No mapped parking facilities were found. Try a larger search distance.',i=>card(text(i.name),[field('Address',text(i.address)),field('Distance',distance(i.distance_m)),field('Parking type',human(i.parking_type)),field('Mapped capacity',format(i.capacity,' spaces',0)),field('Payment',i.fee==='yes'?'Fee indicated':i.fee==='no'?'No fee indicated':'Not available'),field('Available spaces','Not measured')], 'Map listing only; verify access, fees and availability at the facility.'));out.notices.push('Live parking occupancy and current rates are not provided by this catalogue.');return out;}
  if(serviceId==='transit-analytics'&&operation==='stops'){collection('Nearby transit stops','No stops found. Try a larger search distance or another address.',i=>card(text(i.name),[field('Distance',distance(i.distance_m)),...(Array.isArray(i.modes)?[field('Transit type',i.modes.map(human).join(', '))]:[])]));return out;}
  if(serviceId==='transit-analytics'&&operation==='arrivals'&&d.stop_name){collection(`Upcoming times — ${d.stop_name}`,'No published departures in the next hour. Try another stop or check later.',i=>card(`Route ${text(i.route_name)}`,[field('Destination',text(i.destination)),field('Scheduled arrival',dateTime(i.arrival_at)),field('Scheduled departure',dateTime(i.departure_at))]));out.notices.push('Published schedule only — live arrival delays are not available.');return out;}

  if(dataMode==='synthetic-demo') out.notices.push('Synthetic demonstration data — not real traffic measurements.');
  if(serviceId==='weather-analytics'&&operation==='weather-forecast'){collection('Weather over the next 24 hours','No forecast intervals are available right now.',i=>card(dateTime(i.valid_from),[field('Conditions',human(i.condition_code)),field('Temperature',format(i.temperature_c,' °C')),field('Chance of precipitation',format(i.precipitation_probability_pct,'%')),field('Wind speed',format(num(i.wind_speed_m_s)?i.wind_speed_m_s*3.6:null,' km/h'))]));out.notices.push('Model-based forecast, not a guaranteed observation.');return out;}
  if(serviceId==='weather-analytics'&&operation==='air'){const a=obj(d.air_quality_index);out.title='Air quality';out.summary='Model-derived air quality estimate.';out.metrics=[field('Estimated AQHI',format(a.value)),field('Health risk category',human(a.category))];const names={pm2_5:'Fine particles (PM2.5)',pm10:'Particles (PM10)',o3:'Ozone',no2:'Nitrogen dioxide',so2:'Sulfur dioxide',co:'Carbon monoxide'};out.cards=rows(d.pollutants).map(i=>card(names[i.pollutant]||human(i.pollutant),[field('Concentration',format(i.concentration,i.unit==='ug_m3'?' µg/m³':` ${i.unit||''}`))]));out.notices.push('Use official local air-quality advisories for health decisions.');return out;}
  if(serviceId==='weather-analytics'&&typeof source==='string'&&/open[-_]meteo/i.test(source))out.notices.push('Open-Meteo model estimates, not direct weather station readings.');
  switch(serviceId) {
    case 'construction-incidents':
      collection('Reported incidents','No reported incidents found. Try increasing your search radius. Unreported incidents may still exist.', i=>card(human(i.incident_type),[field('Status',human(i.status)),field('Distance',distance(i.distance_from_center_m)),field('Reported',dateTime(i.submitted_at)),field('Last updated',dateTime(i.updated_at))],(i.description?`${i.description} · `:'')+(i.is_stale===true?'Older user report — not verified live information.':'User report — not verified live information.')));
      if(Array.isArray(d.items)) out.metrics=[field('Incidents found',num(p.total)?String(p.total):`${items.length} shown`)];
      break;
    case 'live-traffic':
      out.title='Route traffic';out.recognized='congestion_level' in d && 'estimated_travel_seconds' in d;
      out.summary=d.data_status==='no_data'?'No recent traffic observations for this route. Estimates are not based on live observations.':`Congestion: ${human(d.congestion_level)}`;
      out.metrics=d.data_status==='no_data'?[field('Straight-line distance',distance(d.distance_m)),field('Travel time','Not available'),field('Traffic delay','Not available')]:[field('Straight-line distance',distance(d.distance_m)),field('Estimated journey',duration(d.estimated_travel_seconds)),field('Estimated delay',duration(d.estimated_delay_seconds)),field('Average speed',format(d.average_speed_kmh,' km/h'))];
      if(num(d.segments_without_data)&&d.segments_without_data>0)out.notices.push(`${d.segments_without_data} route segments have no observations.`);
      out.cards=d.data_status==='no_data'?[]:rows(d.segments).map(i=>card(`Segment ${format(i.segment_number,'',0)}`,[field('Congestion',human(i.congestion_level)),field('Length',distance(i.length_m)),field('Estimated delay',duration(i.delay_seconds)),field('Observations',format(i.users_counted,'',0))]));break;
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
      else collection('Nearby fuel stations','No catalogued fuel stations found. Try a larger search radius.',i=>card(text(i.name),[field('Address',text(i.address)),field('Distance',distance(i.distance_m)),field('Fuel grades',Array.isArray(i.available_fuel_types)&&i.available_fuel_types.length?i.available_fuel_types.map(human).join(', '):'Not independently confirmed'),...(rows(i.prices).length?rows(i.prices).flatMap(quote):[field('Reported prices','No price reports available')])]));
      out.notices.push('Prices are unverified user reports, not live retail prices.');if(d.catalog_source==='synthetic_demo_catalogue_not_real_stations')out.notices.push('Demo station catalogue — these are not real stations.');break;
    default:out.recognized=false;
  }
  if(!out.recognized){out.title='Result received';out.summary='This response format is not recognized. Open technical details to inspect the original result.';out.empty='';out.metrics=[];out.cards=[];}
  return out;
}
