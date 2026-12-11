import { useEffect, useState } from "react";
import { fetchPlaceTrust, reportPlace, resolveReport, type PlaceTrust as Trust, type ReportKind } from "../lib/api";

const KINDS: { kind: Exclude<ReportKind, "confirm">; label: string; hint: string }[] = [
  { kind: "closed", label: "Quán đã đóng cửa / chuyển chỗ", hint: "VD: dọn đi từ tháng trước" },
  { kind: "price", label: "Giá đã thay đổi", hint: "VD: cơm sườn giờ 40k" },
  { kind: "hours", label: "Giờ mở cửa sai", hint: "VD: mở 10h–21h, nghỉ chủ nhật" },
  { kind: "location", label: "Vị trí trên bản đồ sai", hint: "VD: quán ở trong hẻm 12, không phải mặt đường" },
  { kind: "menu", label: "Thực đơn sai / thiếu món", hint: "VD: hết bán bún bò" },
  { kind: "other", label: "Khác", hint: "Mô tả ngắn chỗ sai" },
];

const KIND_LABEL: Record<string, string> = {
  approved: "Đã duyệt",
  report: "Sửa theo báo sai",
  menu: "Cập nhật menu",
  edit: "Admin sửa",
  photo: "Ảnh quán",
};

/** "2026-12-10T..." -> "10/12" */
function dayMonth(iso: string | null): string {
  const m = iso ? /^\d{4}-(\d{2})-(\d{2})/.exec(iso) : null;
  return m ? `${m[2]}/${m[1]}` : "";
}

/** "3 tháng trước", "hôm nay"... */
function ago(iso: string | null): string | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  if (!Number.isFinite(t)) return null;
  const days = Math.floor((Date.now() - t) / 86400_000);
  if (days < 1) return "hôm nay";
  if (days < 30) return `${days} ngày trước`;
  if (days < 365) return `${Math.floor(days / 30)} tháng trước`;
  return `${Math.floor(days / 365)} năm trước`;
}

