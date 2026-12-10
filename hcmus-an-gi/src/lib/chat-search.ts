import type { ApiDish } from "./api";
import { dishMatches } from "./dish-match";

export function openAt(hours: string, minute: number): boolean {
  if (/24\s*\/\s*(?:7|24)/.test(hours)) return true;
  for (const match of (hours || "").matchAll(/(\d{1,2})(?::|h)(\d{2})?\s*[-–—]\s*(\d{1,2})(?::|h)(\d{2})?/gi)) {
    const start = +match[1] * 60 + Number(match[2] || 0);
    const end = +match[3] * 60 + Number(match[4] || 0);
    if (end < start ? minute >= start || minute < end : minute >= start && minute < end) return true;
  }
  return false;
}

function words(text: string) {
  return " " + text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d")
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim() + " ";
}

export function matchesDish(dish: ApiDish, names: string[], preference?: string, min?: number | null, max?: number | null) {
  if (names.length && !names.some(term => dishMatches(term, dish.name))) return false;
  if ((min != null || max != null) && (dish.price == null || dish.price <= 0 ||
      (min != null && dish.price < min) || (max != null && dish.price > max))) return false;
  const description = words([dish.name, dish.note, dish.category].filter(Boolean).join(" "));
  switch (preference) {
    case "khong_cay": return description.includes(" khong cay ");
    case "it_cay": return / (?:it|khong) cay /.test(description);
    case "cay": return description.includes(" cay ") && !/ (?:it|khong) cay /.test(description);
    case "chay": return /(?:^|[^\p{L}])chay(?:$|[^\p{L}])/iu.test([dish.name, dish.note, dish.category].join(" "));
    case "thanh_dam": return / (?:thanh dam|it dau mo) /.test(description);
    default: return true;
  }
}
