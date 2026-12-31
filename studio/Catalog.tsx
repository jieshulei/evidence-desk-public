import { Rail, SheetDialog } from "./Tide";
import { useState } from "react";
import {
  ArrowRight,
  Download,
  ClipboardPaste,
  Check,
  RotateCcw,
  Table2,
  Headphones,
  Projector,
  CupSoda,
} from "lucide-react";
import { samples, parseTable, evaluate, type Spec } from "./compare";
import "./catalog.css";
const icons = [Headphones, Projector, CupSoda];
const fields = ["型号", "字段", "适用条件", "数值"];

function create(name: string, source: string, claims: string, type: string) {
  const rows = parseTable(source),
    items = parseTable(claims);
  return {
    name,
    source,
    claims,
    type,
    rows,
    items,
    original: items,
    active: 0,
  };
}
export default function Catalog() {
  const [sets, setSets] = useState(() =>
    samples.map((s) => create(s.name, s.source, s.claims, s.type)),
  );
  const [tab, pick] = useState(0),
    [dialog, open] = useState(false),
    [src, setSrc] = useState(""),
    [copy, setCopy] = useState(""),
    [error, fail] = useState("");
  const current = sets[tab],
    { rows, items, active, original } = current;
  const claim = items[active],
    results = items.map((x) => evaluate(rows, x)),
    r = results[active];
  const update = (patch: Partial<typeof current>) =>
    setSets(sets.map((s, i) => (tab === i ? { ...s, ...patch } : s)));
  const unresolved = results.filter((x) => x.status !== "一致").length;
  const nextIssue = items
    .map((_, i) => (active + i + 1) % items.length)
    .find((i) => i !== active && results[i].status !== "一致");
  function selectItem(i: number) {
    update({ active: i });
    if (window.matchMedia("(max-width:840px)").matches)
      requestAnimationFrame(() =>
        document
          .getElementById("inspector")
          ?.scrollIntoView({ block: "start" }),
      );
  }
  function edit(value: string) {
    update({
      items: items.map((v, i) => (i === active ? { ...v, value } : v)),
    });
  }
  function paste() {
    setSrc(current.source);
    setCopy(current.claims);
    fail("");
    open(true);
  }
  function apply() {
    try {
      const custom = create("自定义物料", src, copy, "custom");
      setSets([...sets.slice(0, 3), custom]);
      pick(3);
      open(false);
    } catch (e) {
      fail((e as Error).message);
    }
  }
  function exportFile() {
    const table = [
      [
        "型号",
        "字段",
        "适用条件",
        "原始值",
        "待审值",
        "判定",
        "依据行",
        "参考值",
        "核查说明",
      ],
      ...items.map((x, i) => [
        x.model,
        x.field,
        x.condition,
        original[i].value,
        x.value,
        results[i].status,
        results[i].index < 0 ? "" : String(results[i].index + 1),
        results[i].expected,
        results[i].why,
      ]),
    ];
    const csv = table
      .map((row) =>
        row
          .map(
            (v) =>
              '"' +
              (/^\s*[-+=@]/.test(v) ? "'" : "") +
              v.replaceAll('"', '""') +
              '"',
          )
          .join(","),
      )
      .join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" }),
    );
    a.download = "SpecGuard-" + current.name + ".csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  const selectedKey = (x: Spec) =>
    x.model + " · " + x.field + " · " + x.condition;
  return (
    <div className="catalog tide">
      <Rail view="catalog">
        {" "}
        {sets.map((s, i) => {
          const Icon = icons[i] ?? Table2;
          return (
            <button key={i} aria-pressed={i === tab} onClick={() => pick(i)}>
              <Icon />
              {s.name}
            </button>
          );
        })}
      </Rail>
      <div className="desk">
        <div className="intro">
          <div>
            <h1>
              {tab === 3
                ? "自定义规格核查"
                : samples[tab].title + " · " + current.name}
            </h1>
            <p>
              {tab === 3
                ? "使用你粘贴的两份表，数据只在当前页面处理。"
                : "发布前核对型号、条件和数值。选一条冲突，按高亮规格修正并导出。此处为虚构样例。"}
            </p>
          </div>
          <div className="mastActions">
            <button className="solid" onClick={paste}>
              <ClipboardPaste />
              粘贴自己的数据
            </button>
            <button onClick={exportFile}>
              <Download />
              导出报告
            </button>
          </div>
        </div>
        <div className="pair">
          <section>
            <div className="topline">
              <h2>待发布参数</h2>
              <span className="progress" aria-live="polite">
                {items.length - unresolved}/{items.length} 一致 · {unresolved}{" "}
                条待处理
              </span>
              <button
                className="text"
                onClick={() => update({ items: original, active: 0 })}
              >
                <RotateCcw />
                重置本组
              </button>
            </div>
            <div className={"banner " + current.type}>
              <div>
                <small>
                  {tab === 3 ? "自定义数据" : "概念物料　/　0" + (tab + 1)}
                </small>
                <h3>{claim.model}</h3>
                <b>
                  {claim.field}　{claim.value || "—"}
                </b>
                <p>{claim.condition}</p>
              </div>
              {tab !== 3 && (
                <div className="product" aria-hidden>
                  <i />
                  <i />
                </div>
              )}
            </div>
            <div className="claims">
              {items.map((x, i) => (
                <button
                  key={i}
                  aria-pressed={active === i}
                  onClick={() => selectItem(i)}
                >
                  <span>{selectedKey(x)}</span>
                  <strong>{x.value || "—"}</strong>
                  <small className={"result" + results[i].status}>
                    {results[i].status}
                  </small>
                </button>
              ))}
            </div>
          </section>
          <section id="inspector">
            <div className="topline">
              <h2>规格核对</h2>
              {nextIssue !== undefined ? (
                <button className="text" onClick={() => selectItem(nextIssue)}>
                  下一条待处理 <ArrowRight />
                </button>
              ) : (
                <span>{unresolved ? "请核实当前项" : "本组全部一致"}</span>
              )}
            </div>
            <strong>{selectedKey(claim)}</strong>
            <div className="modify">
              <input
                aria-label="待审数值"
                maxLength={80}
                value={claim.value}
                onChange={(e) => edit(e.target.value)}
              />
              {r.status === "冲突" && (
                <button className="solid" onClick={() => edit(r.expected)}>
                  <Check />
                  采用规格值
                </button>
              )}
              {claim.value !== original[active].value && (
                <button onClick={() => edit(original[active].value)}>
                  撤销
                </button>
              )}
            </div>
            <div className={"feedback result" + r.status} role="status">
              <b>{r.status}</b>　{r.why}
              {r.status === "冲突" &&
                rows.some(
                  (x) =>
                    x.field === claim.field &&
                    x.value === claim.value &&
                    x.model === claim.model &&
                    x.condition !== claim.condition,
                ) && (
                  <div>
                    这个数值出现在同型号的「
                    {
                      rows.find(
                        (x) =>
                          x.field === claim.field &&
                          x.value === claim.value &&
                          x.model === claim.model &&
                          x.condition !== claim.condition,
                      )?.condition
                    }
                    」条件下。
                  </div>
                )}
            </div>
            <div className="topline">
              <h2>{tab === 3 ? "导入规格表" : "样例规格表"}</h2>
              <span>
                {r.index >= 0
                  ? "依据在第 " + (r.index + 1) + " 行"
                  : "没有唯一依据"}
              </span>
            </div>
            <div className="sheet">
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    {fields.map((n) => (
                      <th key={n}>{n}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((x, i) => (
                    <tr key={i} className={i === r.index ? "source" : ""}>
                      <td>{i + 1}</td>
                      <td>{x.model}</td>
                      <td>{x.field}</td>
                      <td>{x.condition}</td>
                      <td>{x.value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
        <div className="under">
          本页按规格表实时比对，不调用模型。缺少依据的条目会保留在导出报告中。{" "}
          <a href="#camera">
            查看从海报定位到手册引文的完整案例 <ArrowRight />
          </a>
        </div>
      </div>
      {dialog && (
        <SheetDialog label="用自己的规格表核查" dismiss={() => open(false)}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              apply();
            }}
          >
            <h2>用自己的规格表核查</h2>
            <p>
              从 Excel
              复制四列，不含表头。每行依次填型号、字段、适用条件、数值，用制表符或
              | 分隔。无条件填「通用」，每表最多 100 行。
            </p>
            <label>
              参考规格表
              <textarea
                autoFocus
                rows={5}
                value={src}
                onChange={(e) => setSrc(e.target.value)}
              />
            </label>
            <label>
              待发布参数
              <textarea
                rows={5}
                value={copy}
                onChange={(e) => setCopy(e.target.value)}
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <p>仅在本页处理。重新核查会替换上一组自定义数据，刷新后清空。</p>
            <div className="modify">
              <button type="button" onClick={() => open(false)}>
                取消
              </button>
              <button className="solid">开始核查</button>
            </div>
          </form>
        </SheetDialog>
      )}
    </div>
  );
}
