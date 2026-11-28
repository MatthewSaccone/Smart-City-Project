export async function GET() {
  try {
    const response = await fetch(`${process.env.REGISTRY_API_URL || "http://localhost:8090"}/v1/services`, {cache:"no-store",redirect:"error",signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!Array.isArray(data.services)) throw new Error();
    const services: Record<string, number> = {};
    for (const item of data.services) if (typeof item.service_id === "string" && Number.isFinite(item.healthy_instance_count)) services[item.service_id] = Math.max(0,item.healthy_instance_count);
    return Response.json({services}, {headers:{"Cache-Control":"no-store"}});
  } catch { return Response.json({message:"Service availability is temporarily unknown."}, {status:503}); }
}
