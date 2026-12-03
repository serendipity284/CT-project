import bounds from "../../backend-python/input_understanding/budget_patterns.json";
import limitPatterns from "../../backend-python/input_understanding/unlimited_patterns.json";
import { CAMPUSES, type CampusId } from "./campuses";

export type Intent = {
  preference?: string;
  distanceMode?: "walking" | "radius";
  openAt?: number | null;
  sortOrder?: "near" | "price_asc" | "price_desc";
  budgetIsDefault?: boolean;
  radiusIsDefault?: boolean;
  foodName?: string | null;
  placeName?: string | null;
  campus?: CampusId;
  budgetMin?: number | null;
  budget?: number | null;
  radiusM?: number | null;
};

export type ChatTurn = {
  role: "user" | "bot";
  text: string;
  /** true = sau bong bóng này hiện danh sách quán ngay trong khung chat */
  list?: boolean;
    choices?: { label: string; value: string }[];
    suggestion?: { id: number; probPct: number };
    /** danh sách id quán được bốc ngẫu nhiên (theo thứ tự) -> hiện thành list trong khung chat */
    picks?: number[];
};

const CAMPUS_Q5 = /quận\s*5|q\.?\s*5|nguyễn văn cừ|nvc/i;
const CAMPUS_LANG = /làng|linh trung|thủ đức|lang dai hoc|làng đại học/i;

function moneyValue(number: string, unit = "") {
  const grouped = /^\d{1,3}(?:[.,]\d{3})+$/.test(number);
  const value = Number(grouped ? number.replace(/[.,]/g, "") : number.replace(",", "."));
  if (unit === "tr" || unit === "trieu") return Math.round(value * 1_000_000);
  if (["k", "nghin", "ngan"].includes(unit)) return Math.round(value * 1000);
  if (value < 10) return null;
  return value < 1000 ? Math.round(value * 1000) : value;
}

function parseBudget(text: string): Pick<Intent, "budgetMin" | "budget"> {
  if (new RegExp(limitPatterns.budget).test(text)) return { budgetMin: null, budget: null };
  const amount = bounds.amount;
  const range = text.match(new RegExp("\\b" + amount + bounds.range + amount));
  if (range) {
    const low = moneyValue(range[1], range[2] || range[4]);
    const high = moneyValue(range[3], range[4] || range[2]);
    return low && high && low <= high ? { budgetMin: low, budget: high } : {};
  }
  const min = text.match(new RegExp(bounds.minimum + amount)) ??
    text.match(new RegExp("\\b" + amount + bounds.above));
  const max = text.match(new RegExp(bounds.maximum + amount));
  if (min || max) return {
    budgetMin: min ? moneyValue(min[1], min[2]) : null,
    budget: max ? moneyValue(max[1], max[2]) : null,
  };
  const plain = Array.from(text.matchAll(new RegExp("\\b" + amount, "g")))
    .find(hit => hit[2] || Number(hit[1]) >= 10000 || hit[0] === text.trim());
  const budget = plain && moneyValue(plain[1], plain[2]);
  return budget ? { budgetMin: null, budget } : {};
}

function budgetLabel(intent: Intent) {
  const low = intent.budgetMin?.toLocaleString("vi-VN");
  const high = intent.budget?.toLocaleString("vi-VN");
  if (low && high) return 'từ ' + low + 'đ đến ' + high + 'đ';
  if (low) return 'tối thiểu ' + low + 'đ';
  return high ? 'tối đa ' + high + 'đ' : 'không giới hạn giá';
}

function parseRadius(text: string): number | undefined {
  const m = text.match(/(\d+(?:[.,]\d+)?)\s*(km|m|mét|met)\b/i);
  if (!m) return undefined;
  const n = Number(m[1].replace(",", "."));
  const unit = m[2].toLowerCase();
  if (unit === "km") return Math.round(n * 1000);
  return Math.round(n);
}

export function readIntent(text: string, prev: Intent): Intent {
  const next = { ...prev, budget: prev.budget ?? null, radiusM: prev.radiusM ?? null };
  const venue = text.normalize("NFC").match(
    /(?:^|\s)(quán|quan|tiệm|tiem|nhà hàng|nha hang)\s+(.+?)(?=\s+(?:ở|tại|gần|từ\s+(?=\d)|trên\s+(?=\d)|tối thiểu|tối đa|ít nhất|dưới|ngân sách|trong bán kính|quận\s+\d|q\d|bán|có bán|\d+\s*(?:k|m|km))|[,.!?;]|$)/iu,
  );
  const name = venue?.[2].trim();
  const explicitVenue = /(?:^|\s)(?:ở|tại|o|tai)\s+(?:quán|quan|tiệm|tiem|nhà hàng|nha hang)\s+/iu.test(text);
  if (name && (explicitVenue || /^\p{Lu}/u.test(name))) next.placeName = name;
  if (CAMPUS_Q5.test(text)) next.campus = "q5";
  if (CAMPUS_LANG.test(text)) next.campus = "lang";
  const normalized = text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d");
  Object.assign(next, parseBudget(normalized));
  const radius = parseRadius(text);
  if (new RegExp(limitPatterns.radius).test(normalized)) next.radiusM = null;
  else if (radius) next.radiusM = radius;
  return next;
}

export function missingPrompt(intent: Intent): string | null {
  if (!intent.campus && !intent.placeName) {
    return "Bạn đang ở cơ sở nào — Quận 5 (Nguyễn Văn Cừ) hay Làng Đại học?";
  }
  return null;
}

export function replyFor(
  text: string,
  prev: Intent,
): { intent: Intent; say: string; ready: boolean } {
  const intent = readIntent(text, prev);
  const ask = missingPrompt(intent);
  if (ask) return { intent, say: ask, ready: false };
  if (intent.placeName) {
    return { intent, say: `Mình đã ghi nhận quán ${intent.placeName}.`, ready: true };
  }
  const c = CAMPUSES[intent.campus!];
  return {
    intent,
    say: `Được. Mình ghim các quán quanh ${c.short}, ${budgetLabel(intent)}, ${intent.radiusM == null ? "không giới hạn bán kính" : `trong ${intent.radiusM}m`}. Chọn một quán để xem đường đi trên bản đồ nghiêng.`,
    ready: true,
  };
}
