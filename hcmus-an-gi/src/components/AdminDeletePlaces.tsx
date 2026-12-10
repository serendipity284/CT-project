import { useEffect, useState } from "react";
import {
  deletePlaces,
  fetchDeletedPlaces,
  previewDeletePlaces,
  restorePlace,
  type DeleteCandidate,
  type DeleteFilter,
  type DeletePreview,
} from "../lib/api";
import { CAMPUSES, type CampusId } from "../lib/campuses";

const STATUS_LABEL: Record<string, string> = {
  approved: "Đang hiện", pending: "Chờ duyệt", rejected: "Bị từ chối", hidden: "Đã ẩn (đóng cửa)", deleted: "Đã xóa mềm",
};

/** Admin: tìm quán theo ID / tên / điều kiện -> xem trước -> ẩn (xóa mềm); quán đã ẩn -> khôi phục / xóa vĩnh viễn. */
export function AdminDeletePlaces({ onChanged }: { onChanged: () => void }) {
  // ---- bộ lọc
  const [ids, setIds] = useState("");
  const [name, setName] = useState("");
  const [exact, setExact] = useState(false);
  const [campus, setCampus] = useState("");
  const [status, setStatus] = useState<string[]>([]);
  const [noDishes, setNoDishes] = useState(false);
  const [noReviews, setNoReviews] = useState(false);
  const [olderDays, setOlderDays] = useState("");
  // ---- xem trước / xác nhận
  const [preview, setPreview] = useState<DeletePreview | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  // ---- quán đã xóa mềm
  const [deleted, setDeleted] = useState<DeleteCandidate[] | null>(null);
  const [hardFor, setHardFor] = useState<DeleteCandidate | null>(null);
  const [hardTyped, setHardTyped] = useState("");

  const loadDeleted = () => fetchDeletedPlaces().then(setDeleted).catch(() => setDeleted([]));
  useEffect(() => { void loadDeleted(); }, []);

  function filter(): DeleteFilter {
    const idList = ids.split(/[\s,;]+/).map((x) => Number(x)).filter((n) => Number.isInteger(n) && n > 0);
    return {
      ids: idList.length ? idList : undefined,
      name: name.trim() || undefined,
      name_mode: exact ? "exact" : "contains",
      campus: campus || undefined,
      status: status.length ? (status as DeleteFilter["status"]) : undefined,
      no_dishes: noDishes || undefined,
      no_reviews: noReviews || undefined,
      older_than_days: Number(olderDays) > 0 ? Number(olderDays) : undefined,
      mode: "soft",
    };
  }

  async function runPreview() {
    setBusy(true); setErr(""); setMsg(""); setPreview(null); setTyped("");
    try {
      const pv = await previewDeletePlaces(filter());
      setPreview(pv);
      setPicked(new Set(pv.places.filter((p) => p.review_status !== "deleted").map((p) => p.id)));
    } catch (e) { setErr(e instanceof Error ? e.message : "Không xem trước được"); }
    finally { setBusy(false); }
  }

  const selected = preview?.places.filter((p) => picked.has(p.id)) ?? [];
  const confirmWord = selected.length === 1 ? selected[0].name : `XOA ${selected.length}`;

  async function runDelete() {
    if (!preview?.confirm_token || !selected.length) return;
    setBusy(true); setErr("");
    try {
      const r = await deletePlaces({ ids: selected.map((p) => p.id), mode: "soft", confirm_token: preview.confirm_token, reason: reason.trim() || undefined });
      setMsg(`Đã ẩn ${r.deleted} quán${r.skipped ? ` (bỏ qua ${r.skipped} quán đã ẩn sẵn)` : ""}. Có thể khôi phục ở mục bên dưới.`);
      setPreview(null); setReason(""); setTyped("");
      onChanged();
      void loadDeleted();
    } catch (e) { setErr(e instanceof Error ? e.message : "Xóa thất bại"); }
    finally { setBusy(false); }
  }

  async function restore(p: DeleteCandidate) {
    setBusy(true); setErr("");
    try { await restorePlace(p.id); setMsg(`Đã khôi phục “${p.name}”.`); onChanged(); void loadDeleted(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Không khôi phục được"); }
    finally { setBusy(false); }
  }

  async function hardDelete(p: DeleteCandidate) {
    setBusy(true); setErr("");
    try {
      const pv = await previewDeletePlaces({ ids: [p.id], mode: "hard" });
      if (!pv.confirm_token) throw new Error(pv.warnings[0] || "Không xóa được quán này");
      await deletePlaces({ ids: [p.id], mode: "hard", confirm_token: pv.confirm_token, reason: p.reason ?? undefined });
      setMsg(`Đã xóa vĩnh viễn “${p.name}” (đã lưu bản chụp trong bảng place_deletions).`);
      setHardFor(null); setHardTyped("");
      void loadDeleted();
    } catch (e) { setErr(e instanceof Error ? e.message : "Xóa vĩnh viễn thất bại"); }
    finally { setBusy(false); }
  }

  const toggle = (arr: string[], v: string) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

  return (
    <div className="adm-del">
      <section className="adm-card">
        <strong>Tìm quán cần xóa</strong>
        <p className="muted">Nhập ít nhất 1 điều kiện. Bước này chỉ xem trước, chưa xóa gì.</p>
        <div className="adm-edit">
          <label>ID quán (cách nhau dấu phẩy)<input className="field" value={ids} placeholder="VD: 12, 15, 40" onChange={(e) => setIds(e.target.value)} /></label>
          <label>Tên quán<input className="field" value={name} placeholder="VD: quán test" onChange={(e) => setName(e.target.value)} /></label>
          <label className="cf-radio adm-inline"><input type="checkbox" checked={exact} onChange={(e) => setExact(e.target.checked)} /> Tên khớp chính xác</label>
          <label>Cơ sở
            <select className="field" value={campus} onChange={(e) => setCampus(e.target.value)}>
              <option value="">Cả 2 cơ sở</option>
              {(Object.keys(CAMPUSES) as CampusId[]).map((c) => <option key={c} value={c}>{CAMPUSES[c].short}</option>)}
            </select>
          </label>
          <label>Tạo trước hơn (ngày)<input className="field" inputMode="numeric" value={olderDays} placeholder="Tùy chọn" onChange={(e) => setOlderDays(e.target.value)} /></label>
        </div>
        <div className="row wrap">
          {(["approved", "pending", "rejected", "hidden"] as const).map((s) => (
            <button key={s} type="button" className={status.includes(s) ? "chip is-on" : "chip"} onClick={() => setStatus((v) => toggle(v, s))}>{STATUS_LABEL[s]}</button>
          ))}
          <button type="button" className={noDishes ? "chip is-on" : "chip"} onClick={() => setNoDishes((v) => !v)}>Không có menu</button>
          <button type="button" className={noReviews ? "chip is-on" : "chip"} onClick={() => setNoReviews((v) => !v)}>Không có review</button>
        </div>
        <footer className="row wrap">
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void runPreview()}>{busy ? "Đang tìm…" : "Xem trước"}</button>
        </footer>
      </section>

      {preview && (
        <section className="adm-card">
          <strong>{preview.count ? `${preview.count} quán khớp — chọn quán muốn ẩn` : "Không có quán nào khớp"}</strong>
          {preview.warnings.map((w) => <p key={w} className="pt-warn">⚠ {w}</p>)}
          {preview.places.length > 0 && (
            <>
              <div className="row wrap">
                <button type="button" className="alley-link" onClick={() => setPicked(new Set(preview.places.map((p) => p.id)))}>Chọn tất cả</button>
                <button type="button" className="alley-link" onClick={() => setPicked(new Set())}>Bỏ chọn</button>
              </div>
              <div className="adm-table" role="table">
                {preview.places.map((p) => (
                  <label key={p.id} className="adm-row">
                    <input type="checkbox" checked={picked.has(p.id)} disabled={p.review_status === "deleted"}
                      onChange={() => setPicked((s) => { const n = new Set(s); if (n.has(p.id)) n.delete(p.id); else n.add(p.id); return n; })} />
                    <span className="adm-id">#{p.id}</span>
                    <span><b>{p.name}</b> <span className="muted">· {p.cuisine} · {CAMPUSES[p.campus as CampusId]?.short ?? p.campus} · {p.address}</span></span>
                    <span className="muted">{p.dish_count} món · {p.review_count} review</span>
                    <span className={`cf-st is-${p.review_status}`}>{STATUS_LABEL[p.review_status] ?? p.review_status}</span>
                  </label>
                ))}
              </div>
              <label className="adm-confirm-field">Lý do (lưu vào nhật ký)
                <input className="field" maxLength={300} value={reason} placeholder="VD: quán test, quán đã đóng cửa…" onChange={(e) => setReason(e.target.value)} />
              </label>
              {selected.length > 0 && (
                <label className="adm-confirm-field">
                  <span>Gõ <code>{confirmWord}</code> để xác nhận ẩn {selected.length} quán</span>
                  <input className="field" value={typed} onChange={(e) => setTyped(e.target.value)} />
                </label>
              )}
              <footer className="row wrap">
                <button type="button" className="alley-btn" disabled={busy || !selected.length || typed.trim() !== confirmWord}
                  onClick={() => void runDelete()}>
                  {busy ? "Đang xóa…" : `🗑 Ẩn ${selected.length} quán`}
                </button>
                <span className="muted">Ẩn = xóa mềm: quán biến mất khỏi kết quả, dữ liệu còn nguyên và khôi phục được.</span>
              </footer>
            </>
          )}
        </section>
      )}

      {msg && <p className="adm-empty">✓ {msg}</p>}
      {err && <p className="error">{err}</p>}

      <section className="adm-card">
        <strong>Quán đã xóa mềm {deleted ? `(${deleted.length})` : ""}</strong>
        {!deleted ? <p className="muted">Đang tải…</p> : !deleted.length ? <p className="muted">Chưa có quán nào bị xóa.</p> : (
          <div className="adm-table">
            {deleted.map((p) => (
              <div key={p.id} className="adm-row">
                <span className="adm-id">#{p.id}</span>
                <span><b>{p.name}</b> <span className="muted">· {p.address}</span>
                  {p.reason && <div className="muted">Lý do: {p.reason}</div>}
                  {p.deleted_by && <div className="muted">Xóa bởi {p.deleted_by}</div>}
                </span>
                <span className="row wrap">
                  <button type="button" className="chip" disabled={busy} onClick={() => void restore(p)}>↶ Khôi phục</button>
                  {hardFor?.id !== p.id ? (
                    <button type="button" className="chip adm-danger" disabled={busy} onClick={() => { setHardFor(p); setHardTyped(""); }}>Xóa vĩnh viễn</button>
                  ) : (
                    <span className="hx-confirm">
                      Gõ tên quán để xóa vĩnh viễn (menu, review, lượt lưu cũng mất):
                      <input className="field tiny" value={hardTyped} onChange={(e) => setHardTyped(e.target.value)} placeholder={p.name} />
                      <button type="button" className="alley-btn" disabled={busy || hardTyped.trim() !== p.name} onClick={() => void hardDelete(p)}>Xóa</button>
                      <button type="button" className="alley-link" onClick={() => setHardFor(null)}>Hủy</button>
                    </span>
                  )}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
