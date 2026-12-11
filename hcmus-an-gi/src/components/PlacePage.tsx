import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ArrowLeft, Check, Pencil, X } from "lucide-react";
import { CampusMap } from "./CampusMap";
import { CAMPUSES, gateById, walkMinutes, type CampusId } from "../lib/campuses";
import { distanceLabel } from "../lib/walking";
import { mapsPinUrl, mapsSearchUrl } from "../lib/maps";
import type { Place } from "../lib/places-data";
import type { Review } from "../lib/storage";
import { apiEnabled, avatarSrc, fetchMyReviews, type MyReviews, renamePlaceAdmin, resetPlaceImageApi, softDeleteOne, submitPlacePhoto, uploadPlaceImage } from "../lib/api";
import { shrinkImage } from "../lib/image";
import AlleyDirections from "./AlleyDirections";
import { PlaceTrust } from "./PlaceTrust";
import { AddMenuPanel } from "./AddMenuPanel";
import AlleyContribute from "./AlleyContribute";
import type { Directions } from "../lib/alleyApi";
import { getApiUser } from "../lib/api";
import type { UserLocation } from "../lib/useUserLocation";
import { walkMinutesFromMeters } from "../lib/geo";   
import { Bookmark } from "lucide-react";
import {
    addCuratedReview, deleteCuratedReview, fetchCuratedReviews,
    SOURCE_LABEL, SOURCE_COLOR, MAIN_SOURCES, EXTRA_SOURCE_GROUPS, sourceLabel,
    type CuratedReview, type ReviewSource
} from "../lib/api";
import { createPortal } from "react-dom";

/** Enter trong ô 1 dòng không tự gửi form; trong textarea Enter = xuống hàng. Chỉ gửi bằng nút. */
function blockEnterSubmit(e: React.KeyboardEvent<HTMLFormElement>) {
  if (e.key !== "Enter") return;
  const t = e.target as HTMLElement;
  if (t instanceof HTMLTextAreaElement) { e.stopPropagation(); return; }
  if (t instanceof HTMLInputElement) e.preventDefault();
}

