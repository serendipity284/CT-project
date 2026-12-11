/** Client gọi FastAPI + MySQL. Không có VITE_API_URL → dùng offline. */

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export function apiEnabled() {
  return Boolean(BASE);
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("hcmus_api_token");
  return token
    ? { "Content-Type": "application/json", Authorization: `Bearer ${token}` }
    : { "Content-Type": "application/json" };
}

/** Lỗi API giữ nguyên status + detail (vd detail.code = "needs_pin" khi cần ghim vị trí quán). */
export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export type GeocodeResult =
  | { found: false }
  | { found: true; lat: number; lng: number; precision: "house" | "street" | "area"; provider: string; label: string };

export function geocodePreview(address: string, campus: string) {
  return req<GeocodeResult>("/geocode", { method: "POST", body: JSON.stringify({ address, campus }) });
}

export async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { ...authHeaders(), ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = res.statusText;
    let detail: unknown = null;
    try {
      const j = await res.json();
      detail = j.detail;
      msg = typeof j.detail === "string" ? j.detail
        : Array.isArray(j.detail) && j.detail[0]?.msg ? j.detail[0].msg
        : typeof j.detail?.message === "string" ? j.detail.message
        : (j.message ?? JSON.stringify(j));
    } catch {
      /* ignore */
    }
    throw new ApiError(typeof msg === "string" ? msg : "API lỗi", res.status, detail);
  }
  return res.json() as Promise<T>;
}

export type ApiPlace = {
  id: number;
  name: string;
  campus: string;
  lat: number;
  lng: number;
  price_min: number;
  price_max: number;
  /** giá món phụ / nước uống / topping (0 = chưa rõ); price_min/max chỉ tính món chính */
  extra_price_min?: number;
  extra_price_max?: number;
  cuisine: string;
  address: string;
  hours: string;
  meters?: number;
  dish_names?: string[];
  note?: string | null;
};

export type ApiUser = { id: string; email: string; name: string };

export async function health() {
  return req<{ status: string; mysql: boolean }>("/health");
}

export async function fetchPlaces(campus: string, budget?: number, radiusM?: number) {
  const q = new URLSearchParams({ campus });
  if (budget != null) q.set("budget", String(budget));
  if (radiusM != null) q.set("radius_m", String(radiusM));
  return req<ApiPlace[]>(`/places?${q}`);
}

export async function signup(email: string, password: string, name: string) {
  const data = await req<{ token: string; user: ApiUser }>("/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password, name }),
  });
  localStorage.setItem("hcmus_api_token", data.token);
  localStorage.setItem("hcmus_api_user", JSON.stringify(data.user));
  return data;
}

export async function login(email: string, password: string) {
  const data = await req<{ token: string; user: ApiUser }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  localStorage.setItem("hcmus_api_token", data.token);
  localStorage.setItem("hcmus_api_user", JSON.stringify(data.user));
  return data;
}

export async function loginWithFirebaseToken(idToken: string) {
  const data = await req<{
    token: string;
    user: ApiUser & { email_verified?: boolean };
  }>("/auth/firebase", {
    method: "POST",
    body: JSON.stringify({ id_token: idToken }),
  });
  localStorage.setItem("hcmus_api_token", data.token);
  localStorage.setItem("hcmus_api_user", JSON.stringify(data.user));
  return data;
}

export function logoutApi() {
  localStorage.removeItem("hcmus_api_token");
  localStorage.removeItem("hcmus_api_user");
}

export function getApiUser(): ApiUser | null {
  try {
    const raw = localStorage.getItem("hcmus_api_user");
    return raw ? (JSON.parse(raw) as ApiUser) : null;
  } catch {
    return null;
  }
}

/** Thời điểm (ms) token hết hạn, đọc từ `exp` trong JWT. 0 = không có / token hỏng. */
export function apiSessionExpiresAt(): number {
  try {
    const part = localStorage.getItem("hcmus_api_token")!.split(".")[1];
    const { exp } = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/")));
    return typeof exp === "number" ? exp * 1000 : 0;
  } catch {
    return 0;
  }
}

/** Điểm trung bình mỗi quán (chỉ review sạch, mỗi người 1 review) */
export async function fetchReviewSummary() {
  const raw = await req<Record<string, { avg: number; count: number }>>("/reviews/summary");
  const out: Record<number, { avg: number; count: number }> = {};
  for (const [k, v] of Object.entries(raw)) out[Number(k)] = v;
  return out;
}

