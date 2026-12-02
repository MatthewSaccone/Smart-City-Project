// Primary searches in real-data mode. Provider selection is an implementation detail.
export const realSearches = {
  'live-traffic': [['route', 'Check traffic']],
  'traffic-predictor': [['route-forecast', 'Plan a future drive']],
  'construction-incidents': [['provider-incidents', 'Find road incidents']],
  'parking-analytics': [['parking', 'Find nearby parking']],
  'weather-analytics': [['current', 'Current conditions'], ['weather-forecast', '24-hour forecast']],
  'transit-analytics': [['stops', 'Find nearby stops']],
  'gasoline-analytics': [['provider-search', 'Find nearby fuel stations'], ['oil-stations', 'Compare local fuel prices']],
};
export function additionalSearches(service, operation, place, regional) {
  if (service === 'weather-analytics' && operation === 'current') return ['air'];
  if (service === 'construction-incidents' && operation === 'provider-incidents') {
    const {latitude:lat, longitude:lon} = place;
    return ['community', ...(lat >= 43.55 && lat <= 43.86 && lon >= -79.65 && lon <= -79.10 ? ['municipal'] : [])];
  }
  if (regional && service === 'parking-analytics' && operation === 'parking') {
    const {latitude:lat, longitude:lon} = place;
    if (lat >= 48.25 && lat <= 48.90 && lon >= 7.30 && lon <= 8.10) return ['live-occupancy'];
  }
  return [];
}
export function priceStart(place, regional) {
  return regional && typeof place.countryCode === 'string' && place.countryCode.toUpperCase() === 'FR' ? 'provider-prices' : 'oil-stations';
}
export function priceFallback(operation, data, countryCode) {
  // Only fallback on a successful empty result, never on a quota or auth error.
  if (!Array.isArray(data?.items) || data.items.length) return null;
  if (operation === 'provider-prices') return 'oil-stations';
  if (operation === 'oil-stations' && typeof countryCode === 'string' && /^[a-z]{2}$/i.test(countryCode)) return 'oil-country';
  return null;
}
// Compare like with like; never compare across grades, currencies or units.
export function lowestReports(items, provider) {
  const groups = new Map();
  for (const item of Array.isArray(items) ? items : []) {
    if (!item || typeof item !== 'object') continue;
    const seen = new Set();
    for (const q of Array.isArray(item.prices) ? item.prices : []) {
      if (!q || q.stale === true || q.is_stale === true) continue;
      const fuel = provider === 'provider-prices' ? q.fuel_type : q.fuel;
      const price = provider === 'provider-prices' ? q.price_per_litre : q.price;
      const currency = q.currency;
      const unit = provider === 'provider-prices' ? 'L' : q.unit;
      if (typeof fuel !== 'string' || !fuel.trim() || typeof price !== 'number' || !Number.isFinite(price) || price <= 0 || typeof currency !== 'string' || !/^[A-Z]{3}$/.test(currency) || typeof unit !== 'string' || !unit.trim()) continue;
      const key = JSON.stringify([fuel,currency,unit]);
      const entry = groups.get(key) || {fuel,currency,unit,count:0,price:Infinity,name:''};
      if (!seen.has(key)) {entry.count++;seen.add(key);}
      if (price < entry.price) {entry.price=price;entry.name=typeof item.name==='string'?item.name:'Unnamed station';}
      groups.set(key,entry);
    }
  }
  return [...groups.values()].filter(g=>g.count>=2);
}
