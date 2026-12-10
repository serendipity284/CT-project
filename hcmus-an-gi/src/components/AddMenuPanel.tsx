import { useState } from "react";
import { addPlaceMenu, fetchPlaceInfo } from "../lib/api";
import { parseThousand, toThousand } from "../lib/contrib-format";
import { MenuEditor, dishPayload, type Dish } from "./MenuEditor";

/** Món đang có trong menu, kèm bản gốc để biết người dùng đã sửa gì. */
type ExistingDish = {
  id: number;
  name: string;
  price: number | null;
  priceText: string;
  ingredients_text: string;
  orig: { name: string; price: number | null; ingredients_text: string };
  deleted: boolean;
};

const priceOf = (p: number | null | undefined) => (p && p > 0 ? p : null);
const isChanged = (d: ExistingDish) =>
  d.name.trim() !== d.orig.name ||
  (d.price != null && d.price !== d.orig.price) ||
  d.ingredients_text.trim() !== d.orig.ingredients_text;

/** Trang quán: "📷 Bổ sung menu" — thêm món mới, sửa hoặc xóa món đang có. */
export function AddMenuPanel({ placeId, placeName, dishCount, loggedIn, onNeedLogin, onAdded }: {
  placeId: number;
  placeName: string;
  dishCount: number;
  loggedIn: boolean;
  onNeedLogin: () => void;
  onAdded: () => Promise<void> | void;
}) {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"scan" | "manual">("scan");
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [existing, setExisting] = useState<ExistingDish[]>([]);
  const [loading, setLoading] = useState(false);
  const [scanBusy, setScanBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [filter, setFilter] = useState("");

  const valid = dishes.filter((d) => d.name.trim());
  const edited = existing.filter((d) => !d.deleted && isChanged(d));
  const removed = existing.filter((d) => d.deleted);
  const emptyName = existing.some((d) => !d.deleted && !d.name.trim());
  const total = valid.length + edited.length + removed.length;

  async function openPanel() {
    if (!loggedIn) return onNeedLogin();
    setOpen(true);
    setMsg("");
    setLoading(true);
    try {
      const info = await fetchPlaceInfo(placeId);
      setExisting(info.dishes.map((d) => {
        const ing = (d.ingredients ?? []).join(", ");
        const price = priceOf(d.price);
        return {
          id: d.id, name: d.name, price, priceText: toThousand(price), ingredients_text: ing,
          orig: { name: d.name, price, ingredients_text: ing }, deleted: false,
        };
      }));
    } catch (e) {
      setMsg(e instanceof Error ? `Không tải được menu hiện tại: ${e.message}` : "Không tải được menu hiện tại");
    } finally {
      setLoading(false);
    }
  }

  function close() {
    setOpen(false); setDishes([]); setExisting([]); setMsg(""); setFilter("");
  }

  const patch = (id: number, p: Partial<ExistingDish>) =>
    setExisting((prev) => prev.map((d) => (d.id === id ? { ...d, ...p } : d)));

  async function submit() {
    setBusy(true);
    setMsg("");
    try {
      const edits = edited.map((d) => ({
        id: d.id,
        name: d.name.trim(),
        price: d.price !== d.orig.price ? d.price : null,
        ingredients: d.ingredients_text.trim() !== d.orig.ingredients_text
          ? d.ingredients_text.split(/[,;]/).map((s) => s.trim()).filter(Boolean)
          : [],
      }));
      const r = await addPlaceMenu(placeId, [...edits, ...dishPayload(valid)], undefined, removed.map((d) => d.id));
      const parts = [
        r.added && `thêm ${r.added} món mới`,
        r.updated && `sửa ${r.updated} món`,
        r.deleted && `xóa ${r.deleted} món`,
      ].filter(Boolean);
      close();
      setMsg(parts.length ? `Đã ${parts.join(", ")}. Cảm ơn bạn!` : "Không có gì thay đổi so với menu hiện tại.");
      await onAdded();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Không cập nhật được menu");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div className="amp">
        <button type="button" className="chip" onClick={() => void openPanel()}>
          📷 {dishCount ? "Bổ sung / sửa menu" : "Thêm menu cho quán này"}
        </button>
        {msg && <span className="muted">{msg}</span>}
      </div>
    );
  }

  const q = filter.trim().toLowerCase();
  const shown = q ? existing.filter((d) => d.name.toLowerCase().includes(q) || d.orig.name.toLowerCase().includes(q)) : existing;

  return (
    <div className="amp cf-card hx-contrib">
      <strong>{existing.length ? "Sửa / bổ sung menu" : "Thêm menu"} cho “{placeName}”</strong>

      {loading && <p className="muted">Đang tải menu hiện tại…</p>}
      {!loading && existing.length > 0 && (
        <>
          <p className="muted">
            <b>Món đang có ({existing.length})</b> — sửa trực tiếp tên, giá (nghìn đồng) hoặc thành phần; bấm <b>Xóa</b> nếu quán không còn bán.
            Thay đổi sẽ được admin xem lại và có thể hoàn tác.
          </p>
          {existing.length > 8 && (
            <input className="field" placeholder="Tìm món trong menu…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          )}
          <div className="amp-existing">
            {shown.map((d) => {
              const changed = !d.deleted && isChanged(d);
              return (
                <div key={d.id} className={`hx-dish-card${d.deleted ? " is-deleted" : changed ? " is-changed" : ""}`}>
                  <div className="hx-dish-grid">
                    <label><span>Tên món
                      {d.deleted && <span className="amp-tag del">sẽ xóa</span>}
                      {changed && <span className="amp-tag chg">đã sửa</span>}</span>
                      <input className="field" value={d.name} disabled={d.deleted} onChange={(e) => patch(d.id, { name: e.target.value })} />
                    </label>
                    <label><span>Giá (nghìn đ)</span>
                      <input className="field tiny" inputMode="decimal" placeholder="?" value={d.priceText} disabled={d.deleted}
                        onChange={(e) => patch(d.id, { priceText: e.target.value, price: parseThousand(e.target.value) })} />
                    </label>
                    {d.deleted ? (
                      <button type="button" className="chip" onClick={() => patch(d.id, { deleted: false })}>↶ Giữ lại</button>
                    ) : (
                      <button type="button" className="chip" onClick={() => patch(d.id, { deleted: true })}>Xóa</button>
                    )}
                  </div>
                  {!d.deleted && (
                    <label><span>Thành phần (cách nhau bằng dấu phẩy)</span>
                      <input className="field" placeholder="VD: sườn, bì, trứng" value={d.ingredients_text}
                        onChange={(e) => patch(d.id, { ingredients_text: e.target.value })} />
                    </label>
                  )}
                  {changed && (
                    <button type="button" className="hx-ing-add" onClick={() => patch(d.id, {
                      name: d.orig.name, price: d.orig.price, priceText: toThousand(d.orig.price), ingredients_text: d.orig.ingredients_text,
                    })}>↶ Bỏ sửa</button>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}

      <p className="muted"><b>Thêm món mới</b> — món trùng tên món đang có (không phân biệt dấu) sẽ được cập nhật giá thay vì thêm trùng.</p>
      <div className="row wrap">
        <button type="button" className={mode === "scan" ? "chip is-on" : "chip"} onClick={() => setMode("scan")}>📷 Chụp / tải ảnh menu</button>
        <button type="button" className={mode === "manual" ? "chip is-on" : "chip"} onClick={() => setMode("manual")}>✍️ Tự nhập món</button>
      </div>
      <MenuEditor mode={mode} dishes={dishes} onDishes={setDishes} canScan={loggedIn} onBusyChange={setScanBusy} />

      {emptyName && <p className="error">Tên món không được để trống (muốn bỏ món thì bấm Xóa).</p>}
      {msg && <p className="error">{msg}</p>}
      <div className="cf-nav">
        <button type="button" className="chip" disabled={busy} onClick={close}>Hủy</button>
        <button type="button" className="btn-primary" disabled={busy || scanBusy || loading || emptyName || !total} onClick={() => void submit()}>
          {busy ? "Đang gửi…" : `Gửi ${[
            valid.length && `${valid.length} món mới`,
            edited.length && `${edited.length} món sửa`,
            removed.length && `${removed.length} món xóa`,
          ].filter(Boolean).join(", ") || "thay đổi"}`}
        </button>
      </div>
    </div>
  );
}
