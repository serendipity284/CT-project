/** Chỉ đường đi bộ qua OSRM công cộng (không cần API key). */

export type RouteResult = {
  coordinates: [number, number][]; // [lng, lat]
  distanceM: number;
  durationSec: number;
};

export async function fetchWalkingRoute(
  fromLat: number,
  fromLng: number,
  toLat: number,
  toLng: number,
  signal?: AbortSignal,
): Promise<RouteResult | null> {
  const url =
    `https://routing.openstreetmap.de/routed-foot/route/v1/driving/` +
    `${fromLng},${fromLat};${toLng},${toLat}` +
    `?overview=full&geometries=geojson`;
  try {
    const res = await fetch(url, { signal });
    if (!res.ok) return null;
    const data = await res.json();
    const route = data?.routes?.[0];
    if (!route?.geometry?.coordinates?.length) return null;
    return {
      coordinates: route.geometry.coordinates as [number, number][],
      distanceM: route.distance,
      durationSec: Math.round(route.duration),
    };
  } catch {
    return null;
  }
}
