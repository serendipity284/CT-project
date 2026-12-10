import { matchesDish, openAt } from "./lib/chat-search";
import { anyDishMatches, dishMatches } from "./lib/dish-match";
import { useCallback, useEffect, useMemo,useRef, useState } from "react";
import { Bookmark, RefreshCw, Send, Trash2 } from "lucide-react";
import {
  BUDGET_PRESETS,
  CAMPUSES,
  RADIUS_PRESETS,
  haversine,
  vnd,
  gateById,
  
  type CampusId,
} from "./lib/campuses";
import { replyFor, type ChatTurn, type Intent } from "./lib/chat-intent";
import type { Place } from "./lib/places-data";
import { generatePlaces, initialPlaces } from "./lib/places-generator";
import { fetchWalkingRoute } from "./lib/routing";
import { fetchWalkDistances, type WalkInfo } from "./lib/walking";
import { LocationPicker, type LatLng } from "./components/LocationPicker";
import { useUserLocation } from "./lib/useUserLocation";
import { ProfilePage } from "./components/ProfilePage";
import { ApiError, avatarSrc, fetchMe, geocodePreview, searchHeanaPlaces } from "./lib/api";
import { Loader2 } from "lucide-react";
import { updateNameApi, fetchCollections, createCollectionApi, toggleInCollectionApi, deleteCollectionApi, type Collection } from "./lib/api";
import { comparePrice, comparePreference } from "./lib/sort-places";
import { CollectionPicker } from "./components/CollectionPicker";
import { AccountMenu } from "./components/AccountMenu";

import {
  apiEnabled, 
  fetchHistory as apiFetchHistory,
  fetchPlaces as apiFetchPlaces,
  fetchReviews as apiFetchReviews,
  fetchSaves as apiFetchSaves,
  fetchCollections as apiFetchCollections,
  getApiUser,
  apiSessionExpiresAt,

  health as apiHealth,
  login as apiLogin,
  logoutApi,
  postHistory as apiPostHistory,
  postReview as apiPostReview,
  signup as apiSignup,
  toggleSaveApi,
  contributePlace,

  postChat,
  scanMenuImages,
  contributeWithMenu,
  fetchPlaceInfo,
  fetchMenus,
  fetchReviewSummary,
  fetchSavedPlaces,
  saveSurveyApi,
  fetchPreferenceApi,
  type ApiDish,
  type ApiMenuMeta,
  type ApiPlaceInfo,
  type ApiSavedPlace,
  type EmotionContext,
  type PendingChatAction,
  type ScannedDish,
  type HeanaRankedPlace
} from "./lib/api";
import { mapsPinUrl, mapsSearchUrl, splitAddress } from "./lib/maps";
import { shrinkImage } from "./lib/image";
import {
  DEFAULT_PREFERENCE,
  type SurveyAnswers,
  type SurveyChoice,
  type SurveyFactor,
  type UserPreference,
} from "./lib/heana-types";
import { FACTOR_LABEL, preferenceFromChoices } from "./lib/heana-ranking";
//random-suggest-test
import { suggestRandomPlaces } from "./lib/random-suggest";

import {
  addHistory,
  addReview,
  getCurrentUser,
  sessionExpiresAt,
  getHistory,
  getReviews,
  getSaves,
  signIn,
  signOut,
  signUp,
  toggleSave,
  addContribution,
  getContributions,
  // getGuestPref,
  // setGuestPref,
  // isSurveySkipped,
  // setSurveySkipped,
  renameUser,
  type HistoryItem,
  type Review,
  type User,
} from "./lib/storage";

import { ChatHome, type NavTarget } from "./components/ChatHome";
import { PlacePage, ModerationBadge, type PlaceMode } from "./components/PlacePage";
import { ResultsMapPanel } from "./components/ResultsMapPanel";
import { ContributeForm } from "./components/ContributeForm";
import type { Criterion, ListSort } from "./components/ChatExtras";
import { addViewed, cuisineNudge, loadViewed, recentPlaces, type ViewedPlace } from "./lib/view-history";

// import { PlaceListView } from "./components/PlaceListView";

import { fbAuth } from "./lib/firebase";
import {
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  sendEmailVerification,
  updateProfile,
  signOut as firebaseSignOut,
} from "firebase/auth";
import { loginWithFirebaseToken } from "./lib/api";

import { onAuthStateChanged } from "firebase/auth";

type SavedPlace = Place & { dishes: ApiDish[]; menu_meta?: ApiMenuMeta | null };
type MenuFile = { file: File; url: string };
type ScanMeta = { phone: string; hours: string; notes: string };
const EMPTY_META: ScanMeta = { phone: "", hours: "", notes: "" };
type SortKey = "near" | "price_asc" | "price_desc";

