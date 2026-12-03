// TypeScript declarations for normalized service result presentation.
export type ResultField = {label:string;value:string};
export type ResultCard = {title:string;fields:ResultField[];note?:string};
export type PresentedResult = {title:string;summary:string;empty:string;metrics:ResultField[];cards:ResultCard[];notices:string[];timestamp:string;recognized:boolean};
export function presentResult(serviceId:string,operation:string,payload:unknown,dataMode?:string):PresentedResult;
export function dateTime(value:unknown):string;
