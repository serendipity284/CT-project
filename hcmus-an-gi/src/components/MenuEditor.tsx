import { useEffect, useState } from "react";
import { DISH_ROLE_LABEL, scanMenuImages, type DishRole, type ScannedDish, type ScanResult } from "../lib/api";
import { parseThousand, toThousand } from "../lib/contrib-format";
import { shrinkImage } from "../lib/image";

export type Dish = ScannedDish & { priceText?: string };
type MenuFile = { file: File; url: string };

/** Món -> dữ liệu gửi API (bỏ dòng trống, tách thành phần theo dấu phẩy). */
export function dishPayload(dishes: Dish[]): ScannedDish[] {
  return dishes
    .filter((d) => d.name.trim())
    .map((d) => ({
      name: d.name.trim(),
      price: d.price,
      category: d.category ?? undefined,
      role: d.role ?? undefined,
      note: d.note ?? undefined,
      ingredients: (d.ingredients_text ?? "").split(/[,;]/).map((s) => s.trim()).filter(Boolean),
    })) as ScannedDish[];
}

/** Chụp / tải ảnh menu -> AI đọc -> sửa danh sách món. Dùng chung cho "Đóng góp quán" và "Bổ sung menu". */
export function MenuEditor({ mode, dishes, onDishes, canScan, onScanResult, onBusyChange }: {
  mode: "scan" | "manual";
  dishes: Dish[];
  onDishes: (next: Dish[] | ((prev: Dish[]) => Dish[])) => void;
  /** đã đăng nhập (đọc menu cần tài khoản) */
  canScan: boolean;
  /** AI đọc xong: nơi dùng tự lấy thêm tên quán / giờ mở / SĐT... */
  onScanResult?: (res: ScanResult) => void;
  onBusyChange?: (busy: boolean) => void;
}) {
  const [files, setFiles] = useState<MenuFile[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  useEffect(() => onBusyChange?.(busy), [busy, onBusyChange]);
  // thu hồi URL ảnh xem trước khi rời form
  useEffect(() => () => files.forEach((f) => URL.revokeObjectURL(f.url)), []); // eslint-disable-line react-hooks/exhaustive-deps

  async function addFiles(list: File[]) {
    const room = Math.max(0, 10 - files.length);
    const picked = list.filter((f) => f.type.startsWith("image/")).slice(0, room);
    if (list.length > picked.length) setMsg("Tối đa 10 ảnh cho mỗi menu.");
    const shrunk = await Promise.all(picked.map((f) => shrinkImage(f)));
    setFiles((prev) => [...prev, ...shrunk.map((file) => ({ file, url: URL.createObjectURL(file) }))].slice(0, 10));
  }

  async function runScan() {
    if (!files.length) return;
    setBusy(true);
    setMsg("");
    try {
      const res = await scanMenuImages(files.map((f) => f.file));
      onDishes((res.dishes || []).map((d) => ({ ...d, priceText: toThousand(d.price) })));
      onScanResult?.(res);
      setMsg(`AI đọc được ${res.dishes?.length ?? 0} món từ ${res.images} ảnh. Bạn kiểm tra lại tên và giá nhé.`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Đọc menu thất bại");
    } finally {
      setBusy(false);
    }
  }

  const patch = (i: number, p: Partial<Dish>) => onDishes((prev) => prev.map((d, j) => (j === i ? { ...d, ...p } : d)));

  return (
    <>
      {mode === "scan" && (
        <>
          <p className="muted">Menu nhiều trang thì chọn nhiều ảnh (tối đa 10). AI đọc món, giá, và cả tên quán, giờ mở, SĐT nếu có trên menu.</p>
          <input type="file" accept="image/*" multiple capture="environment"
            disabled={!canScan || busy || files.length >= 10}
            onChange={(e) => {
              const list = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (list.length) void addFiles(list);
            }} />
          {files.length > 0 && (
            <div className="thumbs">
              {files.map((m, i) => (
                <div key={m.url} className="thumb">
                  <img src={m.url} alt={`Trang ${i + 1}`} />
                  <span>Trang {i + 1}</span>
                  <button type="button" className="chip" disabled={busy} onClick={() => {
                    URL.revokeObjectURL(m.url);
                    setFiles((prev) => prev.filter((_, j) => j !== i));
                  }}>Xóa</button>
                </div>
              ))}
            </div>
          )}
          {files.length > 0 && (
            <button type="button" className="btn-primary" disabled={busy || !canScan} onClick={() => void runScan()}>
              {busy ? "AI đang đọc menu… (vài chục giây)" : `AI đọc menu (${files.length} ảnh)`}
            </button>
          )}
        </>
      )}

      {(mode === "manual" || dishes.length > 0) && (
        <div className="dish-list">
          {dishes.length > 0 && (
            <p className="hx-legend">
              <b>{dishes.length} món.</b> Giá nhập theo <b>nghìn đồng</b> (gõ <b>35</b> = 35.000đ).
              {mode === "scan" && " Ô viền cam là món AI chưa đọc được giá."}{" "}
              <b>Thành phần</b> là tùy chọn (dùng để lọc dị ứng); bỏ trống thì hệ thống tự suy luận.{" "}
              <b>Loại</b>: chỉ <b>món chính</b> được tính vào khoảng giá quán; món phụ, nước, topping hiện giá riêng.
            </p>
          )}
          {dishes.map((d, i) => (
            <div key={i} className="hx-dish-card">
              <div className="hx-dish-grid">
                <label><span>Tên món</span>
                  <input className="field" placeholder="Tên món" value={d.name} onChange={(e) => patch(i, { name: e.target.value })} />
                </label>
                <label><span>Nhóm</span>
                  <input className="field tiny" placeholder="VD: Cơm" value={d.category ?? ""} onChange={(e) => patch(i, { category: e.target.value || null })} />
                </label>
                <label title="Chỉ món chính được tính vào khoảng giá của quán"><span>Loại</span>
                  <select className="field tiny" value={d.role ?? ""}
                    onChange={(e) => patch(i, { role: (e.target.value || null) as DishRole | null })}>
                    <option value="">AI tự xếp</option>
                    {(Object.keys(DISH_ROLE_LABEL) as DishRole[]).map((r) => (
                      <option key={r} value={r}>{DISH_ROLE_LABEL[r]}</option>
                    ))}
                  </select>
                </label>
                <label className={d.price == null ? "is-warn" : ""}>
                  <span>Giá (nghìn đ){d.price == null ? " · chưa rõ" : ""}</span>
                  <input className="field tiny" inputMode="decimal" placeholder="35"
                    value={d.priceText ?? toThousand(d.price)}
                    onChange={(e) => patch(i, { priceText: e.target.value, price: parseThousand(e.target.value) })} />
                </label>
                <button type="button" className="chip" onClick={() => onDishes((prev) => prev.filter((_, j) => j !== i))}>Xóa</button>
              </div>
              {d.ingredients_text === undefined ? (
                <button type="button" className="hx-ing-add" onClick={() => patch(i, { ingredients_text: "" })}>+ Nhập thành phần</button>
              ) : (
                <label><span>Thành phần (cách nhau bằng dấu phẩy)</span>
                  <input className="field" placeholder="VD: sườn, bì, trứng, đồ chua" value={d.ingredients_text}
                    onChange={(e) => patch(i, { ingredients_text: e.target.value })} />
                </label>
              )}
            </div>
          ))}
          <button type="button" className="chip" onClick={() => onDishes((prev) => [...prev, { name: "", price: null, priceText: "" }])}>+ Thêm món</button>
        </div>
      )}
      {msg && <p className={/lỗi|thất bại|tối đa|không/i.test(msg) ? "error" : "muted"}>{msg}</p>}
    </>
  );
}
