import { useState } from "react";
import { addPlaceMenu } from "../lib/api";
import { MenuEditor, dishPayload, type Dish } from "./MenuEditor";

/** Trang quán: "📷 Bổ sung menu" — thêm / cập nhật món cho quán đã có. */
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
  const [scanBusy, setScanBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const valid = dishes.filter((d) => d.name.trim());

  async function submit() {
    setBusy(true);
    setMsg("");
    try {
      const r = await addPlaceMenu(placeId, dishPayload(valid));
      const parts = [r.added && `thêm ${r.added} món mới`, r.updated && `cập nhật ${r.updated} món`].filter(Boolean);
      setMsg(parts.length ? `Đã ${parts.join(", ")}. Cảm ơn bạn!` : "Các món này đã có sẵn trong menu, không có gì thay đổi.");
      setDishes([]);
      setOpen(false);
      await onAdded();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Không bổ sung được menu");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div className="amp">
        <button type="button" className="chip" onClick={() => (loggedIn ? setOpen(true) : onNeedLogin())}>
          📷 {dishCount ? "Bổ sung / cập nhật menu" : "Thêm menu cho quán này"}
        </button>
        {msg && <span className="muted">{msg}</span>}
      </div>
    );
  }

  return (
    <div className="amp cf-card hx-contrib">
      <strong>{dishCount ? "Bổ sung menu" : "Thêm menu"} cho “{placeName}”</strong>
      <p className="muted">Món đã có (trùng tên, không phân biệt dấu) sẽ được cập nhật giá; món mới được thêm vào.</p>
      <div className="row wrap">
        <button type="button" className={mode === "scan" ? "chip is-on" : "chip"} onClick={() => setMode("scan")}>📷 Chụp / tải ảnh menu</button>
        <button type="button" className={mode === "manual" ? "chip is-on" : "chip"} onClick={() => setMode("manual")}>✍️ Tự nhập món</button>
      </div>
      <MenuEditor mode={mode} dishes={dishes} onDishes={setDishes} canScan={loggedIn} onBusyChange={setScanBusy} />
      {msg && <p className="error">{msg}</p>}
      <div className="cf-nav">
        <button type="button" className="chip" disabled={busy} onClick={() => { setOpen(false); setDishes([]); setMsg(""); }}>Hủy</button>
        <button type="button" className="btn-primary" disabled={busy || scanBusy || !valid.length} onClick={() => void submit()}>
          {busy ? "Đang gửi…" : `Gửi ${valid.length} món`}
        </button>
      </div>
    </div>
  );
}
