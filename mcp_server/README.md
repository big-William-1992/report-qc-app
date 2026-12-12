# 星衍放射质控 · 通用 MCP Server

把「星衍 AI 放射质控系统」的质控引擎（规则引擎 + 可选 LLM 语义层）以
**Model Context Protocol** 暴露，让任意支持 MCP 的 LLM 客户端（Claude Desktop、
Cursor、Cline、VS Code、通用 Agent）都能用自然语言驱动放射报告质控。

- **纯标准库、零第三方依赖**：只需 Python 3.10+，无需 `pip install mcp`。
- **离线优先、PHI 安全**：规则引擎确定性、零网络；LLM 默认走本地 Ollama。
  不联网、不上传任何患者数据。
- **合规红线**：仅提示、不断诊；不输出诊断结论，所有发现仅供医师人工复核。

---

## 1. 目录结构

```
report_qc_app/
├── src/                     # 质控引擎与 LLM 层（被桥接，无需改动）
└── mcp_server/
    ├── qc_mcp_server.py     # MCP stdio 服务端（stdlib-only）
    ├── qc_bridge.py         # 引擎桥接层
    ├── SKILL.md             # 技能说明（给 LLM 的文档）
    ├── pyproject.toml       # 打包元数据
    └── README.md            # 本文件
```

## 2. 接入 MCP 客户端

### Claude Desktop

编辑 `~/Library/Application Support/Claude/claude_desktop_config.json`
（macOS）或对应平台的配置文件，加入：

```json
{
  "mcpServers": {
    "xingyan-qc": {
      "command": "python3",
      "args": ["/abs/path/to/report_qc_app/mcp_server/qc_mcp_server.py"]
    }
  }
}
```

重启 Claude Desktop，即可在对话中让它「检查一下这段 CT 报告」。

### Cursor

`Settings → MCP → Add new MCP server`，类型选 `stdio`，命令填：

```
python3 /abs/path/to/report_qc_app/mcp_server/qc_mcp_server.py
```

### Cline / VS Code

在 MCP 配置（`.clinerules` / `mcp.json`）中加入同样的 `command + args` 条目。

> 路径必须写成**绝对路径**，且 `python3` 需能找到（也可用虚拟环境解释器绝对路径）。

## 3. 启用 LLM 语义层（可选）

`qc_full` 默认会尝试本地 Ollama：

```bash
# 安装并启动 Ollama 后拉取模型（离线权重，约 2GB）
ollama pull qwen2.5:3b
ollama serve   # 默认 http://localhost:11434
```

若 Ollama 未启动，`qc_full` 会返回 `llm_available=false` 并**自动降级**为纯规则
结果，不影响使用。可用其它 provider（MLX / vLLM / 云端 API）通过
`src/llm_config.json` 或环境变量 `LLM_PROVIDER` 切换，详见 `src/llm_client.py`。

## 4. 工具一览

| 工具 | 作用 |
|------|------|
| `qc_check_report` | 单份报告规则引擎质控（findings / score / error_counts / 可选 auto_fix） |
| `qc_batch` | 批量规则引擎质控 |
| `qc_rules` | 列出规则目录 + 合规红线 + PHI 说明 |
| `qc_full` | 规则 + LLM 融合质控，LLM 不可用时降级 |

## 5. 手动验证（stdio 握手测试）

MCP 使用 LSP 风格的 `Content-Length` 帧，**不是逐行 JSON**。把下面整段粘进终端即可：

```bash
cd report_qc_app/mcp_server
python3 - <<'PY' | python3 qc_mcp_server.py
import json, sys

def send(obj):
    data = json.dumps(obj, ensure_ascii=False).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
    sys.stdout.buffer.flush()

send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2024-11-05", "capabilities": {},
    "clientInfo": {"name": "test", "version": "0"}}})
send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
    "name": "qc_check_report",
    "arguments": {"report": "患者男，45岁。胸部CT：右肺上叶见结节。印象：右肺上叶结节。",
                  "auto_fix": False}}})
PY
```

> 直接喂裸 JSON 行会被协议层丢弃（拿不到 `Content-Length` 或内容超限即返回 EOF），进程随即退出 —— 这是历史 README 的示例错误，已修正。

## 6. 合规声明

本工具定位为**文本级报告质控辅助**（错别字、一致性、规范性检查），不进入诊断
结论链路，符合「纯文本报告质控 = 非医疗器械」的合规路径（参见项目 DATA_SECURITY.md）。
上线前请以最新法规与法务意见为准。
