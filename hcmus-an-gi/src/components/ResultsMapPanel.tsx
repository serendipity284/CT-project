import { X } from "lucide-react";
import { CampusMap } from "./CampusMap";
import { MapBoundary } from "./PlacePage";
import { CampusToggle } from "./CampusToggle";
import type { CampusId } from "../lib/campuses";
import type { Place } from "../lib/places-data";

/** Desktop: bản đồ tất cả quán trong kết quả, ở khung bên phải khung chat. */
export function ResultsMapPanel({ campus, places, hoverId, onPick, onClose, onCampusChange, busy }: {
  campus: CampusId;
  onCampusChange?: (c: CampusId) => void;
  busy?: boolean;
  places: Place[];
  hoverId: number | null;
  onPick: (id: number) => void;
  onClose: () => void;
}) {
  return (
    <aside className="hx-side hx-side-map" aria-label="Bản đồ kết quả">
      <div className="hx-page">
        <div className="hx-page-bar">
          <h2 className="hx-page-title">Bản đồ {places.length} quán</h2>
          {onCampusChange && <CampusToggle value={campus} onChange={onCampusChange} disabled={busy} />}
          <button type="button" className="hx-back-btn" onClick={onClose} title="Ẩn bản đồ">
            <X size={18} /> Ẩn
          </button>
        </div>
        <p className="hx-muted" style={{ margin: "0 0 0.6rem" }}>
          Rê chuột vào thẻ quán để thấy vị trí, bấm ghim trên bản đồ để mở chi tiết.
        </p>
        <div className="hx-bigmap">
          <MapBoundary key={campus}>
            <CampusMap campus={campus} places={places} activeId={hoverId} routeCoords={[]} onPick={onPick} mode="overview" />
          </MapBoundary>
        </div>
      </div>
    </aside>
  );
}
