#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
星衍放射质控 · 通用 MCP Server (stdlib-only, 零第三方依赖)

把仓库内的放射报告质控引擎（规则 + 可选 LLM 语义层）以 MCP 协议暴露，
任何支持 Model Context Protocol 的 LLM 客户端（Claude Desktop / Cursor /
Cline / VS Code / 等）均可一键接入，用自然语言驱动报告质控。

传输：stdio + JSON-RPC 2.0 + LSP 风格 Content-Length 帧。
设计原则：
  - 纯标准库，不依赖 mcp/fastmcp（最大化可移植性，装在任意 Python3 即可跑）；
  - 离线优先、PHI 安全：规则引擎确定性、零网络；LLM 不可用时优雅降级；
  - 启动即把 fd 1 重定向到日志文件，MCP 响应走原始 stdout 管道，杜绝引擎
    内部 print 污染协议帧。

用法（被 MCP 客户端拉起，通常无需手动运行）：
  python3 qc_mcp_server.py
"""
from __future__ import annotations

import os
import sys
import json
import logging
import contextlib

# ── 0) 协议帧无关的路径与日志准备 ──────────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))
_LOG_PATH = os.path.join(_HERE, "mcp_server.log")

# 保存真正的 stdout 管道（客户端连接），随后把 fd 1 重定向到日志文件，
# 以免引擎/依赖内部 print 把非协议文本写进协议流。
try:
    _ORIG_STDOUT_FD = os.dup(1)
except OSError:
    _ORIG_STDOUT_FD = 1

_LOG_FILE = open(_LOG_PATH, "a", buffering=1, encoding="utf-8")
try:
    os.dup2(_LOG_FILE.fileno(), 1)
except OSError:
    pass
sys.stdout = _LOG_FILE
sys.stderr = _LOG_FILE

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=_LOG_FILE,
)
log = logging.getLogger("qc_mcp")

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "xingyan-radiology-qc"

# ── 1) 导入桥接层（内部已把 src/ 注入 sys.path） ─────────────────────
from qc_bridge import (  # noqa: E402
    qc_rules_only,
    qc_batch,
    qc_full,
    qc_rules_catalog,
    get_engine_version,
)

# 引擎版本在 import 期取一次；但引擎依赖缺失时不能让整个服务进程直接退出 ——
# 否则客户端连 initialize 都收不到，只能看到一个死进程。
try:
    ENGINE_VERSION = get_engine_version()
except Exception as _e:  # noqa: BLE001
    ENGINE_VERSION = "unknown"
    log.warning("引擎初始化失败（tools/call 将返回结构化错误）: %s", _e)


# ── 2) 工具清单（MCP tools/list 返回） ─────────────────────────────
TOOLS = [
    {
        "name": "qc_check_report",
        "description": (
            "对单份放射科报告做【规则引擎】质控（确定性、离线、零网络）。"
            "输入报告原文，返回：结构化问题清单 findings（含 rule_id/error_type/"
            "severity/message/suggestion 等）、四维评分 score（准确性/完整性/"
            "规范性/及时性）、错误类型计数 error_counts，可选对确定性错别字自动修正。"
            "适合逐份审报告。注意：仅提示、不断诊，不输出诊断结论。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "report": {
                    "type": "string",
                    "description": "放射报告原文（影像描述 + 诊断印象）。",
                },
                "meta": {
                    "type": "object",
                    "description": (
                        "患者/检查元数据（gender 男/女、modality CT/MR/...、"
                        "applied_site 检查部位）。可省略，省略时引擎自动抽取。"
                    ),
                    "properties": {
                        "gender": {"type": "string"},
                        "modality": {"type": "string"},
                        "applied_site": {"type": "string"},
                    },
                    "additionalProperties": True,
                },
                "auto_fix": {
                    "type": "boolean",
                    "description": "是否对确定性错别字自动修正（默认 false，仅给建议）。",
                },
            },
            "required": ["report"],
        },
    },
    {
        "name": "qc_batch",
        "description": (
            "批量规则引擎质控多份报告，逐份返回与 qc_check_report 相同结构的结果。"
            "适合队列/批量审查场景。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reports": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "报告原文列表。",
                },
                "meta": {
                    "type": "object",
                    "description": "可选共享元数据；逐份自动抽取元信息时忽略。",
                },
            },
            "required": ["reports"],
        },
    },
    {
        "name": "qc_rules",
        "description": (
            "列出本引擎启用的全部质控规则（R1–R25 族）及中文说明、合规红线与 PHI 说明。"
            "调用前可先查此工具了解能力边界。"
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "qc_full",
        "description": (
            "【规则引擎 + LLM 语义层】融合质控。若本地 Ollama 已启动（默认 "
            "qwen2.5:3b），则叠加大模型语义发现；LLM 不可用时优雅降级为纯规则结果。"
            "返回融合后的标准化问题清单 findings、计数 counts、LLM 可用状态与四维评分。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "report": {
                    "type": "string",
                    "description": "放射报告原文。",
                },
                "meta": {
                    "type": "object",
                    "description": "可选元数据（gender/modality/applied_site）。",
                },
                "rag_kind": {
                    "type": "string",
                    "description": "RAG 检索类型：simple / none（默认 simple）。",
                },
            },
            "required": ["report"],
        },
    },
]


# ── 3) 协议帧读写（LSP 风格 Content-Length） ───────────────────────
# 单条消息上限：报告正文远小于此；不设上限时，客户端声明一个超大
# Content-Length 就能让服务端一次性分配巨量内存并长期阻塞（2026-10 审查）。
_MAX_FRAME_BYTES = 1_000_000


def _read_message(stream) -> dict | None:
    """从二进制流读取一个 JSON-RPC 消息帧；EOF 返回 None。"""
    headers: dict[bytes, bytes] = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        if b":" in line:
            k, v = line.split(b":", 1)
            headers[k.strip().lower()] = v.strip()
    length = 0
    try:
        length = int(headers.get(b"content-length", b"0"))
    except Exception:
        length = 0
    if length <= 0 or length > _MAX_FRAME_BYTES:
        if length > _MAX_FRAME_BYTES:
            log.warning("拒绝超大帧: Content-Length=%s (上限 %s)", length, _MAX_FRAME_BYTES)
        return None
    body = stream.read(length)
    try:
        return json.loads(body.decode("utf-8"))
    except Exception as e:  # 解析失败不致命，记日志继续
        log.warning("消息解析失败: %s", e)
        return None


def _write_message(obj: dict) -> None:
    """把 JSON-RPC 消息按帧写入原始 stdout 管道。"""
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    header = ("Content-Length: %d\r\n\r\n" % len(data)).encode("utf-8")
    try:
        os.write(_ORIG_STDOUT_FD, header + data)
    except OSError as e:
        log.error("写入响应失败: %s", e)


def _send_response(req_id, result) -> None:
    _write_message({"jsonrpc": "2.0", "id": req_id, "result": result})


def _send_error(req_id, code: int, message: str) -> None:
    _write_message({
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    })


# ── 4) 工具分发 ───────────────────────────────────────────────────
# 与 HTTP 层（server/main.py 的 20000 字符上限）保持同一口径
_MAX_REPORT_CHARS = 20_000
_MAX_BATCH_REPORTS = 200


def _check_report(report) -> str:
    if not isinstance(report, str) or not report.strip():
        raise ValueError("report 必须为非空字符串")
    if len(report) > _MAX_REPORT_CHARS:
        raise ValueError(f"report 超过 {_MAX_REPORT_CHARS} 字符")
    return report


def _dispatch(name: str, args: dict) -> dict:
    args = args or {}
    if name == "qc_check_report":
        report = _check_report(args.get("report"))
        return qc_rules_only(
            report,
            meta=args.get("meta"),
            auto_fix=bool(args.get("auto_fix", False)),
        )
    if name == "qc_batch":
        reports = args.get("reports")
        if not isinstance(reports, list) or not reports:
            raise ValueError("reports 必须为非空字符串数组")
        if len(reports) > _MAX_BATCH_REPORTS:
            raise ValueError(f"reports 最多 {_MAX_BATCH_REPORTS} 份（收到 {len(reports)}）")
        reports = [_check_report(r) for r in reports]
        return {"results": qc_batch(reports, meta=args.get("meta"))}
    if name == "qc_rules":
        return qc_rules_catalog()
    if name == "qc_full":
        report = _check_report(args.get("report"))
        return qc_full(
            report,
            meta=args.get("meta"),
            rag_kind=str(args.get("rag_kind", "simple")),
        )
    raise ValueError("未知工具: %s" % name)


def _handle_request(req: dict) -> None:
    method = req.get("method", "")
    req_id = req.get("id", None)

    # 通知类（无 id）不需回包
    if req_id is None:
        return

    if method == "initialize":
        params = req.get("params") or {}
        client_version = params.get("protocolVersion") or PROTOCOL_VERSION
        _send_response(req_id, {
            "protocolVersion": client_version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": ENGINE_VERSION},
        })
        return

    if method == "ping":
        _send_response(req_id, {})
        return

    if method == "tools/list":
        _send_response(req_id, {"tools": TOOLS})
        return

    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name", "")
        args = params.get("arguments", {}) or {}
        try:
            result = _dispatch(name, args)
            _send_response(req_id, {
                "content": [
                    {"type": "text", "text": json.dumps(result, ensure_ascii=False)}
                ],
                "isError": False,
            })
        except Exception as e:
            log.exception("tools/call %s 失败", name)
            _send_response(req_id, {
                "content": [{"type": "text", "text": "工具执行错误: %s" % e}],
                "isError": True,
            })
        return

    # 其它方法：返回 method not found
    _send_error(req_id, -32601, "Method not found: %s" % method)


# ── 5) 主循环 ─────────────────────────────────────────────────────
def main() -> None:
    log.info("星衍放射质控 MCP Server 启动 (engine %s, pid %s)", ENGINE_VERSION, os.getpid())
    stdin_buf = getattr(sys.stdin, "buffer", sys.stdin)
    try:
        while True:
            req = _read_message(stdin_buf)
            if req is None:
                break  # EOF：客户端断开
            try:
                _handle_request(req)
            except Exception:
                log.exception("处理请求异常")
    except KeyboardInterrupt:
        log.info("收到中断，退出")
    log.info("MCP Server 退出")


if __name__ == "__main__":
    main()
