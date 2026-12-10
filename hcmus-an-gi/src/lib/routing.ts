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
    // Cộng đoạn "snap" 2 đầu (từ quán/cổng tới đường đi bộ gần nhất) và nối hình vẽ chạm tới điểm thật,
    // để khớp quãng đi bộ của danh sách quán (lib/walking.ts, backend services/walking.py).
    const snap = (data.waypoints ?? []).reduce((s: number, w: { distance?: number }) => s + (w.distance ?? 0), 0);
    const distanceM = Math.round(route.distance + snap);
    return {
      coordinates: [[fromLng, fromLat], ...(route.geometry.coordinates as [number, number][]), [toLng, toLat]],
      distanceM,
      durationSec: Math.round(distanceM / (80 / 60)),
    };
  } catch {
    return null;
  }
}
