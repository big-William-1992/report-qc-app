#!/usr/bin/env python3
"""从 web/static/js/modules/*.js 重建 web/static/js/app.bundle.js。

为什么必须有这个脚本
--------------------
AGENTS.md §1 规定前端**永远不能**用 ES 模块：桌面端有 file:// 与 http:// 两条
加载路径，ES 模块在 file:// 下会被 CORS 拦截，而同一条 <script> 无法同时兼容
两种协议。因此 modules/*.js 只作为代码组织（保留 import/export），真正被
index.html 加载的是合并后的经典脚本 app.bundle.js。

2026-09 曾因为手工拼接时**忘剥 import/export**，产出物在经典脚本下直接
SyntaxError（`Identifier 'toast' has already been declared`），整个界面打不开。
本脚本把「剥模块语法 + 校验」做成硬门槛，任何一项不通过就以非零退出。

用法
----
    python3 tools/rebuild_bundle.py           # 重新生成
    python3 tools/rebuild_bundle.py --check   # 只校验磁盘产物是否与模块同步（CI 用）

校验项
------
1. 产物中不得残留顶层 import/export；
2. 顶层 const/let/class 不得重复声明（多个模块合并进同一作用域，重复即 SyntaxError）；
3. 顶层 function 重复声明只告警（后定义覆盖前定义，AGENTS.md §4 认为一般无害）；
4. **真解析**：本机有 node 时执行 `node --check`（2026-12 加）——正则查不出
   括号/反引号不配对，曾有模块把语句写进模板字面量，产物整体 SyntaxError、
   整个 SPA 白屏，而前 3 项校验全绿。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# 依赖顺序：被依赖者在前。与 web/static/js/app.js 的 import 顺序保持一致。
MODULE_ORDER = [
    "core",
    "shell",
    "qc",
    "rules",
    "data",
    "ocr",
    "settings",
    "ris",
    "feedback",
    "auth",
    "motion",
]

IMPORT_RE = re.compile(r"^\s*import\s")
EXPORT_BLOCK_RE = re.compile(r"^\s*export\s*\{[^}]*\}\s*;?\s*$")
TOP_DECL_RE = re.compile(r"^(?:const|let|class)\s+([A-Za-z_$][\w$]*)")
TOP_FUNC_RE = re.compile(r"^function\s+([A-Za-z_$][\w$]*)")


def strip_module_lines(lines, name):
    """删除模块的 import / export { ... } 行，其余行原样保留。

    与既有产物的格式约定：
      - 分隔行之后空一行；
      - 顶部 import 连同其后的那一个空行一起删除（否则合并后会比原来多一空行）；
      - export { ... } 只删该行本身（保留它前后的空行，与原产物一致）。
    """
    kept = []
    skip_blank = False
    for lineno, line in enumerate(lines, 1):
        if IMPORT_RE.match(line):
            skip_blank = True
            continue
        if EXPORT_BLOCK_RE.match(line):
            continue
        if re.match(r"^\s*export\s", line):
            raise SystemExit(
                f"{name}.js:{lineno}: 出现不支持的 export 形式（只支持 export {{ ... }}）: {line.strip()}"
            )
        if skip_blank:
            skip_blank = False
            if not line.strip():
                continue
        kept.append(line)
    return kept


def build(modules_dir):
    chunks = []
    for name in MODULE_ORDER:
        path = modules_dir / f"{name}.js"
        if not path.is_file():
            raise SystemExit(f"缺少模块: {path}")
        lines = path.read_text(encoding="utf-8").splitlines()
        body = strip_module_lines(lines, name)
        chunks.append("// ====== module: %s.js ======\n\n%s" % (name, "\n".join(body)))
    # 模块之间空一行；末尾不留空行（与原产物一致）
    return "\n\n".join(chunks)


def validate(bundle, root):
    errors = []
    warnings = []
    consts = {}
    funcs = {}

    for lineno, line in enumerate(bundle.splitlines(), 1):
        if IMPORT_RE.match(line):
            errors.append(f"第 {lineno} 行残留 import: {line.strip()[:100]}")
        if EXPORT_BLOCK_RE.match(line):
            errors.append(f"第 {lineno} 行残留 export: {line.strip()[:100]}")

        m = TOP_DECL_RE.match(line)
        if m:
            ident = m.group(1)
            if ident in consts:
                errors.append(
                    f"顶层 {ident} 重复声明：第 {lineno} 行与第 {consts[ident]} 行"
                    "（合并后同一作用域会 SyntaxError）"
                )
            else:
                consts[ident] = lineno

        m = TOP_FUNC_RE.match(line)
        if m:
            ident = m.group(1)
            if ident in funcs:
                warnings.append(
                    f"顶层 function {ident} 重复声明：第 {lineno} 行覆盖第 {funcs[ident]} 行"
                )
            funcs[ident] = lineno

    return errors, warnings


def parse_check(bundle):
    """用 node --check 真解析产物；无 node 返回 None（跳过），失败返回 stderr。"""
    if not shutil.which("node"):
        return None
    fd, path = tempfile.mkstemp(suffix=".js", prefix="bundle_check_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(bundle)
        r = subprocess.run(["node", "--check", path],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return (r.stderr or r.stdout or "node --check 失败（无输出）").strip()
        return None
    except Exception as e:  # noqa: BLE001
        return f"node --check 执行失败：{e}"
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--modules",
        default=str(Path(__file__).resolve().parent.parent / "web" / "static" / "js" / "modules"),
        help="模块目录（默认 web/static/js/modules）",
    )
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent.parent / "web" / "static" / "js" / "app.bundle.js"),
        help="产物路径（默认 web/static/js/app.bundle.js）",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只校验磁盘产物是否与模块同步；不同步则非零退出（CI 用）",
    )
    args = parser.parse_args()

    modules_dir = Path(args.modules)
    out_path = Path(args.out)

    bundle = build(modules_dir)
    errors, warnings = validate(bundle, modules_dir.parent)

    for w in warnings:
        print(f"⚠️  {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"❌ {e}", file=sys.stderr)
        raise SystemExit("bundle 校验失败，未写入")

    parse_err = parse_check(bundle)
    if parse_err:
        for line in parse_err.splitlines():
            print(f"❌ {line}", file=sys.stderr)
        raise SystemExit("bundle 语法校验失败（node --check），未写入")

    if args.check:
        current = out_path.read_text(encoding="utf-8") if out_path.is_file() else ""
        if current != bundle:
            print(
                f"❌ {out_path} 与 modules/*.js 不同步。\n"
                "   请运行: python3 tools/rebuild_bundle.py",
                file=sys.stderr,
            )
            raise SystemExit(1)
        print(f"✅ {out_path.name} 与模块同步（{len(bundle.splitlines())} 行）")
        return

    out_path.write_text(bundle, encoding="utf-8")
    print(f"✅ 已生成 {out_path}（{len(bundle.splitlines())} 行，{len(MODULE_ORDER)} 个模块）")


if __name__ == "__main__":
    main()