/** Thực đơn mọi quán của 1 cơ sở trong 1 request */
export async function fetchMenus(campus: string) {
  return req<Record<string, ApiDish[]>>(`/places/menus?campus=${encodeURIComponent(campus)}`);
}

export async function fetchReviews(placeId?: number) {
  const q = placeId != null ? `?place_id=${placeId}` : "";
  return req<
    {
      id: number;
      place_id: number;
      rating: number;
      body: string;
      moderation_status?: "clean" | "spam" | "toxic";
      created_at: string;
      author_name: string;
    }[]
  >(`/reviews${q}`);
}

export async function postReview(placeId: number, rating: number, body: string) {
  return req<{ ok: boolean; moderation_status: "clean" | "spam" | "toxic" }>("/reviews", {
    method: "POST",
    body: JSON.stringify({ place_id: placeId, rating, body }),
  });
}

export type MyReview = {
  id: number; place_id: number; rating: number; body: string;
  moderation_status: "clean" | "spam" | "toxic"; created_at: string | null;
};

export type MyReviews = { count: number; limit: number; reviews: MyReview[] };

/** Các đánh giá của chính mình ở quán này (mới nhất trước) + giới hạn số lượt. */
export const fetchMyReviews = (placeId: number) =>
  req<MyReviews>(`/reviews/mine?place_id=${placeId}`);

export async function fetchSaves() {
  return req<number[]>("/saves");
}

export async function toggleSaveApi(placeId: number) {
  return req<{ saved: boolean }>(`/saves/${placeId}`, { method: "POST" });
}

export async function fetchHistory() {
  return req<
    {
      id: number;
      campus: string;
      budget: number | null;
      radius_m: number | null;
      query: string;
      created_at: string;
    }[]
  >("/history");
}

export async function postHistory(campus: string, budget: number | null, radiusM: number | null, query: string) {
  return req<{ ok: boolean }>("/history", {
    method: "POST",
    body: JSON.stringify({ campus, budget, radius_m: radiusM, query }),
  });
}

export type PendingChatAction = "confirm_emotion_search" | null;

export type EmotionContext = {
  category?: string;
  confidence?: number;
  wants_food_suggestion?: boolean;
} | null;

export async function postChat(
  message: string,
  slots: {
    campus?: string;
    budget?: number | null;
    budget_min?: number | null;
    budget_unlimited?: boolean;
    budget_is_default?: boolean;
    radius_m?: number | null;
    radius_unlimited?: boolean;
    radius_is_default?: boolean;
    food_name?: string | null;
    place_name?: string | null;
    preference?: string;
    allergies?: string[];
    distance_mode?: "walking" | "radius";
    sort_order?: "near" | "price_asc" | "price_desc";
    open_at?: number | null;
    pending_action?: PendingChatAction;
    suggested_foods?: string[];
    emotion?: EmotionContext;
    emotion_turn?: number;
    turn_count?: number;
  },
) {
  return req<{
    ready: boolean;
    blocked_by_guardrail?: boolean;
    campus?: string;
    budget?: number | null;
    budget_min?: number | null;
    budget_unlimited?: boolean;
    budget_is_default?: boolean;
    radius_m?: number | null;
    radius_unlimited?: boolean;
    radius_is_default?: boolean;
    food_name?: string | null;
    place_name?: string | null;
    preference?: string;
    allergies?: string[];
    reply: string;
    distance_mode?: "walking" | "radius";
    sort_order?: "near" | "price_asc" | "price_desc";
    open_at?: number | null;
    pending_action?: PendingChatAction;
    suggested_foods?: string[];
    /** "chỉ 5 quán thôi" -> số quán tối đa hiện ra; null = lượt này không nhắc */
    result_limit?: number | null;
    emotion?: EmotionContext;
    emotion_turn?: number;
    turn_count?: number;
  }>("/chat", {
    method: "POST",
    body: JSON.stringify({ message, ...slots }),
  });
}


