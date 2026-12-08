# 本地 MCP 接入

服务以 UTF-8、逐行 JSON-RPC 通过 stdio 与客户端通信。默认读内置演示语料，传入 `--corpus` 可读另一份本地 JSON。更新语料文件后重新启动 MCP 进程，网页中临时导入的资料由网页实例单独管理。 [MCP stdio 规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

| 工具 | 参数和输出 |
| --- | --- |
| `search_evidence` | `claim` 必填，`top_k` 默认 5、范围 1–20，`mode` 默认 `baseline`。返回候选段落和可核对的引用位置。数值增强以及可用的本机向量模式可选。 |
| `verify_quote` | `doc_id` 和 `quote` 必填。逐字在指定资料的索引段落中定位，返回第一处匹配、版本及 Unicode 字符区间。 |
| `list_sources` | 无参数。列出已载入资料的标识、标题、版本和出处。 |

默认模式无需模型。三个工具均为只读，资料原文仍可能被调用它们的客户端传递给客户端使用的模型。

## Claude Code

在项目中运行，把脚本参数换成下载后文件的完整路径。若 `python` 不在 PATH 中，使用本机 Python 可执行文件的完整路径。 [Claude Code 的 stdio 配置](https://code.claude.com/docs/en/mcp)

```powershell
claude mcp add --transport stdio evidence-desk -- python -B "<项目路径>/mcp_server.py"
```

## Cursor

在项目的 `.cursor/mcp.json` 中加入下面的服务器条目，再将路径占位符换成实际值。 [Cursor 配置指南](https://cursor.com/guides/coding-agent-mcp)

```json
{
  "mcpServers": {
    "evidence-desk": {
      "command": "python",
      "args": ["-B", "<项目路径>/mcp_server.py"]
    }
  }
}
```

## 实际调用

以下记录来自本地 Python 子进程的 stdio 实际调用，双方分别写入和读取 JSON-RPC。可在 [请求记录](mcp-demo-requests.jsonl) 中查看输入，在 [响应记录](mcp-demo-responses.jsonl) 中查看完整输出。

| 调用 | 实际输出 |
| --- | --- |
| `initialize` | 协商到 `2025-11-25`，服务名 `evidence-desk`。 |
| `tools/list` | 返回三个工具及各自的参数约束。 |
| `list_sources` | 首条资料的 ID 为 `dev-classification`。 |
| `search_evidence` | 查询青桐分类实验准确率，首条候选来自 `dev-classification`，`quote_verified` 为 `true`。 |
| `verify_quote` | 对同一资料核验「准确率 75%」，`verified` 为 `true` 并返回资料版本和字符区间。 |
| `search_evidence` 参数错误 | `top_k` 传 0，返回 `isError: true`。 |

复跑命令在项目根目录执行。

```powershell
Get-Content -Encoding utf8 docs/mcp-demo-requests.jsonl | python -X utf8 -B mcp_server.py
```

在 Windows PowerShell 5 中，管道传递中文前先执行 `$OutputEncoding = [Text.UTF8Encoding]::new($false)`。其他系统可用 `python -B mcp_server.py < docs/mcp-demo-requests.jsonl`。
