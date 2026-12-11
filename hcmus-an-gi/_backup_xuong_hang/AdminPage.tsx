import { useCallback, useEffect, useState } from "react";
import {
  adminDeleteReview,
  adminQueueTotal,
  approvePhotoSubmission,
  approvePlace,
  avatarSrc,
  rejectPhotoSubmission,
  type AdminPhotoSubmission,
  fetchAdminQueue,
  rejectPlace,
  resolveReport,
  restoreReview,
  reviewMenuChange,
  type AdminFlaggedReview,
  type AdminMenuChange,
  type AdminPendingPlace,
  type AdminQueue,
  type AdminReport,
} from "../lib/api";
import { CAMPUSES, type CampusId } from "../lib/campuses";
import { parseThousand, toThousand, vndShort } from "../lib/contrib-format";
import { mapsPinUrl } from "../lib/maps";
import { AdminDeletePlaces } from "./AdminDeletePlaces";

type QueueTab = "places" | "reports" | "reviews" | "menus" | "photos";
type Tab = QueueTab | "delete";
const TABS: { key: Tab; label: string }[] = [
  { key: "places", label: "Quán mới" },
  { key: "reports", label: "Báo sai" },
  { key: "reviews", label: "Review gắn cờ" },
  { key: "menus", label: "Bổ sung menu" },
  { key: "photos", label: "Ảnh quán" },
  { key: "delete", label: "🗑 Xóa quán" },
];
const REJECT_REASONS = ["Quán không có thật / đã đóng cửa", "Trùng quán đã có", "Thông tin sai hoặc thiếu", "Nội dung spam"];

function ago(iso: string | null): string {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (!Number.isFinite(t)) return "";
  const m = Math.floor((Date.now() - t) / 60000);
  if (m < 60) return `${Math.max(1, m)} phút trước`;
  if (m < 1440) return `${Math.floor(m / 60)} giờ trước`;
  return `${Math.floor(m / 1440)} ngày trước`;
}
const price = (lo: number, hi: number) =>
  lo || hi ? `${vndShort(lo || hi)}${hi && hi !== lo ? ` – ${vndShort(hi)}` : ""}` : "Chưa rõ giá";

/** Trang Duyệt của admin: quán mới (đang ẩn), báo sai, review bị gắn cờ, bổ sung menu. */
export function AdminPage({ onOpenPlace, onChanged, onCount }: {
  onOpenPlace: (placeId: number) => void;
  /** dữ liệu quán thay đổi (duyệt / ẩn / sửa) -> App tải lại danh sách */
  onChanged: () => void;
  /** tổng số mục đang chờ (để hiện số trên nút "Duyệt") */
  onCount?: (n: number) => void;
}) {
  const [tab, setTab] = useState<Tab>("places");
  const [q, setQ] = useState<AdminQueue | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setErr("");
    try {
      const data = await fetchAdminQueue();
      setQ(data);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Không tải được hàng chờ");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (q) onCount?.(adminQueueTotal(q));
  }, [q, onCount]);

  /** bỏ 1 mục khỏi danh sách sau khi xử lý xong */
  function drop<K extends QueueTab>(key: K, id: number) {
    setQ((prev) => {
      if (!prev) return prev;
      const list = ((prev[key] ?? []) as { id: number }[]).filter((x) => x.id !== id);
      return { ...prev, [key]: list, counts: { ...prev.counts, [key]: list.length } };
    });
  }

  return (
    <div className="adm">
      <div className="adm-head">
        <h2 className="section">Duyệt thông tin</h2>
        <button type="button" className="chip" disabled={loading} onClick={() => void load()}>
          {loading ? "Đang tải…" : "↻ Tải lại"}
        </button>
      </div>
      <div className="adm-tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key}
            className={tab === t.key ? "is-on" : ""} onClick={() => setTab(t.key)}>
            {t.label}
            {q && t.key !== "delete" && (q.counts[t.key] ?? 0) > 0 && <span className="adm-badge">{q.counts[t.key]}</span>}
          </button>
        ))}
      </div>
      {err && <p className="error">{err}</p>}
      {!q && !err && <p className="muted">Đang tải…</p>}

      {tab === "delete" && <AdminDeletePlaces onChanged={onChanged} />}
      {q && tab === "places" && (
        q.places.length ? q.places.map((p) => (
          <PendingPlaceCard key={p.id} p={p} onOpenPlace={onOpenPlace}
            onDone={() => { drop("places", p.id); onChanged(); }} />
        )) : <Empty text="Không có quán nào chờ duyệt." />
      )}
      {q && tab === "reports" && (
        q.reports.length ? q.reports.map((r) => (
          <ReportCard key={r.id} r={r} onOpenPlace={onOpenPlace}
            onDone={(changed) => { drop("reports", r.id); if (changed) onChanged(); }} />
        )) : <Empty text="Không có báo sai nào đang chờ." />
      )}
      {q && tab === "reviews" && (
        q.reviews.length ? q.reviews.map((r) => (
          <FlaggedReviewCard key={r.id} r={r} onDone={() => { drop("reviews", r.id); onChanged(); }} />
        )) : <Empty text="Không có review nào bị gắn cờ." />
      )}
      {q && tab === "menus" && (
        q.menus.length ? q.menus.map((m) => (
          <MenuChangeCard key={m.id} m={m} onOpenPlace={onOpenPlace}
            onDone={() => { drop("menus", m.id); onChanged(); }} />
        )) : <Empty text="Không có lần bổ sung menu nào chờ xem." />
      )}
      {q && tab === "photos" && (
        q.photos?.length ? q.photos.map((ph) => (
          <PhotoSubmissionCard key={ph.id} ph={ph} onOpenPlace={onOpenPlace}
            onDone={(approved) => { drop("photos", ph.id); if (approved) onChanged(); }} />
        )) : <Empty text="Không có ảnh quán nào chờ duyệt." />
      )}
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="adm-empty">✓ {text}</p>;
}

