import speed from "./speed.json";
import depth from "./depth.json";
import { Trial, type Finding } from "./Trial";
import React, { useState, useRef } from "react";
import Study from "./Study";
import Catalog from "./Catalog";
import { createRoot } from "react-dom/client";
import {
  ScanLine,
  Upload,
  Download,
  ExternalLink,
  FileImage,
  ChevronLeft,
  ChevronRight,
  Check,
  RefreshCw,
  ZoomIn,
  ZoomOut,
  ArrowUpRight,
  TextCursorInput,
  FileText,
  ScanText,
  Layers,
  ChevronDown,
  Sparkles,
  Pencil,
  BookOpen,
  LoaderCircle,
  RotateCcw,
} from "lucide-react";
import example from "./preview.json";
import "./style.css";
import "./tour.css";
import "./tide.css";
import { ThemeButton, SheetDialog } from "./Tide";
type Evidence = {
  text: string;
  paragraph: number;
  version: string;
  source_url: string;
};
type Part = {
  claim: string;
  model: string;
  field: string;
  verdict: string;
  note: string;
  evidence: Evidence | null;
  mode: string;
  candidates?: Evidence[];
};
type Line = {
  text: string;
  box: number[] | null;
  confidence: number | null;
  page: number;
};
type Row = Line & {
  parts: Part[];
  decision: string;
  memo: string;
  revision: number;
  verdict: string;
  original?: string;
};
type Job = {
  name: string;
  id: string;
  assets: string[];
  items: Row[];
  ignored: Line[];
  state: string;
  progress: string;
  model: string;
  remote: boolean;
  revision: string;
  version?: number;
};
const labels: Record<string, string> = {
  conflict: "冲突",
  match: "一致",
  unknown: "待核实",
  accept: "保留",
  edit: "需修改",
  pending: "待补证",
  supports: "支持",
  does_not_support: "不支持",
  insufficient: "资料不足",
};
const repo = "https://github.com/jieshulei/evidence-desk-public";
const publicDemo = import.meta.env.MODE === "pages";
const msg = (e: unknown) => (e instanceof Error ? e.message : "请重试");
async function request(url: string, method = "GET", body?: unknown) {
  const res = await fetch(url, {
    method,
    headers:
      body instanceof FormData ? {} : { "Content-Type": "application/json" },
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    throw new Error(
      typeof d.detail === "string" ? d.detail : "操作失败，请检查文件和服务。",
    );
  }
  return res.json();
}
function download(file: Blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = "SpecGuard-审核报告.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function advice(row: Row) {
  return row.parts
    .filter((p) => p.verdict === "conflict")
    .map((p) => {
      if (p.field.startsWith("全景"))
        return "请删除不支持的拍摄组合，按手册选用同一行的分辨率和帧率。";
      if (p.field.includes("导出")) return "建议删除原画导出承诺。" + p.note;
      return (
        "请将「" + p.field + "」改为 " + p.note.replace(/^手册标注为 /, "")
      );
    })
    .join(" ");
}
const library: Job[] = [
  example,
  speed,
  depth,
  { ...example, name: "我的参数试验", items: [], assets: [], ignored: [] },
];
function Poster({ src, zoom }: { src: string; zoom: number }) {
  const [status, setStatus] = useState("loading");
  return (
    <>
      <img
        alt="待审核物料原图"
        src={src}
        style={{ height: "calc(var(--paper) * " + zoom + ")" }}
        onLoad={() => setStatus("ready")}
        onError={() => setStatus("error")}
      />
      {status !== "ready" && (
        <span className="posterStatus" role="status">
          {status === "loading"
            ? "正在加载海报…"
            : "海报加载失败，请刷新重试。仍可查看核查结果。"}
        </span>
      )}
    </>
  );
}
function App() {
  const [tab, pick] = useState(0);
  const savedTabs = useRef<Job[]>([...library]);
  const trial = publicDemo && tab === 3;
  function switchTo(n: number) {
    if (n === tab) return;
    savedTabs.current[tab] = job;
    pick(n);
    reset(savedTabs.current[n]);
    document.querySelector(".panel")?.scrollTo({ top: 0 });
  }
  function add(part: Finding) {
    const i = job.items.findIndex((r) => r.text === part.claim);
    if (i >= 0) {
      jump(i);
      notify("已定位到清单中的相同文案");
      return;
    }
    if (job.items.length >= 40) {
      fail("本次最多 40 条，请导出后重置。");
      return;
    }
    const r: Row = {
      text: part.claim,
      page: 0,
      confidence: null,
      box: null,
      parts: [part],
      revision: 0,
      verdict: part.verdict,
      decision: "",
      memo: "",
    };
    const j = { ...job, items: [...job.items, r] };
    setJob(j);
    setFilter("");
    select(job.items.length, j);
    notify("已加入清单，可复核并导出");
    requestAnimationFrame(() =>
      document.querySelector(".open")?.scrollIntoView({ block: "nearest" }),
    );
  }
  const [job, setJob] = useState<Job>(example);
  const [active, setActive] = useState(0),
    [zoom, setZoom] = useState(1),
    [page, setPage] = useState(0);
  const [busy, wait] = useState(""),
    [error, fail] = useState(""),
    [notice, notify] = useState("");
  const [modal, show] = useState(""),
    [input, write] = useState(""),
    [extra, setExtra] = useState(-1);
  const [decision, choose] = useState(""),
    [memo, note] = useState(""),
    [hint, setHint] = useState("");
  const [filter, setFilter] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const demo = job.id === "example";
  const base = "/api/jobs/" + job.id;
  const version = "version=" + (job.version ?? 0);
  const row = job.items[active];
  const dirty = row && (decision !== row.decision || memo !== row.memo);
  const reviewed = job.items.filter((i) => i.decision).length;
  const items = job.items
    .map((r, i) => ({ ...r, i }))
    .filter((r) => !filter || r.verdict === filter);
  function select(i: number, j = job) {
    const r = j.items[i];
    setActive(i);
    setPage(r?.page || 0);
    choose(r?.decision || "");
    note(r?.memo || "");
    setHint("");
    notify("");
    fail("");
  }
  function reset(j: Job) {
    setJob(j);
    setFilter("");
    setZoom(1);
    select(0, j);
  }
  async function run(fn: () => Promise<void>, label = "处理中") {
    if (busy) return;
    fail("");
    notify("");
    wait(label);
    show("");
    try {
      await fn();
    } catch (e) {
      fail(e instanceof TypeError && e.message === "Failed to fetch"
        ? "本机服务连接中断。保存可能已生效，请重新载入任务核对后再操作。"
        : msg(e));
    } finally {
      wait("");
    }
  }
  function upload(f?: File) {
    return run(async () => {
      let result;
      if (f) {
        if (f.size > 12 * 1024 * 1024) throw Error("文件不能超过 12 MB");
        const data = new FormData();
        data.append("file", f);
        result = await request("/api/upload", "POST", data);
      } else result = await request("/api/text", "POST", { text: input });
      for (;;) {
        const j = (await request("/api/jobs/" + result.id)) as Job;
        if (j.state === "error") throw Error(j.progress);
        if (j.state === "done") {
          reset(j);
          return;
        }
        wait(j.progress);
        await new Promise((r) => setTimeout(r, 420));
      }
    }, "正在导入");
  }
  function save() {
    run(async () => {
      const change = { decision, memo, revision: row.revision };
      const saved = demo
        ? { ...row, ...change }
        : await request(base + "/" + active + "?" + version, "PUT", change);
      const j = {
        ...job,
        version: (job.version ?? 0) + 1,
        items: job.items.map((x, k) => (k === active ? saved : x)),
      };
      setJob(j);
      const next =
        items.find((x) => x.i > active && !x.decision) ??
        items.find((x) => x.i !== active && !x.decision);
      if (next) {
        select(next.i, j);
        requestAnimationFrame(() =>
          document.querySelector(".open")?.scrollIntoView({ block: "nearest" }),
        );
      }
      notify(demo ? "已暂存于本页，可导出 CSV" : "已保存复核结果");
    });
  }
  function reload() {
    return run(async () => {
      const fresh = await request(base);
      reset(fresh);
      select(Math.min(active, Math.max(0, fresh.items.length - 1)), fresh);
      notify("已载入服务器记录，请核对后继续。");
    });
  }
  function exportCsv() {
    if (dirty) {
      fail("本条有未保存的修改。请先保存，再导出报告。");
      return;
    }
    run(async () => {
      if (!demo) {
        const res = await fetch(base + "/export.csv?" + version);
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw Error(data.detail || "导出失败，请检查本地服务。");
        }
        download(await res.blob());
        return;
      }
      const table = [
        [
          "演示物料",
          "原文",
          "系统核查",
          "引用",
          "来源",
          "版本",
          "复核",
          "备注",
        ],
        ...job.items.flatMap((r) =>
          r.parts.map((p) => [
            job.name,
            r.text,
            labels[p.verdict],
            p.evidence?.text || "",
            p.evidence?.source_url || "",
            p.evidence?.version || "",
            labels[r.decision] || "未复核",
            r.memo,
          ]),
        ),
      ];
      const csv = table
        .map((a) =>
          a
            .map(
              (v) =>
                '"' +
                (/^[\s]*[+@=-]/.test(v) ? "'" : "") +
                v.replaceAll('"', '""') +
                '"',
            )
            .join(","),
        )
        .join("\r\n");
      download(new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" }));
    });
  }
  function correct(i = -1) {
    setExtra(i);
    write(i < 0 ? row.text : job.ignored[i].text);
    show("纠正文字");
  }
  function recheck() {
    run(async () => {
      const j = await request(
        base +
          "/" +
          (extra < 0 ? active : extra) +
          "/recheck?ignored=" +
          (extra >= 0) +
          "&revision=" +
          (row?.revision || 0) + "&" + version,
        "POST",
        { text: input },
      );
      setJob(j);
      setFilter("");
      select(extra < 0 ? active : j.items.length - 1, j);
    }, "重新核查中");
  }
  function suggest() {
    if (
      job.remote &&
      !confirm("将本条文案和候选摘录发往配置的模型服务，可能产生费用。继续？")
    )
      return;
    run(async () => {
      setHint("");
      const a = await request(base + "/" + active + "/suggest?revision=" + row.revision, "POST");
      const current = await request(base) as Job;
      if (current.items[active]?.revision !== row.revision)
        throw Error("复核期间文案已变化，请重新载入任务。");
      setHint(
        a
          .map(
            (x: {
              verdict: string;
              analysis: string;
              quotes: { quote: string }[];
            }) =>
              labels[x.verdict] +
              " · " +
              x.analysis +
              " " +
              x.quotes.map((c) => "「" + c.quote + "」").join(" "),
          )
          .join(" / "),
      );
    }, "正在校验模型引文");
  }
  function jump(i: number) {
    setFilter("");
    select(i);
    requestAnimationFrame(() =>
      document.querySelector(".open")?.scrollIntoView({ block: "nearest" }),
    );
  }
  return (
    <div
      className="shell"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!publicDemo && e.dataTransfer.files[0])
          upload(e.dataTransfer.files[0]);
      }}
    >
      <header inert={!!busy}>
        <div className="brand">
          <span>
            <ScanLine size={24} />
          </span>
          SpecGuard
        </div>
        {publicDemo ? (
          <a className="home" href="#catalog">
            ← 通用核查
          </a>
        ) : (
          <span className="title">产品物料审核</span>
        )}
        <div className="spacer" />
        <a href={repo} target="_blank" rel="noreferrer">
          项目源码 <ArrowUpRight size={15} />
        </a>
        {!publicDemo ? (
          <>
            <input
              hidden
              ref={file}
              type="file"
              accept=".png,.jpg,.jpeg,.webp,.pdf"
              onChange={(e) => {
                if (e.target.files?.[0]) upload(e.target.files[0]);
                e.target.value = "";
              }}
            />
            <button
              className="quiet"
              onClick={() => {
                write("");
                show("粘贴文案");
              }}
            >
              <TextCursorInput />
              粘贴文案
            </button>
            <button className="solid" onClick={() => file.current?.click()}>
              <Upload />
              导入物料
            </button>
          </>
        ) : (
          <a
            className="install"
            href={repo + "#local"}
            target="_blank"
            rel="noreferrer"
          >
            <Download />
            本地运行
          </a>
        )}
        {publicDemo && (
          <button className="solid" onClick={() => switchTo(trial ? 0 : 3)}>
            <TextCursorInput />
            {trial ? "返回海报" : "亲手改参数"}
          </button>
        )}
        <ThemeButton />
      </header>
      <div className={publicDemo ? "bar tourbar" : "bar"} inert={!!busy}>
        {publicDemo ? (
          <nav className="samples" aria-label="切换审核物料">
            {["X4 Air · 轻装", "X4 · 运动", "X5 · 潜水", "参数试验"].map(
              (name, n) => (
                <button
                  key={name}
                  aria-pressed={tab === n}
                  onClick={() => switchTo(n)}
                >
                  {n < 3 && <img alt="" src={library[n].assets[0]} />}
                  {name}
                </button>
              ),
            )}
          </nav>
        ) : (
          <>
            {" "}
            <FileImage />
            <b>{job.name}</b>
            {demo ? (
              <small>交互样例</small>
            ) : (
              <button className="text" onClick={() => reset(example)}>
                查看样例
              </button>
            )}
          </>
        )}
        <span className="spacer" />
        <span className="muted count">
          {reviewed} / {job.items.length} 已复核
        </span>
        <button
          className="export"
          disabled={!job.items.length}
          onClick={exportCsv}
        >
          <Download />
          导出报告
        </button>
      </div>
      {error && (
        <div role="alert" className="error" inert={!!busy}>
          {error}
          {!demo && (
            <button className="text" onClick={() => {
              if (!dirty || confirm("重新载入会丢弃当前未保存的修改，继续吗？")) reload();
            }}>重新载入任务</button>
          )}
          <button className="text" onClick={() => fail("")}>
            关闭
          </button>
        </div>
      )}
      <main inert={!!busy}>
        {trial ? (
          <Trial add={add} />
        ) : (
          <section className="stage">
            <div className="tools">
              {job.assets.length > 0 ? (
                <>
                  <button
                    aria-label="缩小"
                    disabled={zoom <= 0.7}
                    onClick={() => setZoom(zoom - 0.15)}
                  >
                    <ZoomOut />
                  </button>
                  <button className="percent" onClick={() => setZoom(1)}>
                    {Math.round(zoom * 100)}%
                  </button>
                  <button
                    aria-label="放大"
                    disabled={zoom >= 2}
                    onClick={() => setZoom(zoom + 0.15)}
                  >
                    <ZoomIn />
                  </button>
                </>
              ) : (
                <span>文本模式</span>
              )}
              <div className="spacer" />
              {job.assets.length > 1 && (
                <>
                  <button
                    aria-label="上一页"
                    disabled={!page}
                    onClick={() => setPage(page - 1)}
                  >
                    <ChevronLeft />
                  </button>
                  {page + 1} / {job.assets.length}
                  <button
                    aria-label="下一页"
                    disabled={page + 1 === job.assets.length}
                    onClick={() => setPage(page + 1)}
                  >
                    <ChevronRight />
                  </button>
                </>
              )}
              {demo && !publicDemo && (
                <button
                  className="rerun"
                  onClick={() =>
                    fetch("./sample.png")
                      .then((r) => r.blob())
                      .then((b) => upload(new File([b], "X4 Air.png")))
                  }
                >
                  <RefreshCw />
                  重新识别样例
                </button>
              )}
              {demo && publicDemo && (
                <button className="rerun" onClick={() => reset(library[tab])}>
                  <RotateCcw />
                  重置样例
                </button>
              )}
            </div>
            <div className="viewport">
              {job.assets.length ? (
                <div className="paper">
                  <Poster
                    key={job.assets[page]}
                    src={job.assets[page]}
                    zoom={zoom}
                  />
                  {job.items.map((x, i) => {
                    if (x.page !== page || !x.box) return null;
                    const [a, b, c, d] = x.box;
                    return (
                      <button
                        key={i}
                        aria-label={"查看第" + (i + 1) + "条"}
                        className={
                          "region " + x.verdict + (i === active ? " focus" : "")
                        }
                        style={{
                          left: a * 100 + "%",
                          top: b * 100 + "%",
                          width: (c - a) * 100 + "%",
                          height: (d - b) * 100 + "%",
                        }}
                        onClick={() => jump(i)}
                      >
                        <em>{i + 1}</em>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <article>
                  {job.items.map((x, i) => (
                    <button
                      key={i}
                      className={i === active ? "picked" : ""}
                      onClick={() => jump(i)}
                    >
                      {i + 1}. {x.text}
                    </button>
                  ))}
                </article>
              )}
            </div>
            <footer>
              {demo
                ? publicDemo
                  ? [
                      "试试第 2 条，再切到 X4 对比相同的拍摄规格",
                      "对比 X4 Air 第 2 条，看看同样的帧率能否使用",
                      "对比第 1、2 条，防水深度取决于是否装壳",
                    ][tab]
                  : "自制样稿 · 故意包含参数错误，点击标注查看依据"
                : job.assets.length
                  ? "点击标注核查对应文字 · OCR 可能误读"
                  : "每行文案可单独复核"}
            </footer>
          </section>
        )}
        <section className="panel">
          <div className="results">
            <h1>{trial ? "复核清单" : "核查结果"}</h1>
            {trial ? (
              <button
                className="text"
                disabled={!job.items.length}
                onClick={() => {
                  if (confirm("清空所有试验条目及复核记录？"))
                    reset(library[3]);
                }}
              >
                清空清单
              </button>
            ) : (
              <span className="muted">手册摘录 · 9 份</span>
            )}
          </div>
          <div className="filters">
            {["", "conflict", "match", "unknown"].map((v) => (
              <button
                key={v}
                className={(v || "all") + (v === filter ? " chosen" : "")}
                onClick={() => {
                  setFilter(v);
                  const n = job.items.findIndex((x) => !v || x.verdict === v);
                  if (n >= 0) select(n);
                }}
              >
                {labels[v] || "全部"}{" "}
                <b>{job.items.filter((x) => !v || x.verdict === v).length}</b>
              </button>
            ))}
          </div>
          {notice && (
            <div role="status" className="notice">
              <Check />
              {notice}
            </div>
          )}
          {!items.length && (
            <p className="empty">
              {trial && !job.items.length
                ? "点「加入复核清单」，可以把修改前后的文案一起导出。"
                : "没有这类条目，请切换筛选条件。"}
            </p>
          )}
          {items.map((r) => (
            <div
              className={"entry " + (r.i === active ? "open" : "")}
              key={r.i}
            >
              <button
                className="line"
                aria-expanded={active === r.i}
                onClick={() => select(r.i)}
              >
                <em className={r.verdict}>{r.i + 1}</em>
                <strong>{r.text}</strong>
                {r.decision && <Check color="#08765e" />}
                <span className={"tag " + r.verdict}>{labels[r.verdict]}</span>
                <ChevronDown className="chev" />
              </button>
              {r.i === active && (
                <div className="detail">
                  <div className="meta">
                    <ScanText />
                    {r.parts[0].model.toUpperCase().replace("AIR", " Air") ||
                      "机型未确认"}
                    {r.confidence !== null
                      ? " · OCR " + (r.confidence * 100).toFixed(1) + "%"
                      : ""}{" "}
                    · {r.parts[0].mode}
                    {!demo && (
                      <button className="text" onClick={() => correct()}>
                        <Pencil />
                        纠正
                      </button>
                    )}
                  </div>
                  {r.parts.map((p, k) => (
                    <div key={k}>
                      {r.parts.length > 1 && <b>{p.claim}</b>}
                      <p className="explain">{p.note}</p>
                      {p.evidence ? (
                        <div className="quote">
                          <div>
                            <BookOpen />
                            官方手册原文
                            <a
                              target="_blank"
                              rel="noreferrer"
                              href={p.evidence.source_url}
                            >
                              查看来源
                              <ExternalLink />
                            </a>
                          </div>
                          <blockquote>{p.evidence.text}</blockquote>
                          <small>
                            摘录第 {p.evidence.paragraph} 段　版本{" "}
                            {p.evidence.version}
                          </small>
                        </div>
                      ) : p.candidates?.length ? (
                        <details>
                          <summary>查看候选段落，尚未认定为依据</summary>
                          {p.candidates.map((c, i) => (
                            <p key={i}>
                              {c.text}{" "}
                              <a
                                target="_blank"
                                href={c.source_url}
                                rel="noreferrer"
                              >
                                来源
                              </a>
                            </p>
                          ))}
                        </details>
                      ) : null}
                    </div>
                  ))}
                  {!demo && (
                    <button className="text ai" onClick={suggest}>
                      <Sparkles />
                      请求模型复核 · {job.model}
                    </button>
                  )}
                  {hint && <p>{hint}</p>}
                  <div className="actions">
                    <b>人工复核</b>
                    {["edit", "accept", "pending"].map((d) => (
                      <button
                        key={d}
                        className={decision === d ? "picked" : ""}
                        aria-pressed={decision === d}
                        onClick={() => {
                          choose(d);
                          if (d === "edit" && !memo) note(advice(r));
                        }}
                      >
                        {labels[d]}
                      </button>
                    ))}
                  </div>
                  {decision && (
                    <div className="save">
                      <input
                        aria-label="复核备注"
                        value={memo}
                        maxLength={500}
                        placeholder="填写修改建议或备注"
                        onChange={(e) => note(e.target.value)}
                      />
                      <button className="solid" onClick={save}>
                        <Check />
                        保存
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {!demo && job.ignored.length > 0 && (
            <details>
              <summary>其他识别文字（{job.ignored.length}）</summary>
              {job.ignored.map((l, i) => (
                <button key={i} onClick={() => correct(i)}>
                  {l.text} · 补核
                </button>
              ))}
            </details>
          )}
          <div className="footnote">
            <Layers />
            {trial
              ? "浏览器根据手册字段实时比对，不调用云端模型。刷新后清空。"
              : demo
                ? "自制样稿，展示预先运行的识别和检索结果。复核仅在本页暂存。"
                : "保存后写入本机，导出包含未复核条目。"}
            {publicDemo
              ? " 本地版支持上传图片、PDF 和文案。"
              : " 支持图片、PDF（最多 5 页）和逐行文案。"}
          </div>
        </section>
      </main>
      {busy && (
        <div className="overlay" role="status">
          <div className="loading">
            <LoaderCircle />
            {busy}
          </div>
        </div>
      )}
      {modal && (
        <SheetDialog label={modal} dismiss={() => show("")}>
          <div className="modal">
            <h2>{modal}</h2>
            <p>
              {modal === "粘贴文案"
                ? "每行一条，最多 40 条，尽量写明机型和模式。"
                : "请补全型号与条件。重新核查后，本条需要重新复核。"}
            </p>
            <textarea
              autoFocus
              rows={6}
              placeholder="X4 Air 裸机防水 15 米"
              value={input}
              onChange={(e) => write(e.target.value)}
            />
            <div>
              <button onClick={() => show("")}>取消</button>
              <button
                className="solid"
                disabled={!input.trim()}
                onClick={() => (modal === "粘贴文案" ? upload() : recheck())}
              >
                <FileText />
                开始核查
              </button>
            </div>
          </div>
        </SheetDialog>
      )}
    </div>
  );
}
function Studio() {
  const [page, setPage] = useState(location.hash);
  React.useEffect(() => {
    const route = () => {
      setPage(location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", route);
    return () => window.removeEventListener("hashchange", route);
  }, []);
  if (!publicDemo) return <App />;
  return (
    <>
      <div hidden={page === "#camera" || page === "#study"}>
        <Catalog />
      </div>
      <div hidden={page !== "#camera"}>
        <App />
      </div>
      {page === "#study" && <Study />}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<Studio />);
