"""
test_rules_reload.py — 规则变更必须刷新引擎单例（2026-12-17 审计新增）

背景（真实缺陷）：`server/qc_runtime.py` 的 `_reload_engine_rules()` docstring
写着它是"规则变更后刷新单例的**唯一刷新入口**"。引擎是进程级单例，`run()` 只读
`self.rules_config` 引用，**不会每次重新读盘**。

而 `server/routes/route_qc.py` 里有 6 处会落盘规则：
  · PUT  /qc/rules                      → 有 reload ✅
  · PUT  /qc/rules/config               → 有 reload ✅
  · POST /qc/rules/config/reset         → 无 ❌
  · POST /qc/rules/typos                → 无 ❌
  · POST /qc/rules/typos/toggle         → 无 ❌
  · POST /qc/rules/typos/delete         → 无 ❌
  · POST /qc/rules/typos/batch-import   → 无 ❌

也就是说：管理员停用一个错字词条、删掉一条误报词、批量导入 200 条纠错对，
**界面上都提示成功，质控结果却纹丝不动**，要重启软件才生效。这与 AGENTS.md
§7「改了不生效」是同一类事故（第二套引擎/第二套路由的同源问题）。
"""
import ast
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_ROUTE_QC = os.path.join(_ROOT, "server", "routes", "route_qc.py")


def _route_funcs():
    tree = ast.parse(open(_ROUTE_QC, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node


def _calls(node):
    """函数体内被调用的名字集合（含 obj.attr 的 attr 名）。"""
    names = set()
    for n in ast.walk(node):
        if not isinstance(n, ast.Call):
            continue
        if isinstance(n.func, ast.Name):
            names.add(n.func.id)
        elif isinstance(n.func, ast.Attribute):
            names.add(n.func.attr)
    return names


def test_every_rule_save_reloads_engine():
    """每个落盘规则配置的端点都必须紧跟着刷新引擎单例。"""
    offenders = []
    for fn in _route_funcs():
        calls = _calls(fn)
        writes = calls & {"save_rules_config", "learn_typo"}
        if not writes:
            continue
        if "_reload_engine_rules" not in calls:
            offenders.append(f"{fn.name}（{sorted(writes)} 后未刷新引擎）")
    assert not offenders, (
        "以下端点写了规则配置但没有刷新引擎单例——保存成功但**本次运行不生效**，"
        "要重启软件才看得到：\n  " + "\n  ".join(offenders))


def test_guard_is_not_vacuous():
    """反证守卫不是空跑：必须真的扫到了会写规则的端点。"""
    writers = [fn.name for fn in _route_funcs()
               if _calls(fn) & {"save_rules_config", "learn_typo"}]
    assert len(writers) >= 5, f"只扫到 {len(writers)} 个写规则的端点，守卫可能失效：{writers}"
    assert "qc_rules_put" in writers and "qc_rules_typo_toggle" in writers


# ── 行为验证：只断言"代码里出现了 _reload_engine_rules" 不算测到 ──────────────

class _EngineStub:
    """记录 reload 次数的假引擎（真正的 RuleEngine 会加载词表，慢且与本题无关）。"""

    def __init__(self):
        self.rules_config = {"typos": {}, "disabled_typos": []}
        self.reloads = 0

    def reload_rules(self):
        self.reloads += 1
        self.rules_config = dict(self.rules_config)


@pytest.fixture()
def isolated_rules(monkeypatch, tmp_path):
    """把规则读写钉到内存，避免碰仓库里的 assets/rules_config.json。

    ⚠️ 2026-12-17 教训：直接在仓库根跑 `engine.save_rules_config()` 会写真实的
    `assets/rules_config.json`（本文件第一版实测污染了 100+ 条词条，已 `git checkout` 还原）。
    """
    import engine
    import server.deps as deps
    import server.qc_runtime as rt
    from server.routes import route_qc

    state = {"typos": {"甲壮腺": "甲状腺"}, "disabled_typos": []}
    monkeypatch.setattr(engine, "load_rules_config", lambda *a, **k: dict(state))
    monkeypatch.setattr(engine, "save_rules_config",
                        lambda cfg, *a, **k: state.update(cfg))
    monkeypatch.setattr(engine, "learn_typo",
                        lambda w, c, *a, **k: state["typos"].__setitem__(w.strip(), c.strip()) or True)
    monkeypatch.setattr(engine, "default_rules_config", lambda *a, **k: {"typos": {}})
    # 审计写入是另一条链路（已由 test_endpoint_smoke_admin_orders 覆盖），此处只关心 reload
    monkeypatch.setattr(deps, "log_audit", lambda *a, **k: None)

    stub = _EngineStub()
    monkeypatch.setattr(rt, "_ENGINE", stub)
    return route_qc, stub, state


def test_toggle_actually_refreshes_engine(isolated_rules):
    """停用一条错字后，引擎必须真的被刷新（不能只是提示成功）。"""
    from server.schemas import TypoItemReq
    route_qc, stub, _state = isolated_rules
    before = stub.reloads
    route_qc.qc_rules_typo_toggle(TypoItemReq(wrong="甲壮腺", correct="0"), emp="admin")
    assert stub.reloads == before + 1, "toggle 写了配置却没刷新引擎（要重启才生效）"


def test_learn_typo_actually_refreshes_engine(isolated_rules):
    """「已学习」之后必须立刻生效——docstring 承诺的是「下次自动识别」。"""
    from server.schemas import LearnTypoReq
    route_qc, stub, _state = isolated_rules
    before = stub.reloads
    route_qc.qc_rules_learn_typo(LearnTypoReq(wrong="占位", correct="位置"), emp="admin")
    assert stub.reloads == before + 1, "learn-typo 只落盘不刷新，『下次自动识别』是假的"


def test_config_reset_actually_refreshes_engine(isolated_rules):
    """恢复默认规则库后必须立刻生效（它是破坏性动作，更不能等重启）。"""
    route_qc, stub, _state = isolated_rules
    before = stub.reloads
    route_qc.qc_rules_config_reset(emp="admin")
    assert stub.reloads == before + 1, "恢复默认后引擎仍是旧规则"
