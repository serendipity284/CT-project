/** Tiện ích cho form đóng góp quán: giờ mở cửa dạng khung giờ, giá nhập theo nghìn đồng. */

export type HoursRange = { open: string; close: string }; // "06:00", "14:00"
export type HoursValue = { mode: "unknown" | "allday" | "ranges"; ranges: HoursRange[] };

export const EMPTY_HOURS: HoursValue = { mode: "unknown", ranges: [{ open: "", close: "" }] };

const hm = (t: string) => {
  const [h, m] = t.split(":");
  return `${Number(h)}:${m}`;
};

/** -> "6:00–14:00, 17:00–21:00" | "24/7" | "" (chưa rõ). Đúng định dạng nhãn "Đang mở" đọc được. */
export function formatHours(v: HoursValue): string {
  if (v.mode === "allday") return "24/7";
  if (v.mode !== "ranges") return "";
  return v.ranges.filter((r) => r.open && r.close).map((r) => `${hm(r.open)}–${hm(r.close)}`).join(", ");
}

/** Lỗi của khung giờ, null nếu hợp lệ. */
export function hoursError(v: HoursValue): string | null {
  if (v.mode !== "ranges") return null;
  const filled = v.ranges.filter((r) => r.open || r.close);
  if (!filled.length) return "Chọn giờ mở và giờ đóng, hoặc chọn \"Chưa rõ\".";
  if (filled.some((r) => !r.open || !r.close)) return "Mỗi ca cần cả giờ mở và giờ đóng.";
  if (filled.some((r) => r.open === r.close)) return "Giờ mở và giờ đóng không được trùng nhau.";
  return null;
}

/** Đọc chuỗi giờ (từ ảnh menu) thành khung giờ để điền sẵn. Không đọc được -> null. */
export function parseHours(text: string | null | undefined): HoursValue | null {
  const t = (text || "").trim();
  if (!t) return null;
  if (/24\s*\/\s*(?:7|24)|24\s*h|cả ngày|ca ngay/i.test(t)) return { mode: "allday", ranges: [] };
  const ranges: HoursRange[] = [];
  for (const m of t.matchAll(/(\d{1,2})(?:[:h](\d{2})?)?\s*[-–—đến]+\s*(\d{1,2})(?:[:h](\d{2})?)?/gi)) {
    const a = Number(m[1]), b = Number(m[3]);
    if (a > 24 || b > 24) continue;
    const pad = (h: number, mm?: string) => `${String(h % 24).padStart(2, "0")}:${(mm || "00").padStart(2, "0")}`;
    ranges.push({ open: pad(a, m[2]), close: pad(b, m[4]) });
  }
  return ranges.length ? { mode: "ranges", ranges: ranges.slice(0, 3) } : null;
}

/** Ô giá nhập theo NGHÌN đồng: "35" -> 35000, "2,5" -> 2500. Gõ đủ số ("35000") vẫn hiểu đúng. */
export function parseThousand(input: string): number | null {
  const t = input.trim().replace(",", ".");
  if (!t) return null;
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0) return null;
  return Math.round(n >= 1000 ? n : n * 1000);
}

/** 35000 -> "35", 2500 -> "2.5" (để hiện lại trong ô nhập theo nghìn). */
export function toThousand(v: number | null | undefined): string {
  if (v == null) return "";
  return String(Math.round(v / 100) / 10);
}

export const vndShort = (v: number) => (v >= 1000 ? `${Math.round(v / 100) / 10}k`.replace(".0k", "k") : `${v}đ`);

/** Chuẩn hoá loại món theo danh sách có sẵn: "com" / "CƠM " -> "Cơm" nếu đã có. */
export function matchCuisine(input: string, known: string[]): string {
  const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d").toLowerCase().trim();
  const hit = known.find((k) => fold(k) === fold(input));
  if (hit) return hit;
  const t = input.trim();
  return t ? t[0].toUpperCase() + t.slice(1) : t;
}
