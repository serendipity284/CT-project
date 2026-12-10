import { useMemo, useState } from "react";
import {
  ApiError,
  contributePlace,
  contributeWithMenu,
  geocodePreview,
  scanMenuImages,
  type DuplicateDetail,
  type ScannedDish,
} from "../lib/api";
import { CAMPUSES, type CampusId } from "../lib/campuses";
import { shrinkImage } from "../lib/image";
import { addContribution, type ContributedPlace } from "../lib/storage";
import {
  EMPTY_HOURS,
  formatHours,
  hoursError,
  matchCuisine,
  parseHours,
  parseThousand,
  toThousand,
  vndShort,
  type HoursValue,
} from "../lib/contrib-format";
import { openStatus } from "../lib/open-status";
import { OpenBadge } from "./ChatExtras";
import { LocationPicker, type LatLng } from "./LocationPicker";

type Step = 1 | 2 | 3;
type MenuMode = "scan" | "manual" | "none";
type MenuFile = { file: File; url: string };
type Dish = ScannedDish & { priceText?: string };

type Props = {
  campus: CampusId;
  userName: string | null;
  useApi: boolean;
  /** các loại món đang có trong DB (để chọn, tránh "Cơm" / "cơm tấm" / "Com" lẫn lộn) */
  cuisines: string[];
  onLogin: () => void;
  /** đã lưu lên server -> App tải lại danh sách quán */
  onSavedApi: (placeId: number) => Promise<void> | void;
  /** chế độ offline -> App cập nhật danh sách từ localStorage */
  onSavedOffline: (list: ContributedPlace[]) => void;
  /** mở trang quán đã có (khi bị báo trùng) */
  onOpenPlace: (placeId: number) => void;
};

const STEPS: { n: Step; label: string }[] = [
  { n: 1, label: "Menu" },
  { n: 2, label: "Thông tin & vị trí" },
  { n: 3, label: "Xác nhận" },
];

const REASON: Record<DuplicateDetail["candidates"][number]["reason"], string> = {
  same_name: "trùng tên",
  same_spot: "cùng vị trí",
  similar_name: "tên gần giống, ở gần",
};

