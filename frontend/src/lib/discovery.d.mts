// TypeScript declarations for the shared JavaScript discovery consumer.
export class DiscoveryError extends Error {}
export function discover(serviceId: string, fetcher?: typeof fetch): Promise<Array<{instance_id: string; endpoint: string}>>;
export function invokeDiscovered(serviceId: string, path: string, options: RequestInit, fetcher?: typeof fetch): Promise<{response: Response; instanceId: string}>;