export type ContributeBody = {
  name: string;
  campus: string;
  lat?: number; // bỏ trống → server tự định vị theo địa chỉ
  lng?: number;
  maps_url?: string; // link Google Maps (tùy chọn) → server lấy tọa độ chính xác
  price_min?: number; // bỏ trống → AI/server tự tính từ giá các món
  price_max?: number;
  cuisine: string;
  address: string;
  hours: string;
  note?: string;
  menu_meta?: { phone?: string | null; hours?: string | null; notes?: string | null };
  /** đã xác nhận "không phải quán trùng" sau cảnh báo của server */
  force?: boolean;
};

/** 409 khi đóng góp quán nghi trùng */
export type DuplicateDetail = {
  code: "duplicate";
  message: string;
  can_force: boolean;
  candidates: { id: number; name: string; address: string; distance_m: number | null; reason: "same_name" | "same_spot" | "similar_name" }[];
};

/** Kiểm tra trùng sớm (bước 2 form đóng góp) */
export type DuplicateCandidate = DuplicateDetail["candidates"][number] & { dish_count?: number };
export async function checkDuplicate(b: { campus: string; name: string; lat?: number; lng?: number }) {
  return req<{ candidates: DuplicateCandidate[]; can_force: boolean }>("/places/check-duplicate", {
    method: "POST",
    body: JSON.stringify(b),
  });
}

/** Bổ sung thực đơn cho quán đã có (món trùng tên -> cập nhật giá) */
/** Bổ sung / sửa / xóa món của quán đã có. Món có `id` = sửa món đó; `deleteIds` = bỏ món khỏi menu. */
export async function addPlaceMenu(
  placeId: number,
  dishes: (ScannedDish & { id?: number; ingredients?: string[] })[],
  menu_meta?: { phone?: string; notes?: string },
  deleteIds: number[] = [],
) {
  return req<{ ok: boolean; added: number; updated: number; deleted: number; unchanged: number }>(`/places/${placeId}/menu`, {
    method: "POST",
    body: JSON.stringify({ dishes, menu_meta, delete_ids: deleteIds }),
  });
}

export type ReportKind = "confirm" | "closed" | "price" | "hours" | "location" | "menu" | "other";
export type PlaceUpdate = {
  kind: "approved" | "report" | "menu" | "edit";
  summary: string;
  source: string | null;
  created_at: string | null;
};
export type PlaceTrust = {
  /** admin đã sửa gì gần đây (90 ngày), mới nhất trước */
  updates?: PlaceUpdate[];
  contributor: string | null;
  created_at: string | null;
  updated_at: string | null;
  confirmations: number;
  last_confirmed_at: string | null;
  open_reports: { kind: ReportKind; label: string; count: number }[];
  /** chỉ admin */
  reports?: { id: number; kind: ReportKind; label: string; detail: string | null; author: string | null; created_at: string | null }[];
};

export async function fetchPlaceTrust(placeId: number) {
  return req<PlaceTrust>(`/places/${placeId}/trust`);
}

export async function reportPlace(placeId: number, kind: ReportKind, detail?: string) {
  return req<{ ok: boolean; trust: PlaceTrust }>(`/places/${placeId}/reports`, {
    method: "POST",
    body: JSON.stringify({ kind, detail: detail || undefined }),
  });
}

export async function resolveReport(
  reportId: number,
  action: "dismiss" | "fixed" | "hide_place",
  /** "fixed" kèm sửa thông tin quán trong cùng 1 lần (bỏ trống = giữ nguyên) */
  edits?: Partial<{ name: string; cuisine: string; address: string; hours: string; price_min: number; price_max: number; note: string }>,
) {
  return req<{ ok: boolean; trust: PlaceTrust }>(`/reports/${reportId}/resolve`, {
    method: "POST",
    body: JSON.stringify({ action, edits: edits && Object.keys(edits).length ? edits : undefined }),
  });
}

export async function contributePlace(body: ContributeBody) {
  return req<{ ok: boolean; id: number; lat: number; lng: number; approx_location: boolean; location_source: string; rate_limit?: unknown }>("/places/contribute", {
    method: "POST",
    body: JSON.stringify(body),
  });
}


export type DishRole = "main" | "side" | "drink" | "topping";

export const DISH_ROLE_LABEL: Record<DishRole, string> = {
  main: "Món chính",
  side: "Món phụ",
  drink: "Nước uống",
  topping: "Topping / thêm",
};