/** Độ tin cậy thông tin quán + "Thông tin vẫn đúng" / "Báo sai thông tin" (admin: xử lý báo sai). */
export function PlaceTrust({ placeId, loggedIn, isAdmin, onNeedLogin }: {
  placeId: number;
  loggedIn: boolean;
  isAdmin?: boolean;
  onNeedLogin: () => void;
}) {
  const [trust, setTrust] = useState<Trust | null>(null);
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Exclude<ReportKind, "confirm">>("price");
  const [detail, setDetail] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let dead = false;
    setTrust(null); setOpen(false); setMsg(""); setDetail("");
    fetchPlaceTrust(placeId).then((t) => { if (!dead) setTrust(t); }).catch(() => {});
    return () => { dead = true; };
  }, [placeId]);

  async function send(k: ReportKind, text?: string) {
    if (!loggedIn) return onNeedLogin();
    setBusy(true);
    setMsg("");
    try {
      const res = await reportPlace(placeId, k, text);
      setTrust(res.trust);
      setOpen(false);
      setDetail("");
      setMsg(k === "confirm" ? "Cảm ơn bạn đã xác nhận!" : "Đã gửi báo sai, cảm ơn bạn! Admin sẽ kiểm tra lại.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Không gửi được");
    } finally {
      setBusy(false);
    }
  }

  async function resolve(id: number, action: "dismiss" | "fixed" | "hide_place") {
    setBusy(true);
    try {
      setTrust((await resolveReport(id, action)).trust);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Không xử lý được");
    } finally {
      setBusy(false);
    }
  }

  const updated = ago(trust?.updated_at ?? null);
  const confirmed = ago(trust?.last_confirmed_at ?? null);
  const reported = trust?.open_reports.reduce((n, r) => n + r.count, 0) ?? 0;
  const current = KINDS.find((k) => k.kind === kind)!;

  const updates = trust?.updates ?? [];
  return (
    <div className="pt">
      {updates.length > 0 && (
        <div className="pt-updates" aria-label="Cập nhật gần đây">
          <strong>🛠 Cập nhật gần đây</strong>
          <ul>
            {updates.slice(0, showAll ? 5 : 2).map((u, i) => (
              <li key={i}>
                <span className={`pt-kind is-${u.kind}`}>{KIND_LABEL[u.kind] ?? "Cập nhật"}</span>
                <span className="pt-when">{dayMonth(u.created_at)}</span>
                {u.summary}
                {u.source && <span className="muted"> · theo {u.source.charAt(0).toLowerCase() + u.source.slice(1)}</span>}
              </li>
            ))}
          </ul>
          {updates.length > 2 && (
            <button type="button" className="alley-link" onClick={() => setShowAll((v) => !v)}>
              {showAll ? "Thu gọn" : `Xem thêm ${Math.min(5, updates.length) - 2} cập nhật`}
            </button>
          )}
        </div>
      )}
      {trust && (
        <p className="pt-line">
          {trust.contributor && <span>Thêm bởi <b>{trust.contributor}</b></span>}
          {updated && <span>Cập nhật {updated}</span>}
          <span className={trust.confirmations ? "pt-ok" : ""}>
            {trust.confirmations
              ? `✓ ${trust.confirmations} người xác nhận còn đúng${confirmed ? ` (gần nhất ${confirmed})` : ""}`
              : "Chưa ai xác nhận"}
          </span>
          {reported > 0 && (
            <span className="pt-warn" title={trust.open_reports.map((r) => `${r.label}: ${r.count}`).join("\n")}>
              ⚠ {reported} báo sai đang chờ kiểm tra ({trust.open_reports.map((r) => r.label.toLowerCase()).join(", ")})
            </span>
          )}
        </p>
      )}

      <div className="row wrap">
        <button type="button" className="chip" disabled={busy} onClick={() => void send("confirm")}>✓ Thông tin vẫn đúng</button>
        <button type="button" className={open ? "chip is-on" : "chip"} disabled={busy}
          onClick={() => (loggedIn ? setOpen((o) => !o) : onNeedLogin())}>⚑ Báo sai thông tin</button>
      </div>

      {open && (
        <div className="pt-form">
          <div className="pt-kinds">
            {KINDS.map((k) => (
              <label key={k.kind} className="cf-radio">
                <input type="radio" name={`pt-kind-${placeId}`} checked={kind === k.kind} onChange={() => setKind(k.kind)} />
                {k.label}
              </label>
            ))}
          </div>
          <input className="field" maxLength={500} value={detail} onChange={(e) => setDetail(e.target.value)}
            placeholder={`${current.hint}${kind === "other" ? " (bắt buộc)" : " (tùy chọn)"}`} />
          <div className="row wrap">
            <button type="button" className="btn-primary" disabled={busy || (kind === "other" && !detail.trim())}
              onClick={() => void send(kind, detail.trim())}>{busy ? "Đang gửi…" : "Gửi báo sai"}</button>
            <button type="button" className="chip" onClick={() => setOpen(false)}>Hủy</button>
          </div>
        </div>
      )}
      {msg && <p className="muted">{msg}</p>}

      {isAdmin && trust?.reports && trust.reports.length > 0 && (
        <div className="pt-admin">
          <strong>Báo sai cần xử lý (admin)</strong>
          {trust.reports.map((r) => (
            <div key={r.id} className="pt-report">
              <div>
                <b>{r.label}</b>{r.detail ? ` — ${r.detail}` : ""}
                <div className="muted">{r.author ?? "Ẩn danh"} · {ago(r.created_at) ?? ""}</div>
              </div>
              <div className="row wrap">
                <button type="button" className="chip" disabled={busy} onClick={() => void resolve(r.id, "fixed")}>Đã sửa</button>
                <button type="button" className="chip" disabled={busy} onClick={() => void resolve(r.id, "dismiss")}>Bỏ qua</button>
                {r.kind === "closed" && (
                  <button type="button" className="chip" disabled={busy} onClick={() => void resolve(r.id, "hide_place")}>Ẩn quán</button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
