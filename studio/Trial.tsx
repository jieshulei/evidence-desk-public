import { useState } from "react";
import {
  ArrowLeftRight,
  BookOpen,
  ExternalLink,
  Plus,
  RotateCcw,
} from "lucide-react";
import facts from "./specs.json";
type Values = { model: string; kind: string; value: string; fps: string };
const types = [
  ["全景视频", "全景模式视频支持分辨率&帧率", "K", "5.7"],
  ["裸机防水", "防水深度", "米", "60"],
  ["搭配潜水壳防水", "防水深度", "米", "60"],
  ["标配电池容量", "电池容量", "mAh", "2800"],
  ["超能电池容量", "电池容量", "mAh", "2800"],
  ["传感器尺寸", "传感器尺寸", "英寸", "1/1.28"],
  ["相机重量约", "相机重量", "克", "200"],
  ["支持 App 导出", "不支持导出素材", "K", "8"],
];
const trials = [
  { model: "X4 Air", kind: "全景视频", value: "5.7", fps: "60" },
  { model: "X5", kind: "裸机防水", value: "60", fps: "30" },
  { model: "X5", kind: "标配电池容量", value: "2800", fps: "30" },
  { model: "X4 Air", kind: "传感器尺寸", value: "1/1.28", fps: "30" },
];
const units = (v: Values) => types.find((t) => t[0] === v.kind)!;
const number = /^(?:0|[1-9]\d{0,4})(?:\.\d{1,3})?$/;
export function compare(v: Values) {
  const { model, kind, value, fps } = v;
  const [, field, unit] = units(v);
  const video = kind === types[0][0];
  const claim =
    model + " " + kind + " " + value + unit + (video ? "@" + fps + "fps" : "");
  const ev = facts.find(
    (r) =>
      r.text
        .split("｜")
        .some((t) => t === model || t === "Insta360 " + model) &&
      r.text.includes(field),
  );
  function result(verdict: string, note: string) {
    return {
      claim,
      model,
      field,
      verdict,
      note,
      evidence: verdict === "unknown" ? null : (ev ?? null),
      mode: "浏览器字段比对",
    };
  }
  const missing = result(
    "unknown",
    "当前手册摘录没有覆盖这个条件，请补充依据。",
  );
  if (!ev) return missing;
  const text = ev.text;
  const ok = (pass: boolean, note: string) =>
    result(pass ? "match" : "conflict", note);
  if (video) {
    const modes = Array.from(
      text.matchAll(/(\d+(?:\.\d+)?K\+?)：[\d× ]+@([\d/]+)fps/g),
    );
    const row = modes.find((x) => x[1] === Number(value) + "K");
    if (!row)
      return ok(
        false,
        model +
          " 的全景视频规格列出了 " +
          modes.map((r) => r[1]).join("、") +
          "，未列出 " +
          value +
          "K。",
      );
    return ok(
      row[2].split("/").includes(fps),
      model + " 的 " + row[1] + " 全景视频支持 " + row[2] + " fps。",
    );
  }
  if (field === "不支持导出素材") {
    if (
      !text
        .split("不支持导出素材")[1]
        .split(/[｜ /]+/)
        .includes(Number(value) + "K")
    )
      return missing;
    return ok(false, "手册明确将该规格列为 App 内不支持导出的素材。");
  }
  const pat =
    field === "防水深度"
      ? kind.startsWith("裸机")
        ? /裸机：(\d+)/
        : /搭配潜水壳：(\d+)/
      : field === "电池容量"
        ? kind.startsWith("标配")
          ? /标配电池：(\d+)/
          : /超能电池：(\d+)/
        : field === "传感器尺寸"
          ? /(\d+\/[\d.]+) 英寸/
          : /约 (\d+) 克/;
  const real = text.match(pat)?.[1];
  if (!real) return missing;
  return ok(
    real.includes("/")
      ? Number(real.slice(2)) === Number(value.slice(2))
      : Number(value) === Number(real),
    model + " " + kind + " " + real + " " + unit + "。",
  );
}
export type Finding = ReturnType<typeof compare>;
export function Trial({ add }: { add: (part: Finding) => void }) {
  const [v, set] = useState(trials[0]);
  const [previous, remember] = useState<Finding | null>(null);
  const valid =
    v.kind === "传感器尺寸"
      ? /^1\/[1-9]\d?(?:\.\d{1,3})?$/.test(v.value)
      : number.test(v.value) && Number(v.value) > 0;
  const result = valid ? compare(v) : null;
  const video = v.kind === "全景视频";
  function change(next: Values) {
    if (result) remember(result);
    set(next);
  }
  const states: Record<string, string> = {
    match: "一致",
    conflict: "冲突",
    unknown: "待核实",
  };
  const toggle = video
    ? { ...v, model: v.model === "X4" ? "X4 Air" : "X4" }
    : v.kind.includes("防水")
      ? { ...v, kind: v.kind === "裸机防水" ? "搭配潜水壳防水" : "裸机防水" }
      : v.kind.includes("电池")
        ? {
            ...v,
            kind: v.kind === "标配电池容量" ? "超能电池容量" : "标配电池容量",
          }
        : null;
  return (
    <section className="trial">
      <div className="results">
        <h1>改一个参数，结论会变吗？</h1>
        <button
          className="text"
          onClick={() => {
            set(trials[0]);
            remember(null);
          }}
        >
          <RotateCcw />
          恢复初始值
        </button>
      </div>
      <p>选择一条文案，修改机型、条件或数值。浏览器将直接比对手册摘录。</p>
      <div className="presets">
        {["拍摄帧率", "防水条件", "电池容量", "传感器"].map((t, i) => (
          <button
            key={t}
            onClick={() => {
              remember(null);
              set(trials[i]);
            }}
          >
            {t}
          </button>
        ))}
      </div>
      <div className="controls">
        <label>
          机型
          <select
            value={v.model}
            onChange={(e) => change({ ...v, model: e.target.value })}
          >
            {["X3", "X4", "X4 Air", "X5"].map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </label>
        <label>
          宣传内容
          <select
            value={v.kind}
            onChange={(e) => {
              const kind = e.target.value;
              const t = types.find((t) => t[0] === kind)!;
              change({
                ...v,
                kind,
                value: t[1] === units(v)[1] ? v.value : t[3],
              });
            }}
          >
            {types.map(([name]) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label>
          数值（{units(v)[2]}）
          <input
            value={v.value}
            inputMode={v.kind === "传感器尺寸" ? "text" : "decimal"}
            maxLength={10}
            onChange={(e) => change({ ...v, value: e.target.value.trim() })}
          />
        </label>
        {video && (
          <label>
            帧率（fps）
            <select
              value={v.fps}
              onChange={(e) => change({ ...v, fps: e.target.value })}
            >
              {[24, 25, 30, 48, 50, 60, 100, 120].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {toggle && (
        <button className="swap" onClick={() => change(toggle)}>
          <ArrowLeftRight />
          只换成{video ? " " + toggle.model : toggle.kind}试试
        </button>
      )}
      <div aria-live="polite">
        {!result ? (
          <p role="alert">
            请输入{v.kind === "传感器尺寸" ? "如 1/1.8 的尺寸" : "有效的正数"}。
          </p>
        ) : (
          <>
            {previous && previous.claim !== result.claim && (
              <div className="prior">
                上次　{previous.claim} · {states[previous.verdict]}
              </div>
            )}
            <div className="outcome">
              <strong>{result.claim}</strong>
              <span className={"tag " + result.verdict}>
                {states[result.verdict]}
              </span>
            </div>
            <p>{result.note}</p>
            {result.evidence && (
              <div className="quote">
                <div>
                  <BookOpen />
                  官方手册原文
                  <a
                    href={result.evidence.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    查看来源
                    <ExternalLink />
                  </a>
                </div>
                <blockquote>{result.evidence.text}</blockquote>
                <small>
                  摘录第 {result.evidence.paragraph} 段　版本{" "}
                  {result.evidence.version}
                </small>
              </div>
            )}
            <button className="solid add" onClick={() => add(result)}>
              <Plus />
              加入复核清单
            </button>
          </>
        )}
      </div>
    </section>
  );
}
