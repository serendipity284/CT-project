// So khớp tên món theo NGUYÊN TỪ, tôn trọng dấu tiếng Việt.
// Bản Python giống hệt: backend-python/services/dish_match.py — sửa một bên thì sửa cả hai.
//  1. Cụm từ truy vấn phải xuất hiện liền nhau, trọn từ, trong tên món.
//  2. Truy vấn có dấu (và tên món có dấu) -> so có dấu: "phở" chỉ khớp "phở", không khớp "phô mai".
//     Truy vấn không dấu / tên món nhập không dấu -> so không dấu: "pho bo" vẫn khớp "Phở bò".
//  3. Từ bị "nhốt" trong món ghép không khớp khi gõ riêng: "mì" ≠ "bánh mì", "gà" ≠ "ga tô", "bò" ≠ "bò bía".

// từ trong [ ] là từ bị nhốt ("bánh" vẫn khớp "bánh mì", "mì" thì không)
const COMPOUND_DISHES = [
  "bánh [mì]", "bột [mì]", "[bò] bía", "[ga] tô", "[phô] mai", "bánh [canh]", "bánh [căn]",
  "sữa [chua]", "[cà] phê", "[cà] ri", "bánh [bò]", "[mì] căn",
];

function tokens(text: string): string[] {
  return (text || "").toLowerCase().normalize("NFC").match(/[\p{L}\p{N}_]+/gu) ?? [];
}

function strip(token: string): string {
  return token.replace(/đ/g, "d").normalize("NFD").replace(/\p{M}/gu, "");
}

const hasMarks = (xs: string[]) => xs.some((x) => strip(x) !== x);

function find(hay: string[], needle: string[]): number[] {
  const out: number[] = [];
  for (let i = 0; i + needle.length <= hay.length; i++) {
    if (needle.every((w, k) => hay[i + k] === w)) out.push(i);
  }
  return out;
}

const COMPOUNDS = COMPOUND_DISHES.map((spec) => {
  const words = spec.split(" ");
  return {
    toks: words.map((w) => tokens(w.replace(/[[\]]/g, ""))[0]),
    locked: words.flatMap((w, k) => (w.startsWith("[") ? [k] : [])),
  };
});

export function dishMatches(query: string, text: string): boolean {
  const q = tokens(query);
  if (!q.length) return true;
  const t = tokens(text);
  const accented = hasMarks(q) && hasMarks(t);
  const norm = (xs: string[]) => (accented ? xs : xs.map(strip));
  const cq = norm(q), ct = norm(t);
  return find(ct, cq).some((i) => {
    const end = i + cq.length;
    return !COMPOUNDS.some(({ toks, locked }) => {
      const comp = norm(toks);
      return find(ct, comp).some((j) => {
        const covers = i <= j && end >= j + comp.length;
        const hitsLocked = locked.some((k) => i <= j + k && j + k < end);
        return hitsLocked && !covers;
      });
    });
  });
}

export const anyDishMatches = (query: string, texts: (string | null | undefined)[]) =>
  texts.some((t) => !!t && dishMatches(query, t));
