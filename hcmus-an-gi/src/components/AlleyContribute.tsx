import type { CampusId } from '../lib/campuses';
import { useEffect, useMemo, useState } from 'react';
import { contributeRoute, fetchEntrances, type Entrance } from '../lib/alleyApi';
import { LocationPicker, type LatLng } from './LocationPicker';

type Step = { name: string; instruction: string; distance: string };
type Props = { placeId: number; campus: CampusId; placePos: LatLng; onDone?: () => void };

/** GPS cách quán quá mức này thì coi như người dùng không đứng ở miệng hẻm */
const GPS_MAX_M = 300;
/** Cổng hẻm phải nằm trong bán kính này quanh quán (backend cũng chặn) */
const ENTRANCE_MAX_M = 1000;

const emptyStep = (): Step => ({ name: '', instruction: '', distance: '' });
const num = (s: string) => (s.trim() === '' ? undefined : Number(s));

function distM(a: LatLng, b: LatLng) {
  const R = 6_371_000;
  const dLat = ((b.lat - a.lat) * Math.PI) / 180;
  const dLng = ((b.lng - a.lng) * Math.PI) / 180;
  const h = Math.sin(dLat / 2) ** 2
    + Math.cos((a.lat * Math.PI) / 180) * Math.cos((b.lat * Math.PI) / 180) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

const fmtDist = (m: number) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`);

export function AlleyContribute({ placeId, campus, placePos, onDone }: Props) {
  const [entrances, setEntrances] = useState<Entrance[]>([]);
  const [entId, setEntId] = useState<string>('new');
  const [entName, setEntName] = useState('');
  const [pin, setPin] = useState<LatLng | null>(null);
  const [pinHint, setPinHint] = useState<(LatLng & { zoom?: number }) | null>({ ...placePos, zoom: 18 });
  const [gpsMsg, setGpsMsg] = useState('');
  const [geoBusy, setGeoBusy] = useState(false);
  const [steps, setSteps] = useState<Step[]>([emptyStep()]);
  const [finalInstr, setFinalInstr] = useState('');
  const [finalDist, setFinalDist] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => { fetchEntrances(campus).then(setEntrances).catch(() => {}); }, [campus]);

  // Chỉ gợi ý các cổng gần quán, gần nhất lên đầu
  const nearby = useMemo(
    () => entrances
      .map((en) => ({ ...en, d: distM(placePos, en) }))
      .filter((en) => en.d <= ENTRANCE_MAX_M)
      .sort((a, b) => a.d - b.d),
    [entrances, placePos.lat, placePos.lng],
  );

  const setStep = (i: number, patch: Partial<Step>) =>
    setSteps((arr) => arr.map((s, k) => (k === i ? { ...s, ...patch } : s)));

  function useMyLocation() {
    if (!('geolocation' in navigator)) {
      setGpsMsg('Trình duyệt không hỗ trợ GPS. Bạn kéo ghim tới miệng hẻm nhé.');
      return;
    }
    setGeoBusy(true);
    setGpsMsg('');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setGeoBusy(false);
        const v = { lat: Number(pos.coords.latitude.toFixed(6)), lng: Number(pos.coords.longitude.toFixed(6)) };
        const d = distM(v, placePos);
        if (d > GPS_MAX_M) {
          setPinHint({ ...placePos, zoom: 18 });
          setGpsMsg(`Bạn đang cách quán ~${fmtDist(d)}, có vẻ không đứng ở miệng hẻm. Bạn bấm vào miệng hẻm trên bản đồ nhé.`);
          return;
        }
        setPin(v);
        setPinHint({ ...v, zoom: 19 });
        const acc = Math.round(pos.coords.accuracy);
        setGpsMsg(acc > 30
          ? `Đã ghim theo GPS (sai số ~${acc} m, trong hẻm thường lệch). Kéo ghim cho đúng miệng hẻm nếu cần.`
          : `Đã ghim theo GPS (sai số ~${acc} m).`);
      },
      (err) => {
        setGeoBusy(false);
        setGpsMsg(err.code === err.PERMISSION_DENIED
          ? 'Bạn chưa cho phép truy cập vị trí. Bạn bấm vào miệng hẻm trên bản đồ nhé.'
          : 'Không lấy được vị trí. Bạn bấm vào miệng hẻm trên bản đồ nhé.');
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  }

  async function submit(e: React.SyntheticEvent) {
    e.preventDefault();
    setMsg('');
    if (entId === 'new') {
      if (!pin) { setMsg('Bạn ghim miệng hẻm trên bản đồ trước khi gửi.'); return; }
      const d = distM(pin, placePos);
      if (d > ENTRANCE_MAX_M) {
        setMsg(`Ghim đang cách quán ~${fmtDist(d)}. Miệng hẻm phải trong vòng ${fmtDist(ENTRANCE_MAX_M)} quanh quán.`);
        return;
      }
    }
    setBusy(true);
    try {
      const body = {
        place_id: placeId,
        ...(entId === 'new'
          ? { entrance: { name: entName.trim(), lat: pin!.lat, lng: pin!.lng } }
          : { entrance_node_id: Number(entId) }),
        steps: steps
          .filter((s) => s.name.trim() || s.instruction.trim())
          .map((s) => ({ name: s.name, instruction: s.instruction, distance_m: num(s.distance) })),
        final_instruction: finalInstr,
        final_distance_m: num(finalDist),
      };
      await contributeRoute(body);
      setMsg('Cảm ơn bạn! Tuyến đường đã được lưu.');
      onDone?.();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Không gửi được');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="alley-form" onSubmit={submit}>
      <h4 className="alley-h">Đóng góp đường vào hẻm</h4>
      <label>Cổng hẻm
        <select value={entId} onChange={(e) => setEntId(e.target.value)}>
          <option value="new">+ Tạo cổng mới</option>
          {nearby.map((en) => <option key={en.id} value={en.id}>{en.name} (cách quán ~{fmtDist(en.d)})</option>)}
        </select>
      </label>
      {entId === 'new' && (
        <div className="alley-new-entrance">
          <input placeholder="Tên cổng hẻm (vd: Hẻm 227 Nguyễn Văn Cừ)" value={entName} required minLength={2}
            onChange={(e) => setEntName(e.target.value)} />
          <div className="row wrap" style={{ alignItems: 'center', gap: 8, margin: '6px 0' }}>
            <button type="button" className="alley-btn" onClick={useMyLocation} disabled={geoBusy}>
              {geoBusy ? 'Đang lấy vị trí…' : '📍 Tôi đang đứng ở miệng hẻm'}
            </button>
            {pin && <button type="button" className="alley-link" onClick={() => setPin(null)}>Bỏ ghim</button>}
          </div>
          {gpsMsg && <p className="alley-note">{gpsMsg}</p>}
          <LocationPicker
            campus={campus}
            value={pin}
            onChange={setPin}
            hint={pinHint}
            reference={{ ...placePos, label: 'Quán' }}
            emptyText="Bấm vào chỗ miệng hẻm (ngoài đường lớn) trên bản đồ, hoặc kéo ghim để chỉnh."
          />
        </div>
      )}
      <p className="alley-note">Các điểm mốc theo thứ tự từ cổng đi vào:</p>
      {steps.map((s, i) => (
        <div className="alley-row" key={i}>
          <input placeholder="Điểm mốc (vd: Cây me)" value={s.name} onChange={(e) => setStep(i, { name: e.target.value })} />
          <input placeholder="Hướng dẫn tới đây" value={s.instruction} onChange={(e) => setStep(i, { instruction: e.target.value })} />
          <input placeholder="m" inputMode="decimal" value={s.distance} onChange={(e) => setStep(i, { distance: e.target.value })} />
          <button type="button" className="alley-link" onClick={() => setSteps((a) => a.filter((_, k) => k !== i))}>Xóa</button>
        </div>
      ))}
      {steps.length < 12 && (
        <button type="button" className="alley-link" onClick={() => setSteps((a) => [...a, emptyStep()])}>+ Thêm điểm mốc</button>
      )}
      <div className="alley-row">
        <input placeholder="Hướng dẫn cuối: tới quán (vd: Quán bên phải)" value={finalInstr} required minLength={4}
          onChange={(e) => setFinalInstr(e.target.value)} />
        <input placeholder="m" inputMode="decimal" value={finalDist} onChange={(e) => setFinalDist(e.target.value)} />
      </div>
      <button className="alley-btn" disabled={busy}>{busy ? 'Đang gửi…' : 'Gửi đóng góp'}</button>
      {msg && <p className="alley-note">{msg}</p>}
    </form>
  );
}

export default AlleyContribute;
