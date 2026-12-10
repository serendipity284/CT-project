import { useEffect, useMemo, useState } from "react";
import {
  ApiError,
  addPlaceMenu,
  checkDuplicate,
  contributePlace,
  contributeWithMenu,
  fetchMyContributions,
  geocodePreview,
  type MyContribution,
  type DuplicateCandidate,
  type DuplicateDetail,
  type ScanResult,
} from "../lib/api";
import { CAMPUSES, type CampusId } from "../lib/campuses";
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
import { MenuEditor, dishPayload, type Dish } from "./MenuEditor";

type Step = 1 | 2 | 3;
type MenuMode = "scan" | "manual" | "none";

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

const STATUS: Record<MyContribution["review_status"], string> = {
  pending: "Chờ duyệt",
  approved: "Đã duyệt",
  rejected: "Bị từ chối",
  hidden: "Đã ẩn",
};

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
  // kiểm tra trùng ngay ở bước 2: quán nghi trùng + người dùng đã xác nhận "quán khác"
  const [early, setEarly] = useState<{ candidates: DuplicateCandidate[]; can_force: boolean } | null>(null);
  const [notDupe, setNotDupe] = useState(false);
  const [checking, setChecking] = useState(false);
  const [done, setDone] = useState<{ id: number | null; name: string; dishes: number; merged?: boolean; pending?: boolean } | null>(null);
  // quán mình đã gửi + trạng thái duyệt
  const [mine, setMine] = useState<MyContribution[]>([]);
  const loadMine = () => {
    if (useApi && userName) fetchMyContributions().then(setMine).catch(() => setMine([]));
  };
  useEffect(loadMine, [useApi, userName]); // eslint-disable-line react-hooks/exhaustive-deps

  // đổi tên quán / ghim -> phải kiểm tra trùng lại
  useEffect(() => {
    setNotDupe(false);
    setEarly(null);
  }, [name, pin?.lat, pin?.lng]);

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
  /** AI đọc menu xong -> điền sẵn các ô còn trống ở bước 2 (không ghi đè thứ người dùng đã nhập) */
  function onScanned(res: ScanResult) {
    if (res.restaurant_hint && !name.trim()) setName(String(res.restaurant_hint));
    if (res.address_hint && !address.trim()) setAddress(String(res.address_hint));
    if (res.cuisine_hint && !cuisine.trim()) setCuisine(matchCuisine(String(res.cuisine_hint), topCuisines));
    if (res.phone && !phone.trim()) setPhone(String(res.phone));
    const h = parseHours(res.hours);
    if (h && hours.mode === "unknown") setHours(h);
    setScanNotes((res.notes ?? []).join("\n"));
  }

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
          force: force || notDupe,
        };
        const res = validDishes.length
          ? await contributeWithMenu({ ...payload, dishes: dishPayload(validDishes) })
          : await contributePlace(payload);
        setDone({ id: res.id, name: name.trim(), dishes: validDishes.length, pending: true });
        loadMine();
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

  /** Quán đã có -> gửi các món vừa nhập vào quán đó thay vì tạo quán mới */
  async function mergeInto(c: DuplicateCandidate) {
    if (!userName) return onLogin();
    setBusy(true);
    setMsg("");
    try {
      const r = await addPlaceMenu(c.id, dishPayload(validDishes), phone.trim() || scanNotes.trim()
        ? { phone: phone.trim() || undefined, notes: scanNotes.trim() || undefined } : undefined);
      setDone({ id: c.id, name: c.name, dishes: r.added + r.updated, merged: true });
      await onSavedApi(c.id);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Không bổ sung được menu");
    } finally {
      setBusy(false);
    }
  }

  /** "Xem lại →": kiểm tra lỗi, rồi hỏi server có quán nghi trùng không (trước khi sang bước 3) */
  async function goReview() {
    const errs = step2Errors();
    if (errs.length) return setMsg(errs.join(" "));
    setMsg("");
    setDupe(null);
    if (useApi && !notDupe) {
      setChecking(true);
      try {
        const r = await checkDuplicate({ campus, name: name.trim(), ...(pin ? { lat: pin.lat, lng: pin.lng } : {}) });
        if (r.candidates.length) {
          setEarly(r);
          return;
        }
      } catch {
        /* lỗi mạng: bỏ qua, server vẫn kiểm tra lại lúc gửi */
      } finally {
        setChecking(false);
      }
    }
    setEarly(null);
    setStep(3);
  }

  function reset() {
    setStep(1); setMenuMode(useApi ? "scan" : "none"); setDishes([]); setScanNotes("");
    setEarly(null); setNotDupe(false);
    setName(""); setCuisine(""); setHours(EMPTY_HOURS); setPriceMin(""); setPriceMax(""); setPhone(""); setNote("");
    setAddress(""); setMapsUrl(""); setPin(null); setPinHint(null); setGpsMsg(""); setMsg(""); setDupe(null); setDone(null);
  }

  // ------------------------------------------------------------------ giao diện
  if (done) {
    return (
      <div className="stack hx-contrib cf">
        <div className="cf-done">
          <h3>{done.pending ? `📨 Đã gửi “${done.name}”, đang chờ admin duyệt` : done.merged ? `🎉 Đã bổ sung menu cho “${done.name}”` : `🎉 Đã thêm “${done.name}”`}</h3>
          <p className="muted">
            {done.merged
              ? `${done.dishes} món được thêm hoặc cập nhật giá. `
              : done.dishes ? `Kèm ${done.dishes} món. ` : ""}
            {done.pending
              ? "Quán sẽ hiện trong kết quả tìm ngay khi admin duyệt. Bạn theo dõi trạng thái ở mục “Quán bạn đã gửi”."
              : "Cảm ơn bạn đã đóng góp! Người khác có thể bấm “Thông tin vẫn đúng” hoặc báo sai để quán luôn được cập nhật."}
          </p>
          <div className="row wrap">
            {done.id != null && !done.pending && <button type="button" className="btn-primary" onClick={() => onOpenPlace(done.id!)}>Xem quán</button>}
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

      {mine.length > 0 && (
        <details className="cf-mine" open={mine.some((m) => m.review_status !== "approved")}>
          <summary>Quán bạn đã gửi ({mine.length})</summary>
          <ul>
            {mine.map((m) => (
              <li key={m.id}>
                <span className={`cf-st is-${m.review_status}`}>{STATUS[m.review_status]}</span>
                {m.review_status === "approved"
                  ? <button type="button" className="alley-link" onClick={() => onOpenPlace(m.id)}>{m.name}</button>
                  : <b>{m.name}</b>}
                {m.review_status === "rejected" && m.review_note && <span className="muted"> — lý do: {m.review_note}</span>}
              </li>
            ))}
          </ul>
        </details>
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

          {menuMode === "none" && (
            <p className="muted">Không sao, bạn bấm “Tiếp tục” và nhập khoảng giá ở bước sau là được.</p>
          )}
          {menuMode !== "none" && (
            <MenuEditor mode={menuMode} dishes={dishes} onDishes={setDishes} canScan={!!userName}
              onScanResult={onScanned} onBusyChange={setScanBusy} />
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

          {early && (
            <div className="cf-dupe" role="alert">
              <strong>Có thể quán này đã có trên HEANA rồi:</strong>
              {early.candidates.map((c) => (
                <div key={c.id} className="cf-dupe-row">
                  <div>
                    <b>{c.name}</b>{" "}
                    <span className="muted">
                      · {REASON[c.reason]}{c.distance_m != null ? ` · cách ${c.distance_m} m` : ""}
                      {c.dish_count != null ? ` · ${c.dish_count ? `${c.dish_count} món trong menu` : "chưa có menu"}` : ""}
                    </span>
                    <div className="muted">{c.address}</div>
                  </div>
                  <div className="row wrap">
                    {validDishes.length > 0 && (
                      <button type="button" className="btn-primary" disabled={busy} onClick={() => void mergeInto(c)}>
                        {busy ? "Đang gửi…" : `Thêm ${validDishes.length} món vào quán này`}
                      </button>
                    )}
                    <button type="button" className="chip" onClick={() => onOpenPlace(c.id)}>Xem quán</button>
                  </div>
                </div>
              ))}
              {early.can_force ? (
                <button type="button" className="alley-btn" onClick={() => { setNotDupe(true); setEarly(null); setStep(3); }}>
                  Không phải, đây là quán khác — tiếp tục
                </button>
              ) : (
                <p className="muted">
                  Quán trùng tên đã có. {validDishes.length ? "Bạn thêm món vào quán đó, hoặc" : "Bạn"} mở quán đó để bổ sung menu / báo sai thông tin nhé.
                </p>
              )}
            </div>
          )}

          {msg && <p className="error">{msg}</p>}
          <div className="cf-nav">
            <button type="button" className="chip" onClick={() => setStep(1)}>← Menu</button>
            <button type="button" className="btn-primary" disabled={checking} onClick={() => void goReview()}>
              {checking ? "Đang kiểm tra trùng…" : "Xem lại →"}
            </button>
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
