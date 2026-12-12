export type Spec = {
  model: string;
  field: string;
  condition: string;
  value: string;
};
export function parseTable(text: string): Spec[] {
  const rows = text
    .trim()
    .split(/\r?\n/)
    .filter((s) => s.trim());
  if (!rows.length || rows.length > 100)
    throw Error("每份表需要 1 至 100 条记录。");
  return rows.map((s, i) => {
    const cols = s.split(s.includes("\t") ? "\t" : "|").map((v) => v.trim());
    if (cols.length !== 4 || cols.some((x) => !x || x.length > 80))
      throw Error("第 " + (i + 1) + " 行需要 4 个非空单元格，每格最多 80 字。");
    const [model, field, condition, value] = cols;
    return { model, field, condition, value };
  });
}
const id = (v: string) => v.normalize("NFC").trim().replace(/\s+/g, " ");
function same(a: string, b: string) {
  if (id(a) === id(b)) return true;
  const re =
    /^(\d+(?:\.\d+)?)\s*(kg|g|mm|cm|m|mL|L|ml|W|Hz|kHz|h|分钟|小时|克|千克|毫升|升)$/;
  const x = a.match(re),
    y = b.match(re);
  if (!x || !y) return false;
  const units: Record<string, [string, number]> = {
    kg: ["g", 3],
    千克: ["g", 3],
    克: ["g", 0],
    mm: ["mm", 0],
    cm: ["mm", 1],
    m: ["mm", 3],
    L: ["ml", 3],
    升: ["ml", 3],
    mL: ["ml", 0],
    毫升: ["ml", 0],
    kHz: ["Hz", 3],
    小时: ["h", 0],
  };
  function canonical(m: RegExpMatchArray) {
    const [base, k] = units[m[2]] ?? [m[2], 0];
    const [whole, part = ""] = m[1].split(".");
    return base + ":" + BigInt(whole + part + "0".repeat(80 + k - part.length));
  }
  return canonical(x) === canonical(y);
}
export function evaluate(rows: Spec[], claim: Spec) {
  const equal = (k: keyof Spec, r: Spec) => id(r[k]) === id(claim[k]);
  const model = rows.filter((r) => equal("model", r));
  const fields = model.filter((r) => equal("field", r));
  const hits = fields.filter((r) => equal("condition", r));
  const source = hits[0];
  const unknown = (why: string) => ({
    status: "待核实",
    why,
    index: -1,
    expected: "",
  });
  if (!claim.value.trim()) return unknown("请输入待审数值。");
  if (!model.length) return unknown("规格表中未收录此型号。");
  if (!fields.length) return unknown("这个型号没有对应字段。");
  if (!source) return unknown("条件不一致，不能借用其他条件下的参数。");
  if (hits.some((r) => !same(source.value, r.value)))
    return unknown("规格表中同一条件存在多个不同值，请核实来源。");
  const pass = same(source.value, claim.value);
  const number = /^(\d+(?:\.\d+)?)\s*([^\d\s]*)$/;
  const a = claim.value.trim().match(number),
    b = source.value.match(number);
  if (!pass && (!a || !b || a[2] !== b[2]))
    return unknown(
      "单位、格式或文本不同，请人工比对。参考值为 " + source.value + "。",
    );
  return {
    status: pass ? "一致" : "冲突",
    why: pass
      ? "型号、字段、条件和数值均匹配。"
      : "该条件下的规格为 " + source.value + "。",
    index: rows.indexOf(source),
    expected: source.value,
  };
}
export const samples = [
  {
    name: "无线耳机",
    title: "漫游系列",
    type: "buds",
    source:
      "N1 | 播放时长 | 降噪开启 | 6 小时\nN1 | 播放时长 | 降噪关闭 | 9 小时\nN1 Pro | 播放时长 | 降噪开启 | 9 小时\nN1 | 单耳重量 | 不含耳帽 | 4.5 g",
    claims:
      "N1 | 播放时长 | 降噪开启 | 9 小时\nN1 | 播放时长 | 降噪关闭 | 9 小时\nN1 | 单耳重量 | 不含耳帽 | 5 g\nN1 | 充电时间 | 有线 | 30 分钟",
  },
  {
    name: "便携投影",
    title: "暮光系列",
    type: "beam",
    source:
      "P2 | 亮度 | 标准模式 | 500 lm\nP2 | 亮度 | 高亮模式 | 800 lm\nP2 | 机身重量 | 不含电源 | 1.2 kg\nP2 Max | 亮度 | 标准模式 | 900 lm",
    claims:
      "P2 | 亮度 | 标准模式 | 800 lm\nP2 | 机身重量 | 不含电源 | 1200 g\nP2 Max | 亮度 | 标准模式 | 900 lm\nP2 | 亮度 | 节能模式 | 300 lm",
  },
  {
    name: "随行水杯",
    title: "山野系列",
    type: "cup",
    source:
      "B3 | 容量 | 满杯 | 600 mL\nB3 | 容量 | 建议水位 | 500 mL\nB3 | 重量 | 含杯盖 | 320 g\nB3 Mini | 容量 | 满杯 | 350 mL",
    claims:
      "B3 | 容量 | 建议水位 | 600 mL\nB3 Mini | 容量 | 满杯 | 350 mL\nB3 | 重量 | 含杯盖 | 0.32 kg\nB3 | 保温时间 | 室温 | 12 小时",
  },
];
