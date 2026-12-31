import { Rail } from "./Tide";
import { useState } from "react";
import { ArrowUpRight, Check, ArrowRight } from "lucide-react";
import { examples, stats, pairs } from "./study.json";
import "./study.css";
const arms = ["视觉模型直读", "开源检索", "SpecGuard"];
const labels: Record<string, string> = {
  match: "一致",
  conflict: "冲突",
  unknown: "待核实",
};
const notes = [
  {
    name: "相邻型号",
    head: "只差一个 H，转速一样吗？",
    source: "Orion Fans · 第 1 页",
    columns: ["型号", "额定转速"],
    rows: [
      ["OD8025-12HHBIP68", "3800 RPM"],
      ["OD8025-12HBIP68", "3300 RPM"],
    ],
    target: 1,
    why: "3800 属于双 H 型号。遮住文案里的数字，再按型号定位，程序比较的是 3800 和 3300。",
    unit: "转/分钟",
  },
  {
    name: "同一行的两个值",
    head: "同一台电源，该看哪一列？",
    source: "Omron · 第 2 页",
    columns: ["型号", "额定电流", "增强电流"],
    rows: [
      ["S8VK-G48024", "20 A", "24 A"],
      ["S8VK-G48048", "10 A", "12 A"],
    ],
    target: 1,
    why: "10 A 是额定电流，增强电流为 12 A。系统未能绑定型号，回退到视觉模型后仍然误放。这类结果需要人工对照原表。",
    unit: "A",
  },
  {
    name: "单位换算",
    head: "120 mA 和 0.12 A 矛盾吗？",
    source: "Orion Fans · 第 1 页",
    columns: ["型号", "额定电流"],
    rows: [
      ["OD8025-24HBIP68", "0.12 A"],
      ["OD8025-24MBIP68", "0.10 A"],
    ],
    target: 0,
    why: "原表使用安培。选对型号后按十进制换算，0.12 A 等于 120 mA。模型直读虽然报告了 0.12，却没有按要求换算。",
    unit: "mA",
  },
  {
    name: "缺少依据",
    head: "包装盒高度能从这里读出来吗？",
    source: "明纬 · 第 2 页",
    columns: ["手册字段", "原表数据"],
    rows: [
      ["产品尺寸", "129 × 97 × 30 mm"],
      ["包装信息", "0.35 kg · 40 件 / 15 kg / 0.92 ft³"],
    ],
    target: -1,
    why: "30 mm 是产品高度，0.92 代表包装体积。指定页没有包装盒高度。原页直读选择待核实，系统转交视觉模型后却放行了 92 mm。发布前需要补充包装尺寸依据。",
    unit: "",
  },
];
export default function Study() {
  const [which, pick] = useState(0),
    [guess, vote] = useState(""),
    [group, change] = useState(0),
    [round, setRound] = useState(10);
  const item = examples[which],
    note = notes[which],
    line = stats[group].map((x) => x[round - 1]);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [reviews, save] = useState<Record<number, boolean>>({});
  const summary = pairs[group][round - 1];
  const [policy, setPolicy] = useState(1);
  const risk = summary.risks[policy];
  const claim = item.claim.replace("Current为", "Current 为");
  const revised =
    item.gold === "conflict"
      ? claim.replace(/\d+(?= [^ ]+。$)/, item.number)
      : claim;
  const action =
    item.gold === "conflict"
      ? "按原表修正"
      : item.gold === "unknown"
        ? "标记待补证"
        : "确认保留";
  const reviewed = reviews[which];
  function choose(i: number) {
    pick(i);
    vote(answers[i] || "");
    if (window.matchMedia("(max-width:840px)").matches) window.scrollTo(0, 0);
  }
  function answer(k: string) {
    vote(k);
    setAnswers({ ...answers, [which]: k });
    if (window.matchMedia("(max-width:840px)").matches)
      requestAnimationFrame(() =>
        document
          .querySelector(".lab .vote")
          ?.scrollIntoView({ block: "start" }),
      );
  }
  const diff = line[2].seconds - line[0].seconds;
  return (
    <div className="catalog lab tide">
      <Rail view="study">
        {" "}
        {notes.map((n, i) => (
          <button key={i} aria-pressed={i === which} onClick={() => choose(i)}>
            <span className="caseNo" aria-hidden="true">
              0{i + 1}
            </span>
            {n.name}
          </button>
        ))}
      </Rail>
      <div className="desk">
        <div className="intro">
          <div>
            <h1>{note.head}</h1>
            <p>先对照规格表判断文案，再看三种方法的历史结果。</p>
          </div>
          <a href={item.link} target="_blank" rel="noreferrer">
            {note.source} · 查看原表 <ArrowUpRight />
          </a>
        </div>
        <div className="pair">
          <section className="quiz">
            <small>
              原始文案　/　0{which + 1}　·　已复核{" "}
              {Object.values(reviews).filter(Boolean).length}/{examples.length}
            </small>
            <h2>{claim}</h2>
            <table>
              <thead>
                <tr>
                  {note.columns.map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {note.rows.map((row, i) => (
                  <tr
                    key={i}
                    className={guess && i === note.target ? "source" : ""}
                  >
                    {row.map((x) => (
                      <td key={x}>{x}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <p>按原表重排的两行参数，完整条件见厂商 PDF。</p>
            <div className="vote">
              {Object.entries(labels).map(([k, v]) => (
                <button
                  key={k}
                  aria-pressed={guess === k}
                  disabled={reviewed}
                  onClick={() => answer(k)}
                >
                  {guess === k && <Check />}
                  {v}
                </button>
              ))}
            </div>
          </section>
          <section aria-live="polite" className="reveal">
            {!guess ? (
              <>
                <small>你的判断</small>
                <h2>这条文案可以发布吗？</h2>
                <p>
                  对照规格表选一个判断。作答后可查看视觉模型、开源检索和
                  SpecGuard 的实测结果。人工处理只保留到离开试题页。
                </p>
              </>
            ) : (
              <>
                <h2>
                  {guess === item.gold ? "判断正确" : "再看原表"} ·{" "}
                  {labels[item.gold]}
                  {item.gold !== "unknown" &&
                    " · 参考值 " + item.number + " " + note.unit}
                </h2>
                <p>{note.why}</p>
                {item.results.map((r, i) => (
                  <div key={i} className="prediction">
                    <span>{arms[i]}</span>
                    <span>返回值 {r.value || "—"}</span>
                    <b className={r.label === item.gold ? "right" : "miss"}>
                      {labels[r.label]} ·{" "}
                      {r.label === item.gold ? "判对" : "判错"}
                    </b>
                  </div>
                ))}
                <div className="decision">
                  {reviewed && (
                    <p>
                      {item.gold === "unknown"
                        ? "待补证 · 暂缓发布"
                        : item.gold === "match"
                          ? "已确认 · " + claim
                          : "已修正 · " + revised}
                    </p>
                  )}
                  <div>
                    <button
                      onClick={() => save({ ...reviews, [which]: !reviewed })}
                    >
                      {reviewed ? "撤销复核" : action}
                    </button>
                    <button
                      className="text"
                      onClick={() => choose((which + 1) % notes.length)}
                    >
                      下一题 <ArrowRight />
                    </button>
                  </div>
                </div>
              </>
            )}
          </section>
        </div>
        <section className="cost">
          <div className="topline">
            <h2>重复审核，建库省时间吗？</h2>
            <a
              href="https://github.com/jieshulei/evidence-desk-public/blob/main/docs/reuse.md"
              target="_blank"
              rel="noreferrer"
            >
              实验方法与数据 <ArrowUpRight />
            </a>
          </div>
          <div className="controls">
            <div>
              {["全部资料", "已见模板", "新品牌"].map((x, i) => (
                <button
                  key={x}
                  aria-pressed={group === [0, 2, 1][i]}
                  onClick={() => change([0, 2, 1][i])}
                >
                  {x}
                </button>
              ))}
            </div>
            <label>
              每份累计 {round} 批{" "}
              <input
                type="range"
                aria-label="累计批次"
                min="1"
                max="10"
                value={round}
                onChange={(e) => setRound(Number(e.target.value))}
              />
            </label>
          </div>
          <div className="bars">
            {line.map((s, i) => (
              <div key={i}>
                <span>{arms[i]}</span>
                <div>
                  <i
                    style={{
                      width:
                        (100 * s.seconds) /
                          Math.max(...line.map((x) => x.seconds)) +
                        "%",
                    }}
                  />
                </div>
                <strong>{s.seconds.toFixed(2)} 秒</strong>
                <small>
                  判对 {s.ok}/{s.n}　误放 {s.bad}/{Math.round(s.n * 0.6)}　待核{" "}
                  {s.review}
                </small>
              </div>
            ))}
          </div>
          <p>
            <b>
              与原页直读相比，系统累计{diff > 0 ? "多用" : "少用"}{" "}
              {Math.abs(diff).toFixed(2)} 秒。
            </b>{" "}
            {
              [
                "五份资料中，只有两个已见模板复用了结构化数值。",
                "三份新品牌的参数未能直接比较，系统回退到原页批审。",
                "两份模板曾参与调试，不能用来代表新品牌的表现。",
              ][group]
            }
          </p>
          <div className="paired">
            <b>
              按资料与文案去重后，直读判对 {summary.direct}/{summary.total}
              ，系统判对 {summary.desk}/{summary.total}。
            </b>
            <p>
              其中 {summary.gain} 条只有系统判对，{summary.loss}{" "}
              条只有直读判对，{summary.neither}{" "}
              条双方都判错。这里只比较两组的判定标签。上方时间包含重复审核。
            </p>
          </div>
          <div className="riskPlan">
            <h3>模型判为一致，先复核哪些？</h3>
            <p>当前有 {summary.risks[2].n} 条视觉模型判为一致，其中 {summary.risks[2].errors} 条实际冲突或缺证。试着切换复核范围。</p>
            <div className="controls">
              <div>
                {["数值矛盾", "再加同字段多值", "全部视觉一致"].map((s, i) => (
                  <button key={s} aria-pressed={policy === i} onClick={() => setPolicy(i)}>{s}</button>
                ))}
              </div>
            </div>
            <p aria-live="polite">
              <b>选中 {risk.n} 条，覆盖 {risk.errors} 条历史误放，队列外还有 {summary.risks[2].errors - risk.errors} 条。</b>
              {" "}加上已有的 {summary.waiting} 条待核实，共 {risk.n + summary.waiting} 条，未计冲突复查。
            </p>
            <div className="riskCompare" aria-label="相同条数下覆盖的历史误放">
              {[
                ["按批次正序", risk.forward],
                ["随机期望", risk.expected],
                ["按批次倒序", risk.reverse],
                ["所选策略", risk.errors],
              ].map(([name, value]) => (
                <div key={name}><span>{name}</span><strong>{value}</strong></div>
              ))}
            </div>
            <p>同样选 {risk.n} 条，上方数字是各方法覆盖的误放条数。随机值是数学期望。改变顺序会影响结果，试试把批次调到 1。</p>
            <p>{[
              "比对文案值和模型返回值。例如文案写 80 转/分钟，模型说一致却返回 10000000。此时要查看原表，不能直接判错。",
              "同一资料、型号和条件，若两个不同数值先后都被判一致，从第二个不同值开始提示。第一个也可能错。",
              "即使模型复述了文案的数字，也可能读错列。试试上面的「同一行的两个值」。"
            ][policy]} 规则来自这批历史错误。仅按去重数据回放，未测人工纠错率、审核时间或独立样本效果。</p>
          </div>
          <p>
            本地 Qwen3-VL 8B · 直读使用原页图像和文本，开源组用 pdfplumber 与
            BM25。每批 10
            条，均缓存重复文案。计时含资料准备，不含人工。误放指冲突或缺证却被判为一致。
          </p>
        </section>
      </div>
    </div>
  );
}