/** Nút hành động cần xác nhận lần 2 (xóa, hoàn tác…) */
function ConfirmButton({ label, ask, onConfirm, danger, disabled }: {
  label: string; ask: string; onConfirm: () => void; danger?: boolean; disabled?: boolean;
}) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return <button type="button" className={danger ? "chip adm-danger" : "chip"} disabled={disabled} onClick={() => setAsking(true)}>{label}</button>;
  }
  return (
    <span className="hx-confirm">
      {ask}
      <button type="button" className="alley-btn" disabled={disabled} onClick={() => { setAsking(false); onConfirm(); }}>Đồng ý</button>
      <button type="button" className="alley-link" onClick={() => setAsking(false)}>Hủy</button>
    </span>
  );
}

// ------------------------------------------------------------------ quán mới
function PendingPlaceCard({ p, onDone, onOpenPlace }: { p: AdminPendingPlace; onDone: () => void; onOpenPlace: (id: number) => void }) {
  const [editing, setEditing] = useState(false);
  const [f, setF] = useState({
    name: p.name, cuisine: p.cuisine, address: p.address, hours: p.hours ?? "",
    min: toThousand(p.price_min || null), max: toThousand(p.price_max || null),
  });
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [showDishes, setShowDishes] = useState(false);

  async function approve() {
    setBusy(true); setErr("");
    try {
      const edits: Parameters<typeof approvePlace>[1] = {};
      if (editing) {
        if (f.name.trim() !== p.name) edits.name = f.name.trim();
        if (f.cuisine.trim() !== p.cuisine) edits.cuisine = f.cuisine.trim();
        if (f.address.trim() !== p.address) edits.address = f.address.trim();
        if (f.hours.trim() !== (p.hours ?? "")) edits.hours = f.hours.trim();
        const lo = parseThousand(f.min), hi = parseThousand(f.max);
        if (lo != null && lo !== p.price_min) edits.price_min = lo;
        if (hi != null && hi !== p.price_max) edits.price_max = hi;
      }
      await approvePlace(p.id, edits);
      onDone();
    } catch (e) { setErr(e instanceof Error ? e.message : "Không duyệt được"); }
    finally { setBusy(false); }
  }

  async function reject() {
    if (reason.trim().length < 2) return setErr("Chọn hoặc nhập lý do từ chối.");
    setBusy(true); setErr("");
    try { await rejectPlace(p.id, reason.trim()); onDone(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Không từ chối được"); }
    finally { setBusy(false); }
  }

  const campusName = CAMPUSES[p.campus as CampusId]?.short ?? p.campus;
  return (
    <article className="adm-card">
      <header>
        <div>
          <strong className="adm-title">{p.name}</strong>
          <span className="muted"> · {p.cuisine} · {campusName} · {price(p.price_min, p.price_max)}</span>
        </div>
        <span className="muted">{p.contributor ?? "Ẩn danh"}{p.contributor_email ? ` (${p.contributor_email})` : ""} · {ago(p.created_at)}</span>
      </header>
      <dl className="adm-dl">
        <dt>Địa chỉ</dt><dd>{p.address} · <a href={mapsPinUrl(p.lat, p.lng)} target="_blank" rel="noreferrer">xem ghim trên Google Maps</a></dd>
        <dt>Giờ mở</dt><dd>{p.hours || "Chưa rõ"}</dd>
        {p.phone && <><dt>SĐT</dt><dd>{p.phone}</dd></>}
        {p.note && <><dt>Ghi chú</dt><dd>{p.note}</dd></>}
        <dt>Thực đơn</dt>
        <dd>
          {p.dishes.length ? (
            <>
              {p.dishes.length} món{" "}
              <button type="button" className="alley-link" onClick={() => setShowDishes((v) => !v)}>{showDishes ? "Ẩn" : "Xem"}</button>
              {showDishes && (
                <ul className="adm-dishes">
                  {p.dishes.map((d) => <li key={d.id}>{d.name} — {d.price ? vndShort(d.price) : "chưa rõ giá"}</li>)}
                </ul>
              )}
            </>
          ) : "Không có"}
        </dd>
      </dl>

      {p.duplicates.length > 0 && (
        <div className="cf-dupe">
          <strong>Nghi trùng với quán đã có:</strong>
          {p.duplicates.map((d) => (
            <div key={d.id} className="cf-dupe-row">
              <span><b>{d.name}</b> <span className="muted">· {d.address}{d.distance_m != null ? ` · cách ${d.distance_m} m` : ""}</span></span>
              <button type="button" className="chip" onClick={() => onOpenPlace(d.id)}>Xem</button>
            </div>
          ))}
        </div>
      )}

      {editing && (
        <div className="adm-edit">
          <label>Tên quán<input className="field" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label>Loại món<input className="field" value={f.cuisine} onChange={(e) => setF({ ...f, cuisine: e.target.value })} /></label>
          <label>Địa chỉ<input className="field" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
          <label>Giờ mở<input className="field" value={f.hours} placeholder="6:00–14:00, 17:00–21:00" onChange={(e) => setF({ ...f, hours: e.target.value })} /></label>
          <label>Giá từ (nghìn đ)<input className="field" inputMode="decimal" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} /></label>
          <label>Giá đến (nghìn đ)<input className="field" inputMode="decimal" value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} /></label>
        </div>
      )}

      {rejecting && (
        <div className="adm-reject">
          <div className="row wrap">
            {REJECT_REASONS.map((r) => (
              <button key={r} type="button" className={reason === r ? "chip is-on" : "chip"} onClick={() => setReason(r)}>{r}</button>
            ))}
          </div>
          <input className="field" value={reason} maxLength={300} placeholder="Lý do (người đóng góp sẽ thấy)" onChange={(e) => setReason(e.target.value)} />
        </div>
      )}

      {err && <p className="error">{err}</p>}
      <footer className="row wrap">
        {!rejecting ? (
          <>
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void approve()}>
              {busy ? "Đang lưu…" : editing ? "✓ Lưu & duyệt" : "✓ Duyệt"}
            </button>
            <button type="button" className={editing ? "chip is-on" : "chip"} disabled={busy} onClick={() => setEditing((v) => !v)}>
              {editing ? "Bỏ sửa" : "✎ Sửa trước khi duyệt"}
            </button>
            <button type="button" className="chip adm-danger" disabled={busy} onClick={() => setRejecting(true)}>✕ Từ chối</button>
          </>
        ) : (
          <>
            <button type="button" className="alley-btn" disabled={busy} onClick={() => void reject()}>{busy ? "Đang gửi…" : "Xác nhận từ chối"}</button>
            <button type="button" className="chip" disabled={busy} onClick={() => { setRejecting(false); setErr(""); }}>Hủy</button>
          </>
        )}
      </footer>
    </article>
  );
}

