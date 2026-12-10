/** Quãng ĐI BỘ thật tới quán (không phải đường chim bay).
 *  - Có backend: POST /distances (backend cache theo cổng trường trong MySQL).
 *  - Offline: gọi thẳng OSRM table (profile foot, FOSSGIS) — 1 request cho cả danh sách.
 *  Gốc = cổng GẦN NHẤT của cơ sở (khi chưa có GPS) hoặc vị trí GPS người dùng.
 *  OSRM lỗi -> trả đường chim bay và đánh dấu kind = "straight". */
import { apiEnabled, req } from "./api";
import { CAMPUS_GATES, haversine, type CampusId, type Gate } from "./campuses";
import type { Origin } from "./geo";

export type WalkInfo = {
  meters: number;
  seconds: number;
  kind: "walking" | "straight";
  /** Cổng trường xuất phát (null khi tính từ GPS) */
  gateId: string | null;
};

type Pt = { id: number; lat: number; lng: number };

const OSRM_FOOT = "https://routing.openstreetmap.de/routed-foot";
const WALK_M_PER_SEC = 80 / 60;
const CHUNK = 80;

function straight(origins: { lat: number; lng: number; id?: string | null }[], places: Pt[]) {
  const out = new Map<number, WalkInfo>();
  for (const p of places) {
    let best = Infinity;
    let gate: string | null = null;
    for (const o of origins) {
      const d = haversine(o.lat, o.lng, p.lat, p.lng);
      if (d < best) { best = d; gate = o.id ?? null; }
    }
    out.set(p.id, { meters: Math.round(best), seconds: Math.round(best / WALK_M_PER_SEC), kind: "straight", gateId: gate });
  }
  return out;
}

async function osrmTable(origins: { lat: number; lng: number; id?: string | null }[], places: Pt[], signal?: AbortSignal) {
  const out = new Map<number, WalkInfo>();
  for (let start = 0; start < places.length; start += CHUNK) {
    const part = places.slice(start, start + CHUNK);
    const coords = [...origins, ...part].map((p) => `${p.lng.toFixed(6)},${p.lat.toFixed(6)}`).join(";");
    const src = origins.map((_, i) => i).join(";");
    const dst = part.map((_, j) => origins.length + j).join(";");
    const res = await fetch(
      `${OSRM_FOOT}/table/v1/driving/${coords}?sources=${src}&destinations=${dst}&annotations=distance`,
      { signal },
    );
    if (!res.ok) throw new Error(`OSRM ${res.status}`);
    const data = await res.json();
    if (data.code !== "Ok") throw new Error(`OSRM ${data.code}`);
    const sSnap: number[] = data.sources.map((w: { distance?: number }) => w.distance ?? 0);
    const dSnap: number[] = data.destinations.map((w: { distance?: number }) => w.distance ?? 0);
    part.forEach((p, j) => {
      let best = Infinity;
      let gate: string | null = null;
      origins.forEach((o, i) => {
        const v = data.distances[i][j];
        if (v == null) return;
        const total = v + sSnap[i] + dSnap[j];
        if (total < best) { best = total; gate = o.id ?? null; }
      });
      if (Number.isFinite(best)) {
        out.set(p.id, { meters: Math.round(best), seconds: Math.round(best / WALK_M_PER_SEC), kind: "walking", gateId: gate });
      }
    });
  }
  // quán nằm ngoài mạng đường -> chim bay, đánh dấu rõ
  const missing = places.filter((p) => !out.has(p.id));
  for (const [id, v] of straight(origins, missing)) out.set(id, v);
  return out;
}

type ApiItem = { place_id: number; meters: number; seconds: number; kind: "walking" | "straight"; gate: Gate | null };

export async function fetchWalkDistances(
  campus: CampusId,
  origin: Origin,
  places: Pt[],
  signal?: AbortSignal,
): Promise<Map<number, WalkInfo>> {
  if (!places.length) return new Map();
  const gps = origin.source === "gps";
  const origins = gps ? [{ lat: origin.lat, lng: origin.lng, id: null }] : CAMPUS_GATES[campus];
  try {
    if (apiEnabled()) {
      const data = await req<{ items: ApiItem[] }>("/distances", {
        method: "POST",
        body: JSON.stringify({
          campus,
          place_ids: places.map((p) => p.id),
          ...(gps ? { origin_lat: origin.lat, origin_lng: origin.lng } : {}),
        }),
        signal,
      });
      const out = new Map<number, WalkInfo>();
      for (const it of data.items) {
        out.set(it.place_id, { meters: it.meters, seconds: it.seconds, kind: it.kind, gateId: it.gate?.id ?? null });
      }
      // quán chỉ có ở client (chưa lưu DB) -> tính thẳng qua OSRM
      const rest = places.filter((p) => !out.has(p.id));
      if (rest.length) for (const [id, v] of await osrmTable(origins, rest, signal)) out.set(id, v);
      return out;
    }
    return await osrmTable(origins, places, signal);
  } catch (e) {
    if (signal?.aborted) throw e;
    return straight(origins, places);
  }
}

/** Nhãn hiển thị: "463 m đi bộ" hoặc "≈190 m (chim bay)" */
export function distanceLabel(meters: number, kind?: WalkInfo["kind"]) {
  const m = meters >= 1000 ? `${(meters / 1000).toFixed(1).replace(".", ",")} km` : `${Math.round(meters)} m`;
  return kind === "walking" ? `${m} đi bộ` : `≈${m} (chim bay)`;
}
