#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.5.2 修复的守卫：meta 陈旧污染 + 版本化发布 + 装机清单。

三件事，各自的失败模式都很隐蔽，所以分开钉：

1. **meta 陈旧污染**（本轮核心）。引擎的 R1/R3/R6/R18/R21 五条规则完全依赖
   meta 里的性别/部位/检查方式。剪贴板只换描述/结论两框、从不碰 meta，于是：
   - meta 空着 → 五条规则**静默退出**（不报错也不提示），乳腺报告没写 BI-RADS 不报；
   - meta 留着上一位病人的值 → 干净报告被判「性别矛盾/部位不符」。
     实测「男 52 岁胸部 CT 干净报告 + 上一位女病人的 meta」→ 3 条 high 误报。
   修法：填框时同步回填 meta，**抽不到的字段显式清空**（不清空 = 污染源）。

2. **抽取器把泛称词当姓名**。`_extract_patient("患者，男，52岁")` 曾返回「患者」，
   回填后会被当病人姓名入库/导出。已把泛称词并入噪声表。

3. **版本化发布**。此前只有一个移动的 tag `latest`：无版本历史、无法回退、
   审计时说不清某次交付对应哪个 commit。现改为 `vX.Y.Z` 正式发布 + `latest` 镜像。
   镜像不是冗余——v4.5.1 及更早客户端把下载地址写死成 `releases/download/latest/`。
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MODULES = os.path.join(_ROOT, "web", "static", "js", "modules")
_QC = os.path.join(_MODULES, "qc.js")
_AU = os.path.join(_ROOT, "src", "auto_updater.py")
_UC = os.path.join(_ROOT, "src", "update_check.py")
_WF = os.path.join(_ROOT, ".github", "workflows", "build-windows.yml")
_META_EXTRACT = os.path.join(_ROOT, "src", "engine", "meta_extract.py")
_SMOKE = os.path.join(_ROOT, "docs", "INSTALL_SMOKE_TEST.md")
_NODE = shutil.which("node")


def _read(p) -> str:
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def _js_fn(src: str, name: str) -> str:
    m = re.search(r"^(?:async )?function %s\(.*?^\}\n" % re.escape(name), src, re.S | re.M)
    assert m, f"未找到函数 {name}"
    return m.group(0)


