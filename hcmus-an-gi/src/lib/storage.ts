/** Lưu local (demo không cần backend). Thay bằng API khi có MySQL. */
export type ModerationStatus = "clean" | "spam" | "toxic";
export type Review = {
  id: number;
  placeId: number;
  authorName: string;
  rating: number;
  body: string;
  moderationStatus?: ModerationStatus;
  createdAt: string;
};

export type HistoryItem = {
  id: number;
  campus: string;
  budget: number | null;
  radiusM: number | null;
  query: string;
  createdAt: string;
};

export type User = {
  id: string;
  email: string;
  name: string;
};

const K = {
  user: "hcmus_user",
  saves: "hcmus_saves",
  history: "hcmus_history",
  reviews: "hcmus_reviews",
  users: "hcmus_users_db",
  contributions: "hcmus_contributions",
  loginAt: "hcmus_login_at",
  guestPref: "hcmus_guest_pref",
};

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown) {
  localStorage.setItem(key, JSON.stringify(value));
}

export function getCurrentUser(): User | null {
  return read<User | null>(K.user, null);
}

export function setCurrentUser(user: User | null) {
  if (!user) localStorage.removeItem(K.user);
  else write(K.user, user);
}

type StoredUser = User & { password: string };

const SESSION_MS = 7 * 24 * 60 * 60 * 1000;

/** Thời điểm (ms) phiên offline hết hạn. 0 = chưa đăng nhập. */
export function sessionExpiresAt(): number {
  const at = read<number>(K.loginAt, 0);
  return at ? at + SESSION_MS : 0;
}

export function signUp(email: string, password: string, name: string): { ok: true; user: User } | { ok: false; error: string } {
  const users = read<StoredUser[]>(K.users, []);
  if (users.some((u) => u.email.toLowerCase() === email.toLowerCase())) {
    return { ok: false, error: "Email đã được dùng." };
  }
  if (password.length < 6) return { ok: false, error: "Mật khẩu tối thiểu 6 ký tự." };
  const user: StoredUser = {
    id: crypto.randomUUID(),
    email,
    name,
    password,
  };
  users.push(user);
  write(K.users, users);
  const pub = { id: user.id, email: user.email, name: user.name };
  setCurrentUser(pub);
  write(K.loginAt, Date.now());
  return { ok: true, user: pub };
}

export function signIn(email: string, password: string): { ok: true; user: User } | { ok: false; error: string } {
  const users = read<StoredUser[]>(K.users, []);
  const found = users.find(
    (u) => u.email.toLowerCase() === email.toLowerCase() && u.password === password,
  );
  if (!found) return { ok: false, error: "Email hoặc mật khẩu không đúng." };
  const pub = { id: found.id, email: found.email, name: found.name };
  setCurrentUser(pub);
  write(K.loginAt, Date.now());
  return { ok: true, user: pub };
}

export function signOut() {
  setCurrentUser(null);
}

export function getSaves(userId: string): number[] {
  const all = read<Record<string, number[]>>(K.saves, {});
  return all[userId] ?? [];
}

export function toggleSave(userId: string, placeId: number): number[] {
  const all = read<Record<string, number[]>>(K.saves, {});
  const list = new Set(all[userId] ?? []);
  if (list.has(placeId)) list.delete(placeId);
  else list.add(placeId);
  all[userId] = [...list];
  write(K.saves, all);
  return all[userId];
}

export function getHistory(userId: string): HistoryItem[] {
  const all = read<Record<string, HistoryItem[]>>(K.history, {});
  return all[userId] ?? [];
}

export function addHistory(
  userId: string,
  item: Omit<HistoryItem, "id" | "createdAt">,
): HistoryItem[] {
  const all = read<Record<string, HistoryItem[]>>(K.history, {});
  const list = all[userId] ?? [];
  const row: HistoryItem = {
    ...item,
    id: Date.now(),
    createdAt: new Date().toISOString(),
  };
  all[userId] = [row, ...list].slice(0, 30);
  write(K.history, all);
  return all[userId];
}

export function getReviews(): Review[] {
  return read<Review[]>(K.reviews, []);
}

function classifyReviewOffline(text: string): ModerationStatus {
  const low = text.trim().toLowerCase();
  if (/(đm|dm|vcl|vl|cc|đéo|deo|lồn|lon|cặc|cac|ngu|chó|súc vật|mất dạy|khốn nạn|lừa đảo)/i.test(low)) {
    return "toxic";
  }
  if (/(https?:\/\/|www\.|\.com|\.vn|0\d{9,10}|(.)\1{4,})/i.test(low) || low.replace(/[^a-zA-ZÀ-ỹ]/g, "").length < 2) {
    return "spam";
  }
  return "clean";
}

export function addReview(input: Omit<Review, "id" | "createdAt">): Review[] {
  const list = getReviews();
  const row: Review = {
    ...input,
    moderationStatus: input.moderationStatus ?? classifyReviewOffline(input.body),
    id: Date.now(),
    createdAt: new Date().toISOString(),
  };
  const next = [row, ...list].slice(0, 200);
  write(K.reviews, next);
  return next;
}


export type ContributedPlace = {
  id: number;
  name: string;
  campus: "q5" | "lang";
  lat: number;
  lng: number;
  price_min: number;
  price_max: number;
  cuisine: string;
  address: string;
  hours: string;
  note?: string;
  authorName: string;
  createdAt: string;
};

export function getContributions(): ContributedPlace[] {
  return read<ContributedPlace[]>(K.contributions, []);
}

export function addContribution(
  input: Omit<ContributedPlace, "id" | "createdAt">,
): ContributedPlace[] {
  const list = getContributions();
  const row: ContributedPlace = {
    ...input,
    id: Date.now(),
    createdAt: new Date().toISOString(),
  };
  list.unshift(row);
  write(K.contributions, list);
  return list;
}

import type { UserPreference } from "./heana-types";

export function getGuestPref(): UserPreference | null {
  return read<UserPreference | null>(K.guestPref, null);
}
export function setGuestPref(p: UserPreference) {
  write(K.guestPref, p);
}
export function isSurveySkipped(key: string): boolean {
  return read<Record<string, boolean>>("hcmus_survey_skipped", {})[key] === true;
}

export function setSurveySkipped(key: string) {
  const all = read<Record<string, boolean>>("hcmus_survey_skipped", {});
  all[key] = true;
  write("hcmus_survey_skipped", all);
}

export function renameUser(userId: string, name: string): User | null {
    const users = read<StoredUser[]>(K.users, []);
    const i = users.findIndex((u) => u.id === userId);
    if (i >= 0) {
        users[i] = { ...users[i], name };
        write(K.users, users);
    }
    const cur = getCurrentUser();
    if (!cur || cur.id !== userId) return null;
    const next = { ...cur, name };
    setCurrentUser(next);
    return next;
}