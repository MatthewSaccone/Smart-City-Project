// TypeScript declarations for primary and supplemental search choices.
export const realSearches: Record<string, [string,string][]>;
type Location = {latitude:number;longitude:number;countryCode?:string};
export function additionalSearches(service:string, operation:string, place:Location, regional:boolean):string[];
export function priceStart(place:Location, regional:boolean):string;
export function priceFallback(operation:string, data:unknown, countryCode?:string):string|null;
export function lowestReports(items:unknown, provider:string):{fuel:string;currency:string;unit:string;count:number;price:number;name:string}[];
