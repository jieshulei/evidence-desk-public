# 证据核对台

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

支持一次导入多条待发布文案、逐条人工复核并导出带出处和版本的 CSV。 [两分钟演示与实测结果](docs/batch-review.md)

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
  R --> E[保存与导出 JSON]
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
