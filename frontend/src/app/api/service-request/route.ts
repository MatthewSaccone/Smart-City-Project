// Validate requested operations and route business calls to a discovered healthy instance.
import { DiscoveryError, invokeDiscovered } from "@/lib/discovery.mjs";
import { accessToken, frontendUrl } from "@/lib/auth";

const routes = {
  "parking-analytics": {
    path: "/v1/parking/facilities",
    query: {
      south: "min_lat",
      west: "min_lon",
      north: "max_lat",
      east: "max_lon",
    },
  },
  "live-traffic": {
    path: "/v1/traffic/congestion/route",
    query: {
      start_latitude: "start_latitude",
      start_longitude: "start_longitude",
      destination_latitude: "end_latitude",
      destination_longitude: "end_longitude",
    },
  },
  "construction-incidents": {
    path: "/v1/incidents",
    query: {
      latitude: "latitude",
      longitude: "longitude",
      radius_m: "radius_m",
    },
  },
  "weather-analytics": {
    path: "/v1/weather/current",
    query: {
      latitude: "latitude",
      longitude: "longitude",
    },
  },
} as const;

export async function POST(request: Request) {
  if (request.headers.get("origin") !== new URL(frontendUrl).origin) return Response.json({ message: "Forbidden" }, { status: 403 });
  const token = await accessToken();
  if (!token) return Response.json({ message: "Sign in before making a request." }, { status: 401 });
  let form: FormData;

  try {
    form = await request.formData();
  } catch {
    return Response.json(
      { message: "Could not read the submitted form." },
      { status: 400 },
    );
  }

  const id = form.get("serviceId");
  const operation = form.get("operation");
  const real = process.env.CITY_DATA_MODE === "real";
  function nearby() {return new URLSearchParams({latitude:String(numberField("latitude")),longitude:String(numberField("longitude")),radius_m:String(numberField("radius_m"))});}
  function routeParams() {return new URLSearchParams({start_latitude:String(numberField("start_latitude")),start_longitude:String(numberField("start_longitude")),end_latitude:String(numberField("destination_latitude")),end_longitude:String(numberField("destination_longitude"))});}

  function numberField(name: string): number {
    const raw = form.get(name);
    if (
      typeof raw !== "string" ||
      !raw.trim() ||
      !Number.isFinite(Number(raw))
    ) {
      throw new Error(`Enter a valid number for ${name}.`);
    }
    return Number(raw);
  }

  let path: string;
  let options: RequestInit = {
    method: "GET",
    cache: "no-store",
    redirect: "error",
  };

  try {
    if (id === "live-traffic" && real) {
      path = `/v1/traffic/provider-route?${routeParams()}`;
    } else if (id === "traffic-predictor" && operation === "route-forecast" && real) {
      const time = form.get("forecast_time_utc");
      const forecast = typeof time === "string" ? Date.parse(time) : NaN;
      if (!Number.isFinite(forecast) || forecast <= Date.now() || forecast > Date.now()+7*86400000) throw new Error("Choose a future departure within seven days.");
      const params = routeParams(); params.set("depart_at", new Date(forecast).toISOString());
      path = `/v1/traffic/provider-forecast?${params}`;
    } else if (id === "construction-incidents" && operation === "provider-incidents" && real) {
      path = `/v1/incidents/provider/current?${nearby()}`;
    } else if (id === "construction-incidents" && operation === "municipal" && real) {
      path = `/v1/incidents/municipal/restrictions?${nearby()}`;
    } else if (id === "construction-incidents" && operation === "incident-detail") {
      const incident=form.get("incident_id");if(typeof incident!=="string"||!/^[a-fA-F0-9-]{36}$/.test(incident))throw new Error("Choose a community incident report first.");
      path=`/v1/incidents/${encodeURIComponent(incident)}`;
    } else if (id === "construction-incidents" && operation === "report") {
      const kind = form.get("incident_type"), description = form.get("description"), key=form.get("idempotency_key");
      if (typeof kind !== "string" || !["construction","accident","other_traffic"].includes(kind) || typeof description !== "string" || description.trim().length<10 || description.length>2000 || typeof key !== "string" || !/^[A-Za-z0-9_-]{8,128}$/.test(key)) throw new Error("Choose an incident type and enter a description of 10–2000 characters.");
      path="/v1/incidents"; options={...options,method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":key},body:JSON.stringify({incident_type:kind,description:description.trim(),location:{latitude:numberField("latitude"),longitude:numberField("longitude")}})};
    } else if (id === "weather-analytics" && (operation === "weather-forecast" || operation === "air")) {
      const params = new URLSearchParams({latitude:String(numberField("latitude")),longitude:String(numberField("longitude"))});
      if (operation === "weather-forecast") {const now=Date.now();params.set("start_at",new Date(now).toISOString());params.set("end_at",new Date(now+24*3600000).toISOString());params.set("limit","25");}
      path = `/v1/${operation === "air" ? "environment/air-quality" : "weather/forecast"}?${params}`;
    } else if (id === "parking-analytics" && operation === "live-occupancy" && real) {
      path = `/v1/parking/provider/occupancy?${nearby()}`;
    } else if (id === "parking-analytics" && real) {
      path = `/v1/parking/${operation === "local-parking" ? "mapped-facilities" : "provider/nearby"}?${nearby()}`;
    } else if (id === "transit-analytics" && operation === "stops") {
      path = `/v1/transit/${real?"published/":""}stops?${nearby()}`;
    } else if (id === "transit-analytics") {
      const stop = form.get("stop_id");
      if (typeof stop !== "string" || !stop.trim() || stop.trim().length > 128) {
        throw new Error("Enter a valid stop ID.");
      }
      path = `/v1/transit/${real?"published/":""}stops/${encodeURIComponent(stop.trim())}/arrivals`;
    } else if (id === "traffic-predictor" && form.get("operation") === "history") {
      const params = new URLSearchParams({
        latitude: String(numberField("latitude")),
        longitude: String(numberField("longitude")),
        radius_m: String(numberField("radius_m")),
        timezone: "America/Toronto",
      });
      path = `/v1/traffic/history/patterns?${params}`;
    } else if (id === "traffic-predictor") {
      const time = form.get("forecast_time_utc");
      const forecast = typeof time === "string" ? Date.parse(time) : NaN;
      const now = Date.now();

      if (
        !Number.isFinite(forecast) ||
        forecast <= now ||
        forecast > now + 7 * 24 * 60 * 60 * 1000
      ) {
        throw new Error("Choose a future forecast time within the next seven days.");
      }

      path = "/v1/traffic/predictions";
      options = {
        ...options,
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          location: {
            latitude: numberField("latitude"),
            longitude: numberField("longitude"),
          },
          forecast_time: new Date(forecast).toISOString(),
        }),
      };
    } else if (
      id === "parking-analytics" ||
      id === "live-traffic" ||
      id === "construction-incidents" ||
      id === "weather-analytics"
    ) {
      const route = routes[id];
      const params = new URLSearchParams();

      for (const [field, parameter] of Object.entries(route.query)) {
        params.set(parameter, String(numberField(field)));
      }
      path = `${route.path}?${params}`;
    } else if (id === "gasoline-analytics" && operation === "provider-prices" && real) {
      path = `/v1/gas-stations/provider/prices?${nearby()}`;
    } else if (id === "gasoline-analytics" && operation === "oil-country" && real) {
      const country = form.get("oil_country");
      if (typeof country !== "string" || !/^[A-Za-z]{2}$/.test(country)) throw new Error("Choose a two-letter country code.");
      path = `/v1/gas-prices/oilapi/country?${new URLSearchParams({country})}`;
    } else if (id === "gasoline-analytics" && operation === "oil-stations" && real) {
      path = `/v1/gas-prices/oilapi/stations?${nearby()}`;
    } else if (id === "gasoline-analytics" && operation === "provider-search" && real) {
      path = `/v1/gas-stations/provider/nearby?${nearby()}`;
    } else if (id === "gasoline-analytics" && form.get("operation") === "report") {
      const station = form.get("station_id");
      const fuel = form.get("fuel_type");
      const key = form.get("idempotency_key");
      if (typeof station !== "string" || !/^[A-Za-z0-9_-]{1,128}$/.test(station)
          || typeof key !== "string" || !/^[A-Za-z0-9_-]{8,128}$/.test(key)) {
        throw new Error("Enter a valid station ID and report request key.");
      }
      path = `/v1/gas-stations/${encodeURIComponent(station)}/price-reports`;
      options = {...options, method: "POST", headers: {"Content-Type":"application/json","Idempotency-Key":key},
        body: JSON.stringify({fuel_type:fuel, price_per_litre:numberField("price_per_litre"),currency:"CAD"})};
    } else if (id === "gasoline-analytics") {
      const params = new URLSearchParams({
        latitude: String(numberField("latitude")),
        longitude: String(numberField("longitude")),
        radius_m: String(numberField("radius_m")),
      });
      const fuel = form.get("fuel_type");
      if (typeof fuel === "string" && fuel.trim()) params.set("fuel_type", fuel.trim());
      const comparing = form.get("operation") === "compare";
      if (comparing && !params.has("fuel_type")) throw new Error("Fuel type is required for comparison.");
      path = `${comparing ? "/v1/gas-prices/comparisons" : "/v1/gas-stations"}?${params}`;
    } else {
      return Response.json(
        { message: "This service is not connected yet." },
        { status: 400 },
      );
    }
  } catch (error) {
    return Response.json(
      {
        message: error instanceof Error ? error.message : "Check the form inputs.",
      },
      { status: 400 },
    );
  }

  try {
    const upstreamHeaders = new Headers(options.headers);
    upstreamHeaders.set("Authorization", `Bearer ${token}`);
    const {response, instanceId} = await invokeDiscovered(String(id), path, {
      ...options, headers: upstreamHeaders,
    });

    const data = await response.json().catch(() => null);

    if (!response.ok) {
      if (response.status===401) return Response.json({message:"Your session is not accepted by this service. Sign in again and retry."},{status:401});
      if (response.status===403) return Response.json({message:"Your account does not have permission for this action."},{status:403});
      const detail = data?.error?.message ?? data?.detail;
      return Response.json(
        {
          message:
            typeof detail === "string"
              ? detail
              : "The service could not complete the request. Check your selections and try again.",
        },
        { status: response.status },
      );
    }

    if (data === null) {
      return Response.json(
        { message: "The service did not return a JSON result." },
        { status: 502 },
      );
    }

    return Response.json(data, {status: response.status, headers: {
      "X-Service-Instance": instanceId,
      ...(response.headers.get("X-Data-Mode") ? {"X-Data-Mode": response.headers.get("X-Data-Mode")!} : {}),
    }});
  } catch (error) {
    if (error instanceof DiscoveryError) return Response.json({message: "This service is temporarily unavailable or still needs its data source configured. Please try again later."}, {status:503});
    return Response.json(
      { message: "This service is taking too long to respond. Please try again shortly." },
      { status: 502 },
    );
  }
}