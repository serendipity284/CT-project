import { CAMPUSES, type CampusId } from "../lib/campuses";

/** Nút chọn cơ sở: Quận 5 / Làng Đại học. */
export function CampusToggle({ value, onChange, disabled }: {
  value: CampusId;
  onChange: (c: CampusId) => void;
  disabled?: boolean;
}) {
  return (
    <div className="campus-toggle" role="radiogroup" aria-label="Chọn cơ sở">
      {(Object.keys(CAMPUSES) as CampusId[]).map((id) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={value === id}
          className={value === id ? "campus-toggle-btn is-on" : "campus-toggle-btn"}
          title={CAMPUSES[id].label}
          disabled={disabled}
          onClick={() => value !== id && onChange(id)}
        >
          {id === "q5" ? "Quận 5" : "Làng Đại học"}
        </button>
      ))}
    </div>
  );
}
