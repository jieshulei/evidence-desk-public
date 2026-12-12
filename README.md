# SpecGuard · 产品海报与文案审核

**X4 能拍的规格，X4 Air 也能写吗？** 点击海报第 2 个标注。手册里确实出现过 5.7K@60fps，但那一行属于另一款相机。工作台把文案、原图位置和对应机型的手册原文放在一起，供发布前逐条复核。

[**直接体验 · 无需登录**](https://jieshulei.github.io/evidence-desk-public/)　[本机操作录像 · 20 秒](docs/specguard.mp4)　[评测与反例](docs/specguard.md)　[原证据核对台](#classic)

[![自制海报的四个参数标注和右侧逐项核查结果](docs/images/specguard.png)](https://jieshulei.github.io/evidence-desk-public/)

**30 秒体验**　点击「亲手改参数」，保留 5.7K@60fps，只把 X4 Air 换成 X4，观察判定和原文。再试试 X5 裸机和搭配潜水壳的 60 米防水文案。每次都可以加入复核清单，和上次的文案一起导出。

**三张海报**　切换 X4 Air、X4 和 X5，点任一编号查看手册来源。选择「需修改」并编辑建议，保存后导出 CSV。共 12 条参数，包含冲突、一致和待核实。样稿为自制，故意包含错误，与厂商没有合作关系。

**在线演示**　海报展示本地 OCR 与检索的预存结果，参数试验在浏览器实时比对手册字段，不调用云端模型。复核结果按物料分别保存到刷新为止，导出当前清单。网页没有上传入口。处理自己的文件请运行本地版。

## 我负责的部分

从课程项目「证据核对台」延伸出设计物料审核场景。我负责审核流程、检索选型和验收方向，使用 AI 辅助开发。新版的代码实现、样例构造和自动化验证由 Codex 协作完成。关键取舍是把找依据、判参数、给建议和人工确认分开，便于追查出错位置。

- [React + TypeScript](studio/src.tsx) 按页面坐标绘制标注，支持缩放、纠正 OCR、补核漏选文字和逐条复核。
- [FastAPI + Pydantic](guard/app.py) 通过后台队列和进度查询处理上传，SQLite 保存复核记录。保存与导出检查资料指纹，旧版本写入返回 409。
- [RapidOCR + PDFium](guard/scan.py) 本地识别图片和 PDF，保留相对坐标与识别置信度。
- [检索和核查](guard/audit.py) 拆分拍摄、导出等事实。BM25 可单独工作，也可融合 BGE-M3 向量排名，再按型号和字段重排。核查覆盖部分传感器、全景视频规格、重量、电池容量、防水深度与 App 导出条件。模型建议需通过引文校验，不能替代人工决定。

## 一次对照

18 条自拟文案中，12 条有明确依据。相同的前五段预算下，基础 BM25 找齐依据 **10/12**，启用查询补充、拆分、混合检索和重排后 **12/12**。本地 Qwen2.5 1.5B 在全文、BM25 和新版候选下分别判对 **6/18、8/18、9/18**。其中一个错误是模型读到了「不支持导出」仍选择支持。演示里的标签来自字段规则。这个开发集只用于排错，未测真实用户节时。

<a id="local"></a>
## 本地运行

Python 3.11、Node.js 24。在仓库根目录执行。首次安装需要联网，基础核查无需密钥。Windows PowerShell 示例如下。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-guard.txt
npm ci --prefix studio
npm run build --prefix studio
.venv/Scripts/python.exe -m uvicorn guard.app:app --host 127.0.0.1 --port 8912
```

在 Linux 上将 Python 路径替换为 `.venv/bin/python`。也可通过 `docker compose up --build` 运行基础版。打开 [本地审核台](http://127.0.0.1:8912/)，点「重新识别样例」可重跑整条链路。支持 PNG、JPEG、WebP、最多 5 页的 PDF（单文件 ≤12 MB）或最多 40 条逐行文案。只在本机使用，不对公网暴露服务。

可选的向量与模型配置、审阅数据保留方式、测试及复跑命令见 [技术说明](docs/specguard.md)。本地版和下方原版是两个独立入口。

---

<a id="classic"></a>
## 原版 · 证据核对台


输入一句待核查的文档表述，找到对应原文，对照条件和数值，再导出带出处与版本的人工核对记录。

![使用合成材料核对分类准确率并定位原文](docs/images/evidence-review.png)

图中使用内置合成材料演示核对分类准确率。仓库自带两套可以立即试用的资料。

## 3 分钟上手

1. 使用 Python 3.11 或更新版本，在仓库根目录运行。启动与基础检索只用 Python 标准库。

   ```sh
   python -B server.py
   ```

2. 打开 [工作台](http://127.0.0.1:8765)，输入「青桐分类实验准确率达到 95%」。查看候选原文中的 75% 和测试条件。
3. 勾选依据，选择人工判定并保存，到「核对记录」下载 JSON。可粘贴资料，也可导入 UTF-8 的 TXT 或 Markdown。

试用另一套资料时，停止当前实例，或加上 `--port 8766` 另开一个本地端口。

```sh
python -B server.py --corpus data/insta360_corpus.json --examples data/insta360_demo_cases.json --data-dir tmp/manual-demo
```

影石官方手册仅用于演示规格、机型和适用条件的核查。候选卡可打开官方出处。仓库仅存必要检索摘录，保留原文链接和采集日期。章节号与字符位置指向本地摘录，格式化表格保留行列关系。

## 批量核对

在仓库根目录启动手册演示。批量检索和人工复核可以离线完成。

```sh
python -B server.py --corpus data/insta360_corpus.json --data-dir tmp/portfolio-batch --port 8766
```

1. 打开 [工作台](http://127.0.0.1:8766)，切到「批量核对」，导入 [四条演示文案](docs/batch-demo-claims.txt)。也可以直接粘贴，每行一句，最多 20 句。
2. 点击「开始批量核对」。第一条可以定位 X5 标配电池在 8K@30fps 下的续航原文。第二条的传感器数字与 X4 Air 的对应表项冲突。选中依据，填写判定和修改建议，再保存本条。找不到决定性证据时可保存为「资料不足」。
3. 点「导出审阅 CSV」，检查文案、人工判定、原文位置、出处链接、资料版本和审阅状态。配置模型后，可勾选「同时请求模型建议」。资料更新后需重查才能使用该批结果。

### 批量版实测

使用同一份公开手册摘录，让本机 Ollama 上的 Qwen2.5 1.5B 分别看全文和 BM25 的前五段，逐题核查同样 12 条文案。完整正确要求裁决正确且引用覆盖全部登记的必要证据。

| 12 条小样 | 全文 | BM25 前五 |
| --- | ---: | ---: |
| 输入 token 中位数 | 6,019 | 652 |
| 请求耗时中位数 | 5.53 秒 | 2.60 秒 |
| 模型收到全部必要证据 | 10/10 | 8/10 |
| 通过程序校验的建议 | 3/12 | 6/12 |
| 裁决与引文完整正确 | 0/12 | 1/12 |

实际浏览器验收完成了 4 条文案的导入、复核、保存和 CSV 导出，并验证资料换版后旧批次会被拦截。两组在本机小模型上的完整正确率均较低，真实用户的审阅耗时仍待测。 [失败案例、复跑命令与测量方法](docs/batch-review.md)

## 架构

```mermaid
flowchart LR
  A[待核查表述与资料] --> B[段落索引]
  B --> C[BM25 默认检索]
  B -. 可选 .-> V[纯向量或混合检索]
  C --> D[候选原文与字段对照]
  V --> D
  D -. 可选 .-> M[模型辅助建议]
  D --> H[人工核对]
  M --> H
  H --> R[引用与版本校验]
  R --> E[保存并导出 JSON 或 CSV]
```

## 核心评测

| 检索模式 | 历史同义集关键原文 Hit@5 | 手册留出集关键原文 Hit@5 |
| --- | ---: | ---: |
| BM25（默认） | 7/23 | 9/10 |
| 数字增强 | 7/23 | 9/10 |
| 纯向量 | 17/23 | 8/10 |
| 混合（无改写） | 15/23 | 9/10 |
| 混合（带改写） | 17/23 | 未测 |

表格切分修复后，已进入前五的命中依据中，保留机型或列名的片段由 1/5 增至 5/5。样本规模较小，指标衡量候选召回。手册结果来自裁剪前的历史语料，当前仓库附有可核算的名次记录。[评测定义与漏召回案例](docs/evaluation.md)

## 已知局限

- 候选段落和可核验引文需要结合文档上下文解释。模型可能混淆测试集、验证集等条件，最终判定由人确认。
- 默认前五每份资料最多两段，相关段落集中在同一份资料时可能漏召回。
- 带文字层的 PDF 导入需要 `pypdf`。扫描件需要先在外部提取文字。导入资料保留在当前服务进程，已保存的判断写入本地 JSON。

## 可选功能与复跑

- 检索支持 `--retrieval-mode numeric|dense|hybrid-base|hybrid`（每次选一个）。向量模式通过本机 Ollama 使用 `EVIDENCE_EMBED_MODEL`，查询改写通过 `--query-expansion` 开启。
- 页面模型建议默认走 Ollama。可用 `EVIDENCE_OLLAMA_ENDPOINT` 配置本机地址、`EVIDENCE_MODEL` 指定生成模型。
- `python -B collect_sources.py` 联网采集当前手册，产生的整页 HTML 与完整转换语料保存在忽略提交的 `tmp/collected`，可自行指定输出参数。
- `python -B run_tests.py` 运行测试。[AI 协作与独立验收](docs/ai-workflow.md)

## 云端模型配置

默认使用本机 Ollama。选择云端提供方后，点击「使用云端模型分析」会将当前主张、用于分析的候选摘录及标题发送给配置的服务。只检索、人工核对与保存可继续在本地完成。

| 环境变量 | 用途 |
| --- | --- |
| `EVIDENCE_LLM_PROVIDER` | `ollama`（默认）或 `openai`（兼容 Chat Completions） |
| `EVIDENCE_LLM_BASE_URL` | 云端兼容接口的基础地址，OpenAI 默认 `https://api.openai.com/v1`。Ollama 模式可指定本机回环地址。 |
| `EVIDENCE_LLM_API_KEY` | 云端 API 凭据，从本机环境注入 |
| `EVIDENCE_LLM_MODEL` | 云端模式必填，选择供应方支持对应结构化输出的模型。本地模式可覆写生成模型。 |

在 PowerShell 中设置提供方、地址和模型后，给当前进程注入 `EVIDENCE_LLM_API_KEY`，再启动工作台。

```powershell
$env:EVIDENCE_LLM_PROVIDER = 'openai'
$env:EVIDENCE_LLM_BASE_URL = 'https://api.openai.com/v1'
$env:EVIDENCE_LLM_MODEL = 'gpt-4o-mini'
python -B server.py
```

- OpenAI 与支持结构化输出的通义模型使用 Chat Completions 的 `json_schema`。通义的基础地址按所在地域填写。 [OpenAI 文档](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=chat) · [通义文档](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions)
- DeepSeek 官方地址填 `https://api.deepseek.com`。该地址使用 `json_object` 加提示中的 JSON Schema，由本应用严格校验回包。 [DeepSeek 文档](https://api-docs.deepseek.com/guides/json_mode/)
- 项目作者已在本机使用 DeepSeek API 完成云端辅助核查，实测通过（2026-12-09 记录）。
- 云端建议中的引文必须逐字出现在实际发送的候选摘录里，并经当前资料版本和位置校验。资料换版后旧建议作废。向量检索和查询改写继续使用本地 Ollama。
- 自动测试使用模拟响应。不同供应方账户、模型和地区的真实连通性需用自己的授权配置确认。

## MCP 工具

支持从 Claude Code 或 Cursor 检索证据、核验引文和列出资料。[配置与实际调用记录](docs/mcp.md)
