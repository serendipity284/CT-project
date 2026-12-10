import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { CampusMap } from "./CampusMap";
import { CAMPUSES, gateById, walkMinutes, type CampusId } from "../lib/campuses";
import { distanceLabel } from "../lib/walking";
import { mapsPinUrl, mapsSearchUrl } from "../lib/maps";
import type { Place } from "../lib/places-data";
import type { Review } from "../lib/storage";
import { apiEnabled, fetchGoogleReviews } from "../lib/api";
import AlleyDirections from "./AlleyDirections";
import AlleyContribute from "./AlleyContribute";
import type { Directions } from "../lib/alleyApi";
import { getApiUser } from "../lib/api";
import type { UserLocation } from "../lib/useUserLocation";
import { walkMinutesFromMeters } from "../lib/geo";   
import { Bookmark } from "lucide-react";

export type PlaceMode = "detail" | "route";

type Props = {
  mode: PlaceMode;
  place: Place & { meters: number; distanceKind?: "walking" | "straight"; gateId?: string | null };
  campus: CampusId;
  rating?: { avg: number; count: number };
  reviews: Review[];
  /** Khối thông tin chi tiết (món, giá, giờ, địa chỉ, menu…) do App cung cấp */
  info: ReactNode;
  loc: UserLocation;
  route: {
    coords: [number, number][];
    meta: { distanceM: number; durationSec: number } | null;
    loading: boolean;
    error: string;
  };
  onBack: () => void;
  onSwitch: (m: PlaceMode) => void;
  onBigMap: () => void;
  onSubmitReview?: (rating: number, body: string) => Promise<"clean" | "spam" | "toxic" | null>;
  saved: boolean;
  canSave: boolean;          // đã đăng nhập chưa
  onToggleSave: () => void;
  onNeedLogin: () => void;
};

type GData = Awaited<ReturnType<typeof fetchGoogleReviews>>;

function GoogleReviews({ placeId }: { placeId: number }) {
  const [data, setData] = useState<GData | null>(null);
  const [status, setStatus] = useState<"loading" | "ok" | "err">("loading");

  useEffect(() => {
    if (!apiEnabled()) return;
    let cancelled = false;
    setStatus("loading");
    fetchGoogleReviews(placeId)
      .then((d) => { if (!cancelled) { setData(d); setStatus("ok"); } })
      .catch(() => { if (!cancelled) setStatus("err"); });
    return () => { cancelled = true; };
  }, [placeId]);

  if (!apiEnabled()) return null;
  return (
    <>
      <h3 className="hx-page-h3">Đánh giá từ Google</h3>
      {status === "loading" && <p className="hx-muted">Đang tải…</p>}
      {status === "err" && <p className="hx-muted">Không tải được đánh giá Google.</p>}
      {status === "ok" && data && !data.found && (
        <p className="hx-muted">Không tìm thấy quán này trên Google Maps.</p>
      )}
      {status === "ok" && data?.found && (
        <>
          <p className="hx-page-sub">
            <span>{data.rating?.toFixed(1)}/5 ★ · {data.count} lượt</span>
          </p>
          {data.reviews.map((r, i) => (
            <p key={i} className="hx-review-line">
              <strong>{r.author}</strong> · {r.rating}/5 · {r.when}
              {r.text ? ` — ${r.text}` : ""}
            </p>
          ))}
          {data.url && (
            <a className="hx-muted" target="_blank" rel="noreferrer" href={data.url}>
              Nguồn: Google Maps
            </a>
          )}
        </>
      )}
    </>
  );
}

