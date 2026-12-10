/** Lịch sử quán đã xem (Chi tiết / Chỉ đường), lưu trên trình duyệt theo từng tài khoản. */
export type ViewedPlace = { id: number; name: string; cuisine: string; at: number };

const KEY = (userKey: string) => `heana.viewed.${userKey}`;
const MAX = 40;

export function loadViewed(userKey: string): ViewedPlace[] {
  try {
    const raw = localStorage.getItem(KEY(userKey));
    const list = raw ? (JSON.parse(raw) as ViewedPlace[]) : [];
    return Array.isArray(list) ? list.filter((v) => v && typeof v.id === "number") : [];
  } catch {
    return [];
  }
}

export function addViewed(userKey: string, p: { id: number; name: string; cuisine: string }): ViewedPlace[] {
  const next = [{ id: p.id, name: p.name, cuisine: p.cuisine, at: Date.now() },
    ...loadViewed(userKey).filter((v) => v.id !== p.id || Date.now() - v.at > 6 * 3600_000)].slice(0, MAX);
  try {
    localStorage.setItem(KEY(userKey), JSON.stringify(next));
  } catch { /* trình duyệt chặn storage: bỏ qua */ }
  return next;
}

export function clearViewed(userKey: string) {
  try { localStorage.removeItem(KEY(userKey)); } catch { /* bỏ qua */ }
}

/** Quán khác nhau xem gần nhất (mới nhất trước). */
export function recentPlaces(list: ViewedPlace[], n = 5): ViewedPlace[] {
  const seen = new Set<number>();
  return list.filter((v) => (seen.has(v.id) ? false : (seen.add(v.id), true))).slice(0, n);
}

/** Nếu 7 ngày qua xem cùng một loại món >= 3 lần -> gợi ý đổi sang loại khác có nhiều quán. */
export function cuisineNudge(
  list: ViewedPlace[],
  allCuisines: string[],
  now = Date.now(),
): { cuisine: string; count: number; alternatives: string[] } | null {
  const week = list.filter((v) => now - v.at < 7 * 86400_000 && v.cuisine);
  const counts = new Map<string, number>();
  for (const v of week) counts.set(v.cuisine, (counts.get(v.cuisine) ?? 0) + 1);
  const top = [...counts.entries()].sort((a, b) => b[1] - a[1])[0];
  if (!top || top[1] < 3) return null;
  const pool = new Map<string, number>();
  // chỉ gợi ý món ăn chính, bỏ đồ uống / tráng miệng
  const drink = /nước|nuoc|trà|tra sua|cà phê|cafe|coffee|chè|sinh tố|kem|bánh ngọt/i;
  for (const c of allCuisines) if (c && !counts.has(c) && !drink.test(c)) pool.set(c, (pool.get(c) ?? 0) + 1);
  const alternatives = [...pool.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([c]) => c);
  return alternatives.length ? { cuisine: top[0], count: top[1], alternatives } : null;
}
