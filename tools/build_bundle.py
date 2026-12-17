#!/usr/bin/env python3
"""
tools/build_bundle.py — 兼容入口，**实现已合并到 rebuild_bundle.py**（2026-12-17）

为什么改成空壳
--------------
本仓曾同时存在两个打包脚本，各自独立实现「剥 import/export + 拼接」：

| 脚本 | 谁在用 | 产物格式 |
|------|--------|----------|
| `tools/rebuild_bundle.py` | CI（mac/linux/windows 三条流水线）、`tests/test_frontend_bundle.py` | 模块间空两行、末尾无空行 |
| `tools/build_bundle.py`   | AGENTS.md §1/§14、`scripts/check_all.sh` | 按 `\\n`.join、末尾补空行 |

两者对空行的处理不同 → **产物逐字节不同**。而"是否同步"是逐字节比较：

  · 按 AGENTS.md 跑 `build_bundle.py` 生成 → `rebuild_bundle.py --check` ❌ 不同步
  · 按 CI 要求跑 `rebuild_bundle.py` 生成 → 两个 check 都 ✅

也就是说：**照文档做，反而生成 CI 拒绝的产物**，且本机的
`scripts/check_all.sh` 会绿（它用的是 build_bundle 的 check），
直到推上去被 CI 拦下。这与 AGENTS.md §7「第二套实现」是同一类事故，
只是发生在工具层。

现在只保留 `rebuild_bundle.py` 一份实现，本文件仅转发参数并透传退出码，
所以 AGENTS.md / check_all.sh 里的旧命令仍然可用，且产出的就是 CI 要的那份。

用法（不变）：
    python3 tools/build_bundle.py            # 生成
    python3 tools/build_bundle.py --check    # 只校验是否已同步（CI/测试用）
"""
import os
import subprocess
import sys

_REAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rebuild_bundle.py")


def main() -> int:
    # 原样转发参数：--check / --modules / --out 都支持
    return subprocess.run([sys.executable, _REAL, *sys.argv[1:]]).returncode


if __name__ == "__main__":
    raise SystemExit(main())