// ------------------------------------------------------------------ báo sai
function ReportCard({ r, onDone, onOpenPlace }: { r: AdminReport; onDone: (changed: boolean) => void; onOpenPlace: (id: number) => void }) {
  const [editing, setEditing] = useState(false);
  const [f, setF] = useState({
    hours: r.place_hours ?? "", address: r.place_address, min: toThousand(r.price_min || null), max: toThousand(r.price_max || null),
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function act(action: "dismiss" | "fixed" | "hide_place") {
    setBusy(true); setErr("");
    try {
      // sửa thông tin + đóng báo cáo trong 1 lần -> trang quán hiện thông báo "đã sửa gì, theo báo sai của ai"
      const edits: Parameters<typeof approvePlace>[1] = {};
      if (action === "fixed" && editing) {
        if (f.hours.trim() !== (r.place_hours ?? "")) edits.hours = f.hours.trim();
        if (f.address.trim() !== r.place_address) edits.address = f.address.trim();
        const lo = parseThousand(f.min), hi = parseThousand(f.max);
        if (lo != null && lo !== r.price_min) edits.price_min = lo;
        if (hi != null && hi !== r.price_max) edits.price_max = hi;
      }
      await resolveReport(r.id, action, edits);
      onDone(action !== "dismiss");
    } catch (e) { setErr(e instanceof Error ? e.message : "Không xử lý được"); }
    finally { setBusy(false); }
  }

  return (
    <article className="adm-card">
      <header>
        <div>
          <strong className="adm-title">{r.place_name}</strong>
          <span className="adm-tag">{r.label}</span>
        </div>
        <span className="muted">{r.author ?? "Ẩn danh"} · {ago(r.created_at)}</span>
      </header>
      {r.detail && <p className="adm-quote">“{r.detail}”</p>}
      <p className="muted">Hiện tại: {r.place_hours || "chưa rõ giờ"} · {price(r.price_min, r.price_max)} · {r.place_address}</p>
      {editing && (
        <div className="adm-edit">
          <label>Giờ mở<input className="field" value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })} /></label>
          <label>Địa chỉ<input className="field" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
          <label>Giá từ (nghìn đ)<input className="field" inputMode="decimal" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} /></label>
          <label>Giá đến (nghìn đ)<input className="field" inputMode="decimal" value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} /></label>
        </div>
      )}
      {err && <p className="error">{err}</p>}
      <footer className="row wrap">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void act("fixed")}>
          {editing ? "✓ Lưu sửa & đóng báo cáo" : "✓ Đã sửa"}
        </button>
        <button type="button" className={editing ? "chip is-on" : "chip"} disabled={busy} onClick={() => setEditing((v) => !v)}>✎ Sửa thông tin quán</button>
        <button type="button" className="chip" disabled={busy} onClick={() => onOpenPlace(r.place_id)}>Mở quán</button>
        <button type="button" className="chip" disabled={busy} onClick={() => void act("dismiss")}>Bỏ qua</button>
        {r.kind === "closed" && (
          <ConfirmButton label="Ẩn quán" ask="Ẩn quán khỏi kết quả tìm?" danger disabled={busy} onConfirm={() => void act("hide_place")} />
        )}
      </footer>
    </article>
  );
}