/** Bỏ dấu tiếng Việt + chữ thường để so khớp tìm kiếm ("pho" khớp "Phở"). */
function normalizeText(s: string) {
  return s
    .toLowerCase()
    .replace(/đ/g, "d")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim();
}
function menuPhrase(text: string) {
  return normalizeText(text).replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

/** Từ điển nhóm nguyên liệu: nhập từ gốc -> tự động chặn các chế phẩm/bộ phận liên quan */
const ALLERGEN_SYNONYMS: Record<string, string[]> = {
  "thit heo": [
    "thit heo", "heo", "lon", "thit lon", "suon", "bi", "cha", "pate", "pa te",
    "ba roi", "ba chi", "thit bam", "thit xay", "xa xiu", "lap xuong",
    "xuc xich", "gio", "gio lua", "cha lua", "nem", "thit nguoi", "jambon",
    "dam bong", "thit nuong", "thit kho", "cot let", "mong gio", "gio heo",
    "chan gio", "long heo", "tiet canh", "ruoc", "cha bong", "top mo",
  ],
  "thit bo": [
    "thit bo", "bo", "bo vien", "gan bo", "nam bo", "gau bo", "bap bo",
    "duoi bo", "bo kho", "bo ne", "la lot", "tai bo",
  ],
  "thit ga": [
    "thit ga", "ga", "canh ga", "dui ga", "uc ga", "chan ga", "long ga",
    "ga xe", "ga ran", "ga nuong",
  ],
  "hai san": [
    "hai san", "tom", "cua", "ghe", "muc", "bach tuoc", "ngheu", "so", "oc",
    "hau", "ca", "mam tom", "mam ruoc", "nuoc mam", "cha ca", "tom kho", "tep",
  ],
  "tom": ["tom", "tom kho", "tep", "mam tom", "mam ruoc", "cha tom"],
  "cua": ["cua", "gach cua", "cha cua", "rieu cua"],
  "ca": ["ca", "cha ca", "ca vien", "mam ca", "nuoc mam"],
  "trung": ["trung", "trung op la", "trung chien", "trung kho", "trung cut", "trung muoi", "trung bac thao", "op la"],
  "dau phong": ["dau phong", "lac", "bo dau phong", "muoi lac"],
  "sua": ["sua", "sua dac", "sua tuoi", "pho mai", "cheese", "bo sua", "bo thuc vat", "kem", "whey"],
  "hanh": ["hanh", "hanh la", "hanh tay", "hanh phi", "hanh tim"],
  "toi": ["toi", "toi phi", "toi bam"],
  "rau mui": ["rau mui", "ngo", "ngo ri", "ngo gai"],
  "nam": ["nam", "nam huong", "nam rom", "nam kim cham", "nam bao ngu", "nam dong co"],
  "dau nanh": ["dau nanh", "dau hu", "tau hu", "tuong", "nuoc tuong", "xi dau", "dau phu", "chao"],
};
const VEGETARIAN_EXCLUDED = ["thit heo", "thit bo", "thit ga", "hai san", "trung", "mam"];

function isVegetarianLabel(text: string): boolean {
  return /(?:^|\s|[,;/()-])chay(?:$|\s|[,;/()-])/.test(normalizeText(text));
}

function getEffectiveAllergies(allergies: string[], preference?: string): string[] {
  if (preference === "chay") {
    return Array.from(new Set([...allergies, ...VEGETARIAN_EXCLUDED]));
  }
  return allergies;
}

/** Mở rộng danh sách dị ứng thô thành toàn bộ từ khóa đồng nghĩa / chế phẩm */
function expandAllergies(allergies: string[]): string[] {
  const expanded = new Set<string>();
  for (const raw of allergies) {
    const norm = normalizeText(raw);
    if (!norm) continue;
    expanded.add(norm);

    // Khớp trực tiếp key hoặc khớp ngược nếu user nhập từ con (VD: nhập "heo" hoặc "lon" -> ra cả nhóm "thit heo")
    for (const [groupKey, variants] of Object.entries(ALLERGEN_SYNONYMS)) {
      if (
        norm === groupKey ||
        variants.includes(norm) ||
        (norm.length >= 3 && (groupKey.includes(norm) || variants.some((v) => v === norm)))
      ) {
        for (const v of variants) expanded.add(v);
      }
    }
  }
  return Array.from(expanded);
}

/** So khớp theo ranh giới từ (tránh "bo" dính nhầm vào "bo vien" hoặc "bi" dính nhầm vào "bi do") */
function containsKeyword(haystack: string, keyword: string): boolean {
  if (!keyword) return false;
  const escaped = keyword.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?:^|\\s|[,;/()-])${escaped}(?:$|\\s|[,;/()-])`).test(haystack);
}

function extractChatAllergies(text: string): string[] {
  const m = text.match(
    /(?:dị ứng|di ung|không ăn được|khong an duoc|kiêng|kieng|tránh|tranh)\s+(?:với\s+|voi\s+|món\s+|mon\s+)?([^,.!?]+)/i
  );
  if (!m) return [];
  return m[1]
    .split(/\s+(?:cho|giúp|tìm|ở|tại|gần)\b/i)[0]   // cắt "cho mình quán..." nếu không có dấu phẩy
    .split(/\s*(?:,|và|va|hoặc|hoac|hay|\+)\s*/i)
    .map((s) => s.trim())
    .filter((s) => s.length >= 2);
}
/** 2. Kiểm tra một MÓN cụ thể có chứa thành phần dị ứng hay không */
function isDishAllergic(
  dish: { name?: string; ingredients?: string[] },
  allergies: string[],
  preference?: string,
  placeIsVeg = false
): boolean {
  const dishIsVeg = placeIsVeg || isVegetarianLabel(dish.name ?? "");
  // Nếu ăn chay & món có nhãn "chay" -> chỉ lọc dị ứng cá nhân, bỏ qua rule chặn từ khóa thịt/cá
  const targetAllergies =
    preference === "chay" && dishIsVeg
      ? allergies
      : getEffectiveAllergies(allergies, preference);

  const expandedAllergies = expandAllergies(targetAllergies);
  if (expandedAllergies.length === 0) return false;
  const hay = normalizeText([dish.name ?? "", ...(dish.ingredients ?? [])].join(" "));
  return expandedAllergies.some((a) => containsKeyword(hay, a));
}

function shouldExcludePlace(place: Place, allergies: string[], preference?: string): boolean {
  const placeIsVeg = isVegetarianLabel(`${place.name} ${place.cuisine}`);

  // Case "Ăn mặn": không lọc thành phần mặn, nhưng ẩn các quán thuần chay
  if (preference === "man") {
    return placeIsVeg;
  }

  const tier1Allergies =
    preference === "chay" && placeIsVeg
      ? allergies
      : getEffectiveAllergies(allergies, preference);
  const expandedAllergies = expandAllergies(tier1Allergies);

  if (expandedAllergies.length > 0) {
    const placeHeader = normalizeText(`${place.name} ${place.cuisine}`);
    if (expandedAllergies.some((a) => containsKeyword(placeHeader, a))) return true;
  }

  const dishes = (place as Place & { dishes?: ApiDish[] }).dishes ?? [];
  if (dishes.length > 0) {
    const safeDishes = dishes.filter((d) => !isDishAllergic(d, allergies, preference, placeIsVeg));
    return safeDishes.length === 0;
  }

  const dishNames = place.dish_names ?? [];
  if (dishNames.length > 0) {
    const safeNames = dishNames.filter((name) => !isDishAllergic({ name }, allergies, preference, placeIsVeg));
    return safeNames.length === 0;
  }

  return false;
}


/** Đọc phiên đã lưu khi mở web; quá 7 ngày thì xóa và bắt đăng nhập lại. */
function restoreSession(useApi: boolean): User | null {
  const stored = useApi ? getApiUser() : getCurrentUser();
  const expiresAt = useApi ? apiSessionExpiresAt() : sessionExpiresAt();
  if (stored && Date.now() < expiresAt) return stored;
  if (useApi) {
    logoutApi();
    void firebaseSignOut(fbAuth).catch(() => {});
  } else {
    signOut();
  }
  return null;
}

export default function App() {
  const [suggestedIds, setSuggestedIds] = useState<number[]>([]);
  const useApi = apiEnabled();
  
  const [apiError, setApiError] = useState("");
  const [user, setUser] = useState<User | null>(() => restoreSession(useApi));
  const [avatarUrl, setAvatarUrl] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
    useEffect(() => {
        if (!user || !useApi) {
            setAvatarUrl(null);
            setIsAdmin(false);
            return;
        }
        let cancelled = false;
        fetchMe()
            .then((me) => {
                if (!cancelled) {
                    setAvatarUrl(avatarSrc(me.avatar_url));
                    setIsAdmin(Boolean(me.is_admin)); // (hoặc me.role === "admin" tùy trường API)
                }
            })
            .catch(() => { });
        return () => { cancelled = true; };
    }, [user?.id, useApi]);
  const [places, setPlaces] = useState<Place[]>(() => initialPlaces());
  const [reviews, setReviews] = useState<Review[]>([]);
  // API: điểm từ server (chỉ review sạch, mỗi người 1 review) + review của quán đang mở
  const [ratingSummary, setRatingSummary] = useState<Record<number, { avg: number; count: number }> | null>(null);
  const [placeReviews, setPlaceReviews] = useState<{ placeId: number; list: Review[] } | null>(null);
    const [saved, setSaved] = useState<number[]>([]);
    const [collections, setCollections] = useState<Collection[]>([]);
    const [pickerPlaceId, setPickerPlaceId] = useState<number | null>(null);
    const [activeCollection, setActiveCollection] = useState<number | null>(null); // lọc ở tab "Của tôi"
    const [history, setHistory] = useState<HistoryItem[]>([]);
    const [deleteTarget, setDeleteTarget] = useState<Collection | null>(null);
    const [deleting, setDeleting] = useState(false);
    const [deleteErr, setDeleteErr] = useState("");
  const [campus, setCampus] = useState<CampusId>("q5");
  const userLoc = useUserLocation(campus);
  const [budgetMin, setBudgetMin] = useState<number | null>(null);
  const [budget, setBudget] = useState<number | null>(null);
  const [radius, setRadius] = useState<number | null>(null);
  const [onlySaved, setOnlySaved] = useState(false);
  const [query, setQuery] = useState("");
  const [directoryQuery, setDirectoryQuery] = useState("");
  const [directoryHistoryFilter, setDirectoryHistoryFilter] = useState(false);
  
  const [sortBy, setSortBy] = useState<SortKey>("near");
  const [activeId, setActiveId] = useState<number | null>(null);
  const [tab, setTab] = useState<"list" | "chat" | "me" | "contribute">("list");
  const [intent, setIntent] = useState<Intent>({});

  const [chatFilter, setChatFilter] = useState<{ food: string; place: string; suggestedFoods: string[] }>({ food: "", place: "", suggestedFoods: [] });
  const [chatAllergies, setChatAllergies] = useState<string[]>([]);
  const [serverResults, setServerResults] = useState<HeanaRankedPlace[] | null>(null);
  // đang chờ /chat + tìm quán (hiện bong bóng "…" và khoá nút gửi)
  const [chatBusy, setChatBusy] = useState(false);
  // đã gửi câu chat tự do nào chưa (để ẩn khung "Thử hỏi / Xem lại gần đây")
  const [chatStarted, setChatStarted] = useState(false);
  // sắp xếp nhanh ngay trên danh sách quán trong chat ("best" = thứ tự gốc của server/AI)
  const [listSort, setListSort] = useState<ListSort>("best");
  // số quán tối đa hiện trong khung chat ("chỉ 5 quán thôi"); mặc định 15
  const [resultLimit, setResultLimit] = useState<number | null>(null);
  // desktop: bản đồ kết quả bên phải + quán đang rê chuột
  const [mapOpen, setMapOpen] = useState(true);
  const [hoverId, setHoverId] = useState<number | null>(null);
  // lịch sử quán đã xem (Chi tiết / Chỉ đường) theo tài khoản, khách dùng chung "guest"
  const viewedKey = user?.id ?? "guest";
  const [viewed, setViewed] = useState<ViewedPlace[]>(() => loadViewed(user?.id ?? "guest"));
  useEffect(() => setViewed(loadViewed(viewedKey)), [viewedKey]);
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      role: "bot",
      text: 'Nói quán bạn cần. Ví dụ: "quận 5, dưới 40k, trong 500m". Thiếu ý nào mình hỏi lại.',
    },
  ]);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState("");
  const [stars, setStars] = useState(5);
  const [page, setPage] = useState<"home" | "login">("home");
  // "chat" = giao diện chat mới (mặc định); "classic" = giao diện danh sách + bản đồ cũ
  const [screen, setScreen] = useState<"chat" | "place" | "classic" | "profile">("chat");
  const [placeMode, setPlaceMode] = useState<PlaceMode>("detail");
  const [placeReturn, setPlaceReturn] = useState<"chat" | "classic">("chat");
  // Desktop rộng (≥ 1200px): chi tiết quán mở ở khung bên phải, vẫn thấy danh sách + chat
  const [wideScreen, setWideScreen] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(min-width: 1200px)").matches,
  );
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1200px)");
    const on = () => setWideScreen(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  // Esc đóng khung chi tiết bên phải
  useEffect(() => {
    if (!(screen === "place" && wideScreen && placeReturn === "chat")) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setScreen("chat"); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [screen, wideScreen, placeReturn]);
  const [routeCoords, setRouteCoords] = useState<[number, number][]>([]);
  const [routeMeta, setRouteMeta] = useState<{ distanceM: number; durationSec: number } | null>(
    null,
  );
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeError, setRouteError] = useState("");
  const [regenMsg, setRegenMsg] = useState("");
  const [contribName, setContribName] = useState("");
  const [contribCuisine, setContribCuisine] = useState("Cơm");
  const [contribAddress, setContribAddress] = useState("");
  const [contribHours, setContribHours] = useState("7:00–20:00");
  const [contribMin, setContribMin] = useState(""); // bỏ trống → AI tự tính
  const [contribMax, setContribMax] = useState("");
  const [contribNote, setContribNote] = useState("");
  const [contribMapsUrl, setContribMapsUrl] = useState("");
  // Vị trí quán do người dùng ghim trên bản đồ (chính xác tới cửa quán)
  const [contribPin, setContribPin] = useState<LatLng | null>(null);
  const [contribPinHint, setContribPinHint] = useState<(LatLng & { zoom?: number }) | null>(null);
  const [contribGeoBusy, setContribGeoBusy] = useState(false);
  const [contribMsg, setContribMsg] = useState("");
  const [contribBusy, setContribBusy] = useState(false);
  const [scannedDishes, setScannedDishes] = useState<ScannedDish[]>([]);
  const [menuMode, setMenuMode] = useState<"scan" | "manual">("scan");
  const [scanBusy, setScanBusy] = useState(false);
  const [menuFiles, setMenuFiles] = useState<MenuFile[]>([]);
  const [scanMeta, setScanMeta] = useState<ScanMeta | null>(null);
  const [activeInfo, setActiveInfo] = useState<ApiPlaceInfo>({ dishes: [], menu_meta: null });
  const [savedApi, setSavedApi] = useState<ApiSavedPlace[]>([]);
  const [viewSavedId, setViewSavedId] = useState<number | null>(null);
  // Emotion context from server – persisted across chat turns
  const chatRequestId = useRef(0);
  const [pendingAction, setPendingAction] = useState<PendingChatAction>(null);
  const [emotionCtx, setEmotionCtx] = useState<EmotionContext>(null);
  const [emotionTurn, setEmotionTurn] = useState<number | undefined>(undefined);
  const [turnCount, setTurnCount] = useState(0);
  const [entered, setEntered] = useState(false);          // đã qua màn chào chưa
  const guestAnswers = useRef<SurveyAnswers | null>(null); // kết quả khách, chỉ trong phiên

  const [pref, setPref] = useState<UserPreference>(DEFAULT_PREFERENCE);
  const [surveyStage, setSurveyStage] = useState<"q1" | "q2" | "q3" | null>(null);
  const [surveyAns, setSurveyAns] = useState<{ q1: SurveyChoice; q2: SurveyChoice | null }>({
    q1: "any",
    q2: null,
  });
  // const askedFor = useRef<string | null>(null);
  // true = khảo sát này được bật từ nút 🎲 -> làm xong sẽ tự động random
  const pendingRandom = useRef(false);
  // tăng mỗi lần reset để buộc tính lại đường, kể cả khi quán đang chọn không đổi
  const [searchSeq, setSearchSeq] = useState(0);

  const loadFromApi = useCallback(async () => {
    if (!useApi) return;
    setApiError("");
    try {
      const h = await apiHealth();
    
      const list = await apiFetchPlaces(campus);
      // 1 request lấy thực đơn cả cơ sở (trước đây gọi /info cho TỪNG quán: 100 quán = 100 request)
      const menus = await fetchMenus(campus).catch(() => ({} as Record<string, ApiDish[]>));
      const detailedPlaces = list.map((p) => ({
        ...p,
        campus: p.campus as CampusId,
        image_url: (p as { image_url?: string | null }).image_url ?? null,
        dish_names: p.dish_names ?? [],
        dishes: menus[String(p.id)] ?? [], // Bắt buộc có mảng dishes kèm ingredients
      }));
      setPlaces(detailedPlaces);
      setRatingSummary(await fetchReviewSummary().catch(() => null));
      const revs = await apiFetchReviews();
      setReviews(
        revs.map((r) => ({
          id: r.id,
          placeId: r.place_id,
          authorName: r.author_name,
          rating: r.rating,
          body: r.body,
          moderationStatus: r.moderation_status ?? "clean",
          createdAt: String(r.created_at),
        })),
      );
    } catch (e) {
      
      setApiError(e instanceof Error ? e.message : "Không gọi được API");
    }
  }, [useApi, campus]);

  useEffect(() => {
  if (!useApi) return;

  async function syncVerification() {
    const u = fbAuth.currentUser;
    if (!u) return;
    await u.reload();                       // lấy trạng thái mới nhất từ Firebase
    if (!u.emailVerified) return;
    const stored = getApiUser() as { email_verified?: boolean } | null;
    if (!stored || stored.email_verified) return; // đã đăng xuất hoặc đã đồng bộ thì thôi
    const data = await loginWithFirebaseToken(await u.getIdToken(true));
    setUser(data.user);                     // JWT mới có ev = true, DB cập nhật = 1
  }

  const run = () => { void syncVerification().catch(() => {}); };
  const unsub = onAuthStateChanged(fbAuth, run);   // khi mở lại trang
  window.addEventListener("focus", run);           // khi quay lại từ tab email
  return () => {
    unsub();
    window.removeEventListener("focus", run);
  };
}, [useApi]);

  // Hết 7 ngày kể từ lúc đăng nhập thì tự đăng xuất, kể cả khi tab đang mở
  useEffect(() => {
    if (!user) return;
    const check = () => {
      const expiresAt = useApi ? apiSessionExpiresAt() : sessionExpiresAt();
      if (Date.now() >= expiresAt) doLogout();
    };
    const left = (useApi ? apiSessionExpiresAt() : sessionExpiresAt()) - Date.now();
    const timer = window.setTimeout(check, Math.max(0, left));
    window.addEventListener("focus", check); // máy ngủ làm timer trễ
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("focus", check);
    };
  }, [user, useApi]);

  useEffect(() => {
    if (!user) {
      setSaved([]);
      setHistory([]);
      return;
    }
    if (useApi) {
      (async () => {
        try {
          setSaved(await apiFetchSaves());
          const h = await apiFetchHistory();
          setHistory(
            h.map((x) => ({
              id: x.id,
              campus: x.campus,
              budget: x.budget,
              radiusM: x.radius_m,
              query: x.query,
              createdAt: String(x.created_at),
            })),
          );
        } catch {
          /* token hết hạn */
        }
      })();
    } else {
      setSaved(getSaves(user.id));
      setHistory(getHistory(user.id));
    }
  }, [user, useApi]);
  useEffect(() => {
    void loadFromApi();
  }, [loadFromApi]);
  const browsingDirectory =
        (screen === "classic" || (screen === "place" && placeReturn === "classic")) &&
        tab === "list";
  const searchText = browsingDirectory ? directoryQuery : query;
  const allAllergies = useMemo(() => {
  const fromSurvey = (pref.allergies ?? [])
    .flatMap((item) => item.split(/[,;]/))
    .map((s) => s.trim())
    .filter(Boolean);
  return Array.from(new Set([...fromSurvey, ...chatAllergies]));
}, [pref.allergies, chatAllergies]);

  // Khoảng cách = quãng ĐI BỘ thật từ cổng gần nhất (hoặc GPS), 1 request cho cả danh sách.
  // Chỉ dùng đường chim bay khi người dùng nói rõ "đường chim bay" (distanceMode = "radius").
  const straightMode = !browsingDirectory && intent.distanceMode === "radius";
  const [walk, setWalk] = useState<{ key: string; map: Map<number, WalkInfo> } | null>(null);
  const [walkRetry, setWalkRetry] = useState(0);
  const walkKey = useMemo(() => [
    campus, userLoc.origin.source, userLoc.origin.lat, userLoc.origin.lng,
    places.map((p) => `${p.id},${p.campus},${p.lat},${p.lng}`).join("|"),
  ].join("#"), [campus, userLoc.origin.source, userLoc.origin.lat, userLoc.origin.lng, places]);
  useEffect(() => {
    const controller = new AbortController();
    const other: CampusId = campus === "q5" ? "lang" : "q5";
    const otherGate = { lat: CAMPUSES[other].lat, lng: CAMPUSES[other].lng, source: "gate" as const, label: "" };
    Promise.all([
      fetchWalkDistances(campus, userLoc.origin, places.filter((p) => p.campus === campus), controller.signal),
      // cơ sở còn lại (khi duyệt danh bạ tất cả cơ sở) tính từ cổng của chính cơ sở đó
      fetchWalkDistances(other, otherGate, places.filter((p) => p.campus === other), controller.signal),
    ]).then(([a, b]) => {
      if (controller.signal.aborted) return;
      setWalk({ key: walkKey, map: new Map([...b, ...a]) });
      // mạng/OSRM/backend lỗi tạm thời -> thử lại (tối đa 3 lần, cách 10 giây)
      if ([...a.values()].some((v) => v.kind === "straight") && walkRetry < 3) {
        retryTimer = window.setTimeout(() => setWalkRetry((n) => n + 1), 10000);
      }
    }).catch(() => {});
    let retryTimer: number | undefined;
    return () => { controller.abort(); window.clearTimeout(retryTimer); };
  // walkKey đã gồm campus, origin và toạ độ các quán
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [walkKey, walkRetry]);
  useEffect(() => setWalkRetry(0), [walkKey]);
  const walkMap = walk?.key === walkKey ? walk.map : null;

  const ratings = useMemo(() => {
        if (ratingSummary) return ratingSummary;
        const m: Record<number, { avg: number; count: number }> = {};
        // review bị đánh dấu spam / toxic không được tính điểm
        for (const r of reviews.filter((x) => (x.moderationStatus ?? "clean") === "clean")) {
            const cur = m[r.placeId] ?? { avg: 0, count: 0 };
            m[r.placeId] = { avg: (cur.avg * cur.count + r.rating) / (cur.count + 1), count: cur.count + 1 };
        }
    return m;
  }, [reviews, ratingSummary]);
  const ranked = useMemo(() => {
    const tokens = normalizeText(searchText).split(/\s+/).filter(Boolean);
    const allCampuses = browsingDirectory
      ? !directoryHistoryFilter
      : Boolean(chatFilter.place) && !intent.campus;
    const limitResults = browsingDirectory ? directoryHistoryFilter : true;

    const food = browsingDirectory ? "" : normalizeText(chatFilter.food);
    // tên món nguyên văn (giữ dấu) để so khớp theo nguyên từ: "phở" ≠ "phô mai", "mì" ≠ "bánh mì"
    const foodQ = browsingDirectory ? "" : (chatFilter.food || "").trim();
    const menuTerms = browsingDirectory || food || pendingAction ? [] : chatFilter.suggestedFoods.map(menuPhrase).filter(Boolean);
    const placeQ = browsingDirectory ? "" : normalizeText(chatFilter.place);
    const prefCmp = browsingDirectory ? null : comparePreference(pref, ratings);

    const serverOrder = browsingDirectory || !serverResults ? null :
      new Map(serverResults.map((row, index) => [row.place_id, { row, index }]));

    const relevance = (p: Place) => {
      if (!food) return 0;
      if (anyDishMatches(foodQ, p.dish_names ?? [])) return 3;
      if (dishMatches(foodQ, p.name)) return 2;
      if (dishMatches(foodQ, p.cuisine)) return 1;
      return 0;
    };

    const dishTerms = food ? [foodQ] : menuTerms;
    const preference = browsingDirectory ? undefined : intent.preference;
    const usesDishPrice = !browsingDirectory && dishTerms.length > 0 &&
      (budgetMin !== null || budget !== null || sortBy !== "near");
    const dishPrices = new Map<number, number>();
    const matchedLabels = new Map<number, string>();
    const list = places
      .filter((p) => !serverOrder || serverOrder.has(p.id))
      .filter((p) => allCampuses || p.campus === campus)
      .filter((p) => browsingDirectory || !shouldExcludePlace(p, allAllergies, intent.preference))
      .map((p) => ({
        ...p,
        price_min: serverOrder?.get(p.id)?.row.price_min ?? p.price_min,
        price_max: serverOrder?.get(p.id)?.row.price_max ?? p.price_max,
        ...(() => {
          const info = straightMode ? undefined : walkMap?.get(p.id);
          return info
            ? { meters: info.meters, distanceKind: info.kind, gateId: info.gateId }
            : {
                // chưa tải xong / chế độ chim bay: đường chim bay, đánh dấu rõ
                meters: haversine(userLoc.origin.lat, userLoc.origin.lng, p.lat, p.lng),
                distanceKind: "straight" as const,
                gateId: null as string | null,
              };
        })(),
      }))
      .filter((p) => {
        if (!Number.isFinite(p.meters)) return false;
        if (!limitResults) return true;
        if (radius !== null && p.meters > radius) return false;

        const dishes = (p as Place & { dishes?: ApiDish[] }).dishes ?? [];
        
        if (dishes.length > 0 && (food || budgetMin !== null || budget !== null)) {
          const placeIsVeg = isVegetarianLabel(`${p.name} ${p.cuisine}`);
          const activePref = browsingDirectory ? undefined : intent.preference;
          const matching = dishes.filter((d) => {
            if (isDishAllergic(d, allAllergies, activePref, placeIsVeg)) return false;
            if (food && !dishMatches(foodQ, d.name)) return false;
            if (budgetMin !== null || budget !== null) {
              if (d.price == null || d.price <= 0) return false;
              if (budgetMin !== null && d.price < budgetMin) return false;
              if (budget !== null && d.price > budget) return false;
            }
            return true;
          });
          return matching.length > 0;
        }

        if (budgetMin !== null && p.price_max > 0 && p.price_max < budgetMin) return false;
        if (budget !== null && p.price_min > 0 && p.price_min > budget) return false;
        return true;
      })
      .filter((p) => !onlySaved || saved.includes(p.id))
      .filter((p) => {
        if (browsingDirectory) {
          if (!tokens.length) return true;
          const hay = normalizeText(`${p.name} ${p.cuisine} ${p.address}`);
          return tokens.every((t) => hay.includes(t));
        }
        if (intent.openAt != null && !openAt(p.hours, intent.openAt)) return false;
        const hasDishAttrPref = Boolean(preference && preference !== "chay" && preference !== "man");
        if (usesDishPrice || hasDishAttrPref || menuTerms.length) {
          const dishes = (p as Place & { dishes?: ApiDish[] }).dishes ?? [];
          const row = serverOrder?.get(p.id)?.row;
          const eligible = row ? new Set(row.matched_dishes.map(d => d.dish_id)) : null;
          const matches = dishes.filter(d => (!eligible || eligible.has(d.id)) && matchesDish(d, dishTerms, preference, budgetMin, budget) && !isDishAllergic(d, allAllergies, intent.preference, isVegetarianLabel(`${p.name} ${p.cuisine}`)));
          if (!matches.length) return false;
          const prices = matches.map(d => d.price).filter((v): v is number => v != null && v > 0);
          if (usesDishPrice && !prices.length) return false;
          if (prices.length) {
            const price = sortBy === "price_desc" ? Math.max(...prices) : Math.min(...prices);
            dishPrices.set(p.id, price);
            const dish = matches.find(d => d.price === price)!;
            matchedLabels.set(p.id, dish.name + " · " + price.toLocaleString("vi-VN") + "đ");
          }
        }
        if (menuTerms.length && !(p.dish_names ?? []).some((dish) => {
          const name = " " + menuPhrase(dish) + " ";
          return menuTerms.some((term) => name.includes(" " + term + " "));
        })) return false;
        if (placeQ && !normalizeText(p.name).includes(placeQ)) return false;
        if (food && relevance(p) === 0) return false;
        return true;
      });

    const priceKnown = (p: { price_max: number }) => p.price_max > 0;
    list.sort((a, b) => {
      if (!browsingDirectory && !intent.sortOrder && serverOrder) {
        return (prefCmp?.(a, b) ?? 0) || serverOrder.get(a.id)!.index - serverOrder.get(b.id)!.index;
      }
      if (food && sortBy === "near" && intent.sortOrder !== "near") {
        const d = relevance(b) - relevance(a);
        if (d) return d;
      }
      if (!intent.sortOrder && prefCmp) return prefCmp(a, b) || a.meters - b.meters;
      if (sortBy === "near") return a.meters - b.meters;
      if (usesDishPrice) {
        const delta = dishPrices.get(a.id)! - dishPrices.get(b.id)!;
        return (sortBy === "price_desc" ? -delta : delta) || a.meters - b.meters;
      }
      if (priceKnown(a) !== priceKnown(b)) return priceKnown(a) ? -1 : 1;
      const diff = sortBy === "price_asc" ? comparePrice(a, b) : b.price_max - a.price_max || b.price_min - a.price_min;
      return diff || a.meters - b.meters;
    });
    return list.map(p => ({
  ...p,
  meters: Math.round(p.meters),
  matchedDish: matchedLabels.get(p.id),
  allergyWarning: serverOrder?.get(p.id)?.row.allergy_warning ?? null,
}));
  }, [straightMode, walkMap, places, campus, budgetMin, budget, radius, onlySaved, saved, searchText, sortBy,
      browsingDirectory, directoryHistoryFilter, chatFilter, pendingAction, intent, userLoc.origin.lat, userLoc.origin.lng, allAllergies, serverResults, pref, ratings]);

  const active: (Place & { meters: number; distanceKind?: WalkInfo["kind"]; gateId?: string | null }) | null =
    ranked.find((p) => p.id === activeId) ??
    // quán mở từ "Xem lại gần đây" có thể không nằm trong kết quả lọc hiện tại
    (() => {
      const p = activeId != null ? places.find((x) => x.id === activeId) : undefined;
      if (!p) return null;
      const origin = p.campus === campus ? userLoc.origin : CAMPUSES[p.campus as CampusId];
      return { ...p, meters: Math.round(haversine(origin.lat, origin.lng, p.lat, p.lng)), distanceKind: "straight" as const, gateId: null };
    })() ??
    ranked[0] ?? null;

  // Danh sách trong khung chat sau khi bấm nút sắp xếp nhanh ("best" giữ thứ tự gốc)
  const chatResults = useMemo(() => {
    if (listSort === "best") return ranked;
    const list = [...ranked];
    const known = (p: { price_min: number; price_max: number }) => p.price_max > 0 || p.price_min > 0;
    const low = (p: { price_min: number; price_max: number }) => p.price_min > 0 ? p.price_min : p.price_max;
    if (listSort === "near") list.sort((a, b) => a.meters - b.meters);
    else if (listSort === "price_asc") list.sort((a, b) =>
      Number(known(b)) - Number(known(a)) || low(a) - low(b) || a.meters - b.meters);
    else list.sort((a, b) => {
      const ra = ratings[a.id], rb = ratings[b.id];
      return Number(!!rb) - Number(!!ra) || (rb?.avg ?? 0) - (ra?.avg ?? 0) || (rb?.count ?? 0) - (ra?.count ?? 0) || a.meters - b.meters;
    });
    return list;
  }, [ranked, listSort, ratings]);

  // Tiêu chí AI đã hiểu -> hiện thành thẻ trên danh sách quán, bấm ✕ để bỏ
  const criteria = useMemo<Criterion[]>(() => {
    const k = (n: number) => (n >= 1000 ? `${Math.round(n / 100) / 10}k`.replace(".0k", "k") : `${n}đ`);
    const out: Criterion[] = [{ key: "campus", label: `Cơ sở ${CAMPUSES[campus].short}`, removable: false }];
    if (chatFilter.food) out.push({ key: "food", label: `Món: ${chatFilter.food}`, removable: true });
    if (chatFilter.place) out.push({ key: "place", label: `Quán: ${chatFilter.place}`, removable: true });
    // món AI gợi ý ("gợi ý 5 món khác"): mỗi món 1 thẻ; bấm tên món = chỉ tìm món đó, ✕ = bỏ món đó
    if (!chatFilter.food && !pendingAction) {
      for (const d of chatFilter.suggestedFoods) {
        out.push({ key: `sugg:${d}`, label: d, removable: true, title: "Bấm để chỉ tìm món này" });
      }
    }
    if (budget != null || budgetMin != null) {
      const label = budget != null && budgetMin != null ? `${k(budgetMin)} – ${k(budget)}`
        : budget != null ? `≤ ${k(budget)}` : `≥ ${k(budgetMin!)}`;
      out.push({ key: "budget", label: `Giá ${label}`, removable: true });
    }
    if (radius != null) {
      out.push({ key: "radius", label: radius >= 1000 ? `Trong ${(radius / 1000).toLocaleString("vi-VN")} km` : `Trong ${radius} m`, removable: true });
    }
    const PREF: Record<string, string> = { cay: "Cay", khong_cay: "Không cay", it_cay: "Ít cay", chay: "Ăn chay", man: "Ăn mặn", thanh_dam: "Thanh đạm" };
    if (intent.preference && PREF[intent.preference]) out.push({ key: "preference", label: PREF[intent.preference], removable: true });
    if (intent.openAt != null) {
      const h = Math.floor(intent.openAt / 60), m = intent.openAt % 60;
      out.push({ key: "openAt", label: `Mở lúc ${h}:${String(m).padStart(2, "0")}`, removable: true });
    }
    if (resultLimit) out.push({ key: "limit", label: `Chỉ ${resultLimit} quán`, removable: true });
    const fromChat = new Set(chatAllergies);
    for (const a of allAllergies) {
      out.push(fromChat.has(a)
        ? { key: `allergy:${a}`, label: `Tránh: ${a}`, removable: true }
        : { key: `allergy:${a}`, label: `Tránh: ${a}`, removable: false, title: "Từ bài khảo sát — sửa trong menu ☰ → Khảo sát" });
    }
    return out;
  }, [campus, chatFilter.food, chatFilter.place, chatFilter.suggestedFoods, pendingAction, budget, budgetMin, radius, intent.preference, intent.openAt, chatAllergies, allAllergies, resultLimit]);

  const recentViewed = useMemo(() => recentPlaces(viewed, 5), [viewed]);
  const nudge = useMemo(() => cuisineNudge(viewed, places.map((p) => p.cuisine)), [viewed, places]);

  useEffect(() => {
    if (!active) {
      setRouteCoords([]);
      setRouteMeta(null);
      setRouteError("");
      return;
    }
    let cancelled = false;
    // Chưa có GPS -> xuất phát từ cổng GẦN NHẤT của quán này (không phải cổng chính cố định)
    const gate = userLoc.origin.source === "gate" ? gateById(active.gateId) : undefined;
    const origin = gate ? { lat: gate.lat, lng: gate.lng } : userLoc.origin;
    setRouteLoading(true);
    setRouteError("");
    fetchWalkingRoute(origin.lat, origin.lng, active.lat, active.lng).then((r) => {
      if (cancelled) return;
      setRouteLoading(false);
      if (!r) {
        setRouteCoords([
          [origin.lng, origin.lat],
          [active.lng, active.lat],
        ]);
        setRouteMeta(null);
        setRouteError("Không lấy được đường đi bộ OSRM — đang hiện đường thẳng.");
        return;
      }
      setRouteCoords(r.coordinates);
      setRouteMeta({ distanceM: r.distanceM, durationSec: r.durationSec });
      setRouteError("");
    });
    return () => {
      cancelled = true;
    };
    }, [searchSeq, active?.id, active?.gateId, campus, active?.lat, active?.lng, userLoc.origin.lat, userLoc.origin.lng, userLoc.origin.source]);

  const mapReview = (r: Awaited<ReturnType<typeof apiFetchReviews>>[number]): Review => ({
    id: r.id,
    placeId: r.place_id,
    authorName: r.author_name,
    rating: r.rating,
    body: r.body,
    moderationStatus: r.moderation_status ?? "clean",
    createdAt: String(r.created_at),
  });
  // review của đúng quán đang mở (danh sách chung chỉ có 100 review mới nhất của mọi quán)
  useEffect(() => {
    if (!useApi || !active) return;
    let cancelled = false;
    const id = active.id;
    apiFetchReviews(id)
      .then((rs) => !cancelled && setPlaceReviews({ placeId: id, list: rs.map(mapReview) }))
      .catch(() => {});
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [useApi, active?.id]);

  useEffect(() => {
    const empty: ApiPlaceInfo = { dishes: [], menu_meta: null };
    if (!useApi || !active) {
      setActiveInfo(empty);
      return;
    }
    let cancelled = false;
    fetchPlaceInfo(active.id)
      .then((d) => !cancelled && setActiveInfo(d))
      .catch(() => !cancelled && setActiveInfo(empty));
    return () => {
      cancelled = true;
    };
  }, [useApi, active?.id]);

  useEffect(() => {
    if (!useApi || !user) {
      setSavedApi([]);
      return;
    }
    fetchSavedPlaces()
      .then(setSavedApi)
      .catch(() => setSavedApi([]));
  }, [useApi, user, saved]);

    useEffect(() => {
        if (!useApi || !user) { setCollections([]); return; }
        fetchCollections().then(setCollections).catch(() => setCollections([]));
    }, [useApi, user, saved]);

 
  useEffect(() => {
    if (!user || !useApi) return;
    let cancelled = false;
    (async () => {
      // Khách vừa khảo sát trước khi đăng nhập -> gắn vào tài khoản này
      const pending = guestAnswers.current;
      if (pending) {
        try {
          const p = await saveSurveyApi(pending);
          guestAnswers.current = null;
          if (!cancelled) setPref(p);
          return;
        } catch {
          /* lưu lỗi thì rơi xuống: đọc khảo sát đã có của tài khoản */
        }
      }
      try {
        const p = await fetchPreferenceApi();
        if (cancelled) return;
        setPref(p);
        if (!p.survey_done) startSurvey(true); // tài khoản mới chưa khảo sát
      } catch {
        /* token hết hạn */
      }
    })();
    return () => { cancelled = true; };
  }, [user?.id, useApi]);

  const savedPlaces: SavedPlace[] = useApi
    ? savedApi.map((p) => ({ ...p, campus: p.campus as CampusId }))
    : places.filter((p) => saved.includes(p.id)).map((p) => ({ ...p, dishes: [] }));
  const viewSaved = savedPlaces.find((p) => p.id === viewSavedId) ?? null;

  const activeReviews = placeReviews && placeReviews.placeId === active?.id
    ? placeReviews.list
    : reviews.filter((r) => r.placeId === active?.id);
  const avg =
    activeReviews.length > 0
      ? activeReviews.reduce((s, r) => s + r.rating, 0) / activeReviews.length
      : 0;


  async function remember(query: string, search = { campus, budget, radiusM: radius }) {
    if (!user) return;
    if (useApi) {
      try {
        await apiPostHistory(search.campus, search.budget, search.radiusM, query);
        const h = await apiFetchHistory();
        setHistory(
          h.map((x) => ({
            id: x.id,
            campus: x.campus,
            budget: x.budget,
            radiusM: x.radius_m,
            query: x.query,
            createdAt: String(x.created_at),
          })),
        );
      } catch (e) {
        setApiError(e instanceof Error ? e.message : "Lỗi lịch sử");
      }
    } else {
      setHistory(addHistory(user.id, { ...search, query }));
    }
  }

  function doLogout() {
  if (useApi) {
    logoutApi();
    void firebaseSignOut(fbAuth).catch(() => {});
  } else signOut();
  setUser(null);
  setPref(DEFAULT_PREFERENCE);
  guestAnswers.current = null;
  startNewChat();
  setEntered(false);
  }

  /** Chạy lại bước tìm quán (không gọi Gemini) sau khi người dùng bỏ một tiêu chí. */
  async function rerunSearch(next: Intent, filter: typeof chatFilter, allergies: string[]) {
    if (!useApi) return; // offline: bộ lọc phía client tự cập nhật theo state
    const requestId = ++chatRequestId.current;
    setChatBusy(true);
    try {
      const activeCampus = next.campus ?? campus;
      const origin = activeCampus === campus ? userLoc.origin : CAMPUSES[activeCampus];
      const res = await searchHeanaPlaces({
        campus: activeCampus,
        user_lat: origin.lat,
        user_lng: origin.lng,
        budget_min: next.budgetMin ?? null,
        budget: next.budget ?? null,
        radius_m: next.radiusM ?? null,
        required_dish: next.foodName ?? null,
        place_name: next.placeName ?? null,
        preference: next.preference ?? null,
        allergies,
        all_candidates: Boolean(filter.suggestedFoods.length || next.preference || next.sortOrder || next.openAt != null),
      });
      if (requestId === chatRequestId.current) setServerResults(res.places);
    } catch {
      if (requestId === chatRequestId.current) setServerResults(null);
    } finally {
      if (requestId === chatRequestId.current) setChatBusy(false);
    }
  }

  function removeCriterion(key: string) {
    if (key === "limit") {
      setResultLimit(null); // chỉ đổi số quán hiện ra, không cần tìm lại
      return;
    }
    const next: Intent = { ...intent };
    let filter = chatFilter;
    let nextChatAllergies = chatAllergies;
    if (key === "food") {
      next.foodName = null;
      filter = { ...chatFilter, food: "", suggestedFoods: [] };
    } else if (key === "place") {
      next.placeName = null;
      filter = { ...chatFilter, place: "" };
    } else if (key === "budget") {
      next.budget = null;
      next.budgetMin = null;
      setBudget(null);
      setBudgetMin(null);
    } else if (key === "radius") {
      next.radiusM = null;
      setRadius(null);
    } else if (key === "preference") {
      next.preference = undefined;
    } else if (key === "openAt") {
      next.openAt = null;
    } else if (key.startsWith("sugg:")) {
      const dish = key.slice("sugg:".length);
      filter = { ...chatFilter, suggestedFoods: chatFilter.suggestedFoods.filter((d) => d !== dish) };
    } else if (key.startsWith("pick:")) {
      const dish = key.slice("pick:".length);
      next.foodName = dish;
      filter = { ...chatFilter, food: dish, suggestedFoods: [] };
    } else if (key.startsWith("allergy:")) {
      const name = key.slice("allergy:".length);
      nextChatAllergies = chatAllergies.filter((a) => a !== name);
    } else return;
    setIntent(next);
    setChatFilter(filter);
    setChatAllergies(nextChatAllergies);
    const survey = allAllergies.filter((a) => !chatAllergies.includes(a));
    void rerunSearch(next, filter, Array.from(new Set([...survey, ...nextChatAllergies])));
  }

  function applyIntent(next: Intent) {
    if (next.sortOrder) setSortBy(next.sortOrder);
    if (next.campus) setCampus(next.campus);
    setBudgetMin(next.budgetMin ?? null);
    if (next.budget !== undefined) setBudget(next.budget);
    if (next.radiusM !== undefined) setRadius(next.radiusM);
  }
    //recommend random 
    // opts.pref: dùng khảo sát vừa làm xong (state `pref` chưa kịp cập nhật trong cùng lượt render)
    // opts.reset: khảo sát mới -> cho phép bốc lại cả những quán đã gợi ý trước đó
    // opts.echo === false: không thêm bong bóng "user" (đã thêm lúc bắt đầu khảo sát)
    function suggestRandom(opts?: { pref?: UserPreference; reset?: boolean; echo?: boolean }) {
        if (opts?.echo !== false) {
            setTurns((t) => [...t, { role: "user", text: "🎲 Gợi ý cho mình 5 quán" }]);
        }
        const activePref = opts?.pref ?? pref;
    const mergedAllergies = Array.from(
      new Set([...(activePref.allergies ?? []), ...chatAllergies])
    );
    const safeRanked = ranked.filter((p) =>
      !shouldExcludePlace(p, mergedAllergies, intent.preference)
    );
    const picks = suggestRandomPlaces(
      safeRanked,
      ratings,
      activePref,
      CAMPUSES[campus],
      radius ?? safeRanked.reduce((max, p) => Math.max(max, p.meters), 1),
      opts?.reset ? [] : suggestedIds,
      5,
    );
        if (!picks.length) {
            setTurns((t) => [...t, {
                role: "bot",
                text: "Chưa có quán nào khớp ngân sách và bán kính hiện tại. Bạn thử tăng ngân sách hoặc khoảng cách nhé."
            }]);
            return;
        }
        const ids = picks.map((s) => s.place.id);
        setSuggestedIds((prev) => [...new Set([...(opts?.reset ? [] : prev), ...ids])]);
        setActiveId(ids[0]);
        setTurns((t) => [...t, {
            role: "bot",
            text: picks.length < 5
                ? `Hiện chỉ có ${picks.length} quán khớp ngân sách và bán kính, mình gợi ý hết cho bạn nhé! Bấm vào từng quán để xem chi tiết hoặc chỉ đường.`
                : "Mình bốc ngẫu nhiên 5 quán hợp với ưu tiên của bạn nhé! Bấm vào từng quán để xem chi tiết hoặc chỉ đường.",
            list: true,
            picks: ids,
        }]);
    }

  /** Nút 🎲 chính: làm khảo sát trước, xong mới random dựa trên khảo sát mới. */
   /** Xoá lịch sử chat + chỉ đường của lần tìm trước. */
  function clearChatAndRoute() {
    setTurns((t) => t.slice(0, 1)); // giữ lời chào
    setSuggestedIds([]);
    setActiveId(null);
    setRouteCoords([]);
    setRouteMeta(null);
    setRouteError("");
    setRouteLoading(false);
    userLoc.reset(); // điểm xuất phát quay về cổng trường
    setSearchSeq((n) => n + 1);
  }

  /** Xoá điều kiện mà bot đang nhớ từ lần tìm trước. */
  function clearSearchContext() {
    setIntent({});
    setChatFilter({ food: "", place: "", suggestedFoods: [] });
    chatRequestId.current++;
    setPendingAction(null);
    setServerResults(null);
    setEmotionCtx(null);
    setEmotionTurn(undefined);
    setTurnCount(0);
    setQuery("");
    setBudgetMin(null);
    setBudget(null);
    setRadius(null);
    setOnlySaved(false);
    setSortBy("near");
    setChatBusy(false);
    setListSort("best");
    setChatStarted(false);
    setResultLimit(null);
  }

  /** Nút 🎲 chính: làm khảo sát trước, xong mới random dựa trên khảo sát mới. */
  function startRandomFlow() {
    clearChatAndRoute();
    setTurns((t) => [...t, { role: "user", text: "🎲 Gợi ý cho mình 5 quán" }]);
    startSurvey(
      false,
      "Trước khi bốc quán, bạn trả lời nhanh bài khảo sát này để mình gợi ý đúng ý bạn nhất nhé!\n\n",
    );
    pendingRandom.current = true; // đặt SAU startSurvey (startSurvey sẽ reset cờ này)
  }

  function startNewChat() {
    clearChatAndRoute();
    clearSearchContext();
    setDraft("");
    pendingRandom.current = false;
    setSurveyStage(null);
    setSurveyAns({ q1: "any", q2: null });
    setCampus("q5");
    setChatAllergies([]);
  }
    async function sendChat(text: string) {
    const clean = text.trim();
    if (!clean) return;
    const mentionedAllergies = extractChatAllergies(clean);
    if (mentionedAllergies.length > 0) {
      setChatAllergies((prev) => Array.from(new Set([...prev, ...mentionedAllergies])));
    }

    if (surveyStage === "q3") {
      void finishSurvey(clean);
      return;
    }
    if (surveyStage === "q1" || surveyStage === "q2") {
      setDraft("");
      setTurns((t) => [
        ...t,
        { role: "user", text: clean },
        {
          role: "bot",
          text: 'Bạn bấm một lựa chọn bên trên nhé (hoặc "Bỏ qua lúc này").',
          // gắn lại nút vì ChatHome chỉ hiện nút ở bong bóng cuối cùng
          choices: surveyStage === "q1" ? q1Choices() : q2Choices(surveyAns.q1),
        },
      ]);
      return;
    }

    const requestId = ++chatRequestId.current;

    setTurns((t) => [...t, { role: "user", text: clean }]);
    setDraft("");
    setChatBusy(true);
    setChatStarted(true);

    try {
      if (useApi) {
        const result = await postChat(clean, {
          budget_min: intent.budgetMin,
          budget_unlimited: intent.budget === null && intent.budgetMin == null,
          radius_unlimited: intent.radiusM === null,
          budget_is_default: intent.budgetIsDefault,
          radius_is_default: intent.radiusIsDefault,
          distance_mode: intent.distanceMode,
          sort_order: intent.sortOrder,
          open_at: intent.openAt,
          preference: intent.preference,
          food_name: intent.foodName,
          place_name: intent.placeName,
          campus: intent.campus,
          budget: intent.budget,
          radius_m: intent.radiusM,
          suggested_foods: chatFilter.suggestedFoods,
          pending_action: pendingAction,
          emotion: emotionCtx,
          emotion_turn: emotionTurn,
          turn_count: turnCount,
          allergies: Array.from(new Set([...allAllergies, ...mentionedAllergies]))
        });

        if (requestId !== chatRequestId.current) return;
        const nextIntent: Intent = {
          campus: result.campus as Intent["campus"],
          budgetMin: result.budget_min ?? null,
          budget: result.budget ?? null,
          radiusM: result.radius_unlimited ? null : result.radius_m ?? undefined,
          distanceMode: result.distance_mode,
          sortOrder: result.sort_order,
          openAt: result.open_at,
          preference: result.preference,
          foodName: result.food_name,
          placeName: result.place_name,
        };
        setChatAllergies(result.allergies ?? []);
        if (result.result_limit) setResultLimit(result.result_limit);
        setIntent(nextIntent);
        setChatFilter({ food: result.food_name ?? "", place: result.place_name ?? "", suggestedFoods: result.suggested_foods ?? [] });
        // Persist emotion context for next turn
        setPendingAction(result.pending_action ?? null);
        setEmotionCtx(result.emotion ?? null);
        setEmotionTurn(result.emotion_turn);
        setTurnCount(result.turn_count ?? turnCount + 1);

        setTurns((t) => [...t, { role: "bot", text: result.reply }]);

        if (result.ready) {
          applyIntent(nextIntent);

          const activeCampus = nextIntent.campus ?? campus;
          const origin = activeCampus === campus ? userLoc.origin : CAMPUSES[activeCampus];
          const mergedAllergies = Array.from(
            new Set([...allAllergies, ...mentionedAllergies, ...(result.allergies ?? [])])
          );

          try {
            const rankedRes = await searchHeanaPlaces({
              campus: activeCampus,
              user_lat: origin.lat,
              user_lng: origin.lng,
              budget_min: result.budget_unlimited ? null : (nextIntent.budgetMin ?? null),
              budget: result.budget_unlimited ? null : (nextIntent.budget ?? null),
              radius_m: result.radius_unlimited ? null : (nextIntent.radiusM ?? null),
              required_dish: nextIntent.foodName ?? null,
              place_name: nextIntent.placeName ?? null,
              preference: nextIntent.preference ?? null,
              allergies: mergedAllergies,
              all_candidates: Boolean(result.suggested_foods?.length || nextIntent.preference || nextIntent.sortOrder || nextIntent.openAt != null),
            });
            if (requestId !== chatRequestId.current) return;
            setServerResults(rankedRes.places);
          } catch {
            if (requestId !== chatRequestId.current) return;
            setServerResults(null);
          }

          setTurns((t) => [...t, { role: "bot", text: "Danh sách quán", list: true }]);
          setActiveId(null);
          setListSort("best");
          void remember(clean, {
            campus: activeCampus,
            budget: nextIntent.budget ?? null,
            radiusM: nextIntent.radiusM ?? null,
          });
        }
      } else {
        // Chế độ offline vẫn sử dụng Regex cũ.
        const result = replyFor(clean, intent);
        const lim = clean.toLowerCase().match(/(?:chỉ|còn|còn lại|lấy|gợi ý|hiện|tối đa|top|cho (?:mình|tôi|em|tui))\s+(?:lại\s+)?(\d{1,2})\s*quán|(?<![\d.,])(\d{1,2})\s*quán\s+(?:thôi|thui|là đủ|là được|đủ rồi)/);
        if (lim) setResultLimit(Math.min(20, Math.max(1, Number(lim[1] ?? lim[2]))));

        setIntent(result.intent);
        setChatFilter({
          suggestedFoods: [],
          food: result.intent.foodName ?? "",
          place: result.intent.placeName ?? "",
        });

        setTurns((t) => [...t, { role: "bot", text: result.say }]);

        if (result.ready) {
          applyIntent(result.intent);
          setTurns((t) => [...t, { role: "bot", text: "Danh sách quán", list: true }]);
          setActiveId(null);
          setListSort("best");
        }
      }
    } catch {
      if (requestId !== chatRequestId.current) return;
      setTurns((t) => [
        ...t,
        { role: "bot", text: "Không thể xử lý yêu cầu. Bạn hãy kiểm tra kết nối backend." },
      ]);
    } finally {
      if (requestId === chatRequestId.current) setChatBusy(false);
    }
  }

  function reloadPlaces() {
    if (useApi) {
      void loadFromApi().then(() => {
        setActiveId(null);
        setRegenMsg("Đã tải lại danh sách quán.");
        setTimeout(() => setRegenMsg(""), 3000);
      });
      return;
    }
    const next = generatePlaces();
    setPlaces(next);
    setActiveId(null);
    setRouteCoords([]);
    setRouteMeta(null);
    setRegenMsg(`Đã tạo ${next.length} quán mẫu mới (chế độ offline).`);
    setTimeout(() => setRegenMsg(""), 3000);
  }


  const locMsg = (r: { approx_location: boolean; location_source: string }) =>
    r.location_source === "client"
      ? "Đã lưu đúng vị trí bạn ghim."
      : r.location_source === "maps_link"
        ? "Đã lấy vị trí chính xác từ link Google Maps."
        : "Đã định vị theo địa chỉ (chính xác tới số nhà).";

  /** Định vị địa chỉ để xem trước; chỉ tự ghim khi chính xác tới số nhà. */
  async function locateContribAddress() {
    const address = contribAddress.trim();
    if (address.length < 4) {
      setContribMsg("Nhập địa chỉ trước khi tìm trên bản đồ.");
      return;
    }
    setContribGeoBusy(true);
    try {
      const r = await geocodePreview(address, campus);
      if (!r.found) {
        setContribPinHint({ lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 });
        setContribMsg("Không tìm thấy địa chỉ này gần trường — hãy ghim tay trên bản đồ.");
      } else if (r.precision === "house") {
        setContribPin({ lat: r.lat, lng: r.lng });
        setContribPinHint({ lat: r.lat, lng: r.lng, zoom: 18 });
        setContribMsg(`Đã tìm thấy: ${r.label}. Kiểm tra ghim có đúng cửa quán không, kéo để chỉnh nếu cần.`);
      } else {
        // chỉ tới đường/khu vực: KHÔNG tự ghim, đưa bản đồ tới gần đó để người dùng ghim
        const hint = r.precision === "street" ? { lat: r.lat, lng: r.lng, zoom: 17 }
          : { lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 };
        setContribPinHint(hint);
        setContribMsg(r.precision === "street"
          ? "Địa chỉ chỉ định vị được tới tuyến đường — hãy bấm đúng cửa quán trên bản đồ."
          : "Địa chỉ chỉ định vị được tới phường/quận (lệch nhiều) — hãy ghim tay trên bản đồ.");
      }
    } catch (e) {
      setContribMsg(e instanceof Error ? e.message : "Không định vị được địa chỉ.");
    } finally {
      setContribGeoBusy(false);
    }
  }

    async function toggleSavedPlace(placeId: number) {
        if (!user) return;
        if (useApi) {
            try {
                const res = await toggleSaveApi(placeId);
                setSaved(await apiFetchSaves());
                if (res.saved) setPickerPlaceId(placeId);     // vừa lưu -> hỏi danh sách con
                else setCollections(await fetchCollections()); // vừa bỏ lưu -> server đã gỡ khỏi danh sách con
            } catch (e) {
                setApiError(e instanceof Error ? e.message : "Lỗi lưu quán");
            }
        } else {
            setSaved(toggleSave(user.id, placeId));
        }
    }

    async function addToCollection(collectionId: number) {
        if (pickerPlaceId == null) return;
        await toggleInCollectionApi(collectionId, pickerPlaceId);
        setCollections(await fetchCollections());
        setPickerPlaceId(null);
    }

    async function createCollectionAndAdd(name: string) {
        if (pickerPlaceId == null) return;
        const col = await createCollectionApi(name);
        await toggleInCollectionApi(col.id, pickerPlaceId);
        setCollections(await fetchCollections());
        setPickerPlaceId(null);
    }
    async function removeCollection() {
        if (!deleteTarget) return;
        setDeleting(true);
        setDeleteErr("");
        try {
            await deleteCollectionApi(deleteTarget.id);
            setCollections((prev) => prev.filter((c) => c.id !== deleteTarget.id));
            if (activeCollection === deleteTarget.id) setActiveCollection(null);
            setDeleteTarget(null);
        } catch (e) {
            setDeleteErr(e instanceof Error ? e.message : "Không xóa được danh sách");
        } finally {
            setDeleting(false);
        }
    }

    async function changeName(name: string) {
        if (!user) return;
        if (useApi) {
            const res = await updateNameApi(name);
            setUser({ ...user, name: res.user.name });
        } else {
            const next = renameUser(user.id, name);
            if (next) setUser(next);
        }
    }
  function clearMenuFiles() {
    setMenuFiles((prev) => {
      prev.forEach((m) => URL.revokeObjectURL(m.url));
      return [];
    });
  }

  async function addMenuFiles(list: File[]) {
    const room = Math.max(0, 10 - menuFiles.length);
    const picked = list.filter((f) => f.type.startsWith("image/")).slice(0, room);
    if (list.length > picked.length) setContribMsg("Tối đa 10 ảnh cho mỗi menu.");
    const shrunk = await Promise.all(picked.map((f) => shrinkImage(f)));
    setMenuFiles((prev) =>
      [...prev, ...shrunk.map((file) => ({ file, url: URL.createObjectURL(file) }))].slice(0, 10),
    );
  }

  function removeMenuFile(i: number) {
    setMenuFiles((prev) => {
      if (prev[i]) URL.revokeObjectURL(prev[i].url);
      return prev.filter((_, j) => j !== i);
    });
  }

  async function runScan() {
    if (menuFiles.length === 0) return;
    setScanBusy(true);
    setContribMsg("");
    try {
      const res = await scanMenuImages(menuFiles.map((m) => m.file));
      const dishes = res.dishes || [];
      setScannedDishes(dishes);
      if (res.restaurant_hint && !contribName.trim()) setContribName(String(res.restaurant_hint));
      if (res.address_hint && !contribAddress.trim()) setContribAddress(String(res.address_hint));
      setScanMeta({
        phone: res.phone ?? "",
        hours: res.hours ?? "",
        notes: (res.notes ?? []).join("\n"),
      });
      setContribMsg(
        `Đã đọc được ${dishes.length} món từ ${res.images} ảnh. Kiểm tra rồi bấm Gửi (khoảng giá sẽ tự tính).`,
      );
    } catch (err) {
      setContribMsg(err instanceof Error ? err.message : "Scan menu thất bại");
    } finally {
      setScanBusy(false);
    }
  }

  async function submitSurvey(a: SurveyAnswers): Promise<UserPreference> {
    let p: UserPreference;
    if (user && useApi) {
      p = await saveSurveyApi(a);                     // server tính + lưu MySQL
    } else {
      p = preferenceFromChoices(a);                   // khách: không gọi API
      guestAnswers.current = a;                     // đã lưu xong, không cần giữ nữa
    }
    setPref(p);
    return p;
  }

  const NAV = {
    back: { label: "← Đổi câu trước", value: "__back" },
    skip: { label: "Bỏ qua lúc này", value: "__skip" },
    none: { label: "Không", value: "__none" },
  };

    const ASK_ALLERGY =
    'Câu 3: Cảm ơn bạn! Bạn có thành phần nào khiến bạn dị ứng hoặc khó chịu khi ăn không? Gõ vào ô chat bên dưới (cách nhau bằng dấu phẩy)';

  const q1Choices = () => [
    { label: FACTOR_LABEL.price, value: "price" },
    { label: FACTOR_LABEL.distance, value: "distance" },
    { label: FACTOR_LABEL.quality, value: "quality" },
    { label: "Sao cũng được", value: "any" },
    NAV.skip,
  ];

  const q2Choices = (q1: SurveyChoice) => [
    ...(["price", "distance", "quality"] as SurveyFactor[])
      .filter((f) => f !== q1)
      .map((f) => ({ label: FACTOR_LABEL[f], value: f })),
    { label: "Sao cũng được", value: "any" },
    NAV.back,
  ];

  const q1Turn = (intro = ""): ChatTurn => ({
    role: "bot",
    text: `${intro}Câu 1: Bạn muốn kết quả tìm kiếm ưu tiên yếu tố nào nhất?`,
    choices: q1Choices(),
  });
  const q2Turn = (q1: SurveyChoice): ChatTurn => ({
    role: "bot",
    text: "Câu 2: Hãy chọn yếu tố phụ để mình đưa ra lựa chọn tốt hơn cho bạn",
    choices: q2Choices(q1),
  });
  const q3Turn = (): ChatTurn => ({
    role: "bot",
    text: ASK_ALLERGY,
    choices: [NAV.back, NAV.none],
  });
    const surveyRedoHint = user
        ? "bấm vào ảnh đại diện ở góc phải trên cùng → Khảo sát"
        : "menu ☰ bên trái → Khảo sát";
  function startSurvey(first: boolean, customIntro?: string) {
    pendingRandom.current = false; // khảo sát mở từ menu / lần đầu thì không tự random
    setSurveyStage("q1");
    setSurveyAns({ q1: "any", q2: null });
    setScreen("chat");
    const intro =
      customIntro ??
      (first
        ? "Chào bạn mới! Trước khi chúng ta bắt đầu việc lựa chọn quán, bạn hãy thực hiện bài khảo sát này để giúp mình tìm quán phù hợp với bạn nhất! (Bạn có thể thực hiện lại bất kỳ lúc nào bạn muốn)\n\n"
        : "");
    setTurns((t) => [...t, q1Turn(intro)]);
  }

  function goBack(label: string) {
    const echo: ChatTurn = { role: "user", text: label };
    if (surveyStage === "q3" && surveyAns.q1 !== "any") {
      setSurveyStage("q2");
      setSurveyAns((a) => ({ ...a, q2: null }));
      setTurns((t) => [...t, echo, q2Turn(surveyAns.q1)]);
    } else if (surveyStage === "q3" || surveyStage === "q2") {
      setSurveyStage("q1");
      setSurveyAns({ q1: "any", q2: null });
      setTurns((t) => [...t, echo, q1Turn()]);
    }
  }

  function skipSurvey(label: string) {
    setSurveyStage(null);
    setSurveyAns({ q1: "any", q2: null });
    setTurns((t) => [...t, { role: "user", text: label }]);
    if (pendingRandom.current) {
      pendingRandom.current = false;
      setTurns((t) => [...t, { role: "bot", text: "Ok, mình bốc quán theo ưu tiên hiện tại nhé." }]);
      suggestRandom({ pref, reset: true, echo: false });
      return;
    }
      setTurns((t) => [
          ...t,
          { role: "bot", text: `Ok, mình bỏ qua khảo sát. Bạn có thể làm lại bất cứ lúc nào (${surveyRedoHint}).` },
      ]);
  }

  function pickChoice(value: string, label: string) {
    if (value === "__skip") return skipSurvey(label);
    if (value === "__back") return goBack(label);
    if (value === "__none") {
       if (surveyStage === "q3") void finishSurvey("không"); // finishSurvey tự thêm bong bóng user + lưu khảo sát
       return;
    }
    if (surveyStage === "q1") {
      const q1 = value as SurveyChoice;
      setSurveyAns({ q1, q2: null });
      if (q1 === "any") {
        setSurveyStage("q3");
        setTurns((t) => [...t, { role: "user", text: label }, q3Turn()]);
      } else {
        setSurveyStage("q2");
        setTurns((t) => [...t, { role: "user", text: label }, q2Turn(q1)]);
      }
    } else if (surveyStage === "q2") {
      setSurveyAns((a) => ({ ...a, q2: value as SurveyChoice }));
      setSurveyStage("q3");
      setTurns((t) => [...t, { role: "user", text: label }, q3Turn()]);
    }
  }

  async function finishSurvey(text: string) {
    const none = /^(không|khong|ko|no|k)$/i.test(text.trim());
    const answers: SurveyAnswers = {
      q1: surveyAns.q1,
      q2: surveyAns.q1 === "any" ? null : surveyAns.q2 ?? "any",
      allergies_text: none ? "" : text,
    };
    setTurns((t) => [...t, { role: "user", text }]);
    setDraft("");
    try {
      const newPref = await submitSurvey(answers);
      setSurveyStage(null);
      if (pendingRandom.current) {
        pendingRandom.current = false;
        setTurns((t) => [
          ...t,
          { role: "bot", text: "Cảm ơn bạn! Dựa trên khảo sát vừa rồi, mình bốc quán cho bạn ngay đây." },
        ]);
        suggestRandom({ pref: newPref, reset: true, echo: false });
        return;
      }
        setTurns((t) => [
            ...t,
            {
                role: "bot",
                text: `Vậy là chúng ta đã sẵn sàng bắt đầu rồi! Bạn có thể làm lại bài khảo sát (${surveyRedoHint}) để thay đổi cách mình tìm kiếm, hoặc nói thẳng với mình trong đoạn chat nhé.` +
                    (user ? "" : "\n\nĐăng nhập để lưu kết quả khảo sát cho các lần sau nhé!"),
            },
        ]);
    } catch (e) {
      setTurns((t) => [
        ...t,
        {
          role: "bot",
          text: `Không lưu được khảo sát: ${e instanceof Error ? e.message : "lỗi"}. Bạn gõ lại dị ứng để thử lần nữa.`,
        },
      ]);
    }
  }

    async function submitContribution(e: React.SyntheticEvent) {
    e.preventDefault();
    if (!user) {
      setContribMsg("Cần đăng nhập để đóng góp quán.");
      setPage("login");
      return;
    }
    const pMin = contribMin.trim() === "" ? undefined : Number(contribMin);
    const pMax = contribMax.trim() === "" ? undefined : Number(contribMax);
    if (pMin !== undefined && pMax !== undefined && pMax < pMin) {
      setContribMsg("Giá max phải ≥ giá min.");
      return;
    }
    if (!useApi && !contribPin) {
      setContribMsg("Hãy ghim vị trí quán trên bản đồ trước khi lưu.");
      return;
    }
    setContribBusy(true);
    setContribMsg("");
    try {
      if (useApi) {
        const menuMeta = scanMeta
          ? {
            phone: scanMeta.phone.trim() || undefined,
             hours: menuMode === "scan" ? scanMeta.hours.trim() || undefined : undefined,
            notes: scanMeta.notes.trim() || undefined,
          }
          : undefined;
        // Có ghim -> gửi toạ độ ghim (chính xác nhất). Không ghim -> server định vị theo link/địa chỉ,
        // nếu chỉ chính xác tới đường/khu vực server trả 422 needs_pin để người dùng ghim.
        const payload = {
          name: contribName.trim(),
          campus,
          ...(contribPin ? { lat: contribPin.lat, lng: contribPin.lng } : {}),
          maps_url: contribMapsUrl.trim() || undefined,
          price_min: pMin,
          price_max: pMax,
          cuisine: contribCuisine.trim(),
          address: contribAddress.trim(),
          hours: contribHours.trim(),
          note: contribNote.trim() || undefined,
          menu_meta: menuMeta,
        };
        const dishesToSend = scannedDishes.filter((d) => d.name.trim())
        if (scannedDishes.length > 0) {
          const res = await contributeWithMenu({
            ...payload,
            dishes: scannedDishes.map((d) => ({
              name: d.name.trim(),
              price: d.price,
              category: d.category ?? undefined,
              note: d.note ?? undefined,
              ingredients: (d.ingredients_text ?? "")
                .split(/[,;]/)
                .map((s) => s.trim())
                .filter(Boolean),
            })),
            menu_meta: scanMeta
              ? {
                  phone: scanMeta.phone.trim() || undefined,
                  hours: scanMeta.hours.trim() || undefined,
                  notes: scanMeta.notes.trim() || undefined,
                }
              : undefined,
          });
          setContribMsg(
            `Đã lưu quán #${res.id} + ${res.dishes_saved} món. ${locMsg(res)}`,
          );
        } else {
          const res = await contributePlace(payload);
          setContribMsg(`Đã lưu quán (id=${res.id}). ${locMsg(res)}`);
        }
        setScannedDishes([]);
        clearMenuFiles();
        setScanMeta(null);
        await loadFromApi();
      } else {
        const list = addContribution({
          name: contribName.trim(),
          campus,
          lat: contribPin!.lat,
          lng: contribPin!.lng,
          price_min: pMin ?? 0,
          price_max: pMax ?? pMin ?? 0,
          cuisine: contribCuisine.trim(),
          address: contribAddress.trim(),
          hours: contribHours.trim(),
          note: contribNote.trim() || undefined,
          authorName: user.name,
        });
        setPlaces((prev) => {
          const mapped = list.map((c) => ({
            id: c.id,
            name: c.name,
            campus: c.campus,
            lat: c.lat,
            lng: c.lng,
            price_min: c.price_min,
            price_max: c.price_max,
            cuisine: c.cuisine,
            address: c.address,
            hours: c.hours,
          }));
          const ids = new Set(mapped.map((m) => m.id));
          return [...mapped, ...prev.filter((p) => !ids.has(p.id))];
        });
        setContribMsg("Đã lưu quán.");
      }
      setContribName("");
      setContribPin(null);
      setContribPinHint(null);
      setContribNote("");
      setContribMapsUrl("");
      setContribMin("");
      setContribMax("");
      if (!useApi) setTab("list");
    } catch (err) {
      const d = err instanceof ApiError ? (err.detail as { code?: string; lat?: number | null; lng?: number | null; precision?: string | null } | null) : null;
      if (d?.code === "needs_pin") {
        setContribPinHint(d.lat != null && d.lng != null && d.precision === "street"
          ? { lat: d.lat, lng: d.lng, zoom: 17 }
          : { lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 });
      }
      setContribMsg(err instanceof Error ? err.message : "Lỗi gửi đóng góp");
    } finally {
      setContribBusy(false);
    }
  }

  function WelcomeGate({ onLogin, onSurvey }: { onLogin: () => void; onSurvey: () => void }) {
    return (
      <div className="sv-overlay" role="dialog" aria-modal="true">
        <div className="sv-card">
          <h3>Chào mừng đến HCMUS Ăn Gì!</h3>
          <p className="sv-intro">
            Làm một bài khảo sát ngắn để mình tìm quán hợp với bạn nhất. Bạn muốn bắt đầu thế nào?
          </p>
          <button type="button" className="sv-opt" onClick={onLogin}>
            <strong>Đăng nhập</strong>
            <br />
            <span className="muted">Kết quả khảo sát được lưu cho các lần sau</span>
          </button>
          <button type="button" className="sv-opt" onClick={onSurvey}>
            <strong>Khảo sát ngay</strong>
            <br />
            <span className="muted">Không cần tài khoản. Đăng nhập sau để lưu kết quả</span>
          </button>
        </div>
      </div>
    );
  }

 const safeActiveInfo: ApiPlaceInfo = useMemo(() => {
  const placeIsVeg = active ? isVegetarianLabel(`${active.name} ${active.cuisine}`) : false;
  return {
    ...activeInfo,
    dishes: activeInfo.dishes.filter((d) =>
      !isDishAllergic(d, allAllergies, browsingDirectory ? undefined : intent.preference, placeIsVeg)
    ),
  };
}, [activeInfo, allAllergies, browsingDirectory, intent.preference, active]);

  if (page === "login") {

    return (
      <LoginPage
        useApi={useApi}
        onBack={() => setPage("home")}
        onDone={(u) => {
          setUser(u);
          setEntered(true);
          setPage("home");
        }}
      />
    );
    }
  if (!entered && !user) {
    return (
      <WelcomeGate
        onLogin={() => setPage("login")}
        onSurvey={() => {
          setEntered(true);
          startSurvey(true);
        }}
      />
    );
  }
    if (screen === "profile" && user) {
        return (
            <ProfilePage
                name={user.name}
                email={user.email}
                avatarUrl={avatarUrl}
                canEdit={useApi}
                onBack={() => setScreen("chat")}
                onAvatarChange={setAvatarUrl}
                onNameChange={changeName}
            />
        );
    }

  if (screen === "chat" || (screen === "place" && active)) {
    // Mở từ khung chat trên màn rộng -> khung bên phải; còn lại giữ trang riêng như cũ
    const sidePanel = screen === "place" && !!active && wideScreen && placeReturn === "chat";
    // bản đồ kết quả: màn rộng, đang ở chat, đã có danh sách quán và không mở chi tiết quán
    const lastListTurn = [...turns].reverse().find((t) => t.list);
    const mapPlaces = lastListTurn
      ? (lastListTurn.picks
          ? lastListTurn.picks.map((id) => chatResults.find((p) => p.id === id)).filter((p): p is (typeof chatResults)[number] => !!p)
          : chatResults.slice(0, resultLimit ?? 15))
      : [];
    const canShowMap = wideScreen && screen === "chat" && mapPlaces.length > 0;
    const sideMap = canShowMap && mapOpen;
    const openPlace = (id: number, mode: PlaceMode) => {
      const p = places.find((x) => x.id === id);
      if (p) setViewed(addViewed(viewedKey, p));
      setActiveId(id);
      setPlaceMode(mode);
      setPlaceReturn("chat");
      setScreen("place");
    };
    return (
      <>
        {/* ẩn (không huỷ) khung chat khi đang ở trang quán → quay lại vẫn còn danh sách */}
        <div style={{ display: screen === "chat" || sidePanel ? "contents" : "none" }}>
          <ChatHome
            sidePlaceId={sidePanel ? active.id : null}
            busy={chatBusy}
            listLimit={resultLimit ?? 15}
            showStarter={!chatStarted}
            criteria={criteria}
            onRemoveCriterion={removeCriterion}
            listSort={listSort}
            onListSort={setListSort}
            recent={recentViewed}
            nudge={nudge}
            sideMapOpen={sideMap}
            canShowMap={canShowMap}
            onShowMap={() => setMapOpen(true)}
            onHoverPlace={setHoverId}
            onNewChat={startNewChat}
            userName={user?.name ?? null}
            userAvatar={avatarUrl}
            onProfile={() => setScreen("profile")}
            turns={turns}
            distanceStatus={straightMode ? "Đang tính theo đường chim bay." : !walkMap ? "Đang tính quãng đi bộ thật…" : ranked.some((p) => p.distanceKind === "straight") ? "Một số quán chưa tính được đường đi bộ — hiện đường chim bay (≈)." : undefined}
            results={chatResults}
            ratings={ratings}
            onOpenPlace={openPlace}
                    onSuggest={startRandomFlow}
                    onReroll={() => suggestRandom()}
                    onSurvey={() => startSurvey(false)}
                    onChoice={pickChoice}
            draft={draft}
            onDraft={setDraft}
            onSend={(t) => void sendChat(t)}
            onLogin={() => setPage("login")}
            onLogout={() => {
                doLogout();
            }}
            onNavigate={(to: NavTarget) => {
              if (to === "chat") return;
              if (to === "list") setDirectoryHistoryFilter(false);
              setTab(to);
              setScreen("classic");
            }}
          />
        </div>
        {sideMap && (
          <ResultsMapPanel
            campus={campus}
            places={mapPlaces}
            hoverId={hoverId}
            onPick={(id) => openPlace(id, "detail")}
            onClose={() => setMapOpen(false)}
          />
        )}
        {screen === "place" && active && (
          <PlacePage
            key={sidePanel ? "panel" : "page"}
            variant={sidePanel ? "panel" : "page"}
            mode={placeMode}
            place={active}
            campus={campus}
            rating={ratings[active.id]}
            reviews={activeReviews}
            info={<PlaceInfoText place={active} info={safeActiveInfo} />}
            isAdmin={isAdmin}
            route={{ coords: routeCoords, meta: routeMeta, loading: routeLoading, error: routeError }}
            onBack={() => setScreen(placeReturn === "classic" ? "classic" : "chat")}
            onSwitch={setPlaceMode}
            loc={userLoc}
            onBigMap={() => {
              setTab("list");
              setScreen("classic");
            }}
            onSubmitReview={
              user
                ? async (rating, text) => {
                    if (useApi) {
                      const res = await apiPostReview(active.id, rating, text);
                      const placeId = active.id;
                      void apiFetchReviews(placeId).then((rs) => setPlaceReviews({ placeId, list: rs.map(mapReview) })).catch(() => {});
                      void fetchReviewSummary().then(setRatingSummary).catch(() => {});
                      const revs = await apiFetchReviews();
                      setReviews(
                        revs.map((r) => ({
                          id: r.id,
                          placeId: r.place_id,
                          authorName: r.author_name,
                          rating: r.rating,
                          body: r.body,
                          moderationStatus: r.moderation_status ?? "clean",
                          createdAt: String(r.created_at),
                        })),
                      );
                      return res.moderation_status;
                    } else {
                      const next = addReview({
                        placeId: active.id,
                        authorName: user.name,
                        rating,
                        body: text,
                      });
                      setReviews(next);
                      return next[0]?.moderationStatus ?? "clean";
                    }
                  }
                : undefined
            }
            saved={saved.includes(active.id)}
            canSave={!!user}
            onToggleSave={() => void toggleSavedPlace(active.id)}
            onNeedLogin={() => setPage("login")}
          />
            )}
            {pickerPlaceId != null && (() => {
                const p = places.find((x) => x.id === pickerPlaceId);
                return (
                    <CollectionPicker
                        placeId={pickerPlaceId}
                        placeName={p?.name ?? "quán"}
                        collections={collections}
                        onPick={addToCollection}
                        onCreate={createCollectionAndAdd}
                        onClose={() => setPickerPlaceId(null)}   // X: giữ quán ở danh sách chung
                    />
                );
            })()}
      </>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Sinh viên HCMUS</p>
          <h1 className="title">Ăn gì gần trường</h1>
        </div>
        <div className="row">
          <button type="button" className="chip" onClick={() => setScreen("chat")}>
            ← Trò chuyện
          </button>
          <button type="button" className="chip" title="Tải lại quán" onClick={reloadPlaces}>
            <RefreshCw size={16} style={{ marginRight: 6, verticalAlign: "middle" }} />
            Tải quán mới
          </button>
                  {user ? (
                      <AccountMenu
                          name={user.name}
                          avatarUrl={avatarUrl}
                          size={40}
                          showName={false}
                          onProfile={() => setScreen("profile")}
                          onMine={() => setTab("me")}
                          onSurvey={() => startSurvey(false)}
                          onLogout={doLogout}
                      />
                  ) : (
                      <button className="btn-primary" type="button" onClick={() => setPage("login")}>
                          Đăng nhập
                      </button>
                  )}
        </div>
      </header>
      
      {apiError && <p className="error">{apiError}</p>}
      {regenMsg && <p className="muted">{regenMsg}</p>}

      {/* BỐ CỤC MỚI: CỘT TRÁI NỘI DUNG CHÍNH - CỘT PHẢI THANH DANH MỤC (KHÔNG MAP, KHÔNG LỌC KHU VỰC) */}
      <div className="stage-no-map">
        {/* CỘT TRÁI: NỘI DUNG CHÍNH */}
        <main className="main-content-panel">
          {tab === "list" && (
            <div className="ds-quan-container">
              {/* Hàng trên cùng: Ô Tìm kiếm + Nút Thêm mới quán ăn */}
              <div className="ds-quan-toolbar">
                <input
                  className="field grow"
                  type="search"
                  value={directoryQuery}
                  onChange={(e) => setDirectoryQuery(e.target.value)}
                  placeholder="Tìm tên quán, món, địa chỉ…"
                  aria-label="Tìm quán"
                />
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setTab("contribute")}
                >
                  + Thêm mới quán ăn
                </button>
              </div>

              {/* Thanh thông tin số lượng & Sắp xếp */}
              <div className="ds-sort-bar">
                <span className="muted">{ranked.length} quán</span>
                <select
                  className="field select"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortKey)}
                  aria-label="Sắp xếp"
                >
                  <option value="near">Gần nhất</option>
                  <option value="price_asc">Giá thấp → cao</option>
                  <option value="price_desc">Giá cao → thấp</option>
                </select>
              </div>

              {/* Danh sách thẻ quán chia 2 cột */}
              <div className="ds-card-list">
                {ranked.map((p) => {
                  const pReviews = reviews.filter((r) => r.placeId === p.id);
                  const ratingAvg =
                    pReviews.length > 0
                      ? (
                          pReviews.reduce((sum, r) => sum + r.rating, 0) /
                          pReviews.length
                        ).toFixed(1)
                      : null;

                  const cleanAddress = splitAddress(p.address).address;
                  const previewDishes = (
                    p as Place & { dishes?: { name: string; price?: number }[] }
                  ).dishes?.slice(0, 3);

                  return (
                    <div
                      key={p.id}
                      role="button"
                      tabIndex={0}
                      className={
                        activeId === p.id
                          ? "ds-place-card is-on"
                          : "ds-place-card"
                      }
                      onClick={() => {
                          setActiveId(p.id);
                          setPlaceMode("detail");
                          setPlaceReturn("classic");
                          setScreen("place");
                          }}
                      onKeyDown={(e) => {
                         if (e.key === "Enter") {
                           setActiveId(p.id);
                           setPlaceMode("detail");
                           setPlaceReturn("classic");
                           setScreen("place");
                              }
                          }}
                    >
                      {/* Cột trái: Hình + Tên quán + Giá + Sao + Địa chỉ */}
                      <div className="ds-card-left">
                        <div className="ds-thumb">
                          {(p as Place & { image_url?: string }).image_url ? (
                            <img
                              src={
                                (p as Place & { image_url?: string }).image_url
                              }
                              alt={p.name}
                            />
                          ) : (
                            <span className="ds-thumb-placeholder">🍜</span>
                          )}
                        </div>

                        <div className="ds-info">
                          <strong className="ds-place-name">{p.name}</strong>
                          <span className="ds-place-price">{priceText(p)}</span>
                          <span className="ds-place-meta">
                            <span className="ds-rating">
                              {ratingAvg ? `${ratingAvg} ★` : "Chưa có ★"}
                            </span>
                            {" · "}
                            <span>Địa chỉ: {cleanAddress || "Đang cập nhật"}</span>
                          </span>
                        </div>
                      </div>

                      {/* Cột phải: Món tiêu biểu + Giá */}
                      {/* Cột phải: Món tiêu biểu */}
                      <div className="ds-card-right">
                       {p.dish_names && p.dish_names.length > 0 ? (
                        <ul className="ds-dish-list">
                         {p.dish_names.slice(0, 3).map((dishName, idx) => (
                          <li key={idx} className="ds-dish-item">
                           <span className="ds-dish-name">• {dishName}</span>
                          </li>
                         ))}
                       </ul>
                     ) : (
                        <div className="ds-no-dishes">
                          <div>Loại: {p.cuisine}</div>
                          <div className="muted">Bấm vào quán để xem chi tiết menu</div>
                        </div>
                      )}
                    </div>
                    </div>
                  );
                })}
              </div>

              {ranked.length === 0 && (
                <p className="muted">
                  {directoryQuery.trim()
                    ? `Không tìm thấy quán khớp "${directoryQuery.trim()}".`
                    : "Chưa có quán nào trong danh sách."}
                </p>
              )}
            </div>
          )}

          {tab === "chat" && (
            <div className="chat">
              <div className="thread">
                {turns.map((t, i) => (
                  <p key={i} className={t.role === "bot" ? "bubble bot" : "bubble me"}>
                    {t.text}
                  </p>
                ))}
              </div>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  sendChat(draft);
                }}
              >
                <input
                  className="field grow"
                  value={draft}
                  placeholder="Quận 5, dưới 35k, 400m"
                  onChange={(e) => setDraft(e.target.value)}
                />
                <button className="btn-primary icon" type="submit" aria-label="Gửi">
                  <Send size={18} />
                </button>
              </form>
            </div>
          )}

          {tab === "contribute" && (
            <ContributeForm
              campus={campus}
              userName={user?.name ?? null}
              useApi={useApi}
              cuisines={places.map((p) => p.cuisine)}
              onLogin={() => setPage("login")}
              onSavedApi={async () => { await loadFromApi(); }}
              onSavedOffline={(list) => {
                setPlaces((prev) => {
                  const mapped = list.map((c) => ({
                    id: c.id, name: c.name, campus: c.campus, lat: c.lat, lng: c.lng,
                    price_min: c.price_min, price_max: c.price_max, cuisine: c.cuisine, address: c.address, hours: c.hours,
                  }));
                  const ids = new Set(mapped.map((m) => m.id));
                  return [...mapped, ...prev.filter((p) => !ids.has(p.id))];
                });
              }}
              onOpenPlace={(id) => {
                setActiveId(id);
                setPlaceMode("detail");
                setPlaceReturn("classic");
                setScreen("place");
              }}
            />
          )}

          {tab === "me" && (
            <div className="stack">
              {!user && (
                <>
                  <p className="muted">
                    Đăng nhập để lưu quán và lịch sử
                    {useApi ? "" : " (localStorage)."}
                  </p>
                  <button className="btn-primary" type="button" onClick={() => setPage("login")}>
                    Đăng nhập / đăng ký
                  </button>
                </>
              )}
              {user && (
                <>
                 <h2 className="section">Quán đã lưu ({savedPlaces.length})</h2>
                                  {useApi && collections.length > 0 && (
                                      <div className="row wrap">
                                          <button type="button" className={activeCollection === null ? "chip is-on" : "chip"}
                                              onClick={() => setActiveCollection(null)}>Tất cả</button>
                                          {collections.map((c) => {
                                              const on = activeCollection === c.id;
                                              return (
                                                  <span key={c.id} className={on ? "col-chip is-on" : "col-chip"}>
                                                      <button type="button" className="col-chip-main" onClick={() => setActiveCollection(c.id)}>
                                                          {c.name} ({c.place_ids.length})
                                                      </button>
                                                      {on && (
                                                          <button type="button" className="col-chip-del"
                                                              aria-label={`Xóa danh sách ${c.name}`} title="Xóa danh sách"
                                                              onClick={() => { setDeleteErr(""); setDeleteTarget(c); }}>
                                                              <Trash2 size={14} />
                                                          </button>
                                                      )}
                                                  </span>
                                              );
                                          })}
                                      </div>
                                  )}
                  {savedPlaces.length === 0 && (
                    <p className="muted">Chưa lưu quán nào. Mở một quán và bấm biểu tượng dấu trang.</p>
                  )}
                  {viewSaved ? (
                    <SavedPlaceDetail
                      place={viewSaved}
                      onBack={() => setViewSavedId(null)}
                      onUnsave={async () => {
                        if (!window.confirm(`Bỏ lưu "${viewSaved.name}"?`)) return;
                        await toggleSavedPlace(viewSaved.id);
                        setViewSavedId(null);
                      }}
                    />
                  ) : (
                    savedPlaces
                      .filter((p) => activeCollection === null ||
                      collections.find((c) => c.id === activeCollection)?.place_ids.includes(p.id))
                      .map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        className="card"
                        onClick={() => setViewSavedId(p.id)}
                      >
                        <strong>{p.name}</strong>
                        <span>
                          {p.cuisine} · {priceText(p)}
                        </span>
                        <span>{splitAddress(p.address).address}</span>
                      </button>
                    ))
                  )}
                  <h2 className="section">Lịch sử</h2>
                  {history.length === 0 && <p className="muted">Chưa có lịch sử.</p>}
                  {history.map((h) => (
                    <button
                      key={h.id}
                      type="button"
                      className="card"
                      onClick={() => {
                        setCampus(h.campus as CampusId);
                        setDirectoryHistoryFilter(true);
                        setDirectoryQuery("");
                        setBudgetMin(null);
                        setBudget(h.budget);
                        setRadius(h.radiusM);
                        setTab("list");
                      }}
                    >
                      <strong>{h.query}</strong>
                      <span>
                        {h.campus === "q5" ? "Quận 5" : "Làng ĐH"} · {h.budget == null ? "Không giới hạn giá" : vnd(h.budget)} · {h.radiusM == null ? "Không giới hạn bán kính" : `${h.radiusM}m`}
                      </span>
                    </button>
                  ))}
                  <button
                    type="button"
                    className="chip"
                    onClick={() =>
                      void remember(`Thủ công ${CAMPUSES[campus].short} ${budget == null ? "không giới hạn giá" : vnd(budget)} · ${radius == null ? "không giới hạn bán kính" : `${radius}m`}`)
                    }
                  >
                    Lưu lần tìm hiện tại
                  </button>
                </>
              )}
            </div>
          )}

                  {deleteTarget && (
                      <div className="sv-overlay" role="alertdialog" aria-modal="true"
                          onClick={() => !deleting && setDeleteTarget(null)}>
                          <div className="sv-card" onClick={(e) => e.stopPropagation()}>
                              <h3>Xóa danh sách "{deleteTarget.name}"?</h3>
                              {deleteErr && <p className="error">{deleteErr}</p>}
                              <div className="row">
                                  <button type="button" className="chip grow" disabled={deleting}
                                      onClick={() => setDeleteTarget(null)}>Giữ lại</button>
                                  <button type="button" className="btn-danger grow" disabled={deleting}
                                      onClick={() => void removeCollection()}>
                                      {deleting ? "Đang xóa…" : "Xóa danh sách"}
                                  </button>
                              </div>
                          </div>
                      </div>
                  )}
        </main>
      </div>
      </div>
  );
}