export type ScannedDish = {
  name: string;
  price: number | null;
  category?: string | null;
  /** AI đọc menu đoán sẵn; người dùng sửa được. Chỉ món chính tính vào khoảng giá quán. */
  role?: DishRole | null;
  note?: string | null;
  ingredients_text?: string; // chỉ dùng ở client, tách thành mảng khi gửi
};

export type ScanResult = {
  ok: boolean;
  images: number;
  restaurant_hint?: string | null;
  phone?: string | null;
  hours?: string | null;
  address_hint?: string | null;
  cuisine_hint?: string | null;
  dishes: ScannedDish[];
  notes?: string[];
  raw_notes?: string | null;
};

/** Gửi 1..10 ảnh (các trang của cùng một menu) để AI đọc một lần. */
export async function scanMenuImages(files: File[]): Promise<ScanResult> {
  const token = localStorage.getItem("hcmus_api_token");
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  const res = await fetch(`${BASE}/menu/scan`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: fd,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = j.detail ?? JSON.stringify(j);
    } catch { /* */ }
    throw new Error(typeof msg === "string" ? msg : "Scan menu loi");
  }
  return res.json() as Promise<ScanResult>;
}

export async function contributeWithMenu(body: ContributeBody & { dishes: ScannedDish[] }) {
  return req<{ ok: boolean; id: number; lat: number; lng: number; approx_location: boolean; location_source: string; dishes_saved: number }>("/places/contribute-with-menu", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type ApiDish = {
  id: number;
  name: string;
  category?: string | null;
  role?: DishRole | null;
  price: number | null;
  note: string | null;
  ingredients?: string[];
};
export type ApiMenuMeta = { phone: string | null; hours: string | null; notes: string | null };
export type ApiPlaceInfo = { dishes: ApiDish[]; menu_meta: ApiMenuMeta | null };
export type ApiSavedPlace = ApiPlace & { dishes: ApiDish[]; menu_meta?: ApiMenuMeta | null };

/** Menu + thông tin AI đọc từ ảnh menu của một quán. */
export async function fetchPlaceInfo(placeId: number) {
  return req<ApiPlaceInfo>(`/places/${placeId}/info`);
}

/** Quán đã lưu của user: đủ thông tin + menu, không lọc theo bán kính. */
export async function fetchSavedPlaces() {
  return req<ApiSavedPlace[]>("/places/saved");
}

import type { SurveyAnswers, UserPreference } from "./heana-types";

export const saveSurveyApi = (a: SurveyAnswers) =>
  req<UserPreference>("/api/heana/onboarding", { method: "POST", body: JSON.stringify(a) });

export const fetchPreferenceApi = () => req<UserPreference>("/api/heana/preferences");

export const fetchGoogleReviews = (placeId: number) =>
  req<{
    found: boolean;
    rating?: number;
    count?: number;
    url?: string;
    reviews: { author: string; rating: number; when: string; text: string }[];
  }>(`/places/${placeId}/google-reviews`);

export type HeanaRankedPlace = {
  place_id: number;
  name: string;
  campus: string;
  address: string;
  lat: number;
  lng: number;
  hours_text: string;
  price_min: number;
  price_max: number;
  cuisine: string;
  rating_avg: number;
  rating_count: number;
  distance_m: number;
  score: number;
  allergy_warning?: string | null;
  matched_dishes: {
    dish_id: number;
    dish_name: string;
    price: number;
    ingredients: string[];
  }[];
};
export async function searchHeanaPlaces(params: {
  all_candidates?: boolean;
  campus: string;
  user_lat: number;
  user_lng: number;
  budget_min?: number | null;
  budget?: number | null;
  radius_m?: number | null;
  required_dish?: string | null;
  place_name?: string | null;
  preference?: string | null;
  allergies?: string[];
}) {
  return req<{
    places: HeanaRankedPlace[];
    total: number;
    relaxation?: unknown;
  }>("/api/heana/search", {
    method: "POST",
    body: JSON.stringify({
      campus: params.campus,
      user_lat: params.user_lat,
      user_lng: params.user_lng,
      budget_min: params.budget_min ?? null,
      budget: params.budget ?? null,
      radius_m: params.radius_m ?? null,
      all_candidates: params.all_candidates ?? false,
      required_dish: params.required_dish ?? null,
      place_name: params.place_name ?? null,
      allergies: params.allergies ?? [],
    }),
  });
}

export type MeUser = { id: string; email: string; name: string; avatar_url: string | null; is_admin: boolean };

export const fetchMe = () => req<MeUser>("/users/me");

/** Backend trả đường dẫn tương đối (/uploads/...) nên cần ghép với BASE. */
export function avatarSrc(url?: string | null): string | null {
    if (!url) return null;
    return /^https?:/i.test(url) ? url : `${BASE}${url}`;
}

export async function uploadAvatar(file: File) {
    const token = localStorage.getItem("hcmus_api_token");
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${BASE}/users/me/avatar`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
    });
    if (!res.ok) {
        let msg = res.statusText;
        try { const j = await res.json(); msg = j.detail ?? msg; } catch { /* */ }
        throw new Error(typeof msg === "string" ? msg : "Không tải được ảnh");
    }
    return res.json() as Promise<{ ok: boolean; user: MeUser }>;
}

export const resetAvatarApi = () =>
    req<{ ok: boolean; user: MeUser }>("/users/me/avatar", { method: "DELETE" });

/** Admin: tải ảnh quán lên (lưu trong DB dùng chung). Trả về image_url tương đối. */
export async function uploadPlaceImage(placeId: number, file: File) {
    const token = localStorage.getItem("hcmus_api_token");
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${BASE}/places/${placeId}/image`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
    });
    if (!res.ok) {
        let msg = res.statusText;
        try { const j = await res.json(); msg = j.detail ?? msg; } catch { /* */ }
        throw new Error(typeof msg === "string" ? msg : "Không tải được ảnh quán");
    }
    return res.json() as Promise<{ ok: boolean; image_url: string }>;
}

