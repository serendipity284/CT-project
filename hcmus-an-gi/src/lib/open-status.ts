import { openAt } from "./chat-search";

export type OpenStatus = "open" | "closing" | "closed";

/** Trạng thái mở cửa theo giờ hiện tại. "closing" = còn mở nhưng đóng trong vòng `soonMin` phút.
 *  Trả về null khi giờ mở cửa trống hoặc không đọc được (không đoán). */
export function openStatus(hours: string | null | undefined, now = new Date(), soonMin = 30): OpenStatus | null {
  const h = (hours || "").trim();
  if (!h || !/\d|24\s*\/\s*(?:7|24)/.test(h)) return null;
  // không có khoảng giờ nào đọc được -> không kết luận
  if (!/24\s*\/\s*(?:7|24)/.test(h) && !/(\d{1,2})(?::|h)(\d{2})?\s*[-–—]\s*(\d{1,2})(?::|h)(\d{2})?/i.test(h)) return null;
  const minute = now.getHours() * 60 + now.getMinutes();
  if (!openAt(h, minute)) return "closed";
  return openAt(h, (minute + soonMin) % 1440) ? "open" : "closing";
}

export const OPEN_LABEL: Record<OpenStatus, string> = {
  open: "Đang mở",
  closing: "Sắp đóng",
  closed: "Đã đóng",
};
