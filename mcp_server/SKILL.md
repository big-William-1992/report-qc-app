---
name: xingyan-radiology-qc
description: 放射科报告 AI 质控技能。通过通用 MCP Server 把星衍放射质控引擎（规则引擎 + 可选 LLM 语义层）接入任意支持 MCP 的 LLM 客户端，对放射报告做离线、确定性质控：错别字、性别/侧别矛盾、描述-结论矛盾、模板缺失、病灶尺寸规范等。仅提示、不断诊，离线运行不联网、不上传患者数据。
metadata:
  category: medical-qc
  compliance: "仅提示、不断诊；不输出诊断结论，所有发现仅供医师人工复核"
---

# 星衍放射质控 · QC Skill

把「星衍 AI 放射质控系统」的质控引擎封装为一个**通用 MCP Server**，让任意支持
Model Context Protocol 的 LLM（Claude Desktop / Cursor / Cline / VS Code /
通用 Agent）都能直接调用，对放射科报告做结构化质控。

## ⚠️ 合规红线（务必遵守）

- **仅提示、不断诊。** 本技能不输出任何诊断结论，不得替代放射科医师诊断，
  也不得自动改写诊断意见。所有 `findings` 仅供人工复核参考。
- **离线优先、PHI 安全。** 规则引擎确定性运行、零网络；LLM 语义层默认走本地
  Ollama（`localhost:11434`，离线权重）。**不联网、不上传任何患者数据。**
- 当 `qc_full` 返回的 `llm_available=false` 时，说明本地大模型未就绪，结果已
  自动降级为纯规则引擎输出，仍可放心使用。

## 能力边界（本引擎实际启用的规则族，R1–R25）

| 规则 | 名称 | 检查内容 |
|------|------|----------|
| R1  | 性别一致性 | 性别与性别专属器官（子宫/前列腺等）矛盾 |
| R2  | 左右侧别一致性 | 描述段左右侧与器官族矛盾 |
| R3  | 评分标准完整性 | 缺 Lung-RADS / BI-RADS 等分级 |
| R4  | 单位规范 | mm/cm 混用、缺失、笔误 |
| R5  | 描述-结论一致性 | 影像所见与诊断印象矛盾 |
| R6  | 检查部位一致性 | 登记部位与描述部位不符 |
| R8  | 错别字（词典） | 专业词典命中；确定性可 `auto_fix` |
| R9  | 自定义互斥冲突 | 用户自定义互斥词对（rules_config.json）在同一范围内同时出现 |
| R10 | 模板完整性 | 缺影像所见/诊断印象段 |
| R12 | 句子级规范 | 句子级规范与男女专属器官误用 |
| R14 | 跨段性质/数量 | 描述-结论性质/数量矛盾 |
| R15 | 单段内部一致 | 单段描述自相矛盾 |
| R17 | 逐部位精确比对 | 描述↔结论按器官+侧别逐一比对 |
| R18 | 检查部位器官漏写 | 登记区域声明→描述应含该区域器官 |
| R19 | 同音/形近错字 | 读音/形近推导；默认开启，可 `auto_fix` |
| R21 | 性别-部位一致 | 性别与检查部位/器官组合矛盾 |
| R22 | 病灶尺寸规范 | 病灶大小不规范/缺失/矛盾 |
| R23 | 繁体/异体提示 | 提示转简体后重试 |
| R24 | 建议强度矛盾 | 随访/处理建议强度前后矛盾 |
| R25 | 时序方向矛盾 | 「较前」随访时序方向矛盾 |
| R16 | 随访时限缺失 | 可选（默认关） |
| R13 / R7 / R11 / R20 | — | 预留或已并入上述规则 |

> 调用 `qc_rules` 工具可随时取回最新目录与版本、合规与 PHI 说明。

## 提供的 MCP 工具

1. **`qc_check_report(report, meta?, auto_fix?)`** — 单份报告规则引擎质控。
   返回 `findings`（问题清单）、`score`（四维评分）、`error_counts`、`fixed`。
2. **`qc_batch(reports, meta?)`** — 批量规则引擎质控，逐份返回。
3. **`qc_rules()`** — 返回规则目录 + 合规红线 + PHI 说明。
4. **`qc_full(report, meta?, rag_kind?)`** — 规则 + LLM 融合质控，LLM 不可用时
   自动降级为纯规则结果；返回融合 `findings`、`counts`、`llm_available`、`score`。

## 典型用法

- 用户贴一段放射报告 → 调用 `qc_check_report` → 把 `findings` 用中文逐条读出，
  提示严重程度（severity: high/medium/low），并明确「以上仅供复核，请医师确认」。
- 审查一批报告 → `qc_batch` → 汇总各报告的 high 级问题。
- 想叠加大模型语义判断 → `qc_full`；若 `llm_available=false`，告知用户本地
  Ollama 未启动，已用纯规则结果。
- 首次或不明能力时先 `qc_rules` 了解边界。

## 安装 / 接入（给宿主客户端）

本 MCP Server 为**纯标准库、零第三方依赖**，只需 Python 3.8+。

```bash
# 仓库内已含 mcp_server/，直接指向脚本即可
python3 /path/to/report_qc_app/mcp_server/qc_mcp_server.py
```

在客户端 MCP 配置中加入（示例，路径按需替换）：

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

详见同目录 `README.md`（Claude Desktop / Cursor / Cline 的具体配置与启动本地
Ollama 的方法）。