/** Người dùng gửi ảnh quán -> chờ admin duyệt. */
export async function submitPlacePhoto(placeId: number, file: File) {
    const token = localStorage.getItem("hcmus_api_token");
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${BASE}/places/${placeId}/photo-submissions`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
    });
    if (!res.ok) {
        let msg = res.statusText;
        try { const j = await res.json(); msg = j.detail ?? msg; } catch { /* */ }
        throw new Error(typeof msg === "string" ? msg : "Không gửi được ảnh");
    }
    return res.json() as Promise<{ ok: boolean; replaced: boolean }>;
}

/** Admin: bỏ ảnh quán, quay về icon mặc định. */
export const resetPlaceImageApi = (placeId: number) =>
    req<{ ok: boolean; image_url: null }>(`/places/${placeId}/image`, { method: "DELETE" });


export async function updateNameApi(name: string) {
  const data = await req<{ ok: boolean; user: MeUser }>("/users/me", {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
  // cập nhật bản lưu trong localStorage cho khớp
  try {
    const raw = localStorage.getItem("hcmus_api_user");
    const cur = raw ? JSON.parse(raw) : {};
    localStorage.setItem("hcmus_api_user", JSON.stringify({ ...cur, name: data.user.name }));
  } catch { /* */ }
  return data;
}

export type Collection = { id: number; name: string; place_ids: number[] };

export const fetchCollections = () => req<Collection[]>("/collections");

export const createCollectionApi = (name: string) =>
    req<Collection>("/collections", { method: "POST", body: JSON.stringify({ name }) });

export const toggleInCollectionApi = (collectionId: number, placeId: number) =>
    req<{ in: boolean }>(`/collections/${collectionId}/places/${placeId}`, { method: "POST" });

export const deleteCollectionApi = (collectionId: number) =>
    req<{ ok: boolean }>(`/collections/${collectionId}`, { method: "DELETE" });


//admin truyen comment vao web

export type ReviewSource =
    | "google_maps" | "facebook" | "tiktok" | "foody"
    | "grabfood" | "shopeefood" | "befood" | "threads" | "instagram" | "youtube" | "lemon8"
    | "other";
export type CuratedReview = {
    id: number; source: ReviewSource; source_name?: string | null; author_name: string; rating: number | null;
    body: string; source_url: string | null; reviewed_at: string | null;
};
export const SOURCE_LABEL: Record<ReviewSource, string> = {
    google_maps: "Google Maps", facebook: "Facebook", tiktok: "TikTok", foody: "Foody",
    grabfood: "GrabFood", shopeefood: "ShopeeFood", befood: "beFood",
    threads: "Threads", instagram: "Instagram", youtube: "YouTube", lemon8: "Lemon8",
    other: "Khác",
};
/** Nguồn hiện thẳng trên form; phần còn lại nằm trong popup "Khác…" */
export const MAIN_SOURCES: ReviewSource[] = ["google_maps", "facebook", "tiktok", "foody"];
/** Nguồn phụ trong popup, chia nhóm cho dễ chọn */
export const EXTRA_SOURCE_GROUPS: { title: string; items: ReviewSource[] }[] = [
    { title: "Ứng dụng giao đồ ăn", items: ["grabfood", "shopeefood", "befood"] },
    { title: "Mạng xã hội", items: ["threads", "instagram", "youtube", "lemon8"] },
];
/** Màu nhận diện cho chip nguồn */
export const SOURCE_COLOR: Partial<Record<ReviewSource, string>> = {
    google_maps: "#1a73e8", facebook: "#1877f2", tiktok: "#111111", foody: "#e4002b",
    grabfood: "#00b14f", shopeefood: "#ee4d2d", befood: "#f5a800",
    threads: "#000000", instagram: "#d62976", youtube: "#ff0000", lemon8: "#c9a800",
};
/** Nhãn hiển thị: nguồn "Khác" có tên tự nhập thì dùng tên đó */
export const sourceLabel = (r: { source: ReviewSource; source_name?: string | null }) =>
    r.source === "other" && r.source_name ? r.source_name : (SOURCE_LABEL[r.source] ?? "Khác");

export const fetchCuratedReviews = (placeId: number) =>
    req<CuratedReview[]>(`/places/${placeId}/curated-reviews`);

export const addCuratedReview = (b: {
    place_id: number; source: ReviewSource; source_name?: string; author_name?: string;
    rating?: number | null; body: string; source_url?: string;
    /** ngày người đó viết đánh giá ở nguồn gốc (YYYY-MM-DD) */
    reviewed_at?: string;
}) => req<{ ok: boolean; id: number }>("/curated-reviews", { method: "POST", body: JSON.stringify(b) });

export const deleteCuratedReview = (id: number) =>
    req<{ ok: boolean }>(`/curated-reviews/${id}`, { method: "DELETE" });

// ---------------------------------------------------------------------------
// Admin duyệt
// ---------------------------------------------------------------------------
export type AdminPendingPlace = {
  id: number; name: string; campus: string; lat: number; lng: number;
  price_min: number; price_max: number; cuisine: string; address: string; note: string | null;
  hours: string | null; phone: string | null; menu_notes: string | null; created_at: string | null;
  contributor: string | null; contributor_email: string | null;
  dishes: ApiDish[];
  duplicates: DuplicateDetail["candidates"];
};
export type AdminReport = {
  id: number; kind: ReportKind; label: string; detail: string | null; created_at: string | null; author: string | null;
  place_id: number; place_name: string; place_address: string; place_hours: string | null;
  price_min: number; price_max: number; is_active: number;
};
export type AdminFlaggedReview = {
  id: number; rating: number; body: string; moderation_status: "spam" | "toxic"; created_at: string | null;
  author: string | null; place_id: number; place_name: string;
};
export type AdminMenuChange = {
  id: number; place_id: number; place_name: string; created_at: string | null; author: string | null;
  added: { id: number; name: string; price: number }[];
  updated: {
    id: number; name: string; old_price: number | null; new_price: number | null;
    /** có = món bị đổi tên */
    old_name?: string;
    /** true = món bị xóa khỏi menu */
    deleted?: boolean;
  }[];
};
export type AdminPhotoSubmission = {
  id: number; place_id: number; place_name: string; author: string | null; created_at: string | null;
  /** ảnh người dùng gửi (data URL) */
  image: string;
  /** ảnh quán hiện tại (đường dẫn tương đối hoặc null = icon mặc định) */
  current_image_url: string | null;
};
export type AdminQueue = {
  counts: { places: number; reports: number; reviews: number; menus: number; photos?: number };
  photos?: AdminPhotoSubmission[];
  places: AdminPendingPlace[];
  reports: AdminReport[];
  reviews: AdminFlaggedReview[];
  menus: AdminMenuChange[];
};

export const fetchAdminQueue = () => req<AdminQueue>("/admin/queue");

export const approvePlace = (id: number, edits: Partial<{
  name: string; cuisine: string; address: string; hours: string; price_min: number; price_max: number; note: string;
}> = {}) => req<{ ok: boolean }>(`/admin/places/${id}/approve`, { method: "POST", body: JSON.stringify(edits) });

export const rejectPlace = (id: number, reason: string) =>
  req<{ ok: boolean }>(`/admin/places/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });

