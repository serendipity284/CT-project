export type CampusId = "q5" | "lang";

export type Gate = { id: string; name: string; lat: number; lng: number };

/** Cổng trường lấy từ OpenStreetMap (node barrier=gate trên ranh giới khuôn viên HCMUS).
 *  Khoảng cách tới quán = quãng ĐI BỘ ngắn nhất từ cổng gần nhất. Giữ khớp backend services/walking.py. */
export const CAMPUS_GATES: Record<CampusId, Gate[]> = {
  q5: [
    { id: "q5-nvc-chinh", name: "Cổng chính Nguyễn Văn Cừ", lat: 10.762831, lng: 106.682499 },
    { id: "q5-nvc-phu", name: "Cổng phụ Nguyễn Văn Cừ", lat: 10.763066, lng: 106.682404 },
  ],
  lang: [
    { id: "lang-nam", name: "Cổng phía Nam (Quảng trường Sáng tạo)", lat: 10.875324, lng: 106.7989 },
    { id: "lang-duong-6", name: "Cổng đường số 6", lat: 10.87725, lng: 106.794718 },
    { id: "lang-duong-4", name: "Cổng đường số 4", lat: 10.877261, lng: 106.799613 },
  ],
};

export function gateById(id: string | null | undefined): Gate | undefined {
  if (!id) return undefined;
  return [...CAMPUS_GATES.q5, ...CAMPUS_GATES.lang].find((g) => g.id === id);
}

/** lat/lng = cổng chính. (Bản cũ đặt "lang" ở 10.87005,106.8004 — cạnh ĐH CNTT, lệch ~750 m.) */
export const CAMPUSES: Record<
  CampusId,
  { id: CampusId; label: string; short: string; lat: number; lng: number }
> = {
  q5: {
    id: "q5",
    label: "Cơ sở Nguyễn Văn Cừ, Quận 5",
    short: "Quận 5",
    lat: CAMPUS_GATES.q5[0].lat,
    lng: CAMPUS_GATES.q5[0].lng,
  },
  lang: {
    id: "lang",
    label: "Làng Đại học, Linh Trung",
    short: "Làng ĐH",
    lat: CAMPUS_GATES.lang[0].lat,
    lng: CAMPUS_GATES.lang[0].lng,
  },
};

export const BUDGET_PRESETS = [30000, 50000, 80000, 120000];
export const RADIUS_PRESETS = [300, 500, 1000, 2000];

/** Khoảng cách đường chim bay (mét). */
export function haversine(aLat: number, aLng: number, bLat: number, bLng: number) {
  const R = 6371000;
  const dLat = ((bLat - aLat) * Math.PI) / 180;
  const dLng = ((bLng - aLng) * Math.PI) / 180;
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((aLat * Math.PI) / 180) *
      Math.cos((bLat * Math.PI) / 180) *
      Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
}

/** Ước lượng phút đi bộ ~80 m/phút (khớp WALK_M_PER_MIN trong geo.ts và backend). */
export function walkMinutes(meters: number) {
  return Math.max(1, Math.round(meters / 80));
}

export function vnd(n: number) {
  return new Intl.NumberFormat("vi-VN").format(n) + "đ";
}
