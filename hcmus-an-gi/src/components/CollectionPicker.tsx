import { useState } from "react";
import { X } from "lucide-react";
import type { Collection } from "../lib/api";

type Props = {
  placeName: string;
  placeId: number;
  collections: Collection[];
  onPick: (collectionId: number) => Promise<void> | void;
  onCreate: (name: string) => Promise<void> | void;
  /** Bấm X: quán vẫn nằm trong danh sách đã lưu chung, không vào danh sách con nào */
  onClose: () => void;
};

export function CollectionPicker({ placeName, placeId, collections, onPick, onCreate, onClose }: Props) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function run(fn: () => Promise<void> | void) {
    setBusy(true);
    setErr("");
    try {
      await fn();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Có lỗi xảy ra");
      setBusy(false);
    }
  }

  return (
    <div className="sv-overlay" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="sv-card col-picker" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="col-x" aria-label="Đóng" onClick={onClose} disabled={busy}>
          <X size={20} />
        </button>
        <h3>Đã lưu "{placeName}"</h3>
        <p className="sv-intro">Bạn muốn thêm quán này vào danh sách nào?</p>

        {collections.length === 0 && (
          <p className="muted">Bạn chưa có danh sách con nào. Tạo danh sách đầu tiên bên dưới nhé.</p>
        )}
        {collections.map((c) => {
          const already = c.place_ids.includes(placeId);
          return (
            <button
              key={c.id}
              type="button"
              className="sv-opt"
              disabled={busy || already}
              onClick={() => void run(() => onPick(c.id))}
            >
              {c.name} <span className="muted">· {c.place_ids.length} quán{already ? " · đã có" : ""}</span>
            </button>
          );
        })}

        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            const n = name.trim();
            if (n) void run(() => onCreate(n));
          }}
        >
          <input
            className="field grow"
            value={name}
            maxLength={80}
            placeholder="+ Tạo danh sách mới…"
            onChange={(e) => setName(e.target.value)}
          />
          <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>
            Tạo & thêm
          </button>
        </form>
        {err && <p className="error">{err}</p>}
      </div>
    </div>
  );
}