/** Trang riêng của 1 quán: "Chi tiết" hoặc "Chỉ đường" (mở từ popup trong chat). */
export function PlacePage({
    mode, place, campus, rating, reviews, info, route, loc, onBack, onSwitch, saved, canSave, onToggleSave, onNeedLogin, onBigMap, onSubmitReview,
}: Props) {
  const origin = CAMPUSES[campus];
  const [alley, setAlley] = useState<Directions | null>(null);
  const [showForm, setShowForm] = useState(false);

  useEffect(() => { setAlley(null); setShowForm(false); }, [place.id]);

// Ghép chặng 1 (OSRM) + chặng 2 (các điểm mốc trong hẻm) thành một đường cho CampusMap
  const mapCoords = useMemo<[number, number][]>(() => {
    if (!alley) return route.coords;
    const s1 = alley.stage1_polyline as [number, number][];
    const s2 = alley.stage2.map((s) => [s.lng, s.lat] as [number, number]);
    const all = [...s1, ...s2];
    return all.length >= 2 ? all : route.coords;
  }, [alley, route.coords]);
  return (
    <div className="hx-app">
      <header className="hx-header">
        <h1 className="hx-logo">HCMUS ĂN GÌ</h1>
      </header>

      <div className="hx-page">
              <div className="hx-page-bar">
                  <button type="button" className="hx-back-btn" onClick={onBack}>
                      <ArrowLeft size={18} /> Quay lại
                  </button>
                  <h2 className="hx-page-title">{place.name}</h2>

                  <button
                      type="button"
                      className={saved ? "hx-save-icon is-saved" : "hx-save-icon"}
                      aria-pressed={saved}
                      aria-label={saved ? "Bỏ lưu quán" : canSave ? "Lưu quán" : "Đăng nhập để lưu quán"}
                      title={saved ? "Bỏ lưu quán" : canSave ? "Lưu quán" : "Đăng nhập để lưu quán"}
                      onClick={canSave ? onToggleSave : onNeedLogin}
                  >
                      <Bookmark size={18} fill={saved ? "currentColor" : "none"} />
                  </button>

                  <button
                      type="button"
                      className="hx-switch"
                      onClick={() => onSwitch(mode === "detail" ? "route" : "detail")}
                  >
                      {mode === "detail" ? "Chỉ đường" : "Chi tiết"}
                  </button>
              </div>

        {mode === "detail" ? (
          <div className="hx-page-body">
            <p className="hx-page-sub">
              <span>{rating ? `${rating.avg.toFixed(1)}/5 ★ · ${rating.count} lượt` : "Chưa có đánh giá"}</span>
              <span>
                {place.distanceKind === "walking"
                  ? <>Cách {gateById(place.gateId)?.name ?? `cổng ${origin.short}`} {distanceLabel(place.meters, "walking")} · {walkMinutes(place.meters)} phút</>
                  : <>Cách {origin.short} {distanceLabel(place.meters, place.distanceKind)}</>}
              </span>
                      </p>
            {info}
            <h3 className="hx-page-h3">Đánh giá</h3>
            {reviews.length === 0 && <p className="hx-muted">Chưa có đánh giá nào.</p>}
            {reviews.slice(0, 10).map((r) => (
              <p key={r.id} className="hx-review-line">
                <strong>{r.authorName}</strong> · {r.rating}/5
                <ModerationBadge status={r.moderationStatus} /> — {r.body}
              </p>
            ))}
            {onSubmitReview && (
              <QuickReviewBox onSubmitReview={onSubmitReview} />
            )}
            <GoogleReviews placeId={place.id} />
          </div>
        ) : (
          <div className="hx-page-body hx-route-body">
            <p className="hx-page-sub">
              {/* Có backend: dùng tổng quãng (cổng gần nhất -> cổng hẻm -> trong hẻm -> quán), khớp danh sách quán */}
              {alley?.total_distance_m ? (
                <span>
                  {alley.distance_kind === "straight" ? "≈ " : ""}Đi bộ khoảng <strong>{Math.round(alley.total_distance_m)} m</strong> ·{" "}
                  <strong>{walkMinutesFromMeters(alley.total_distance_m)} phút</strong>
                  {alley.start_label ? <> · từ {alley.start_label}</> : null}
                </span>
              ) : (
                <>
                  {route.loading && <span>Đang tính đường đi bộ…</span>}
                  {!route.loading && route.meta && (
                    <span>
                      Đi bộ khoảng <strong>{route.meta.distanceM} m</strong> ·{" "}
                      <strong>{walkMinutesFromMeters(route.meta.distanceM)} phút</strong>
                    </span>
                  )}
                </>
              )}
              {route.error && <span className="hx-muted">{route.error}</span>}
            </p>
          <div className="loc-bar">
            <button type="button" className="alley-btn" onClick={() => void loc.request()}
              disabled={loc.status === "loading"}>
              {loc.status === "loading" ? "Đang lấy vị trí…" : "📍 Dùng vị trí của tôi"}
            </button>
            {loc.status === "gps" && <span>Đang tính từ vị trí của bạn.</span>}
            {loc.status === "fallback" && <span className="hx-muted">Không lấy được GPS — tính từ {loc.origin.label}.</span>}
            {loc.status === "gps" && <button type="button" className="alley-link" onClick={loc.reset}>Về cổng trường</button>}
          </div>
            <div className="hx-bigmap">
              <CampusMap
                campus={campus}
                places={[place]}
                activeId={place.id}
                routeCoords={mapCoords}
                onPick={() => {}}
              />
            </div>
            {apiEnabled() && (
              <>
                <AlleyDirections
                  placeId={place.id}
                  origin={loc.origin}
                  onResult={(d) => setAlley(d)}
                  onNoData={() => setShowForm(true)}
                />
                {showForm && (getApiUser() ? (
                  <AlleyContribute placeId={place.id} campus={campus} onDone={() => setShowForm(false)} />
                ) : (
                  <p className="hx-muted">Đăng nhập để đóng góp đường đi trong hẻm.</p>
                ))}
              </>
            )}
            <div className="hx-links">
              <a target="_blank" rel="noreferrer"
                href={`https://www.google.com/maps/dir/?api=1&origin=${loc.origin.lat},${loc.origin.lng}&destination=${place.lat},${place.lng}&travelmode=walking`}>
                Mở Google Maps
              </a>
              <a target="_blank" rel="noreferrer" href={mapsSearchUrl(place.address)}>Theo địa chỉ</a>
              <a target="_blank" rel="noreferrer" href={mapsPinUrl(place.lat, place.lng)}>Theo vị trí</a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
export function ModerationBadge({ status }: { status?: "clean" | "spam" | "toxic" }) {
  const s = status ?? "clean";
  const styles: Record<"clean" | "spam" | "toxic", { bg: string; color: string; border: string; label: string }> = {
    clean: { bg: "#dcfce7", color: "#15803d", border: "#86efac", label: "CLEAN" },
    spam: { bg: "#fef9c3", color: "#a16207", border: "#fde047", label: "SPAM" },
    toxic: { bg: "#fee2e2", color: "#b91c1c", border: "#fca5a5", label: "TOXIC" },
  };
  const st = styles[s];
  return (
    <span
      style={{
        display: "inline-block",
        marginLeft: 8,
        padding: "1px 7px",
        fontSize: 11,
        fontWeight: 700,
        borderRadius: 999,
        backgroundColor: st.bg,
        color: st.color,
        border: `1px solid ${st.border}`,
        verticalAlign: "middle",
      }}
    >
      {st.label}
    </span>
  );
}

function QuickReviewBox({
  onSubmitReview,
}: {
  onSubmitReview: (rating: number, body: string) => Promise<"clean" | "spam" | "toxic" | null>;
}) {
  const [stars, setStars] = useState(5);
  const [text, setText] = useState("");
  const [lastFlag, setLastFlag] = useState<"clean" | "spam" | "toxic" | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <form
      style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 8 }}
      onSubmit={async (e) => {
        e.preventDefault();
        if (!text.trim() || busy) return;
        setBusy(true);
        try {
          const flag = await onSubmitReview(stars, text.trim());
          setLastFlag(flag);
          setText("");
        } finally {
          setBusy(false);
        }
      }}
    >
      <div style={{ display: "flex", gap: 6 }}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            className={stars === n ? "chip is-on" : "chip"}
            onClick={() => setStars(n)}
          >
            {n} ★
          </button>
        ))}
      </div>
      <input
        className="field"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Nhập thử feedback (clean / spam / toxic)..."
        required
        minLength={4}
      />
      <button type="submit" className="btn-primary" disabled={busy}>
        {busy ? "Đang kiểm tra..." : "Gửi & kiểm tra feedback"}
      </button>
      {lastFlag && (
        <p className="hx-muted">
          Kết quả phân loại vừa gửi: <ModerationBadge status={lastFlag} />
        </p>
      )}
    </form>
  );
}