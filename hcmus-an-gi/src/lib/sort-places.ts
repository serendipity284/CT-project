import type { Place } from "./places-data";
import type { UserPreference } from "./heana-types";

type P = Place & { meters: number };
type Ratings = Record<number, { avg: number; count: number }>;

/** Giá đầu thấp trước, bằng nhau thì giá cuối thấp trước. Chưa có giá xếp cuối. */
export function comparePrice(a: Place, b: Place): number {
    const aKnown = a.price_max > 0;
    const bKnown = b.price_max > 0;
    if (aKnown !== bKnown) return aKnown ? -1 : 1;
    return a.price_min - b.price_min || a.price_max - b.price_max;
}

/** Trả về null nếu khách không có ưu tiên rõ ràng. */
export function comparePreference(pref: UserPreference, ratings: Ratings) {
    const ws = [pref.w_price, pref.w_distance, pref.w_quality];
    if (!pref.survey_done || Math.max(...ws) - Math.min(...ws) < 1e-6) return null;

    const criteria = [
        { w: pref.w_price, cmp: (a: P, b: P) => comparePrice(a, b) },
        { w: pref.w_distance, cmp: (a: P, b: P) => a.meters - b.meters }, // gần -> xa
        { w: pref.w_quality, cmp: (a: P, b: P) => (ratings[b.id]?.avg ?? 0) - (ratings[a.id]?.avg ?? 0) },
    ].sort((x, y) => y.w - x.w);

    return (a: P, b: P) => {
        for (const c of criteria) {
            const d = c.cmp(a, b);
            if (d) return d;
        }
        return 0;
    };
}