/** 5 ngôi sao (cùng kiểu sao vàng ở thẻ quán), tô theo điểm 1–5 của đánh giá nguồn ngoài. */
function StarRow({ value }: { value: number }) {
  const n = Math.round(Math.max(0, Math.min(5, Number(value) || 0)));
  return (
    <span className="hx-review-stars" role="img" aria-label={`${n}/5 sao`} title={`${n}/5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <svg key={i} viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 2l3.1 6.6 7.2.9-5.3 5 1.4 7.1L12 18l-6.4 3.6L7 14.5l-5.3-5 7.2-.9z"
            fill={i <= n ? "#e8b100" : "#cdbfb0"} />
        </svg>
      ))}
    </span>
  );
}


export type PlaceMode = "detail" | "route";

/** Bản đồ lỗi (mất mạng, server tile sập) thì chỉ ô bản đồ báo lỗi, không làm trắng cả app */
export class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(err: unknown) { console.warn("[CampusMap]", err); }
  render() {
    return this.state.failed
      ? <p className="hx-muted" style={{ padding: "1rem" }}>Không tải được bản đồ. Bạn dùng các link Google Maps bên dưới nhé.</p>
      : this.props.children;
  }
}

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
  /** "panel": khung chi tiết bên phải khung chat (desktop), không có header riêng */
  variant?: "page" | "panel";
  /** số món đang có trong menu + gọi lại khi người dùng bổ sung menu xong */
  dishCount?: number;
  onMenuAdded?: () => Promise<void> | void;
  /** admin vừa ẩn (xóa mềm) quán này -> App đóng trang quán + tải lại danh sách */
  onDeleted?: () => void;
    onNeedLogin: () => void;
isAdmin: boolean; // user hiện tại có phải admin không (để hiển thị curated reviews)
  /** admin vừa đổi / bỏ ảnh quán -> App cập nhật danh sách (url null = về icon mặc định) */
  onImageChange?: (placeId: number, url: string | null) => void;
  /** admin vừa đổi tên quán -> App cập nhật danh sách */
  onNameChange?: (placeId: number, name: string) => void;
};

/** Ảnh quán ở đầu trang chi tiết. Admin đổi ảnh trực tiếp; người dùng gửi ảnh -> chờ admin duyệt. */
function PlacePhoto({ placeId, name, url, canEdit, canSubmit, loggedIn, onNeedLogin, onChange }: {
    placeId: number; name: string; url?: string | null; canEdit: boolean;
    /** người dùng thường được gửi ảnh chờ duyệt (cần backend) */
    canSubmit: boolean; loggedIn: boolean; onNeedLogin: () => void;
    onChange?: (placeId: number, url: string | null) => void;
}) {
    const fileRef = useRef<HTMLInputElement>(null);
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState("");
    const [bad, setBad] = useState(false);
    useEffect(() => { setBad(false); setMsg(""); }, [url, placeId]);

    async function pick(file?: File) {
        if (!file) return;
        setBusy(true);
        setMsg("");
        try {
            const small = await shrinkImage(file, 1200);
            if (!canEdit) {
                const res = await submitPlacePhoto(placeId, small);
                setMsg(res.replaced
                    ? "Đã thay ảnh bạn gửi trước đó, vẫn đang chờ admin duyệt."
                    : "Đã gửi ảnh, ảnh sẽ hiện sau khi admin duyệt. Cảm ơn bạn!");
                return;
            }
            const res = await uploadPlaceImage(placeId, small);
            onChange?.(placeId, res.image_url);
            setMsg("Đã cập nhật ảnh quán.");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi tải ảnh");
        } finally {
            setBusy(false);
        }
    }

    async function reset() {
        setBusy(true);
        setMsg("");
        try {
            await resetPlaceImageApi(placeId);
            onChange?.(placeId, null);
            setMsg("Đã về ảnh mặc định.");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi");
        } finally {
            setBusy(false);
        }
    }

    const src = avatarSrc(url);
    const hasPhoto = Boolean(src) && !bad;
    if (!hasPhoto && !canEdit && !canSubmit) return null;

    return (
        <div className="hx-place-photo">
            {hasPhoto ? (
                <img src={src!} alt={name} onError={() => setBad(true)} />
            ) : (
                <div className="hx-place-photo-empty" aria-hidden="true">🍜</div>
            )}
            {!canEdit && canSubmit && (
                <div className="hx-place-photo-actions">
                    <input ref={fileRef} type="file" accept="image/*" hidden
                        onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
                    <button type="button" className="hx-back-btn" disabled={busy}
                        onClick={() => (loggedIn ? fileRef.current?.click() : onNeedLogin())}>
                        {busy ? "Đang gửi…" : hasPhoto ? "Gửi ảnh khác cho quán" : "Gửi ảnh quán"}
                    </button>
                    {msg ? <span className="hx-muted">{msg}</span>
                        : <span className="hx-muted">Ảnh sẽ được admin duyệt trước khi hiện.</span>}
                </div>
            )}
            {canEdit && (
                <div className="hx-place-photo-actions">
                    <input ref={fileRef} type="file" accept="image/*" hidden
                        onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
                    <button type="button" className="hx-switch" disabled={busy} onClick={() => fileRef.current?.click()}>
                        {busy ? "Đang xử lý…" : hasPhoto ? "Đổi ảnh quán" : "Thêm ảnh quán"}
                    </button>
                    {url && (
                        <button type="button" className="hx-back-btn" disabled={busy} onClick={() => void reset()}>
                            Dùng ảnh mặc định
                        </button>
                    )}
                    {msg && <span className="hx-muted">{msg}</span>}
                </div>
            )}
        </div>
    );
}

/** "2026-12-01" -> "01/12/2026" */
function formatDate(iso: string): string {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
    return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

/** Tên quán ở thanh trên. Admin bấm ✏️ để sửa tại chỗ (Enter lưu, Esc hủy). */
function PlaceTitle({ placeId, name, canEdit, onChange }: {
    placeId: number; name: string; canEdit: boolean; onChange?: (placeId: number, name: string) => void;
}) {
    const [editing, setEditing] = useState(false);
    const [value, setValue] = useState(name);
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState("");
    useEffect(() => { setEditing(false); setValue(name); setMsg(""); }, [placeId, name]);

    async function save() {
        const v = value.replace(/\s+/g, " ").trim();
        if (v.length < 2) { setMsg("Tên quán cần ít nhất 2 ký tự"); return; }
        if (v === name) { setEditing(false); return; }
        setBusy(true);
        setMsg("");
        try {
            const res = await renamePlaceAdmin(placeId, v);
            onChange?.(placeId, res.name);
            setEditing(false);
            setMsg(res.warning ? `Đã đổi tên. Lưu ý: ${res.warning}` : "");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Không đổi được tên");
        } finally {
            setBusy(false);
        }
    }

    if (!editing) {
        return (
            <div className="hx-page-title-wrap">
                <h2 className="hx-page-title">
                    {name}
                    {canEdit && (
                        <button type="button" className="hx-title-edit" title="Sửa tên quán (admin)"
                            aria-label="Sửa tên quán" onClick={() => { setValue(name); setEditing(true); setMsg(""); }}>
                            <Pencil size={15} />
                        </button>
                    )}
                </h2>
                {msg && <span className="hx-title-msg">{msg}</span>}
            </div>
        );
    }
    return (
        <div className="hx-page-title-wrap">
            <form className="hx-title-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
                <input className="field" autoFocus maxLength={180} value={value} disabled={busy}
                    aria-label="Tên quán mới" onChange={(e) => setValue(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setEditing(false); setMsg(""); } }} />
                <button type="submit" className="hx-title-edit" disabled={busy} title="Lưu tên"><Check size={16} /></button>
                <button type="button" className="hx-title-edit" disabled={busy} title="Hủy"
                    onClick={() => { setEditing(false); setMsg(""); }}><X size={16} /></button>
            </form>
            {msg && <span className="hx-title-msg error">{msg}</span>}
        </div>
    );
}

/** Admin: ẩn (xóa mềm) quán ngay tại trang quán. Khôi phục được ở trang Duyệt → Xóa quán. */
function AdminDeleteButton({ placeId, placeName, onDeleted }: { placeId: number; placeName: string; onDeleted: () => void }) {
    const [open, setOpen] = useState(false);
    const [reason, setReason] = useState("");
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState("");
    async function run() {
        setBusy(true);
        setErr("");
        try {
            await softDeleteOne(placeId, reason.trim() || undefined);
            onDeleted();
        } catch (e) {
            setErr(e instanceof Error ? e.message : "Không xóa được");
        } finally {
            setBusy(false);
        }
    }
    if (!open) {
        return (
            <div className="adm-del-btn">
                <button type="button" className="chip adm-danger" onClick={() => setOpen(true)}>🗑 Xóa quán (admin)</button>
            </div>
        );
    }
    return (
        <div className="adm-del-btn hx-confirm" role="alertdialog" aria-label="Xác nhận xóa quán">
            <span>Ẩn “{placeName}” khỏi HEANA? Có thể khôi phục ở trang Duyệt → Xóa quán.</span>
            <input className="field" maxLength={300} value={reason} placeholder="Lý do (VD: quán đã đóng cửa)" onChange={(e) => setReason(e.target.value)} />
            <button type="button" className="alley-btn" disabled={busy} onClick={() => void run()}>{busy ? "Đang xóa…" : "Xóa quán"}</button>
            <button type="button" className="alley-link" disabled={busy} onClick={() => { setOpen(false); setErr(""); }}>Hủy</button>
            {err && <span className="error">{err}</span>}
        </div>
    );
}

/** Popup chọn nguồn phụ (GrabFood, ShopeeFood, Threads…) hoặc tự nhập tên nguồn. */
function SourcePickerModal({ current, currentName, onPick, onClose }: {
    current: ReviewSource; currentName: string;
    onPick: (src: ReviewSource, name?: string) => void; onClose: () => void;
}) {
    const [custom, setCustom] = useState(current === "other" ? currentName : "");
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [onClose]);
    return createPortal(
        <div className="sv-overlay" role="dialog" aria-modal="true" aria-label="Chọn nguồn đánh giá" onClick={onClose}>
            <div className="sv-card src-picker" onClick={(e) => e.stopPropagation()}>
                <button type="button" className="col-x" aria-label="Đóng" onClick={onClose}><X size={20} /></button>
                <h3>Chọn nguồn khác</h3>
                {EXTRA_SOURCE_GROUPS.map((g) => (
                    <div key={g.title} className="src-group">
                        <p className="src-group-title">{g.title}</p>
                        <div className="src-grid">
                            {g.items.map((k) => (
                                <button key={k} type="button"
                                    className={k === current ? "src-opt is-on" : "src-opt"}
                                    style={{ ["--src" as string]: SOURCE_COLOR[k] ?? "#8a7a6a" }}
                                    onClick={() => onPick(k)}>
                                    <span className="src-dot" />{SOURCE_LABEL[k]}
                                </button>
                            ))}
                        </div>
                    </div>
                ))}
                <form className="src-group" onSubmit={(e) => { e.preventDefault(); if (custom.trim()) onPick("other", custom.trim()); }}>
                    <p className="src-group-title">Nguồn khác nữa? Tự nhập tên</p>
                    <div className="row">
                        <input className="field grow" maxLength={60} value={custom} autoFocus={current === "other"}
                            placeholder="VD: Voz, Blog Ăn gì quận 5…" onChange={(e) => setCustom(e.target.value)} />
                        <button type="submit" className="btn-primary" disabled={!custom.trim()}>Dùng</button>
                    </div>
                </form>
            </div>
        </div>,
        document.body,
    );
}

/** Chip nhãn nguồn, có màu nhận diện */
function SourceChip({ r }: { r: Pick<CuratedReview, "source" | "source_name"> }) {
    return (
        <span className="chip src-chip" style={{ ["--src" as string]: SOURCE_COLOR[r.source] ?? "#8a7a6a" }}>
            {sourceLabel(r)}
        </span>
    );
}

function CuratedReviews({ placeId, isAdmin }: { placeId: number; isAdmin: boolean }) {
    const [list, setList] = useState<CuratedReview[]>([]);
    const [source, setSource] = useState<ReviewSource>("google_maps");
    const [sourceName, setSourceName] = useState(""); // tên tự nhập khi source = "other"
    const [pickerOpen, setPickerOpen] = useState(false);
    const [author, setAuthor] = useState("");
    const [rating, setRating] = useState("");
    const [body, setBody] = useState("");
    const [url, setUrl] = useState("");
    const [reviewedAt, setReviewedAt] = useState(""); // YYYY-MM-DD, ngày đánh giá ở nguồn gốc
    const [confirmId, setConfirmId] = useState<number | null>(null); // đánh giá đang chờ xác nhận xóa
    const [err, setErr] = useState("");
    const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

    const load = () => fetchCuratedReviews(placeId).then(setList).catch(() => setList([]));
    useEffect(() => { if (apiEnabled()) void load(); }, [placeId]);

    if (!apiEnabled()) return null;
    if (!isAdmin && list.length === 0) return null; // chưa có thì ẩn luôn với user thường

    async function submit(e: React.SyntheticEvent) {
        e.preventDefault();
        setErr("");
        try {
            await addCuratedReview({
                place_id: placeId, source, source_name: source === "other" ? sourceName.trim() || undefined : undefined,
                author_name: author.trim() || undefined,
                rating: rating ? Number(rating) : null, body: body.trim(), source_url: url.trim() || undefined,
                reviewed_at: reviewedAt || undefined,
            });
            setBody(""); setAuthor(""); setRating(""); setUrl(""); setReviewedAt("");
            await load();
        } catch (e) { setErr(e instanceof Error ? e.message : "Lỗi"); }
    }

    return (
        <>
            <h3 className="hx-page-h3">Đánh giá tổng hợp từ các nguồn</h3>
            {list.map((r) => (
                <p key={r.id} className="hx-review-line">
                    <SourceChip r={r} />
                    <strong>{r.author_name}</strong>{r.rating ? <> · <StarRow value={r.rating} /></> : null}
                    {r.reviewed_at && <span className="muted"> · {formatDate(r.reviewed_at)}</span>} — <span className="hx-review-body">{r.body}</span>
                    {r.source_url && <> <a target="_blank" rel="noreferrer" href={r.source_url}>(nguồn)</a></>}
                    {isAdmin && (confirmId === r.id ? (
                        <span className="hx-confirm" role="alertdialog" aria-label="Xác nhận xóa">
                            Xóa đánh giá này? Không khôi phục được.
                            <button type="button" className="alley-btn"
                                onClick={async () => {
                                    try { await deleteCuratedReview(r.id); await load(); }
                                    catch (e) { setErr(e instanceof Error ? e.message : "Không xóa được"); }
                                    finally { setConfirmId(null); }
                                }}>Xóa</button>
                            <button type="button" className="alley-link"
                                onClick={() => setConfirmId(null)}>Hủy</button>
                        </span>
                    ) : (
                        <button type="button" className="alley-link" style={{ marginLeft: 8 }}
                            onClick={() => setConfirmId(r.id)}>Xóa</button>
                    ))}
                </p>
            ))}
            {isAdmin && (
                <form className="stack" onSubmit={submit} onKeyDown={blockEnterSubmit}>
                    <div className="src-row" role="radiogroup" aria-label="Nguồn đánh giá">
                        {MAIN_SOURCES.map((k) => (
                            <button key={k} type="button" role="radio" aria-checked={source === k}
                                className={source === k ? "src-opt is-on" : "src-opt"}
                                style={{ ["--src" as string]: SOURCE_COLOR[k] ?? "#8a7a6a" }}
                                onClick={() => setSource(k)}>
                                <span className="src-dot" />{SOURCE_LABEL[k]}
                            </button>
                        ))}
                        {MAIN_SOURCES.includes(source) ? (
                            <button type="button" className="src-opt src-more" onClick={() => setPickerOpen(true)}>Khác…</button>
                        ) : (
                            <button type="button" role="radio" aria-checked className="src-opt is-on"
                                style={{ ["--src" as string]: SOURCE_COLOR[source] ?? "#8a7a6a" }}
                                title="Bấm để đổi nguồn" onClick={() => setPickerOpen(true)}>
                                <span className="src-dot" />{sourceLabel({ source, source_name: sourceName })} ▾
                            </button>
                        )}
                    </div>
                    {pickerOpen && (
                        <SourcePickerModal current={source} currentName={sourceName}
                            onClose={() => setPickerOpen(false)}
                            onPick={(k, name) => { setSource(k); setSourceName(name ?? ""); setPickerOpen(false); }} />
                    )}
                    <input className="field" placeholder="Tên người đánh giá" value={author} onChange={(e) => setAuthor(e.target.value)} />
                    <input className="field" type="number" min={1} max={5} placeholder="Số sao (tùy chọn)" value={rating} onChange={(e) => setRating(e.target.value)} />
                    <input className="field" placeholder="Link nguồn (tùy chọn)" value={url} onChange={(e) => setUrl(e.target.value)} />
                    <label className="hx-date-field">
                        Ngày đánh giá trên nguồn (tùy chọn)
                        <input className="field" type="date" max={today} value={reviewedAt}
                            onChange={(e) => setReviewedAt(e.target.value)} />
                    </label>
                    <textarea className="field" rows={3} required minLength={2} maxLength={1000}
                        placeholder="Nội dung đánh giá (Enter để xuống hàng)" value={body} onChange={(e) => setBody(e.target.value)} />
                    {err && <p className="error">{err}</p>}
                    <button className="btn-primary" type="submit">Thêm đánh giá</button>
                </form>
            )}
        </>
    );
}

/** Trang riêng của 1 quán: "Chi tiết" hoặc "Chỉ đường" (mở từ popup trong chat). */
export function PlacePage({
    mode, place, campus, rating, reviews, info, route, loc, onBack, onSwitch, saved, canSave, onToggleSave, onNeedLogin, onSubmitReview, isAdmin, variant = "page", dishCount = 0, onMenuAdded, onDeleted, onImageChange, onNameChange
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
  const panel = variant === "panel";
  return (
    <div className={panel ? "hx-side" : "hx-app"} role={panel ? "complementary" : undefined} aria-label={panel ? `Thông tin ${place.name}` : undefined}>
      {!panel && (
        <header className="hx-header">
          <h1 className="hx-logo">HCMUS ĂN GÌ</h1>
        </header>
      )}

      <div className="hx-page">
              <div className="hx-page-bar">
                  <button type="button" className="hx-back-btn" onClick={onBack} title={panel ? "Đóng (Esc)" : undefined}>
                      {panel ? <><X size={18} /> Đóng</> : <><ArrowLeft size={18} /> Quay lại</>}
                  </button>
                  <PlaceTitle placeId={place.id} name={place.name} canEdit={apiEnabled() && isAdmin} onChange={onNameChange} />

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
            <PlacePhoto placeId={place.id} name={place.name} url={place.image_url}
              canEdit={apiEnabled() && isAdmin} canSubmit={apiEnabled()} loggedIn={canSave}
              onNeedLogin={onNeedLogin} onChange={onImageChange} />
            <p className="hx-page-sub">
              <span>{rating ? `${rating.avg.toFixed(1)}/5 ★ · ${rating.count} lượt` : "Chưa có đánh giá"}</span>
              <span>
                {place.distanceKind === "walking"
                  ? <>Cách {gateById(place.gateId)?.name ?? `cổng ${origin.short}`} {distanceLabel(place.meters, "walking")} · {walkMinutes(place.meters)} phút</>
                  : <>Cách {origin.short} {distanceLabel(place.meters, place.distanceKind)}</>}
              </span>
                      </p>
            {info}
            {apiEnabled() && (
              <AddMenuPanel key={place.id} placeId={place.id} placeName={place.name} dishCount={dishCount}
                loggedIn={canSave} onNeedLogin={onNeedLogin} onAdded={() => onMenuAdded?.()} />
            )}
            {apiEnabled() && (
              <PlaceTrust placeId={place.id} loggedIn={canSave} isAdmin={isAdmin} onNeedLogin={onNeedLogin} />
            )}
            {apiEnabled() && isAdmin && (
              <AdminDeleteButton key={`del-${place.id}`} placeId={place.id} placeName={place.name} onDeleted={() => onDeleted?.()} />
            )}
            <h3 className="hx-page-h3">Đánh giá</h3>
            {reviews.length === 0 && <p className="hx-muted">Chưa có đánh giá nào.</p>}
            {reviews.slice(0, 10).map((r) => (
              <p key={r.id} className="hx-review-line">
                <strong>{r.authorName}</strong> · <StarRow value={r.rating} />
                <ModerationBadge status={r.moderationStatus} /> — <span className="hx-review-body">{r.body}</span>
              </p>
            ))}
            {onSubmitReview && (
              <QuickReviewBox key={`rv-${place.id}`} placeId={place.id} onSubmitReview={onSubmitReview} />
            )}
                      <CuratedReviews placeId={place.id} isAdmin={isAdmin} />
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
              <MapBoundary key={place.id}>
                <CampusMap
                  campus={campus}
                  places={[place]}
                  activeId={place.id}
                  routeCoords={mapCoords}
                  onPick={() => {}}
                />
              </MapBoundary>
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
                  <AlleyContribute placeId={place.id} campus={campus} placePos={{ lat: place.lat, lng: place.lng }} onDone={() => setShowForm(false)} />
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

const REVIEW_MAX = 500;

function QuickReviewBox({
  placeId,
  onSubmitReview,
}: {
  placeId: number;
  onSubmitReview: (rating: number, body: string) => Promise<"clean" | "spam" | "toxic" | null>;
}) {
  const [stars, setStars] = useState(5);
  const [text, setText] = useState("");
  const [lastFlag, setLastFlag] = useState<"clean" | "spam" | "toxic" | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // các đánh giá của chính mình ở quán này: tối đa `limit` lượt (mặc định 5)
  const [mine, setMine] = useState<MyReviews | null>(null);

  useEffect(() => {
    if (!apiEnabled()) return;
    let alive = true;
    setMine(null);
    fetchMyReviews(placeId).then((r) => { if (alive) setMine(r); }).catch(() => {});
    return () => { alive = false; };
  }, [placeId]);

  const limit = mine?.limit ?? 5;
  const used = mine?.count ?? 0;
  const full = !!mine && used >= limit;

  return (
    <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
      {mine && used > 0 && (
        <div className="hx-my-review">
          <p className="hx-my-review-head">
            <strong>Đánh giá của bạn</strong> · đã gửi {used}/{limit}
          </p>
          {mine.reviews.map((r) => (
            <p key={r.id} className="hx-my-review-body">
              <StarRow value={r.rating} /> <ModerationBadge status={r.moderation_status} /> — {r.body}
            </p>
          ))}
        </div>
      )}

      {full ? (
        <p className="hx-muted" style={{ margin: 0 }}>
          Bạn đã gửi đủ {limit} đánh giá cho quán này.
          {lastFlag && <> Lần gửi vừa rồi: <ModerationBadge status={lastFlag} /></>}
        </p>
      ) : (
        <form
          style={{ display: "flex", flexDirection: "column", gap: 8 }}
          onKeyDown={blockEnterSubmit}
          onSubmit={async (e) => {
            e.preventDefault();
            if (!text.trim() || busy) return;
            setBusy(true);
            setErr(null);
            try {
              const flag = await onSubmitReview(stars, text.trim());
              setLastFlag(flag);
              setText("");
              if (apiEnabled()) setMine(await fetchMyReviews(placeId).catch(() => mine));
            } catch (ex) {
              setErr(ex instanceof Error ? ex.message : "Gửi đánh giá thất bại");
            } finally {
              setBusy(false);
            }
          }}
        >
          {mine && (
            <p className="hx-muted" style={{ margin: 0 }}>
              Bạn còn {limit - used}/{limit} lượt đánh giá cho quán này.
            </p>
          )}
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
          <textarea
            className="field"
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Nhập thử feedback (clean / spam / toxic)... — Enter để xuống hàng"
            required
            minLength={4}
            maxLength={REVIEW_MAX}
          />
          <span className="hx-muted" style={{ alignSelf: "flex-end", fontSize: "0.8rem" }}>{text.length}/{REVIEW_MAX}</span>
          <button type="submit" className="btn-primary" disabled={busy} style={{ alignSelf: "flex-start" }}>
            {busy ? "Đang kiểm tra..." : "Gửi & kiểm tra feedback"}
          </button>
          {err && <p className="hx-muted" style={{ color: "#b42318", margin: 0 }}>{err}</p>}
          {lastFlag && (
            <p className="hx-muted">
              Kết quả phân loại vừa gửi: <ModerationBadge status={lastFlag} />
            </p>
          )}
        </form>
      )}
    </div>
  );
}
