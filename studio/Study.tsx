import { useState } from "react";
import { ArrowLeft, ArrowUpRight, ScanLine, Check, ArrowRight } from "lucide-react";
import { examples, stats } from "./study.json";
import "./study.css";
const arms=["视觉模型直读","开源检索","SpecGuard"];
const labels:Record<string,string>={match:"一致",conflict:"冲突",unknown:"待核实"};
const notes=[
 {name:"相邻型号",head:"只差一个 H，转速一样吗？",source:"Orion Fans · 第 1 页",columns:["型号","额定转速"],rows:[["OD8025-12HHBIP68","3800 RPM"],["OD8025-12HBIP68","3300 RPM"]],target:1,why:"3800 属于双 H 型号。遮住文案里的数字，再按型号定位，程序比较的是 3800 和 3300。",unit:"转/分钟"},
 {name:"同一行的两个值",head:"同一台电源，该看哪一列？",source:"Omron · 第 2 页",columns:["型号","额定电流","增强电流"],rows:[["S8VK-G48024","20 A","24 A"],["S8VK-G48048","10 A","12 A"]],target:1,why:"10 A 是额定电流，增强电流为 12 A。系统未能绑定表头，回退到视觉模型后仍然误放。这类结果需要人工对照原表。",unit:"A"},
 {name:"单位换算",head:"120 mA 和 0.12 A 矛盾吗？",source:"Orion Fans · 第 1 页",columns:["型号","额定电流"],rows:[["OD8025-24HBIP68","0.12 A"],["OD8025-24MBIP68","0.10 A"]],target:0,why:"原表使用安培。选对型号后按十进制换算，0.12 A 等于 120 mA。模型直读虽然报告了 0.12，却没有按要求换算。",unit:"mA"}
];
export default function Study(){
 const [which,pick]=useState(0),[guess,vote]=useState(""),[group,change]=useState(0),[round,setRound]=useState(10);
 const item=examples[which],note=notes[which],line=stats[group].map(x=>x[round-1]);
 function choose(i:number){pick(i);vote("")}
 const diff=line[2].seconds-line[0].seconds;
 return <div className="catalog lab">
 <header><div className="brand"><span><ScanLine/></span>SpecGuard</div><span className="title">审核实验</span><div className="spacer"/><a className="home" href="#catalog"><ArrowLeft/>返回核查台</a></header>
 <div className="desk">
 <nav>{notes.map((n,i)=><button key={i} aria-pressed={i===which} onClick={()=>choose(i)}>{n.name}</button>)}<a href="#camera">相机海报 · OCR 与检索 <ArrowRight/></a></nav>
 <div className="intro"><div><h1>{note.head}</h1><p>真实规格表 · 先查两行参数，再看三种方法当时怎么判。</p></div><a href={item.link} target="_blank" rel="noreferrer">{note.source} · 查看原表 <ArrowUpRight/></a></div>
 <div className="pair">
 <section className="quiz"><small>待发布文案　/　0{which+1}</small><h2>{item.claim.replace("Current为","Current 为")}</h2>
 <table><thead><tr>{note.columns.map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{note.rows.map((row,i)=><tr key={i} className={guess&&i===note.target?"source":""}>{row.map(x=><td key={x}>{x}</td>)}</tr>)}</tbody></table>
 <p>按原表重排的两行参数，完整条件见厂商 PDF。</p>
 <div className="vote">{Object.entries(labels).map(([k,v])=><button key={k} aria-pressed={guess===k} onClick={()=>vote(k)}>{guess===k&&<Check/>}{v}</button>)}</div>
 </section>
 <section aria-live="polite" className="reveal">
 {!guess?<><small>你的判断</small><h2>这条文案可以发布吗？</h2><p>选择「一致」「冲突」或「待核实」，对照原表和模型结果。这里回放本地实验，不会发送你的选择。</p></>:<>
 <h2>{guess===item.gold?"判断正确":"再看高亮行"} · {labels[item.gold]}　{item.number} {note.unit}</h2><p>{note.why}</p>
 {item.results.map((r,i)=><div key={i} className="prediction"><span>{arms[i]}</span><span>返回值 {r.value||"—"}</span><b className={r.label===item.gold?"right":"miss"}>{labels[r.label]} · {r.label===item.gold?"判对":"判错"}</b></div>)}
 <button className="text" onClick={()=>choose((which+1)%notes.length)}>下一题 <ArrowRight/></button></>}
 </section></div>
 <section className="cost"><div className="topline"><h2>重复审核，建库省时间吗？</h2><a href="https://github.com/jieshulei/evidence-desk-public/blob/main/docs/reuse.md" target="_blank" rel="noreferrer">实验方法与数据 <ArrowUpRight/></a></div>
 <div className="controls"><div>{["全部资料","已见模板","新品牌"].map((x,i)=><button key={x} aria-pressed={group===[0,2,1][i]} onClick={()=>change([0,2,1][i])}>{x}</button>)}</div>
 <label>每份累计 {round} 批 <input type="range" aria-label="累计批次" min="1" max="10" value={round} onChange={e=>setRound(Number(e.target.value))}/></label></div>
 <div className="bars">{line.map((s,i)=><div key={i}><span>{arms[i]}</span><div><i style={{width:(100*s.seconds/Math.max(...line.map(x=>x.seconds)))+"%"}}/></div><strong>{s.seconds.toFixed(2)} 秒</strong><small>判对 {s.ok}/{s.n}　误放 {s.bad}/{Math.round(s.n*0.6)}　待核 {s.review}</small></div>)}</div>
 <p><b>与原页直读相比，系统累计{diff>0?"多用":"少用"} {Math.abs(diff).toFixed(2)} 秒。</b> {["五份资料中，只有两个已见模板复用了结构化数值。","三份新品牌的参数未能直接比较，系统回退到原页批审。","两份模板曾参与调试，不能用来代表新品牌的表现。"][group]}</p>
 <p>本地 Qwen3-VL 8B · 直读使用原页图像和文本，开源组用 pdfplumber 与 BM25。每批 10 条，均缓存重复文案。计时含资料准备，不含人工。误放指冲突或缺证却被判为一致。</p></section>
 </div></div>
}