function LoginPage({
  useApi,
  onBack,
  onDone,
}: {
  useApi: boolean;
  onBack: () => void;
  onDone: (u: User) => void;
}) {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

    async function submit(e: React.SyntheticEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (useApi) {
        try {
          const cred =
            mode === "up"
              ? await createUserWithEmailAndPassword(fbAuth, email, password)
              : await signInWithEmailAndPassword(fbAuth, email, password);
          if (mode === "up") {
            await updateProfile(cred.user, { displayName: name });
            await sendEmailVerification(cred.user);
          }
          const data = await loginWithFirebaseToken(await cred.user.getIdToken(true));
          onDone(data.user);
        } catch (err) {
          const code = (err as { code?: string }).code;
          const notInFirebase =
            code === "auth/invalid-credential" || code === "auth/user-not-found";
          if (mode === "in" && notInFirebase) {
            // Có thể là tài khoản cũ (trước khi có Firebase): thử mật khẩu cũ trên MySQL
            const legacy = await apiLogin(email, password);
            try {
              const cred = await createUserWithEmailAndPassword(fbAuth, email, password);
              await sendEmailVerification(cred.user);
            } catch {
              /* đã có trên Firebase thì bỏ qua */
            }
            onDone(legacy.user);
            return;
          }
          if (code === "auth/email-already-in-use") {
            throw new Error('Email này đã có tài khoản. Hãy bấm "Đã có tài khoản? Đăng nhập".');
          }
          throw err;
        }
      } else {
        const res = mode === "up" ? signUp(email, password, name) : signIn(email, password);
        if (!res.ok) setError(res.error);
        else onDone(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi đăng nhập");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login-page">
      <div className="login-card">
        <button type="button" className="chip" onClick={onBack}>
          ← Về trang chính
        </button>
        <h1 className="title">HCMUS Ăn Gì</h1>
        <p className="muted">
          {/* {useApi
            ? "Tài khoản lưu trên MySQL qua API Python."
            : "Chế độ offline — tài khoản chỉ trên trình duyệt này."} */}
        </p>
        <form className="stack" onSubmit={submit}>
          {mode === "up" && (
            <input
              className="field"
              placeholder="Tên hiển thị"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          )}
          <input
            className="field"
            type="email"
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <input
            className="field"
            type="password"
            placeholder="Mật khẩu"
            minLength={6}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          {error && <p className="error">{error}</p>}
          <button className="btn-primary" type="submit" disabled={busy}>
                      {busy ? (
                          <span className="btn-loading"><Loader2 size={18} className="spin" /> Loading…</span>
                      ) : mode === "up" ? "Tạo tài khoản" : "Đăng nhập"}
          </button>
          <button type="button" className="chip" onClick={() => setMode(mode === "up" ? "in" : "up")}>
            {mode === "up" ? "Đã có tài khoản? Đăng nhập" : "Chưa có? Đăng ký"}
          </button>
        </form>
      </div>
    </main>
  );
}

function priceText(p: { price_min: number; price_max: number }) {
  if (!(p.price_max > 0)) return "Chưa rõ giá";
  return p.price_min === p.price_max ? vnd(p.price_min) : `${vnd(p.price_min)}–${vnd(p.price_max)}`;
}

/** Gom món theo nhóm (giữ thứ tự xuất hiện). Món không nhóm → "Khác" nếu quán có nhóm khác. */
function groupDishes(dishes: ApiDish[]): [string, ApiDish[]][] {
  const hasCats = dishes.some((d) => d.category);
  const map = new Map<string, ApiDish[]>();
  for (const d of dishes) {
    const k = d.category || (hasCats ? "Khác" : "");
    map.set(k, [...(map.get(k) ?? []), d]);
  }
  return [...map.entries()];
}

function buildInfoText(place: Place, info: ApiPlaceInfo): string {
  const split = splitAddress(place.address);
  const address = split.address;
  const note = place.note || split.note;
  const m = info.menu_meta;
  const lines = [
    place.name,
    `Loại món: ${place.cuisine}`,
    `Khoảng giá: ${priceText(place)}`,
    `Giờ mở: ${place.hours || "Chưa rõ"}`,
    `Địa chỉ: ${address}`,
  ];
  if (note) lines.push(`Ghi chú: ${note}`);
  if (m?.phone) lines.push(`SĐT: ${m.phone}`);
  if (m?.hours && m.hours !== place.hours) lines.push(`Giờ ghi trên menu: ${m.hours}`);
  if (m?.notes) lines.push(`Lưu ý của quán: ${m.notes.replace(/\n+/g, "; ")}`);
  if (info.dishes.length) {
    lines.push("", `MENU (${info.dishes.length} món)`);
    for (const [cat, items] of groupDishes(info.dishes)) {
      if (cat) lines.push(`# ${cat}`);
      for (const d of items) {
        lines.push(
          `- ${d.name}${d.note ? ` (${d.note})` : ""}: ${d.price != null ? vnd(d.price) : "chưa rõ giá"}`,
        );
      }
    }
  }
  return lines.join("\n");
}

function MenuBlock({ dishes }: { dishes: ApiDish[] }) {
  const [openId, setOpenId] = useState<number | null>(null);
  if (dishes.length === 0) return <p className="muted">Chưa có menu cho quán này.</p>;
  return (
    <div className="menu-text">
      <strong>Menu ({dishes.length} món) · bấm vào món để xem thành phần</strong>
      {groupDishes(dishes).map(([cat, items]) => (
        <div key={cat || "_"} className="menu-group">
          {cat && <em className="menu-cat">{cat}</em>}
          <ul>
            {items.map((d) => {
              const open = openId === d.id;
              const ings = d.ingredients ?? [];
              return (
                <li key={d.id}>
                  <button
                    type="button"
                    className="dish-btn"
                    aria-expanded={open}
                    onClick={() => setOpenId(open ? null : d.id)}
                  >
                    <span>
                      {d.name}
                      {d.note ? ` (${d.note})` : ""}
                    </span>
                    <span>{d.price != null ? vnd(d.price) : "—"}</span>
                  </button>
                  {open && (
                    <div className="dish-ings">
                      <strong>Thành phần</strong>
                      {ings.length ? (
                        <div className="ing-tags">
                          {ings.map((x) => (
                            <span key={x} className="ing-tag">{x}</span>
                          ))}
                        </div>
                      ) : (
                        <p className="muted">Chưa có thông tin thành phần.</p>
                      )}
                      <p className="muted">
                        Do người đóng góp nhập, chỉ để tham khảo. Nếu dị ứng nặng, hãy hỏi lại quán.
                      </p>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

/** Thông tin quán dạng text: loại món, giá, giờ, địa chỉ, SĐT, ghi chú, menu theo nhóm. */
function PlaceInfoText({ place, info }: { place: Place; info: ApiPlaceInfo }) {
  const split = splitAddress(place.address);
  const address = split.address;
  const note = place.note || split.note;
  const m = info.menu_meta;
  const [copied, setCopied] = useState(false);
  return (
    <div className="info-text">
      <strong>Thông tin quán</strong>
      <dl>
        <dt>Loại món</dt>
        <dd>{place.cuisine}</dd>
        <dt>Khoảng giá</dt>
        <dd>{priceText(place)}</dd>
        <dt>Giờ mở</dt>
        <dd>{place.hours || "Chưa rõ"}</dd>
        {m?.hours && m.hours !== place.hours && (
          <>
            <dt>Giờ ghi trên menu</dt>
            <dd>{m.hours}</dd>
          </>
        )}
        <dt>Địa chỉ</dt>
        <dd>{address}</dd>
        {note && (
          <>
            <dt>Ghi chú</dt>
            <dd>{note}</dd>
          </>
        )}
        {m?.phone && (
          <>
            <dt>SĐT</dt>
            <dd>
              <a href={`tel:${m.phone.replace(/[^\d+]/g, "")}`}>{m.phone}</a>
            </dd>
          </>
        )}
        {m?.notes && (
          <>
            <dt>Lưu ý của quán</dt>
            <dd style={{ whiteSpace: "pre-line" }}>{m.notes}</dd>
          </>
        )}
      </dl>
      <MenuBlock dishes={info.dishes} />
      <button
        type="button"
        className="chip"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(buildInfoText(place, info));
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          } catch {
            /* trình duyệt chặn clipboard */
          }
        }}
      >
        {copied ? "Đã sao chép" : "Sao chép thông tin (text)"}
      </button>
    </div>
  );
}

function SavedPlaceDetail({
  place,
  onBack,
  onUnsave,
}: {
  place: SavedPlace;
  onBack: () => void;
  onUnsave: () => void;
}) {
  return (
    <div className="detail">
      <button type="button" className="chip" onClick={onBack}>
        ← Danh sách đã lưu
      </button>
      <h2 className="section">{place.name}</h2>
      <div className="row wrap">
        <a className="chip" target="_blank" rel="noreferrer" href={mapsSearchUrl(place.address)}>
          Xem địa chỉ trên Google Maps
        </a>
        <a className="chip" target="_blank" rel="noreferrer" href={mapsPinUrl(place.lat, place.lng)}>
          Xem theo vị trí đã định vị
        </a>
        <button type="button" className="chip" onClick={onUnsave}>
          Bỏ lưu quán
        </button>
      </div>
      <PlaceInfoText place={place} info={{ dishes: place.dishes, menu_meta: place.menu_meta ?? null }} />
    </div>
  );
}