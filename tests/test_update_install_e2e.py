"""安装链路真实 e2e：在临时沙箱里真跑 auto_updater._INSTALLER_SRC。

背景（2026-12-15）：``install_and_relaunch`` 在所有既有测试里都被 monkeypatch，
macOS 安装脚本（备份 → 删旧 → 装新 → 恢复用户数据 → 清理）从未被真实执行过。
本测试把脚本原文写进沙箱、用真实 Python 子进程跑四个场景（并行以摊薄脚本
开头的 3 秒 sleep）：

 1. success  —— 新文件替换旧文件；license/样本库/规则/RIS/OCR/日志从备份恢复；
                EXCLUDE（adapters/saves/.git）不被删；build_info 落盘；
                _extract/_bak/_old 与归档自身清理干净
 2. bomb     —— >800MB 成员在解包前被拒，应用树原封不动
 3. traversal—— 路径穿越成员被拒（3.12+ filter="data" / 旧版手动检查），无逃逸
 4. empty    —— 空包被拒（本测试首跑发现的缺口：此前空包会把旧应用删光再
                无物可装，等于清空应用，已在 _INSTALLER_SRC 加守卫）

``AU_NO_LAUNCH=1`` 阻止脚本尾部 ``open 启动星衍质控软件.command``。
不在本测试里调用 ``install_and_relaunch`` 本身：它以真实 app_dir 为参数，
对仓库直接跑会覆盖工作区；其 Popen 管线已由 test_update_api.py 覆盖。
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import src.auto_updater as au

PUBLISHED_AT = "2026-12-15T00:00:00Z"


@dataclass
class _Run:
    name: str
    root: Path
    app: Path
    tar: Path
    proc: subprocess.Popen | None = None
    stdout: str = ""
    stderr: str = ""
    rc: int = -1

    def read(self, rel: str) -> str:
        return (self.app / rel).read_text(encoding="utf-8")


def _write(p: Path, content: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _make_old_tree(app: Path) -> None:
    """一棵带用户私有数据的“旧版本”应用树。"""
    _write(app / "VERSION.txt", "OLD")
    _write(app / "src" / "app.py", "old code")
    _write(app / "assets" / "license.dat", "LIC-OLD")
    _write(app / "assets" / "samples.db", "DB-OLD")
    _write(app / "assets" / "rules_config.json", '{"old": 1}')
    _write(app / "assets" / "ris_config.json", '{"ris": "old"}')
    _write(app / "assets" / "ocr_models" / "ocr_old.bin", "OCR")
    _write(app / "logs" / "app.log", "LOG")
    _write(app / "adapters" / "lora.pt", "LORA")
    _write(app / "saves" / "train.bin", "SAVE")
    _write(app / ".git" / "HEAD", "ref: refs/heads/main")
    _write(app / "启动星衍质控软件.command", "#!/bin/sh\necho hi\n")


def _add_file(tf: tarfile.TarFile, rel: str, content: str, prefix: str) -> None:
    data = content.encode("utf-8")
    info = tarfile.TarInfo(name=f"{prefix}/{rel}")
    info.size = len(data)
    info.mtime = int(time.time())
    info.mode = 0o644
    tf.addfile(info, io.BytesIO(data))


def _make_new_tar(tar_path: Path, files: dict[str, str], empty_dirs: tuple[str, ...] = ()) -> None:
    """构造带根目录的更新归档（与 git archive --prefix 的结构一致）。"""
    prefix = "report-qc-app"
    with tarfile.open(tar_path, "w:gz", compresslevel=1) as tf:
        for rel, content in files.items():
            _add_file(tf, rel, content, prefix)
        for d in empty_dirs:
            info = tarfile.TarInfo(name=f"{prefix}/{d}")
            info.type = tarfile.DIRTYPE
            info.mtime = int(time.time())
            info.mode = 0o755
            tf.addfile(info)


class _Zeros:
    """按需吐零字节的伪文件对象：制造 >800MB 成员而不占磁盘。"""

    def __init__(self, n: int) -> None:
        self._n = n

    def read(self, sz: int = -1) -> bytes:
        if sz is None or sz < 0:
            sz = self._n
        sz = min(sz, self._n)
        self._n -= sz
        return b"\0" * sz


def _make_bomb_tar(tar_path: Path) -> None:
    big = 900 * 1024 * 1024  # > 800MB 上限
    with tarfile.open(tar_path, "w:gz", compresslevel=1) as tf:
        info = tarfile.TarInfo(name="report-qc-app/huge.bin")
        info.size = big
        info.mtime = int(time.time())
        info.mode = 0o644
        tf.addfile(info, _Zeros(big))


def _make_traversal_tar(tar_path: Path) -> None:
    prefix = "report-qc-app"
    with tarfile.open(tar_path, "w:gz", compresslevel=1) as tf:
        _add_file(tf, "VERSION.txt", "EVIL", prefix)
        evil = tarfile.TarInfo(name=f"{prefix}/../../evil.txt")
        data = b"escaped"
        evil.size = len(data)
        evil.mtime = int(time.time())
        evil.mode = 0o644
        tf.addfile(evil, io.BytesIO(data))


def _prepare(name: str) -> _Run:
    root = Path(tempfile.mkdtemp(prefix=f"qc_installer_{name}_"))
    app = root / "app"
    app.mkdir()
    _make_old_tree(app)

    tar_path = root / "latest.tar.gz"
    if name == "success":
        _make_new_tar(
            tar_path,
            {
                "VERSION.txt": "NEW",
                "src/app.py": "new code",
                # 新包故意也带一份 license/rules：用户版本必须赢（从备份恢复）
                "assets/license.dat": "LIC-NEW",
                "assets/rules_config.json": '{"new": 1}',
            },
        )
    elif name == "bomb":
        _make_bomb_tar(tar_path)
    elif name == "traversal":
        _make_traversal_tar(tar_path)
    elif name == "empty":
        # 只有空目录、没有任何文件的“坏包”
        _make_new_tar(tar_path, {}, empty_dirs=("sub",))
    else:  # pragma: no cover
        raise AssertionError(name)

    script = root / "installer.py"
    script.write_text(au._INSTALLER_SRC, encoding="utf-8")
    return _Run(name=name, root=root, app=app, tar=tar_path)


def _launch(run: _Run) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            str(run.root / "installer.py"),
            str(run.app),
            str(run.tar),
            PUBLISHED_AT,
        ],
        env={**os.environ, "AU_NO_LAUNCH": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


@pytest.fixture(scope="module")
def runs():
    """并行真跑四个场景（摊薄脚本开头固定的 3 秒 sleep）。"""
    names = ("success", "bomb", "traversal", "empty")
    prepared = {n: _prepare(n) for n in names}
    procs = {n: _launch(r) for n, r in prepared.items()}
    for name, proc in procs.items():
        out, err = proc.communicate(timeout=180)
        r = prepared[name]
        r.stdout, r.stderr, r.rc = out, err, proc.returncode
    yield prepared
    for r in prepared.values():
        shutil.rmtree(r.root, ignore_errors=True)


def test_success_replaces_files_and_preserves_userdata(runs):
    r = runs["success"]
    assert r.rc == 0, f"安装应成功，实际 rc={r.rc}\n{r.stderr}"
    # 新版本文件到位
    assert r.read("VERSION.txt") == "NEW"
    assert r.read("src/app.py") == "new code"
    # 用户私有数据从备份恢复（用户版本优先于新包）
    assert r.read("assets/license.dat") == "LIC-OLD"
    assert r.read("assets/samples.db") == "DB-OLD"
    assert json.loads(r.read("assets/rules_config.json")) == {"old": 1}
    assert json.loads(r.read("assets/ris_config.json")) == {"ris": "old"}
    # 新包没带 ocr_models → 从备份补齐
    assert r.read("assets/ocr_models/ocr_old.bin") == "OCR"
    # 日志恢复
    assert r.read("logs/app.log") == "LOG"
    # EXCLUDE 目录不被删（adapters/saves 是用户训练产物，.git 是仓库）
    assert r.read("adapters/lora.pt") == "LORA"
    assert r.read("saves/train.bin") == "SAVE"
    assert r.read(".git/HEAD").startswith("ref:")
    # build_info 落盘，形成版本比对闭环
    bi = json.loads(r.read("assets/build_info.json"))
    assert bi["build_time"] == PUBLISHED_AT
    # 临时目录与归档清理干净
    assert not (r.app / "update" / "_extract").exists()
    assert not (r.app / "update" / "_bak").exists()
    assert not (r.app / "update" / "_old").exists()
    assert not r.tar.exists(), "安装成功后归档应被删除"


def test_bomb_rejected_before_touching_app(runs):
    r = runs["bomb"]
    assert r.rc != 0, "900MB 更新包必须被拒绝"
    assert "更新包过大" in r.stderr, r.stderr[-500:]
    # 应用树原封不动（拒绝发生在解包前）
    assert r.read("VERSION.txt") == "OLD"
    assert r.read("src/app.py") == "old code"
    assert not (r.app / "update" / "_old").exists(), "拒绝时不应产生备份"


def test_traversal_member_rejected(runs):
    r = runs["traversal"]
    assert r.rc != 0, "路径穿越成员必须被拒绝"
    # 应用树未被删除（异常发生在解包阶段，早于删旧）
    assert r.read("VERSION.txt") == "OLD"
    assert r.read("src/app.py") == "old code"
    # 逃逸目标：TMP=app/update/_extract，../../evil.txt 会落在 app/ 下
    assert not (r.app / "evil.txt").exists(), "路径穿越文件不应落盘"
    assert not (r.root / "evil.txt").exists()


def test_empty_archive_rejected(runs):
    """空包守卫：没有它，脚本会删光旧应用再无物可装（2026-12-15 实测发现）。"""
    r = runs["empty"]
    assert r.rc != 0, "空更新包必须被拒绝"
    assert "更新包内容为空" in r.stderr, r.stderr[-500:]
    # 应用树原封不动
    assert r.read("VERSION.txt") == "OLD"
    assert r.read("assets/license.dat") == "LIC-OLD"
    assert not (r.app / "update" / "_old").exists()
