#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""更新包签名策略测试 —— tools/sign_update.py（发布侧）与
src/auto_updater.py（客户端 fail-closed 校验）的闭环。

覆盖：
  1. 签名产物格式与客户端解析口径一致（.sha256 首 token 64 hex / .sig base64 64B）
  2. 客户端只认内置公钥：错钥签名一律拒收
  3. 缺 .sha256 / 缺 .sig / 归档被篡改 → fail-closed 拒绝安装
  4. 离线通道（QC_UPDATE_LOCAL_DIR）同口径校验
  5. 发布工具自带的「私钥 ↔ 内置公钥」一致性闸（防用错密钥发包）
  6. 有开发机私钥时的全链路happy path（无密钥的 CI 上自动跳过）
"""
import base64
import hashlib
import os
import shutil
import sys
import tarfile

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "tools"), os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import auto_updater as au          # noqa: E402
import sign_update as su           # noqa: E402

DEV_KEY = os.path.expanduser(
    os.path.join("~", ".medical_report_qc", "update_signing_key.pem"))
HAS_DEV_KEY = os.path.isfile(DEV_KEY)


@pytest.fixture
def fail_closed(monkeypatch):
    """强制客户端走 fail-closed（不受环境变量 / 其它测试模块影响）。"""
    monkeypatch.setattr(au, "_REQUIRE_SIGNED_UPDATE", True)


@pytest.fixture
def archive(tmp_path):
    # 离线通道按平台取文件名（Windows=latest.zip / 其余=latest.tar.gz）
    p = tmp_path / au.default_archive_name()
    p.write_bytes(b"PORTABLE-ARCHIVE-BYTES" * 512)
    return str(p)


def _temp_key(tmp_path):
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())
    path = tmp_path / "throwaway.pem"
    path.write_bytes(pem)
    return key, str(path)


# ── 1. 产物格式 ──────────────────────────────────────────────
def test_sidecar_format_matches_client_parsing(archive, tmp_path):
    key, _ = _temp_key(tmp_path)
    sha_path, sig_path = su.sign(archive, key, self_check=False)

    with open(sha_path, encoding="utf-8") as f:
        raw = f.read().strip()
    # 客户端 _verify_download_sha256 用 r"([0-9a-fA-F]{64})" 取首个 token
    import re
    assert re.match(r"([0-9a-fA-F]{64})", raw), f".sha256 格式不被客户端接受: {raw!r}"
    assert raw.split()[0].lower() == hashlib.sha256(
        open(archive, "rb").read()).hexdigest()

    sig_b64 = open(sig_path, encoding="utf-8").read().strip()
    assert len(base64.b64decode(sig_b64)) == 64, "Ed25519 签名应为 64 字节"


def test_verify_only_roundtrip(archive, tmp_path):
    key, _ = _temp_key(tmp_path)
    su.sign(archive, key, self_check=False)
    # verify_only 用内置公钥回验 → 错钥必须失败
    with pytest.raises(SystemExit):
        su.main(["--verify-only", archive])


# ── 2/3. 客户端校验 ──────────────────────────────────────────
def test_wrong_key_rejected_by_client(archive, tmp_path, fail_closed):
    key, _ = _temp_key(tmp_path)
    su.sign(archive, key, self_check=False)
    dest = archive + ".copy"
    shutil.copy(archive, dest)
    with pytest.raises(RuntimeError, match="签名"):
        au._verify_local_signature(dest, archive)


def test_missing_sha256_rejected(archive, fail_closed):
    dest = archive + ".copy"
    shutil.copy(archive, dest)
    with pytest.raises(RuntimeError, match="sha256"):
        au._verify_local_checksum(dest, archive)


def test_missing_sig_rejected(archive, fail_closed):
    dest = archive + ".copy"
    shutil.copy(archive, dest)
    with pytest.raises(RuntimeError, match="签名"):
        au._verify_local_signature(dest, archive)


def test_tampered_archive_rejected(archive, tmp_path, fail_closed):
    if not HAS_DEV_KEY:
        pytest.skip("无开发机私钥，无法构造「签名正确但归档被改」的场景")
    su.sign(archive, su._load_key(DEV_KEY), self_check=True)
    with open(archive, "ab") as f:
        f.write(b"X")
    with pytest.raises(RuntimeError, match="sha256"):
        au._verify_local_checksum(archive, archive)


def test_unsigned_allowed_when_policy_open(archive, monkeypatch):
    """QC_UPDATE_ALLOW_UNSIGNED=1 时缺旁挂文件放行（内测/开发机口径）。"""
    monkeypatch.setattr(au, "_REQUIRE_SIGNED_UPDATE", False)
    dest = archive + ".copy"
    shutil.copy(archive, dest)
    au._verify_local_checksum(dest, archive)
    au._verify_local_signature(dest, archive)  # 不应抛


# ── 4. 离线通道 ──────────────────────────────────────────────
def test_offline_download_enforces_signature(archive, tmp_path, fail_closed,
                                             monkeypatch):
    key, _ = _temp_key(tmp_path)
    su.sign(archive, key, self_check=False)
    monkeypatch.setattr(au, "_UPDATE_LOCAL_DIR", str(tmp_path))

    # 错钥（内置公钥对不上）→ 拒绝
    dest = str(tmp_path / "dl.zip")
    with pytest.raises(RuntimeError, match="签名"):
        au.download(dest)

    # 换成与内置公钥匹配的私钥（仅开发机可跑）→ 通过
    if HAS_DEV_KEY:
        os.remove(archive + ".sig")
        os.remove(archive + ".sha256")
        su.sign(archive, su._load_key(DEV_KEY), self_check=True)
        au.download(dest)
        assert os.path.isfile(dest)


def test_offline_download_missing_sidecar_rejected(archive, tmp_path,
                                                   fail_closed, monkeypatch):
    monkeypatch.setattr(au, "_UPDATE_LOCAL_DIR", str(tmp_path))
    dest = str(tmp_path / "dl.zip")
    with pytest.raises(RuntimeError, match="sha256"):
        au.download(dest)


# ── 5. 发布工具一致性闸 ──────────────────────────────────────
def test_sign_tool_refuses_key_mismatching_embedded_public_key(archive,
                                                               tmp_path):
    _, bad_key_path = _temp_key(tmp_path)
    with pytest.raises(SystemExit, match="不匹配"):
        su.main(["--key", bad_key_path, archive])


def test_sign_tool_default_key_path_is_outside_repo():
    """默认私钥路径必须在用户目录，绝不能落进仓库/分发物。"""
    assert su.DEFAULT_KEY_PATH == os.path.expanduser(
        os.path.join("~", ".medical_report_qc", "update_signing_key.pem"))
    assert not os.path.isfile(os.path.join(_ROOT, "update_signing_key.pem"))
    assert not os.path.isfile(os.path.join(_ROOT, "keys", "update_signing_key.pem"))


# ── 6. 开发机全链路 ──────────────────────────────────────────
@pytest.mark.skipif(not HAS_DEV_KEY, reason="开发机才有更新签名私钥")
def test_dev_key_signs_and_client_accepts(archive, fail_closed):
    su.sign(archive, su._load_key(DEV_KEY), self_check=True)
    au._verify_local_checksum(archive, archive)
    au._verify_local_signature(archive, archive)


def test_source_tarball_layout_matches_macos_installer(tmp_path):
    """发布侧 git archive 产物：单一顶层目录（安装器取 roots[0] 作为源根）。

    macOS/Linux 自动更新从 tag `latest` 的 latest.tar.gz 解包，安装器逻辑是
    「取解压后唯一的顶层目录当源根」——CI 必须带 --prefix 打包，否则源码会
    直接铺在临时目录顶层、与备份/恢复路径错位。
    """
    import subprocess
    tar_path = str(tmp_path / "latest.tar.gz")
    try:
        # --worktree-attributes：按当前检出的 .gitattributes 判定 export-ignore，
        # 与 CI（提交后 HEAD 含同一份 .gitattributes）结果一致，且不必先提交才能跑。
        subprocess.run(
            ["git", "-C", _ROOT, "archive", "--worktree-attributes",
             "--format=tar.gz", "--prefix=report-qc-app/",
             "-o", tar_path, "HEAD"],
            check=True, capture_output=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("非 git 检出环境，跳过源码归档布局校验")
    with tarfile.open(tar_path) as tf:
        members = tf.getmembers()
    roots = {m.name.split("/", 1)[0] for m in members if m.name}
    assert roots == {"report-qc-app"}, f"顶层目录异常: {roots}"
    assert any(m.name.endswith("src/version.py") for m in members)
    # 训练产物（约 339MB）必须被 .gitattributes export-ignore 排除，
    # 否则每次发版的更新包膨胀到数百 MB、医院内网根本拉不动。
    leaked = [m.name for m in members
              if m.name.split("/", 1)[-1].startswith(("adapters/", "saves/"))]
    assert not leaked, f"训练产物泄漏进更新包: {leaked[:5]}"


def test_installer_never_deletes_training_artifacts():
    """安装器 EXCLUDE 必须含 adapters/saves —— 更新包不携带它们，
    若不排除，更新会把用户本地 LoRA 检查点整个删掉（不可恢复）。"""
    import re
    m = re.search(r"EXCLUDE = \{([^}]*)\}", au._INSTALLER_SRC)
    assert m, "安装器里找不到 EXCLUDE 定义"
    assert "adapters" in m.group(1) and "saves" in m.group(1), \
        f"EXCLUDE 未排除训练产物: {m.group(1)}"
