"""GitHub Actions workflow 静态门禁：Context availability 表检查。

背景（2026-12-15 实锤）：build-windows.yml / build-macos-linux.yml 在
a776226（2026-10-15）把 ``if: ${{ secrets.X != '' }}`` 写进了 step 级条件，
而官方 Context availability 表明确规定 ``jobs.<job_id>.steps.if`` 只允许
``github, needs, strategy, matrix, job, runner, env, vars, steps, inputs``，
**不含 secrets**。GitHub 在文件校验阶段直接拒绝整个 workflow：
run 显示 0 job + "This run likely failed because of a workflow file issue"，
两条构建流水线自 10-15 起静默停摆——这正是发布产物缺 latest.tar.gz/.sig、
线上自动更新 404 的上游原因。

官方表：https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#context-availability
本测试用同一张表做静态检查，防止同类回归（本地不装 actionlint 也能拦住）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOWS = sorted(
    p
    for pat in ("*.yml", "*.yaml")
    for p in (_REPO_ROOT / ".github" / "workflows").glob(pat)
)

# 官方表中与 if 相关的两行（只收录被本测试覆盖的键）
_JOB_IF_CONTEXTS = {"github", "needs", "vars", "inputs"}
_STEP_IF_CONTEXTS = {
    "github", "needs", "strategy", "matrix", "job",
    "runner", "env", "vars", "steps", "inputs",
}
# 特殊函数：仅这些受层级限制；format/contains/toJSON 等通用函数随处可用
_SPECIAL_FNS = {"always", "cancelled", "success", "failure", "hashFiles"}
_JOB_IF_FNS = {"always", "cancelled", "success", "failure"}
_STEP_IF_FNS = _JOB_IF_FNS | {"hashFiles"}

# 上下文标识符：必须是链首（前面不能是 . 或标识符），如 secrets.X 里的 secrets；
# github.event.head_commit.message 只认 github
_CTX_RE = re.compile(r"(?<![\w.$])([A-Za-z_][A-Za-z0-9_]*)\s*(?:\.|\[)")
_FUNC_RE = re.compile(r"(?<![\w.$])([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_STR_RE = re.compile(r"'[^']*'|\"[^\"]*\"")


def _strip_strings(expr: str) -> str:
    """去掉字符串字面量，避免 ``message == 'secrets.x'`` 这类误报。"""
    return _STR_RE.sub("''", expr)


def _iter_if_expressions(data: dict):
    """产出 (位置描述, if 表达式, 是否 job 级)。"""
    jobs = data.get("jobs") or {}
    if not isinstance(jobs, dict):
        return
    for jid, job in jobs.items():
        if not isinstance(job, dict):
            continue
        if "if" in job:
            yield f"jobs.{jid}.if", str(job["if"]), True
        steps = job.get("steps") or []
        if not isinstance(steps, list):
            continue
        for idx, step in enumerate(steps):
            if not isinstance(step, dict) or "if" not in step:
                continue
            label = step.get("name") or step.get("uses") or f"step#{idx}"
            yield f"jobs.{jid}.steps[{label}].if", str(step["if"]), False


def test_workflow_dir_has_files():
    assert _WORKFLOWS, "未找到 .github/workflows 下的 workflow 文件"


@pytest.mark.parametrize("path", _WORKFLOWS, ids=lambda p: p.name)
def test_workflow_context_availability(path: Path):
    """if 表达式中出现的上下文/特殊函数必须在该层级被允许。"""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} 不是合法的 workflow 映射"

    problems: list[str] = []
    for where, raw_expr, is_job in _iter_if_expressions(data):
        allowed_ctx = _JOB_IF_CONTEXTS if is_job else _STEP_IF_CONTEXTS
        allowed_fns = _JOB_IF_FNS if is_job else _STEP_IF_FNS
        expr = _strip_strings(raw_expr)
        for m in _CTX_RE.finditer(expr):
            ctx = m.group(1)
            if ctx not in allowed_ctx:
                problems.append(
                    f"{where}: 上下文 '{ctx}' 在此层级不允许 "
                    f"（表达式: {raw_expr.strip()!r}）"
                )
        for m in _FUNC_RE.finditer(expr):
            fn = m.group(1)
            if fn in _SPECIAL_FNS and fn not in allowed_fns:
                problems.append(
                    f"{where}: 特殊函数 '{fn}()' 在此层级不允许 "
                    f"（表达式: {raw_expr.strip()!r}）"
                )

    assert not problems, (
        f"{path.name} 违反 Context availability 表（会让 GitHub 拒绝整个 "
        f"workflow 文件，run 变成 0 job + \"workflow file issue\"）:\n"
        + "\n".join(problems)
    )


def test_if_extraction_sanity():
    """提取逻辑自检：build-windows.yml 已知含 failure()/hashFiles 的 if。"""
    target = _REPO_ROOT / ".github" / "workflows" / "build-windows.yml"
    assert target.exists(), "build-windows.yml 不存在，无法自检"
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    exprs = list(_iter_if_expressions(data))
    assert exprs, "没有提取到任何 if 表达式，检查逻辑可能失效"
    joined = " ".join(e for _, e, _ in exprs)
    assert "failure" in joined or "hashFiles" in joined, (
        f"未提取到已知存在的 failure()/hashFiles：{joined!r}"
    )