export const restoreReview = (id: number) =>
  req<{ ok: boolean }>(`/admin/reviews/${id}/restore`, { method: "POST" });

export const adminDeleteReview = (id: number) =>
  req<{ ok: boolean }>(`/admin/reviews/${id}`, { method: "DELETE" });

export const approvePhotoSubmission = (id: number) =>
  req<{ ok: boolean }>(`/admin/photo-submissions/${id}/approve`, { method: "POST" });

export const rejectPhotoSubmission = (id: number, reason = "") =>
  req<{ ok: boolean }>(`/admin/photo-submissions/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });

/** Tổng số mục đang chờ duyệt (hiện trên nút "Duyệt"). */
export const adminQueueTotal = (q: AdminQueue) =>
  q.counts.places + q.counts.reports + q.counts.reviews + q.counts.menus + (q.counts.photos ?? 0);

export const reviewMenuChange = (id: number, action: "accept" | "revert") =>
  req<{ ok: boolean }>(`/admin/menu-changes/${id}/${action}`, { method: "POST" });

export type MyContribution = {
  id: number; name: string; campus: string; review_status: "pending" | "approved" | "rejected" | "hidden";
  review_note: string | null; created_at: string | null; reviewed_at: string | null;
};
export const fetchMyContributions = () => req<MyContribution[]>("/places/mine");

// ---------------------------------------------------------------------------
// Admin xóa quán (xem trước -> mã xác nhận -> xóa)
// ---------------------------------------------------------------------------
export type DeleteFilter = {
  ids?: number[];
  name?: string;
  name_mode?: "contains" | "exact";
  campus?: string;
  status?: ("approved" | "pending" | "rejected" | "hidden" | "deleted")[];
  no_dishes?: boolean;
  no_reviews?: boolean;
  older_than_days?: number;
  mode?: "soft" | "hard";
};
export type DeleteCandidate = {
  id: number; name: string; campus: string; address: string; cuisine: string; is_active: boolean;
  review_status: string; created_at: string | null; dish_count: number; review_count: number;
  reason?: string | null; deleted_by?: string | null; deleted_at?: string | null;
};
export type DeletePreview = {
  mode: "soft" | "hard"; count: number; places: DeleteCandidate[]; warnings: string[];
  confirm_token: string | null; expires_in: number;
};
export const previewDeletePlaces = (f: DeleteFilter) =>
  req<DeletePreview>("/admin/places/delete/preview", { method: "POST", body: JSON.stringify(f) });
export const deletePlaces = (b: { ids: number[]; mode: "soft" | "hard"; confirm_token: string; reason?: string }) =>
  req<{ ok: boolean; mode: string; deleted: number; skipped: number }>("/admin/places/delete", {
    method: "POST", body: JSON.stringify(b),
  });
export const fetchDeletedPlaces = () => req<DeleteCandidate[]>("/admin/places/deleted");
export const restorePlace = (id: number) => req<{ ok: boolean }>(`/admin/places/${id}/restore`, { method: "POST" });
export const renamePlaceAdmin = (id: number, name: string) =>
  req<{ ok: boolean; name: string; changed: boolean; warning?: string | null }>(`/admin/places/${id}/name`, {
    method: "PATCH", body: JSON.stringify({ name }),
  });

/** Xóa (ẩn) 1 quán: xem trước đúng ID đó rồi xác nhận luôn — dùng cho nút "Xóa quán" ở trang quán. */
export async function softDeleteOne(id: number, reason?: string) {
  const pv = await previewDeletePlaces({ ids: [id], mode: "soft" });
  if (!pv.confirm_token || !pv.places.length) throw new Error(pv.warnings[0] || "Không tìm thấy quán");
  return deletePlaces({ ids: [id], mode: "soft", confirm_token: pv.confirm_token, reason });
}
