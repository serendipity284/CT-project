import { X } from "lucide-react";
import type { ViewedPlace } from "../lib/view-history";
import { OPEN_LABEL, type OpenStatus } from "../lib/open-status";

/** Một tiêu chí AI đã hiểu từ câu chat: món, giá, bán kính, dị ứng... */
export type Criterion = { key: string; label: string; removable: boolean; title?: string };

export type ListSort = "best" | "near" | "price_asc" | "rating";
const SORTS: { key: ListSort; label: string }[] = [
  { key: "best", label: "Phù hợp nhất" },
  { key: "near", label: "Gần nhất" },
  { key: "price_asc", label: "Rẻ nhất" },
  { key: "rating", label: "Đánh giá cao" },
];

/** Bong bóng "đang trả lời" trong lúc chờ Gemini / tìm quán. */
export function TypingBubble() {
  return (
    <div className="hx-row bot" aria-live="polite">
      <span className="hx-typing" aria-label="Đang tìm quán cho bạn">
        <i /><i /><i />
      </span>
    </div>
  );
}

/** Thanh tiêu chí: cho người dùng thấy AI hiểu gì, bấm ✕ để bỏ một tiêu chí. */
export function CriteriaBar({ items, onRemove, disabled }: {
  items: Criterion[];
  onRemove: (key: string) => void;
  disabled?: boolean;
}) {
  if (!items.length) return null;
  return (
    <div className="hx-criteria" aria-label="Tiêu chí đang lọc">
      <span className="hx-criteria-label">Đang lọc:</span>
      {items.map((c) => (
        <span key={c.key} className={c.key.startsWith("allergy:") ? "hx-chip is-warn" : c.key.startsWith("sugg:") ? "hx-chip is-idea" : "hx-chip"} title={c.title}>
          {c.key.startsWith("sugg:") ? (
            <button type="button" className="hx-chip-pick" disabled={disabled}
              onClick={() => onRemove("pick:" + c.key.slice("sugg:".length))}>🍽 {c.label}</button>
          ) : c.label}
          {c.removable && (
            <button type="button" className="hx-chip-x" disabled={disabled} aria-label={`Bỏ tiêu chí ${c.label}`} onClick={() => onRemove(c.key)}>
              <X size={13} />
            </button>
          )}
        </span>
      ))}
    </div>
  );
}

export function SortBar({ value, onChange }: { value: ListSort; onChange: (s: ListSort) => void }) {
  return (
    <div className="hx-sortbar" role="group" aria-label="Sắp xếp danh sách">
      {SORTS.map((s) => (
        <button key={s.key} type="button" className={value === s.key ? "is-on" : ""} aria-pressed={value === s.key}
          onClick={() => onChange(s.key)}>
          {s.label}
        </button>
      ))}
    </div>
  );
}

export function OpenBadge({ status }: { status: OpenStatus | null }) {
  if (!status) return null;
  return <span className={`hx-open is-${status}`}>{OPEN_LABEL[status]}</span>;
}

export const SAMPLE_PROMPTS = [
  "Cơm dưới 35k gần trường",
  "Bún bò trong 500m, không ăn hành",
  "Đang buồn, ăn gì cho vui?",
  "Quán còn mở lúc 9h tối",
  "Đi 4 người tầm 200k",
];

/** Màn chat trống: câu mẫu + quán xem gần đây + gợi ý đổi món. */
export function StarterPanel({ onSend, recent, nudge, onOpenRecent }: {
  onSend: (text: string) => void;
  recent: ViewedPlace[];
  nudge: { cuisine: string; count: number; alternatives: string[] } | null;
  onOpenRecent: (id: number) => void;
}) {
  return (
    <div className="hx-starter">
      {nudge && (
        <div className="hx-nudge">
          <p>
            Tuần này bạn đã xem quán <strong>{nudge.cuisine}</strong> {nudge.count} lần. Đổi món thử nhé?
          </p>
          <div className="hx-starter-row">
            {nudge.alternatives.map((c) => (
              <button key={c} type="button" onClick={() => onSend(`Tìm quán ${c.toLowerCase()}`)}>{c}</button>
            ))}
          </div>
        </div>
      )}
      {recent.length > 0 && (
        <div>
          <p className="hx-starter-title">Xem lại gần đây</p>
          <div className="hx-starter-row">
            {recent.map((v) => (
              <button key={v.id} type="button" className="is-recent" onClick={() => onOpenRecent(v.id)}>{v.name}</button>
            ))}
          </div>
        </div>
      )}
      <div>
        <p className="hx-starter-title">Thử hỏi</p>
        <div className="hx-starter-row">
          {SAMPLE_PROMPTS.map((s) => (
            <button key={s} type="button" onClick={() => onSend(s)}>{s}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