/** Đóng góp quán theo 3 bước: (1) quét / nhập menu -> AI điền sẵn, (2) thông tin & vị trí, (3) xem trước & gửi. */
export function ContributeForm({ campus, userName, useApi, cuisines, onLogin, onSavedApi, onSavedOffline, onOpenPlace }: Props) {
  const [step, setStep] = useState<Step>(1);
  // ---- bước 1: menu
  const [menuMode, setMenuMode] = useState<MenuMode>(useApi ? "scan" : "none");
  const [files, setFiles] = useState<MenuFile[]>([]);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [scanBusy, setScanBusy] = useState(false);
  const [scanNotes, setScanNotes] = useState("");
  // ---- bước 2: thông tin
  const [name, setName] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [hours, setHours] = useState<HoursValue>(EMPTY_HOURS);
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState("");
  const [address, setAddress] = useState("");
  const [mapsUrl, setMapsUrl] = useState("");
  const [pin, setPin] = useState<LatLng | null>(null);
  const [pinHint, setPinHint] = useState<(LatLng & { zoom?: number }) | null>(null);
  const [geoBusy, setGeoBusy] = useState(false);
  const [gpsMsg, setGpsMsg] = useState("");
  // ---- gửi
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [dupe, setDupe] = useState<DuplicateDetail | null>(null);
  const [done, setDone] = useState<{ id: number | null; name: string; dishes: number } | null>(null);

  const topCuisines = useMemo(() => {
    const count = new Map<string, number>();
    for (const c of cuisines) if (c?.trim()) count.set(c.trim(), (count.get(c.trim()) ?? 0) + 1);
    return [...count.entries()].sort((a, b) => b[1] - a[1]).map(([c]) => c);
  }, [cuisines]);

  const validDishes = dishes.filter((d) => d.name.trim());
  const dishPrices = validDishes.map((d) => d.price).filter((p): p is number => p != null && p > 0);
  const autoMin = dishPrices.length ? Math.min(...dishPrices) : null;
  const autoMax = dishPrices.length ? Math.max(...dishPrices) : null;
  const pMin = parseThousand(priceMin) ?? autoMin;
  const pMax = parseThousand(priceMax) ?? autoMax;
  const hoursText = formatHours(hours);

  // ------------------------------------------------------------------ bước 1
  async function addFiles(list: File[]) {
    const room = Math.max(0, 10 - files.length);
    const picked = list.filter((f) => f.type.startsWith("image/")).slice(0, room);
    if (list.length > picked.length) setMsg("Tối đa 10 ảnh cho mỗi menu.");
    const shrunk = await Promise.all(picked.map((f) => shrinkImage(f)));
    setFiles((prev) => [...prev, ...shrunk.map((file) => ({ file, url: URL.createObjectURL(file) }))].slice(0, 10));
  }

  async function runScan() {
    if (!files.length) return;
    setScanBusy(true);
    setMsg("");
    try {
      const res = await scanMenuImages(files.map((f) => f.file));
      setDishes((res.dishes || []).map((d) => ({ ...d, priceText: toThousand(d.price) })));
      // AI điền sẵn các ô còn trống ở bước 2 (không ghi đè thứ người dùng đã nhập)
      if (res.restaurant_hint && !name.trim()) setName(String(res.restaurant_hint));
      if (res.address_hint && !address.trim()) setAddress(String(res.address_hint));
      if (res.cuisine_hint && !cuisine.trim()) setCuisine(matchCuisine(String(res.cuisine_hint), topCuisines));
      if (res.phone && !phone.trim()) setPhone(String(res.phone));
      const h = parseHours(res.hours);
      if (h && hours.mode === "unknown") setHours(h);
      setScanNotes((res.notes ?? []).join("\n"));
      setMsg(`AI đọc được ${res.dishes?.length ?? 0} món từ ${res.images} ảnh. Bạn kiểm tra lại giá, rồi bấm "Tiếp tục".`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Đọc menu thất bại");
    } finally {
      setScanBusy(false);
    }
  }

  const patchDish = (i: number, p: Partial<Dish>) => setDishes((prev) => prev.map((d, j) => (j === i ? { ...d, ...p } : d)));

  // ------------------------------------------------------------------ bước 2
  function useMyLocation() {
    if (!("geolocation" in navigator)) {
      setGpsMsg("Trình duyệt không hỗ trợ GPS. Bạn ghim tay trên bản đồ nhé.");
      return;
    }
    setGeoBusy(true);
    setGpsMsg("");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setGeoBusy(false);
        const v = { lat: Number(pos.coords.latitude.toFixed(6)), lng: Number(pos.coords.longitude.toFixed(6)) };
        const c = CAMPUSES[campus];
        const far = Math.hypot((v.lat - c.lat) * 111_000, (v.lng - c.lng) * 109_000) > 3000;
        if (far) {
          setGpsMsg(`Vị trí của bạn đang cách ${c.short} hơn 3 km — có vẻ bạn không ở quán. Bạn ghim tay trên bản đồ nhé.`);
          return;
        }
        setPin(v);
        setPinHint({ ...v, zoom: 18 });
        const acc = Math.round(pos.coords.accuracy);
        setGpsMsg(acc > 40
          ? `Đã ghim theo GPS (sai số ~${acc} m). Kéo ghim cho đúng cửa quán nếu cần.`
          : `Đã ghim theo GPS (sai số ~${acc} m).`);
      },
      (err) => {
        setGeoBusy(false);
        setGpsMsg(err.code === err.PERMISSION_DENIED
          ? "Bạn chưa cho phép truy cập vị trí. Bật quyền vị trí cho trang này hoặc ghim tay trên bản đồ."
          : "Không lấy được vị trí. Bạn thử lại ngoài trời hoặc ghim tay trên bản đồ.");
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  }

  async function locateAddress() {
    if (address.trim().length < 4) {
      setGpsMsg("Nhập địa chỉ trước khi tìm trên bản đồ.");
      return;
    }
    setGeoBusy(true);
    try {
      const r = await geocodePreview(address.trim(), campus);
      if (!r.found) {
        setPinHint({ lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 });
        setGpsMsg("Không tìm thấy địa chỉ này gần trường — bạn ghim tay trên bản đồ nhé.");
      } else if (r.precision === "house") {
        setPin({ lat: r.lat, lng: r.lng });
        setPinHint({ lat: r.lat, lng: r.lng, zoom: 18 });
        setGpsMsg(`Đã tìm thấy: ${r.label}. Kiểm tra ghim có đúng cửa quán không.`);
      } else {
        setPinHint(r.precision === "street" ? { lat: r.lat, lng: r.lng, zoom: 17 } : { lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 });
        setGpsMsg("Địa chỉ chỉ định vị được tới tuyến đường/khu vực — bạn bấm đúng cửa quán trên bản đồ.");
      }
    } catch (e) {
      setGpsMsg(e instanceof Error ? e.message : "Không định vị được địa chỉ.");
    } finally {
      setGeoBusy(false);
    }
  }

  const step2Errors = (): string[] => {
    const errs: string[] = [];
    if (name.trim().length < 2) errs.push("Nhập tên quán.");
    if (!cuisine.trim()) errs.push("Chọn hoặc nhập loại món.");
    if (address.trim().length < 4) errs.push("Nhập địa chỉ (số nhà + tên đường).");
    if (!useApi && !pin) errs.push("Ghim vị trí quán trên bản đồ.");
    const he = hoursError(hours);
    if (he) errs.push(he);
    if (pMin != null && pMax != null && pMax < pMin) errs.push("Giá đến phải lớn hơn hoặc bằng giá từ.");
    return errs;
  };

  // ------------------------------------------------------------------ bước 3
  async function submit(force = false) {
    if (!userName) return onLogin();
    setBusy(true);
    setMsg("");
    try {
      const finalCuisine = matchCuisine(cuisine, topCuisines);
      if (useApi) {
        const payload = {
          name: name.trim(),
          campus,
          ...(pin ? { lat: pin.lat, lng: pin.lng } : {}),
          maps_url: mapsUrl.trim() || undefined,
          price_min: parseThousand(priceMin) ?? undefined,
          price_max: parseThousand(priceMax) ?? undefined,
          cuisine: finalCuisine,
          address: address.trim(),
          hours: hoursText,
          note: note.trim() || undefined,
          menu_meta: phone.trim() || scanNotes.trim()
            ? { phone: phone.trim() || undefined, notes: scanNotes.trim() || undefined }
            : undefined,
          force,
        };
        const res = validDishes.length
          ? await contributeWithMenu({
              ...payload,
              dishes: validDishes.map((d) => ({
                name: d.name.trim(),
                price: d.price,
                category: d.category ?? undefined,
                note: d.note ?? undefined,
                ingredients: (d.ingredients_text ?? "").split(/[,;]/).map((s) => s.trim()).filter(Boolean),
              })) as ScannedDish[],
            })
          : await contributePlace(payload);
        setDone({ id: res.id, name: name.trim(), dishes: validDishes.length });
        await onSavedApi(res.id);
      } else {
        const list = addContribution({
          name: name.trim(),
          campus,
          lat: pin!.lat,
          lng: pin!.lng,
          price_min: pMin ?? 0,
          price_max: pMax ?? pMin ?? 0,
          cuisine: finalCuisine,
          address: address.trim(),
          hours: hoursText,
          note: note.trim() || undefined,
          authorName: userName,
        });
        onSavedOffline(list);
        setDone({ id: null, name: name.trim(), dishes: 0 });
      }
      setDupe(null);
    } catch (err) {
      const d = err instanceof ApiError ? (err.detail as Partial<DuplicateDetail> & { code?: string; lat?: number | null; lng?: number | null; precision?: string | null } | null) : null;
      if (d?.code === "duplicate") {
        setDupe(d as DuplicateDetail);
      } else if (d?.code === "needs_pin") {
        setStep(2);
        setPinHint(d.lat != null && d.lng != null && d.precision === "street"
          ? { lat: d.lat, lng: d.lng, zoom: 17 }
          : { lat: CAMPUSES[campus].lat, lng: CAMPUSES[campus].lng, zoom: 16 });
        setGpsMsg(err instanceof Error ? err.message : "Cần ghim vị trí quán.");
      } else {
        setMsg(err instanceof Error ? err.message : "Lỗi gửi đóng góp");
      }
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    files.forEach((f) => URL.revokeObjectURL(f.url));
    setStep(1); setMenuMode(useApi ? "scan" : "none"); setFiles([]); setDishes([]); setScanNotes("");
    setName(""); setCuisine(""); setHours(EMPTY_HOURS); setPriceMin(""); setPriceMax(""); setPhone(""); setNote("");
    setAddress(""); setMapsUrl(""); setPin(null); setPinHint(null); setGpsMsg(""); setMsg(""); setDupe(null); setDone(null);
  }

  // ------------------------------------------------------------------ giao diện
  if (done) {
    return (
      <div className="stack hx-contrib cf">
        <div className="cf-done">
          <h3>🎉 Đã thêm “{done.name}”</h3>
          <p className="muted">
            {done.dishes ? `Kèm ${done.dishes} món. ` : ""}Cảm ơn bạn đã đóng góp! Người khác có thể bấm “Thông tin vẫn đúng”
            hoặc báo sai để quán luôn được cập nhật.
          </p>
          <div className="row wrap">
            {done.id != null && <button type="button" className="btn-primary" onClick={() => onOpenPlace(done.id!)}>Xem quán</button>}
            <button type="button" className="chip" onClick={reset}>+ Thêm quán khác</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="stack hx-contrib cf">
      <h2 className="section">Đóng góp quán mới</h2>
      <p className="muted">Thêm quán quanh <strong>{CAMPUSES[campus].short}</strong>. Chụp menu trước, AI sẽ điền sẵn phần lớn thông tin.</p>
      {!userName && (
        <button className="btn-primary" type="button" onClick={onLogin}>Đăng nhập để đóng góp</button>
      )}

      <ol className="cf-steps" aria-label="Các bước">
        {STEPS.map((s) => (
          <li key={s.n} className={s.n === step ? "is-on" : s.n < step ? "is-done" : ""}>
            <span>{s.n < step ? "✓" : s.n}</span>{s.label}
          </li>
        ))}
      </ol>

      {/* ================= BƯỚC 1: MENU ================= */}
      {step === 1 && (
        <section className="cf-card">
          <div className="row wrap">
            {useApi && (
              <button type="button" className={menuMode === "scan" ? "chip is-on" : "chip"} onClick={() => setMenuMode("scan")}>📷 Chụp / tải ảnh menu</button>
            )}
            <button type="button" className={menuMode === "manual" ? "chip is-on" : "chip"} onClick={() => setMenuMode("manual")}>✍️ Tự nhập món</button>
            <button type="button" className={menuMode === "none" ? "chip is-on" : "chip"} onClick={() => setMenuMode("none")}>Quán không có menu</button>
          </div>

          {menuMode === "scan" && (
            <>
              <p className="muted">Menu nhiều trang thì chọn nhiều ảnh (tối đa 10). AI đọc món, giá, và cả tên quán, giờ mở, SĐT nếu có trên menu.</p>
              <input type="file" accept="image/*" multiple capture="environment"
                disabled={!userName || scanBusy || files.length >= 10}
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
                      <button type="button" className="chip" disabled={scanBusy} onClick={() => {
                        URL.revokeObjectURL(m.url);
                        setFiles((prev) => prev.filter((_, j) => j !== i));
                      }}>Xóa</button>
                    </div>
                  ))}
                </div>
              )}
              {files.length > 0 && (
                <button type="button" className="btn-primary" disabled={scanBusy || !userName} onClick={() => void runScan()}>
                  {scanBusy ? "AI đang đọc menu… (vài chục giây)" : `AI đọc menu (${files.length} ảnh)`}
                </button>
              )}
            </>
          )}

          {menuMode === "none" && (
            <p className="muted">Không sao, bạn bấm “Tiếp tục” và nhập khoảng giá ở bước sau là được.</p>
          )}

          {(menuMode === "manual" || dishes.length > 0) && menuMode !== "none" && (
            <div className="dish-list">
              {dishes.length > 0 && (
                <p className="hx-legend">
                  <b>{dishes.length} món.</b> Giá nhập theo <b>nghìn đồng</b> (gõ <b>35</b> = 35.000đ).
                  {menuMode === "scan" && " Ô viền cam là món AI chưa đọc được giá."}{" "}
                  <b>Thành phần</b> là tùy chọn (dùng để lọc dị ứng); bỏ trống thì hệ thống tự suy luận.
                </p>
              )}
              {dishes.map((d, i) => (
                <div key={i} className="hx-dish-card">
                  <div className="hx-dish-grid">
                    <label><span>Tên món</span>
                      <input className="field" placeholder="Tên món" value={d.name} onChange={(e) => patchDish(i, { name: e.target.value })} />
                    </label>
                    <label><span>Nhóm</span>
                      <input className="field tiny" placeholder="VD: Cơm" value={d.category ?? ""} onChange={(e) => patchDish(i, { category: e.target.value || null })} />
                    </label>
                    <label className={d.price == null ? "is-warn" : ""}>
                      <span>Giá (nghìn đ){d.price == null ? " · chưa rõ" : ""}</span>
                      <input className="field tiny" inputMode="decimal" placeholder="35"
                        value={d.priceText ?? toThousand(d.price)}
                        onChange={(e) => patchDish(i, { priceText: e.target.value, price: parseThousand(e.target.value) })} />
                    </label>
                    <button type="button" className="chip" onClick={() => setDishes((prev) => prev.filter((_, j) => j !== i))}>Xóa</button>
                  </div>
                  {d.ingredients_text === undefined ? (
                    <button type="button" className="hx-ing-add" onClick={() => patchDish(i, { ingredients_text: "" })}>+ Nhập thành phần</button>
                  ) : (
                    <label><span>Thành phần (cách nhau bằng dấu phẩy)</span>
                      <input className="field" placeholder="VD: sườn, bì, trứng, đồ chua" value={d.ingredients_text}
                        onChange={(e) => patchDish(i, { ingredients_text: e.target.value })} />
                    </label>
                  )}
                </div>
              ))}
              <button type="button" className="chip" onClick={() => setDishes((prev) => [...prev, { name: "", price: null, priceText: "" }])}>+ Thêm món</button>
            </div>
          )}

          {msg && <p className={/lỗi|thất bại|tối đa|không/i.test(msg) ? "error" : "muted"}>{msg}</p>}
          <div className="cf-nav">
            <span />
            <button type="button" className="btn-primary" disabled={scanBusy} onClick={() => { setMsg(""); setStep(2); }}>
              Tiếp tục →
            </button>
          </div>
        </section>
      )}

      {/* ================= BƯỚC 2: THÔNG TIN & VỊ TRÍ ================= */}
      {step === 2 && (
        <section className="cf-card">
          <div className="cf-grid">
            <label>Tên quán *
              <input className="field" value={name} onChange={(e) => setName(e.target.value)} placeholder="VD: Cơm tấm Cô Năm" />
            </label>
            <label>Loại món chính *
              <input className="field" list="cf-cuisines" value={cuisine} onChange={(e) => setCuisine(e.target.value)}
                onBlur={() => cuisine && setCuisine(matchCuisine(cuisine, topCuisines))} placeholder="Chọn hoặc gõ: Cơm, Bún, Trà sữa…" />
              <datalist id="cf-cuisines">{topCuisines.map((c) => <option key={c} value={c} />)}</datalist>
            </label>
          </div>
          {topCuisines.length > 0 && (
            <div className="cf-pills" aria-label="Loại món phổ biến">
              {topCuisines.slice(0, 10).map((c) => (
                <button key={c} type="button" className={c === cuisine ? "chip is-on" : "chip"} onClick={() => setCuisine(c)}>{c}</button>
              ))}
            </div>
          )}

          <fieldset className="cf-hours">
            <legend>Giờ mở cửa</legend>
            <div className="row wrap">
              {(["ranges", "allday", "unknown"] as const).map((m) => (
                <label key={m} className="cf-radio">
                  <input type="radio" name="cf-hours" checked={hours.mode === m}
                    onChange={() => setHours((h) => ({ mode: m, ranges: h.ranges.length ? h.ranges : [{ open: "", close: "" }] }))} />
                  {m === "ranges" ? "Theo giờ" : m === "allday" ? "Mở 24/7" : "Chưa rõ"}
                </label>
              ))}
            </div>
            {hours.mode === "ranges" && (
              <div className="stack">
                {hours.ranges.map((r, i) => (
                  <div key={i} className="cf-shift">
                    <span>{hours.ranges.length > 1 ? `Ca ${i + 1}` : "Mở"}</span>
                    <input type="time" className="field tiny" value={r.open} aria-label="Giờ mở"
                      onChange={(e) => setHours((h) => ({ ...h, ranges: h.ranges.map((x, j) => (j === i ? { ...x, open: e.target.value } : x)) }))} />
                    <span>đến</span>
                    <input type="time" className="field tiny" value={r.close} aria-label="Giờ đóng"
                      onChange={(e) => setHours((h) => ({ ...h, ranges: h.ranges.map((x, j) => (j === i ? { ...x, close: e.target.value } : x)) }))} />
                    {hours.ranges.length > 1 && (
                      <button type="button" className="alley-link" onClick={() => setHours((h) => ({ ...h, ranges: h.ranges.filter((_, j) => j !== i) }))}>Bỏ ca</button>
                    )}
                  </div>
                ))}
                {hours.ranges.length < 3 && (
                  <button type="button" className="alley-link" onClick={() => setHours((h) => ({ ...h, ranges: [...h.ranges, { open: "", close: "" }] }))}>
                    + Thêm ca (quán nghỉ trưa)
                  </button>
                )}
                {hoursText && <span className="muted">Sẽ lưu: {hoursText}</span>}
              </div>
            )}
          </fieldset>

          <div className="cf-grid">
            <label>Giá từ (nghìn đ)
              <input className="field" inputMode="decimal" value={priceMin} onChange={(e) => setPriceMin(e.target.value)}
                placeholder={autoMin != null ? `Tự tính: ${toThousand(autoMin)}` : "VD: 25"} />
            </label>
            <label>Giá đến (nghìn đ)
              <input className="field" inputMode="decimal" value={priceMax} onChange={(e) => setPriceMax(e.target.value)}
                placeholder={autoMax != null ? `Tự tính: ${toThousand(autoMax)}` : "VD: 45"} />
            </label>
            <label>Số điện thoại
              <input className="field" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Tùy chọn" />
            </label>
            <label>Ghi chú
              <input className="field" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Món đáng thử, có chỗ ngồi…" />
            </label>
          </div>

          <div className="contrib-loc">
            <strong>Vị trí quán {useApi ? "(nên ghim để chỉ đường chính xác)" : "*"}</strong>
            <div className="row wrap" style={{ alignItems: "center", gap: 8 }}>
              <button type="button" className="btn-primary" onClick={useMyLocation} disabled={geoBusy}>
                {geoBusy ? "Đang lấy vị trí…" : "📍 Tôi đang ở quán này"}
              </button>
              {useApi && (
                <button type="button" className="alley-btn" onClick={() => void locateAddress()} disabled={geoBusy}>Tìm theo địa chỉ</button>
              )}
              {pin && <button type="button" className="alley-link" onClick={() => setPin(null)}>Bỏ ghim</button>}
            </div>
            {gpsMsg && <p className="muted">{gpsMsg}</p>}
            <label>Địa chỉ *
              <input className="field" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="VD: 227 Nguyễn Văn Cừ, Phường 4, Quận 5" />
            </label>
            {useApi && (
              <details className="cf-more">
                <summary>Có link Google Maps của quán?</summary>
                <input className="field" type="url" value={mapsUrl} onChange={(e) => setMapsUrl(e.target.value)}
                  placeholder="Mở quán trên Google Maps → Chia sẻ → Sao chép liên kết" />
              </details>
            )}
            <LocationPicker campus={campus} value={pin} onChange={setPin} hint={pinHint} />
          </div>

          {msg && <p className="error">{msg}</p>}
          <div className="cf-nav">
            <button type="button" className="chip" onClick={() => setStep(1)}>← Menu</button>
            <button type="button" className="btn-primary" onClick={() => {
              const errs = step2Errors();
              if (errs.length) return setMsg(errs.join(" "));
              setMsg("");
              setDupe(null);
              setStep(3);
            }}>Xem lại →</button>
          </div>
        </section>
      )}

      {/* ================= BƯỚC 3: XÁC NHẬN ================= */}
      {step === 3 && (
        <section className="cf-card">
          <p className="muted">Quán sẽ hiện trong kết quả tìm như thế này:</p>
          <div className="cf-preview">
            <div>
              <strong className="cf-preview-name">{name.trim()} <OpenBadge status={openStatus(hoursText)} /></strong>
              <span>{matchCuisine(cuisine, topCuisines)} · {pMin != null || pMax != null
                ? `${vndShort(pMin ?? pMax!)}${pMax != null && pMax !== pMin ? ` – ${vndShort(pMax)}` : ""}`
                : "Chưa rõ giá"}</span>
            </div>
            <dl>
              <dt>Giờ mở</dt><dd>{hoursText || "Chưa rõ"}</dd>
              <dt>Địa chỉ</dt><dd>{address.trim()}</dd>
              <dt>Vị trí</dt><dd>{pin ? "Đã ghim trên bản đồ ✓" : mapsUrl.trim() ? "Lấy từ link Google Maps" : "Định vị theo địa chỉ (có thể lệch)"}</dd>
              <dt>Thực đơn</dt><dd>{validDishes.length ? `${validDishes.length} món` : "Không có"}</dd>
              {phone.trim() && <><dt>SĐT</dt><dd>{phone.trim()}</dd></>}
              {note.trim() && <><dt>Ghi chú</dt><dd>{note.trim()}</dd></>}
            </dl>
          </div>

          {dupe && (
            <div className="cf-dupe" role="alert">
              <strong>{dupe.message}</strong>
              {dupe.candidates.map((c) => (
                <div key={c.id} className="cf-dupe-row">
                  <div>
                    <b>{c.name}</b> <span className="muted">· {REASON[c.reason]}{c.distance_m != null ? ` · cách ${c.distance_m} m` : ""}</span>
                    <div className="muted">{c.address}</div>
                  </div>
                  <button type="button" className="chip" onClick={() => onOpenPlace(c.id)}>Xem quán này</button>
                </div>
              ))}
              {dupe.can_force ? (
                <button type="button" className="alley-btn" disabled={busy} onClick={() => void submit(true)}>
                  Không phải, đây là quán khác — vẫn thêm
                </button>
              ) : (
                <p className="muted">Nếu thông tin quán cũ bị sai, bạn mở quán đó và bấm “Báo sai thông tin” nhé.</p>
              )}
            </div>
          )}

          {msg && <p className="error">{msg}</p>}
          <div className="cf-nav">
            <button type="button" className="chip" onClick={() => setStep(2)}>← Sửa thông tin</button>
            <button type="button" className="btn-primary" disabled={busy || !userName} onClick={() => void submit(false)}>
              {busy ? "Đang gửi…" : "Gửi đóng góp"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