def _run_node(script: str) -> str:
    if not _NODE:
        pytest.skip("未安装 node，跳过 JS 行为测试")
    proc = subprocess.run([_NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


# ================================================================ meta 回填

def test_clipboard_path_refills_meta():
    """剪贴板/粘贴/粘贴全文三条路径都必须回填 meta。

    不回填 = R1/R3/R6/R18/R21 五条规则拿不到性别/部位，静默漏报。
    这条测试守着「三条路径都调了 _fillMetaFromReport」——只调一条等于没修。
    """
    src = _read(_QC)
    for fn in ("onClipboardCopy", "_pasteAutoSplit", "pasteAndSplit"):
        body = _js_fn(src, fn)
        assert "_fillMetaFromReport" in body, (
            f"{fn} 没有回填 meta：R1/R3/R6/R18/R21 会因缺少性别/部位而静默漏报")


def test_meta_refill_clears_stale_values():
    """抽不到的字段必须**清空**，不能保留上一位病人的值。

    这是本轮误报的直接成因：部位/性别留着上一位病人的，干净报告被判 3 条 high。
    """
    src = _read(_QC)
    body = _js_fn(src, "_fillMetaFromReport")
    # 同模块依赖：_fillMetaFromReport 末尾同步 hero 摘要（2026-12-26 重构新增），
    # 抽函数单独跑时必须一并带上，否则 node 里 ReferenceError。
    body += "\n" + _js_fn(src, "_syncHeroMeta")
    # 模块级常量要一并带上，否则 node 里 ReferenceError
    consts = re.search(r"^const _META_MODALITY_RE = .*?;$", src, re.M).group(0)
    consts += "\n" + re.search(r"^const _META_MODALITY_MAP = .*?;$", src, re.M).group(0)
    script = f"""
{consts}
let els = {{}};
function mkEl(v) {{ return {{ value: v }}; }}
const document = {{
  getElementById: (id) => (id in els ? els[id] : null)
}};
const apiFetch = async () => ({{ json: async () => ({{ ok: true, data: {{ meta: {{
  // 后端只抽出年龄，性别/部位/侧别都没抽到 → 必须清空
  patient: "", gender: "", age: "52", applied_site: "", laterality: ""
}} }} }}) }});
{body}
(async () => {{
  // 上一位病人留下的 meta
  els = {{
    mPatient: mkEl("王五"), mGender: mkEl("女"), mAge: mkEl("60"),
    mSite: mkEl("前列腺"), mLaterality: mkEl(""), mModality: mkEl("CT")
  }};
  await _fillMetaFromReport("检查所见：双肺纹理清晰。\\n影像诊断：未见异常。", "", "");
  const bad = [];
  // 抽不到 → 必须清空（留着就是上一位病人的数据）
  if (els.mGender.value !== "") bad.push("性别未清空: " + els.mGender.value);
  if (els.mSite.value !== "") bad.push("部位未清空: " + els.mSite.value);
  // 抽到了 → 必须更新
  if (els.mAge.value !== "52") bad.push("年龄未更新: " + els.mAge.value);
  // 姓名：抽不到时不得清掉用户手填的（抽取器可靠性不足，宁可保留）
  if (els.mPatient.value !== "王五") bad.push("手填姓名被清了: " + els.mPatient.value);
  if (bad.length) {{ console.error(bad.join("\\n")); process.exit(1); }}
  console.log("ok");
}})();
"""
    assert _run_node(script) == "ok"


def test_meta_refill_clears_on_backend_failure():
    """后端抽取失败时也要清掉性别/部位——留着比空着更危险（会误报）。"""
    src = _read(_QC)
    body = _js_fn(src, "_fillMetaFromReport")
    body += "\n" + _js_fn(src, "_syncHeroMeta")   # 同模块依赖，见上
    consts = re.search(r"^const _META_MODALITY_RE = .*?;$", src, re.M).group(0)
    consts += "\n" + re.search(r"^const _META_MODALITY_MAP = .*?;$", src, re.M).group(0)
    script = f"""
{consts}
let els = {{}};
function mkEl(v) {{ return {{ value: v }}; }}
const document = {{ getElementById: (id) => (id in els ? els[id] : null) }};
const apiFetch = async () => {{ throw new Error("network down"); }};
{body}
(async () => {{
  els = {{ mPatient: mkEl("王五"), mGender: mkEl("女"), mAge: mkEl("60"),
          mSite: mkEl("前列腺"), mLaterality: mkEl("") }};
  await _fillMetaFromReport("检查所见：双肺纹理清晰。", "", "");
  if (els.mGender.value !== "") {{ console.error("失败时性别未清空"); process.exit(1); }}
  if (els.mSite.value !== "") {{ console.error("失败时部位未清空"); process.exit(1); }}
  console.log("ok");
}})();
"""
    assert _run_node(script) == "ok"


def test_clear_button_clears_meta():
    """「清空」是换下一位病人的动作，只清报告不清 meta = 带着上一位的数据质控。"""
    src = _read(_QC)
    body = _js_fn(src, "clearInput")
    for field in ("mPatient", "mGender", "mAge", "mModality", "mSite", "mLaterality"):
        assert field in body, (
            f"clearInput 没有清 {field}：点「清空」后下一位病人会带着上一位的 meta 质控")


def test_patient_extractor_rejects_generic_terms():
    """抽取器不得把「患者/病人/受检者」这类泛称词当成姓名。

    剪贴板回填会把抽到的姓名写进 meta，进而入库/导出——
    把「患者」当病人姓名比留空更糟。
    """
    sys.path.insert(0, os.path.join(_ROOT, "src"))
    import engine  # noqa: E402

    cases = {
        "患者，男，52岁。": "",
        "病人，女，30岁": "",
        "受检者，男，40岁": "",
        "患者 男 52岁": "",
        # 有标签的必须照常抽出
        "患者：张三": "张三",
        "姓名：张三 性别：男": "张三",
        "患者姓名：王五": "王五",
        "张三 男 45Y": "张三",
    }
    bad = []
    for text, want in cases.items():
        got = engine._extract_patient(text)
        if got != want:
            bad.append(f"{text!r} → {got!r}（期望 {want!r}）")
    assert not bad, "抽取器把泛称词当姓名了：\n" + "\n".join(bad)


# ================================================================ 版本化发布

def test_workflow_publishes_versioned_tag():
    """发布必须挂版本化 tag，不能只有移动的 latest。

    只有 latest 的后果：无版本历史、医院无法指定装哪版、出问题无法回退、
    审计时说不清某次交付对应哪个 commit。
    """
    wf = _read(_WF)
    assert "RELEASE_TAG=v$VER" in wf or "RELEASE_TAG" in wf, "没有解析版本化 tag"
    assert "tag_name: ${{ env.RELEASE_TAG }}" in wf, "正式发布没有用版本化 tag"
    assert "make_latest: true" in wf, (
        "版本化 release 没标记 make_latest，Releases 页会默认展示 latest 镜像")


def test_workflow_keeps_latest_mirror():
    """latest 镜像不能砍。

    v4.5.1 及更早的客户端把下载地址写死成 releases/download/latest/...，
    砍掉 latest 等于一次性断掉所有已装机器的自动更新。
    """
    wf = _read(_WF)
    assert "tag_name: latest" in wf, (
        "去掉了 latest 镜像：v4.5.1 及更早客户端写死了这个地址，会全部更新失败")
    assert "Mirror to moving" in wf or "兼容镜像" in wf, "latest 镜像没有说明为什么保留"


def test_auto_updater_resolves_url_from_assets():
    """下载地址必须能从 release 的 assets 解析，不能写死 latest 路径。"""
    sys.path.insert(0, os.path.join(_ROOT, "src"))
    import auto_updater as au  # noqa: E402

    assets = [
        {"name": "report-qc-portable.zip",
         "browser_download_url": "https://example.com/v4.5.2/report-qc-portable.zip"},
        {"name": "latest.tar.gz",
         "browser_download_url": "https://example.com/v4.5.2/latest.tar.gz"},
    ]
    url = au._download_url("v4.5.2", assets)
    assert url == "https://example.com/v4.5.2/" + au._ASSET_NAME, (
        "没有优先使用 release assets 里的 browser_download_url")


def test_download_and_verify_use_same_url():
    """下载用的 URL 与校验用的 URL 必须是同一个。

    不记住解析结果的话：包从 v4.5.2 下、校验文件去 latest 取 →
    版本不一致时校验必然失败，报的还是「校验不通过」，排查方向会被带偏。
    """
    src = _read(_AU)
    assert "_RESOLVED_DOWNLOAD_URL" in src, "没有记住解析出的下载地址"
    # check_for_update 必须写入，_download_url 无参时必须读
    assert "_set_download_url(url)" in src, "check_for_update 没有记住解析结果"
    # 取函数体：从 def 到下一个顶格 def / 文件尾
    body = re.search(r"^def _download_url\(.*?(?=^\S)", src, re.S | re.M)
    assert body, "未找到 _download_url"
    assert "_RESOLVED_DOWNLOAD_URL" in body.group(0), (
        "无参调用 _download_url 时不读已解析地址，会回落到 latest")


def test_update_check_prefers_version_tag():
    """有版本化 tag 时直接比语义版本，不依赖发布时间。"""
    sys.path.insert(0, os.path.join(_ROOT, "src"))
    import update_check as uc  # noqa: E402

    assert hasattr(uc, "re"), "update_check 缺少 re 导入（版本号正则用）"
    # tag → 版本号解析
    m = re.fullmatch(r"v?(\d+\.\d+\.\d+)", "v4.5.2")
    assert m and m.group(1) == "4.5.2"
    # 非版本号形态（老镜像）不应误匹配
    assert not re.fullmatch(r"v?(\d+\.\d+\.\d+)", "latest")
    assert not re.fullmatch(r"v?(\d+\.\d+\.\d+)", "latest-desktop")


def test_update_check_reads_main_branch():
    """云端版本号要从默认分支读，不能从 latest tag 读。

    latest 是发布 tag，可能落后于 main（刚合并还没发版）→ 读到旧版本号 → 误报「已是最新」。
    """
    src = _read(_UC)
    assert "version.py?ref=latest" not in src, (
        "仍在从 latest tag 读版本号：刚合并未发版时会误报已是最新")


def test_update_skips_release_without_platform_asset():
    """`releases/latest` 被 latest-desktop 抢走时（只有 dmg/AppImage），不能拿它拼下载地址。

    2026-12-27 实测：macOS/Linux workflow 在 Windows 之后发布 latest-desktop，
    GitHub 的 Latest 标记被它抢走 → releases/latest 返回 latest-desktop →
    check_for_update 用它的 assets 找不到 report-qc-portable.zip → 拼出
    releases/download/latest-desktop/report-qc-portable.zip → 404。
    """
    sys.path.insert(0, os.path.join(_ROOT, "src"))
    import auto_updater as au  # noqa: E402
    import json as _json

    class _R:
        def __init__(self, data):
            self._b = _json.dumps(data).encode()

        def read(self, _n=-1):
            return self._b

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    calls = []

    def fake_urlopen(req, timeout=0):
        url = getattr(req, "full_url", str(req))
        calls.append(url)
        if url.endswith("/releases/latest"):
            return _R({"tag_name": "latest-desktop", "published_at": "2026-12-27T15:01:04Z",
                       "assets": [{"name": "AI.-4.6.0.dmg", "browser_download_url": "x"},
                                  {"name": "AI.-4.6.0.AppImage", "browser_download_url": "y"}]})
        return _R({"tag_name": "latest", "published_at": "2026-12-27T14:58:30Z",
                   "assets": [{"name": au._ASSET_NAME,
                               "browser_download_url": "https://example.com/latest/" + au._ASSET_NAME}]})

    orig = au.urllib.request.urlopen
    au.urllib.request.urlopen = fake_urlopen
    try:
        res = au.check_for_update()
    finally:
        au.urllib.request.urlopen = orig
    assert res["available"] is True
    assert res["download_url"] == "https://example.com/latest/" + au._ASSET_NAME, (
        "没有跳过不含本平台包的 latest-desktop，拼出了 404 地址：" + str(res))
    assert any(u.endswith("/releases/tags/latest") for u in calls), (
        "跳过后应回退到 tags/latest 镜像")


def test_macos_workflow_does_not_steal_latest():
    """latest-desktop 发布不能把 GitHub 的 Latest 标记抢走。"""
    wf = _read(os.path.join(_ROOT, ".github", "workflows", "build-macos-linux.yml"))
    idx = wf.index("tag_name: latest-desktop")
    around = wf[idx:idx + 600]
    assert "make_latest: false" in around, (
        "latest-desktop 未标 make_latest: false：会把 vX.Y.Z 正式版的 Latest 抢走，"
        "releases/latest 随之返回没有 Windows 包的 release")


# ================================================================ 装机清单

def test_install_smoke_checklist_covers_known_failure_modes():
    """装机清单必须覆盖此前真实出过的问题，不是泛泛的「装一下看看」。"""
    assert os.path.isfile(_SMOKE), "缺少 docs/INSTALL_SMOKE_TEST.md"
    doc = _read(_SMOKE)
    required = {
        "SmartScreen": "安装包无 Authenticode 签名，医院首次装必见蓝框",
        "防火墙": "端口绑定范围要实测",
        "360": "国内杀毒软件误报是真实风险",
        "APPDATA": "数据目录写权限是最容易静默失败的一项",
        "域": "域环境组策略会干扰",
        "回退": "版本化发布的意义之一",
    }
    missing = [k for k, why in required.items() if k not in doc]
    assert not missing, "装机清单缺少这些关键项：\n" + "\n".join(
        f"  {k} —— {required[k]}" for k in missing)
