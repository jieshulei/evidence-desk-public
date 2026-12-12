# SpecGuard · 产品物料审核

**耳机续航 9 小时，为什么还要改？** 同款耳机在关闭降噪时可以播放 9 小时，打开降噪后只有 6 小时。SpecGuard 把宣传参数放回对应的型号和使用条件中核查，帮助内容和设计人员在发布前发现错配、修正文案、导出审阅记录。

[**试用自己的规格表**](https://jieshulei.github.io/evidence-desk-public/)　[**相机海报 · OCR 与 RAG 案例**](https://jieshulei.github.io/evidence-desk-public/#camera)　[本机实录](docs/specguard.mp4)　[评测与反例](docs/specguard.md)

[![通用核查示例，降噪开启条件对应的参考行已高亮](docs/images/catalog.png)](https://jieshulei.github.io/evidence-desk-public/)

[视觉模型与重复审核成本](docs/reuse.md)　五份资料各审十批，首批投入能否收回？查看旧模板与新品牌的不同结果。

[强模型对照](docs/scope.md)　7 个新品牌、70 条文案，结构化输入比全文多判对 3 条。查看哪些错误能拦住、多少题需要人审。

[版面与参数归属实验](docs/layout.md)　新品牌判对 15/16，为什么仍需逐条复核？查看原页对照和误放案例。

[新品牌测试](docs/blind.md)　模型引用的 0.227 kg 确实在原文里，为什么仍是错的？查看四个新品牌的原文校验与失败案例。

[跨品类实验](docs/categories.md)　同一行写着读取 7000、写入 6000。模型为什么放行了错误文案？查看 9 款产品的逐题对照。

[真实手册对照实验](docs/manuals.md)　3 个品牌、4 款麦克风、32 条文案。查到原文后，为什么还会把 600 Ω 和 2000 Ω 混为一谈？

## 两种资料，两种核查方式

| 手头的材料 | 可以完成的工作 | 适用范围 |
|---|---|---|
| 产品规格表与待发布参数 | 将 Excel 的型号、字段、适用条件和数值四列分别粘贴进两张表，核对参考行，修正并导出 CSV | [浏览器内实时比对](studio/compare.ts)，可自带任意品类的结构化数据 |
| 海报、PDF、自然语言文案与产品手册 | 识别原图位置、检索手册、核对字段、复核模型建议与导出 | [相机专项](https://jieshulei.github.io/evidence-desk-public/#camera)，本地处理上传，网页提供预先跑出的识别与检索结果 |

**快速试用**　在线选择无线耳机、便携投影或随行水杯。点击一条冲突，查看高亮行，试试「采用规格值」与「撤销」。三个品类均为虚构样本。自己的数据只在浏览器本页处理，刷新后清空。缺少条件或同一条件对应多个不同值时标记待核实。字段需对齐，支持部分单位换算，不做同义词推断。通用表格路径无需调用模型。

**相机案例**　面对非结构化资料，先用 OCR 定位文字，再用混合检索缩小候选范围。试着在「亲手改参数」里保持拍摄格式不变，只更换相邻机型。三个自制海报样例使用公开手册摘录，非厂商官方项目。现场参数试验按已收录的手册行计算。


## 我负责的部分

从课程项目「证据核对台」延伸出设计物料审核场景。我负责审核流程、检索选型和验收方向，使用 AI 辅助开发。新版的代码实现、样例构造和自动化验证由 Codex 协作完成。关键取舍是把找依据、判参数、给建议和人工确认分开，便于追查出错位置。

- [React + TypeScript](studio/src.tsx) 按页面坐标绘制标注，支持缩放、纠正 OCR、补核漏选文字和逐条复核。
- [FastAPI + Pydantic](guard/app.py) 通过后台队列和进度查询处理上传，SQLite 保存复核记录。保存与导出检查资料指纹，旧版本写入返回 409。
- [RapidOCR + PDFium](guard/scan.py) 本地识别图片和 PDF，保留相对坐标与识别置信度。
- [检索和核查](guard/audit.py) 拆分拍摄、导出等事实。BM25 可单独工作，也可融合 BGE-M3 向量排名，再按型号和字段重排。核查覆盖部分传感器、全景视频规格、重量、电池容量、防水深度与 App 导出条件。模型建议需通过引文校验，不能替代人工决定。

## 相机专项的检索与判定对照

18 条自拟文案中，12 条有明确依据。相同的前五段预算下，基础 BM25 找齐依据 **10/12**，启用查询补充、拆分、混合检索和重排后 **12/12**。本地 Qwen2.5 1.5B 在全文、BM25 和新版候选下分别判对 **6/18、8/18、9/18**。其中一个错误是模型读到了「不支持导出」仍选择支持。演示里的标签来自字段规则。这个开发集只用于排错，未测真实用户节时。

<a id="local"></a>
## 本地运行相机审核台

Python 3.11、Node.js 24。在仓库根目录执行。首次安装需要联网，基础核查无需密钥。Windows PowerShell 示例如下。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-guard.txt
npm ci --prefix studio
npm run build --prefix studio
.venv/Scripts/python.exe -m uvicorn guard.app:app --host 127.0.0.1 --port 8912
```

在 Linux 上将 Python 路径替换为 `.venv/bin/python`。也可通过 `docker compose up --build` 运行基础版。打开 [本地审核台](http://127.0.0.1:8912/)，点「重新识别样例」可重跑整条链路。支持 PNG、JPEG、WebP、最多 5 页的 PDF（单文件 ≤12 MB）或最多 40 条逐行文案。只在本机使用，不对公网暴露服务。

可选的向量与模型配置、审阅数据保留方式、测试及复跑命令见 [技术说明](docs/specguard.md)。运行 `node --test studio/checks.mjs` 可验证通用比对。

---


<a id="classic"></a>

[早期证据核对台与批量核查说明](CLASSIC.md) · [只读 MCP 工具](docs/mcp.md)