// ------------------------------------------------------------------ review gắn cờ
function FlaggedReviewCard({ r, onDone }: { r: AdminFlaggedReview; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function run(fn: () => Promise<unknown>) {
    setBusy(true); setErr("");
    try { await fn(); onDone(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Không xử lý được"); }
    finally { setBusy(false); }
  }
  return (
    <article className="adm-card">
      <header>
        <div>
          <strong className="adm-title">{r.place_name}</strong>
          <span className={`adm-tag is-${r.moderation_status}`}>{r.moderation_status === "spam" ? "Spam" : "Ngôn từ xấu"}</span>
        </div>
        <span className="muted">{r.author ?? "Ẩn danh"} · {r.rating}★ · {ago(r.created_at)}</span>
      </header>
      <p className="adm-quote">“{r.body}”</p>
      {err && <p className="error">{err}</p>}
      <footer className="row wrap">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void run(() => restoreReview(r.id))}>
          ✓ Khôi phục (gắn cờ nhầm)
        </button>
        <ConfirmButton label="Xóa review" ask="Xóa hẳn review này?" danger disabled={busy}
          onConfirm={() => void run(() => adminDeleteReview(r.id))} />
      </footer>
    </article>
  );
}

// ------------------------------------------------------------------ bổ sung menu
function MenuChangeCard({ m, onDone, onOpenPlace }: { m: AdminMenuChange; onDone: () => void; onOpenPlace: (id: number) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function run(action: "accept" | "revert") {
    setBusy(true); setErr("");
    try { await reviewMenuChange(m.id, action); onDone(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Không xử lý được"); }
    finally { setBusy(false); }
  }
  return (
    <article className="adm-card">
      <header>
        <div>
          <strong className="adm-title">{m.place_name}</strong>
          <span className="muted"> · {[
            m.added.length && `+${m.added.length} món mới`,
            m.updated.filter((d) => !d.deleted).length && `${m.updated.filter((d) => !d.deleted).length} món sửa`,
            m.updated.filter((d) => d.deleted).length && `${m.updated.filter((d) => d.deleted).length} món xóa`,
          ].filter(Boolean).join(", ")}</span>
        </div>
        <span className="muted">{m.author ?? "Ẩn danh"} · {ago(m.created_at)}</span>
      </header>
      <ul className="adm-dishes">
        {m.added.map((d) => <li key={`a${d.id}`}><span className="adm-plus">+</span> {d.name} — {d.price ? vndShort(d.price) : "chưa rõ giá"}</li>)}
        {m.updated.map((d) => d.deleted ? (
          <li key={`u${d.id}`}><span className="adm-del">−</span> <s>{d.name}</s> — xóa khỏi menu</li>
        ) : (
          <li key={`u${d.id}`}>
            <span className="adm-upd">~</span>{" "}
            {d.old_name ? <><s>{d.old_name}</s> → <b>{d.name}</b></> : d.name}
            {d.old_price !== d.new_price && <>: {d.old_price ? vndShort(d.old_price) : "?"} → <b>{d.new_price ? vndShort(d.new_price) : "?"}</b></>}
          </li>
        ))}
      </ul>
      {err && <p className="error">{err}</p>}
      <footer className="row wrap">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void run("accept")}>✓ Giữ thay đổi</button>
        <button type="button" className="chip" disabled={busy} onClick={() => onOpenPlace(m.place_id)}>Mở quán</button>
        <ConfirmButton label="↶ Hoàn tác" ask="Xóa món vừa thêm, trả lại tên / giá cũ và hiện lại món bị xóa?" danger disabled={busy}
          onConfirm={() => void run("revert")} />
      </footer>
    </article>
  );
}

// ------------------------------------------------------------------ ảnh quán
const PHOTO_REJECT_REASONS = ["Không phải ảnh quán này", "Ảnh mờ / tối / khó nhìn", "Nội dung không phù hợp"];

function PhotoSubmissionCard({ ph, onDone, onOpenPlace }: {
  ph: AdminPhotoSubmission; onDone: (approved: boolean) => void; onOpenPlace: (id: number) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const current = avatarSrc(ph.current_image_url);

  async function run(approved: boolean) {
    setBusy(true); setErr("");
    try {
      if (approved) await approvePhotoSubmission(ph.id);
      else await rejectPhotoSubmission(ph.id, reason.trim());
      onDone(approved);
    } catch (e) { setErr(e instanceof Error ? e.message : "Không xử lý được"); }
    finally { setBusy(false); }
  }

  return (
    <article className="adm-card">
      <header>
        <div><strong className="adm-title">{ph.place_name}</strong></div>
        <span className="muted">{ph.author ?? "Ẩn danh"} · {ago(ph.created_at)}</span>
      </header>
      <div className="adm-photo-compare">
        <figure>
          <figcaption className="muted">Ảnh hiện tại</figcaption>
          {current ? <img src={current} alt={`Ảnh hiện tại của ${ph.place_name}`} /> : <div className="adm-photo-empty">🍜</div>}
        </figure>
        <figure>
          <figcaption className="muted">Ảnh mới gửi</figcaption>
          <a href={ph.image} target="_blank" rel="noreferrer" title="Mở ảnh lớn">
            <img src={ph.image} alt={`Ảnh mới cho ${ph.place_name}`} />
          </a>
        </figure>
      </div>
      {rejecting && (
        <div className="adm-reject">
          <div className="row wrap">
            {PHOTO_REJECT_REASONS.map((r) => (
              <button key={r} type="button" className={reason === r ? "chip is-on" : "chip"} onClick={() => setReason(r)}>{r}</button>
            ))}
          </div>
          <input className="field" value={reason} maxLength={300} placeholder="Lý do (tùy chọn)" onChange={(e) => setReason(e.target.value)} />
        </div>
      )}
      {err && <p className="error">{err}</p>}
      <footer className="row wrap">
        {!rejecting ? (
          <>
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void run(true)}>
              {busy ? "Đang lưu…" : "✓ Dùng ảnh này"}
            </button>
            <button type="button" className="chip" disabled={busy} onClick={() => onOpenPlace(ph.place_id)}>Mở quán</button>
            <button type="button" className="chip adm-danger" disabled={busy} onClick={() => setRejecting(true)}>✕ Từ chối</button>
          </>
        ) : (
          <>
            <button type="button" className="alley-btn" disabled={busy} onClick={() => void run(false)}>{busy ? "Đang gửi…" : "Xác nhận từ chối"}</button>
            <button type="button" className="chip" disabled={busy} onClick={() => { setRejecting(false); setErr(""); }}>Hủy</button>
          </>
        )}
      </footer>
    </article>
  );
}
