import { useEffect, useRef } from "react";
import { CAMPUSES, CAMPUS_GATES, type CampusId } from "../lib/campuses";

export type LatLng = { lat: number; lng: number };

type Props = {
  campus: CampusId;
  /** Vị trí đã ghim (null = chưa ghim) */
  value: LatLng | null;
  onChange: (v: LatLng) => void;
  /** Vị trí gợi ý để đưa bản đồ tới (vd kết quả định vị theo địa chỉ) */
  hint?: (LatLng & { zoom?: number }) | null;
  /** Dòng hướng dẫn khi chưa ghim (mặc định: ghim cửa quán) */
  emptyText?: string;
  /** Điểm tham chiếu hiện cố định trên bản đồ (vd vị trí quán khi ghim cổng hẻm) */
  reference?: (LatLng & { label: string }) | null;
};

/** Bản đồ phẳng để ghim đúng cửa quán: bấm vào bản đồ hoặc kéo ghim. */
export function LocationPicker({ campus, value, onChange, hint, emptyText, reference }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const markerRef = useRef<import("maplibre-gl").Marker | null>(null);
  const libRef = useRef<typeof import("maplibre-gl") | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const placeMarker = (v: LatLng) => {
    const lib = libRef.current;
    const map = mapRef.current;
    if (!lib || !map) return;
    if (!markerRef.current) {
      markerRef.current = new lib.Marker({ color: "#c2410c", draggable: true }).setLngLat([v.lng, v.lat]).addTo(map);
      markerRef.current.on("dragend", () => {
        const p = markerRef.current!.getLngLat();
        onChangeRef.current({ lat: Number(p.lat.toFixed(6)), lng: Number(p.lng.toFixed(6)) });
      });
    } else {
      markerRef.current.setLngLat([v.lng, v.lat]);
    }
  };

  useEffect(() => {
    let dead = false;
    (async () => {
      const lib = await import("maplibre-gl");
      if (dead || !host.current) return;
      libRef.current = lib;
      const c = value ?? hint ?? CAMPUSES[campus];
      const map = new lib.Map({
        container: host.current,
        style: "https://tiles.openfreemap.org/styles/liberty",
        center: [c.lng, c.lat],
        zoom: value ? 18 : hint?.zoom ?? 16,
        attributionControl: false,
      });
      mapRef.current = map;
      map.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
      for (const g of CAMPUS_GATES[campus]) {
        const el = document.createElement("div");
        el.className = "gate-pin";
        el.textContent = "Cổng";
        el.title = g.name;
        new lib.Marker({ element: el }).setLngLat([g.lng, g.lat]).addTo(map);
      }
      if (reference) {
        const el = document.createElement("div");
        el.className = "gate-pin";
        el.textContent = reference.label;
        el.title = reference.label;
        new lib.Marker({ element: el }).setLngLat([reference.lng, reference.lat]).addTo(map);
      }
      if (value) placeMarker(value);
      map.on("click", (e) => {
        const v = { lat: Number(e.lngLat.lat.toFixed(6)), lng: Number(e.lngLat.lng.toFixed(6)) };
        placeMarker(v);
        onChangeRef.current(v);
      });
    })();
    return () => {
      dead = true;
      markerRef.current = null;
      mapRef.current?.remove();
      mapRef.current = null;
    };
    // tạo lại bản đồ khi đổi cơ sở
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [campus]);

  useEffect(() => {
    if (value) placeMarker(value);
    else { markerRef.current?.remove(); markerRef.current = null; }
  }, [value?.lat, value?.lng]);

  useEffect(() => {
    if (hint && mapRef.current) mapRef.current.flyTo({ center: [hint.lng, hint.lat], zoom: hint.zoom ?? 17 });
  }, [hint?.lat, hint?.lng, hint?.zoom]);

  return (
    <div className="loc-picker">
      <div ref={host} className="loc-picker-map" style={{ height: 260, borderRadius: 12, overflow: "hidden" }} />
      <p className="hx-muted" style={{ margin: "6px 0 0" }}>
        {value
          ? `Đã ghim: ${value.lat.toFixed(6)}, ${value.lng.toFixed(6)} — kéo ghim để chỉnh.`
          : emptyText ?? "Bấm vào đúng cửa quán trên bản đồ để ghim vị trí (phóng to để thấy hẻm)."}
      </p>
    </div>
  );
}
