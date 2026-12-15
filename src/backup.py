"""
backup.py — 数据库自动备份模块（P0 改造，2026-09-12）

功能：
- SQLite VACUUM INTO 在线备份（不锁库，不中断服务）
- 定时调度：默认每日一次，可通过 env 配置
- 保留策略：7/30/90 天三级轮转（可配）
- 备份对象：所有数据库 + 配置文件（license.dat, rules_config.json, ris_config.json）
- 导出/导入 API 端点

环境变量：
  QC_BACKUP_ENABLED        — 是否启用自动备份（默认 true）
  QC_BACKUP_INTERVAL_DAYS  — 备份间隔天数（默认 1）
  QC_BACKUP_KEEP_DAYS      — 保留天数列表，逗号分隔（默认 7,30,90）
  QC_BACKUP_DIR            — 备份目录（默认 assets/backups/）
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import sqlite3
import threading
import time
from typing import Any, Optional

APP_NAME = "星衍放射质控软件"

# ─── 配置 ──────────────────────────────────────────────

def _enabled() -> bool:
    return os.environ.get("QC_BACKUP_ENABLED", "true").lower() not in ("0", "false", "no")


def _interval_days() -> int:
    try:
        return max(1, int(os.environ.get("QC_BACKUP_INTERVAL_DAYS", "1")))
    except (ValueError, TypeError):  # silent-except-ok: 天数解析失败用默认值 1，非故障
        return 1


def _keep_days() -> list[int]:
    raw = os.environ.get("QC_BACKUP_KEEP_DAYS", "7,30,90")
    days: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            try:
                days.append(max(1, int(part)))
            except ValueError:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                pass
    return sorted(days) or [7]


def backup_dir() -> str:
    d = os.environ.get("QC_BACKUP_DIR", "").strip()
    if not d:
        try:
            import paths
            d = os.path.join(paths.log_user_dir(), "backups")
        except Exception:
            d = os.path.join(os.path.expanduser("~"), ".local", "xingyan_qc", "backups")
    os.makedirs(d, exist_ok=True)
    return d


# ─── 备份核心 ──────────────────────────────────────────


def _resolve_known(fname: str) -> str:
    """把一个已知文件名解析为它的**真实运行时位置**（备份与恢复的唯一解析入口）。

    2026-09-30 修复（自 main 合入）：此前备份只扫 <assets>/、恢复也只写回 <assets>/，
    但打包态下 qc.db / rules_config.json / ris_config.json / license.dat 的真实位置
    在用户可写目录（见 src/paths.py），于是「恢复成功」但数据完全不生效。
    备份与恢复共用本函数，保证两者永远指向同一个文件。
    """
    if fname in ("qc.db", "samples.db"):
        from samplelib import db_path
        return db_path()
    if fname == "accounts.db":
        from samplelib import db_path
        return os.path.join(os.path.dirname(db_path()), "accounts.db")
    try:
        import paths as _p
        fn = {"rules_config.json": _p.rules_config_path,
              "ris_config.json": _p.ris_config_path,
              "license.dat": _p.license_path}.get(fname)
        if callable(fn):
            return fn()
    except Exception:               # silent-except-ok: 解析失败即走下方 <assets>/ 回退
        pass
    # 回退：<assets>/<name>
    try:
        import app_paths
        base = app_paths.frozen_resource_dir()
    except ImportError:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", fname)


def _dedup_existing(cands: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """过滤不存在的文件，并按绝对路径去重（同一文件只备份一份）。"""
    pairs: list[tuple[str, str]] = []
    seen = set()
    for label, p in cands:
        if not p or not os.path.isfile(p):
            continue
        key = os.path.abspath(p)
        if key in seen:
            continue
        seen.add(key)
        pairs.append((label, p))
    return pairs


def _database_files() -> list[tuple[str, str]]:
    """扫描需要备份的数据库文件。返回 (标签, 绝对路径) 列表。

    2026-10 修复：原实现 `from server.db import get_db_path` 引用了一个不存在的
    函数（server/db.py 只有 get_db / init_db），ImportError 被吞掉后 qc.db
    永远不进备份，还会被错贴成 samples.db 标签。
    样本库早已并入 qc.db（见 samplelib.db_path 的说明），这里以它为准。
    """
    import samplelib

    qc_db = os.path.abspath(samplelib.db_path())
    db_root = os.path.dirname(qc_db)

    pairs: list[tuple[str, str]] = []
    if os.path.isfile(qc_db):
        pairs.append(("qc.db", qc_db))

    # 旧版独立库：只在历史安装里存在，存在就一并备份
    for legacy in ("samples.db", "accounts.db"):
        p = os.path.join(db_root, legacy)
        if os.path.isfile(p):
            pairs.append((legacy, p))

    return pairs


def _config_files() -> list[tuple[str, str]]:
    """扫描需要备份的配置文件。

    授权文件以 appdata/license.json 为准 —— 服务端闸门读的就是它
    （2026-10 起 src/license_utils.py 也写同一份）。旧版 assets/license.dat
    若还在，一并备份。
    """
    import paths as _paths

    files: list[tuple[str, str]] = []

    license_json = os.path.join(_paths.user_data_dir(), "license.json")
    if os.path.isfile(license_json):
        files.append(("license.json", license_json))

    license_dat = os.path.join(_paths.assets_dir(), "license.dat")
    if os.path.isfile(license_dat):
        files.append(("license.dat", license_dat))

    for fname in ("rules_config.json", "ris_config.json"):
        fp = os.path.join(_paths.assets_dir(), fname)
        if os.path.isfile(fp):
            files.append((fname, fp))

    # 用户反馈闭环积累的词表（2026-12-13 补充）：user_whitelist.json 是医生长期审核
    # 误报后沉淀的资产，重装/换机丢失后不可恢复，必须纳入备份。源码态在 assets/lexicons，
    # 冻结态在用户数据目录 lexicons/（与 paths.user_lexicon_path 同口径）。
    from paths import user_lexicon_path
    ulp = user_lexicon_path()
    if os.path.isfile(ulp):
        files.append(("user_whitelist.json", ulp))

    # 反馈闭环数据（pending/reviewed/whitelist_delta）：审核记录与待确认队列，
    # 同样属不可再生资产。拷贝整个目录到备份区（见 run_backup 的目录分支）。
    return files


def _feedback_dir() -> Optional[str]:
    """反馈闭环数据目录（与 paths.feedback_data_dir 同口径）；不可用时返回 None。"""
    try:
        import paths
        return paths.feedback_data_dir()
    except Exception:  # silent-except-ok: 文件不可读按「无此文件」处理，调用方会判空
        return None


def _sqlite_backup(src_path: str, dest_path: str) -> None:
    """用 SQLite 在线备份 API 复制数据库（WAL 安全，不锁死长时间）。

    比 shutil.copy2 可靠：直接拷贝运行中的 WAL 库可能得到不一致快照。
    """
    os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
    src_conn = sqlite3.connect(src_path, timeout=30)
    try:
        dest_conn = sqlite3.connect(dest_path, timeout=30)
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()


def _integrity_ok(db_path: str) -> bool:
    try:
        conn = sqlite3.connect(db_path, timeout=30)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            return bool(row and row[0] == "ok")
        finally:
            conn.close()
    except Exception:  # silent-except-ok: 完整性检查执行失败按「不完整」处理，宁可重备
        return False


def _vacuum_into(src_path: str, dest_path: str) -> bool:
    """SQLite VACUUM INTO 在线备份（不锁库，WAL 安全）。

    VACUUM INTO 的目标是 SQL 字面量，路径里的单引号必须转义；备份后跑一次
    integrity_check，避免把损坏文件当成成功。VACUUM 不可用时退回 backup API
    （仍然是 SQLite 自己保证一致性，不用裸 copy）。
    """
    try:
        conn = sqlite3.connect(src_path, timeout=30)
        try:
            escaped = dest_path.replace("'", "''")
            conn.execute(f"VACUUM INTO '{escaped}'")
        finally:
            conn.close()
        return _integrity_ok(dest_path)
    except Exception:
        try:
            _sqlite_backup(src_path, dest_path)
            return _integrity_ok(dest_path)
        except Exception:
            try:
                import logger as _lm
                _lm.log_error("backup._vacuum_into",
                              f"VACUUM INTO/backup API 均失败: {src_path} -> {dest_path}")
            except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                pass
            return False


def run_backup() -> dict[str, Any]:
    """执行一次完整备份。返回结果摘要。"""
    result: dict[str, Any] = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "files": [],
        "errors": [],
    }

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    # 数据库文件
    for label, src_path in _database_files():
        dest = os.path.join(backup_dir(), f"{label}.{ts}")
        ok = _vacuum_into(src_path, dest)
        entry = {"label": label, "src": src_path, "dest": dest, "ok": ok}
        result["files"].append(entry)
        if not ok:
            result["errors"].append(f"备份失败: {label}")

    # 配置文件（直接复制）
    for label, src_path in _config_files():
        dest = os.path.join(backup_dir(), label)
        try:
            shutil.copy2(src_path, dest)
            result["files"].append({"label": label, "dest": dest, "ok": True})
        except Exception as e:
            result["files"].append({"label": label, "dest": dest, "ok": False})
            result["errors"].append(f"配置备份失败: {label}: {e}")

    # 反馈闭环 JSON（pending/reviewed/whitelist_delta）打包成单文件（2026-12-13）
    fb_dir = _feedback_dir()
    if fb_dir and os.path.isdir(fb_dir):
        dest = os.path.join(backup_dir(), f"feedback_json.{ts}")
        try:
            import tarfile
            with tarfile.open(dest, "w:gz") as _tf:
                for _n in ("pending.json", "reviewed.json", "whitelist_delta.json"):
                    _fp = os.path.join(fb_dir, _n)
                    if os.path.isfile(_fp):
                        _tf.add(_fp, arcname=_n)
            result["files"].append({"label": "feedback_json", "dest": dest, "ok": True})
        except Exception as e:
            result["files"].append({"label": "feedback_json", "dest": dest, "ok": False})
            result["errors"].append(f"反馈数据备份失败: {e}")

    # 清理过期备份
    pruned = prune_backups()
    result["pruned"] = pruned

    # 写状态文件
    status_path = os.path.join(backup_dir(), "last_backup.json")
    try:
        with open(status_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
        pass

    try:
        import logger as _lm
        _lm.log_info("backup.run_backup",
                     f"备份完成: {len(result['files'])} 文件, {len(result['errors'])} 错误",
                     files_count=len(result["files"]),
                     errors_count=len(result["errors"]))
    except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
        pass

    return result


def prune_backups() -> int:
    """按 7/30/90 三级轮转清理过期备份，返回删除数量。

    真正的 GFS 语义（DATA_SECURITY.md §5 承诺的「三级轮转」）：
      - 最近一档（默认 7 天）   ：全部保留
      - 中间日档（默认 30 天）  ：每天只保留最新一份
      - 中间周档（默认 90 天）  ：每周只保留最新一份
      - 超过最长档（默认 90 天）：删除

    原实现只要 age ≤ 任一档就保留，等价于「单一 90 天保留」，没有分级。
    """
    bdir = backup_dir()
    keep = _keep_days() or [7, 30, 90]
    daily_days = keep[0]
    weekly_days = keep[1] if len(keep) > 1 else daily_days
    max_days = keep[-1]
    now = datetime.datetime.now()
    removed = 0

    buckets: dict[str, list[tuple[datetime.datetime, str]]] = {}
    for fname in os.listdir(bdir):
        fpath = os.path.join(bdir, fname)
        if not os.path.isfile(fpath) or fname.startswith("last_backup"):
            continue
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(fpath))
        except (OSError, ValueError):
            continue

        age = (now - mtime).days
        if age <= daily_days:
            continue  # 最近一档：全留
        if age > max_days:
            try:
                os.remove(fpath)
                removed += 1
            except OSError:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                pass
            continue

        if age <= weekly_days:
            bucket = mtime.strftime("%Y-%m-%d")   # 每天一份
        else:
            bucket = mtime.strftime("%Y-W%W")     # 每周一份
        buckets.setdefault(bucket, []).append((mtime, fpath))

    for items in buckets.values():
        items.sort(reverse=True)                  # 新的在前
        for _, fpath in items[1:]:
            try:
                os.remove(fpath)
                removed += 1
            except OSError:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                pass

    return removed


def get_backup_status() -> dict[str, Any]:
    """获取备份状态摘要。"""
    bdir = backup_dir()
    status_path = os.path.join(bdir, "last_backup.json")

    last_backup: Optional[dict[str, Any]] = None
    if os.path.isfile(status_path):
        try:
            with open(status_path, "r", encoding="utf-8") as f:
                last_backup = json.load(f)
        except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
            pass

    # 统计现有备份
    backup_files: list[dict[str, Any]] = []
    for fname in sorted(os.listdir(bdir)):
        if fname.startswith("last_backup"):
            continue
        fpath = os.path.join(bdir, fname)
        if os.path.isfile(fpath):
            try:
                size = os.path.getsize(fpath)
                mtime = os.path.getmtime(fpath)
                backup_files.append({
                    "name": fname,
                    "size": size,
                    "mtime": datetime.datetime.fromtimestamp(mtime).isoformat(timespec="seconds"),
                })
            except OSError:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                pass

    return {
        "enabled": _enabled(),
        "interval_days": _interval_days(),
        "keep_days": _keep_days(),
        "dir": bdir,
        "last_backup": last_backup,
        "backup_files": backup_files,
        "total_size": sum(f["size"] for f in backup_files),
    }


def _restore_target(backup_name: str):
    """备份文件名 -> 真实恢复目标。返回 (kind, dest)，无法识别时 (None, None)。

    2026-10 修复：原实现把数据库恢复到 `frozen_resource_dir()/assets/<name>`，
    但真实库在 samplelib.db_path()（冻结态是 exe 同级的 qc.db），恢复写到了
    没人读的位置，等于没恢复。

    2026-12 合并：位置解析统一委托 `_resolve_known`（与备份侧同一入口，
    保证「备份扫的位置」与「恢复写的位置」永远一致，且便于测试替换）。
    本函数只额外负责**分派 kind**（db / file / feedback_tar）。
    """
    import paths as _paths

    for known in ("qc.db", "samples.db", "accounts.db", "license.dat",
                  "rules_config.json", "ris_config.json"):
        if backup_name.startswith(known):
            kind = ("db" if known.endswith(".db") else "file")
            return (kind, _resolve_known(known))

    if backup_name.startswith("license.json"):
        return ("file", os.path.join(_paths.user_data_dir(), "license.json"))
    if backup_name.startswith("user_whitelist.json"):
        # 反馈闭环词表：恢复到其当前真实位置（源码 assets/lexicons；冻结用户目录）
        return ("file", _paths.user_lexicon_path())
    if backup_name.startswith("feedback_json"):
        return ("feedback_tar", _feedback_dir())

    # 兜底：未在已知清单里的文件名，按 `_resolve_known` 的默认规则处理
    # （它自己会回退到 <assets>/<name>）。保留旧行为 —— 自定义命名的备份
    # 也应能恢复，不能因为「名字没被硬编码」就判为非法。
    return ("file", _resolve_known(backup_name))


def _safe_backup_path(backup_name: str) -> Optional[str]:
    """把 backup_name 解析为**保证位于备份目录内**的绝对路径；越界返回 None。

    2026-09-30 安全修复（自 main 合入）：此前 `os.path.join(bdir, backup_name)`
    直接落地，`backup_name="../../../../tmp/evil.db"` 可解析到备份目录之外 ——
    配合 `POST /api/v1/admin/backup/restore` 即成为**任意文件读取/复制**原语
    （admin 权限，但足以把任意文件复制进数据库位置）。

    判据用 realpath（解析符号链接）后做前缀比对，且要求是备份目录的**直接子项**，
    这样 `../x`、`/etc/passwd`、`sub/../../x` 与指向目录外的软链接都会被拒。
    """
    if not backup_name:
        return None
    # 先挡掉绝对路径与明显的目录跳转，避免依赖后续规范化
    if os.path.isabs(backup_name):
        return None
    bdir = os.path.realpath(backup_dir())
    candidate = os.path.realpath(os.path.join(bdir, backup_name))
    if candidate != bdir and candidate.startswith(bdir + os.sep):
        return candidate
    return None


def restore_backup(backup_name: str) -> dict[str, Any]:
    """从备份文件恢复。返回结果摘要。"""
    bdir = backup_dir()
    src = _safe_backup_path(backup_name)
    if src is None:
        # 越界或非法名称：不回显解析后的路径，避免泄露宿主机目录结构
        return {"ok": False, "error": f"非法的备份文件名: {os.path.basename(backup_name)}"}

    if not os.path.isfile(src):
        return {"ok": False, "error": f"备份文件不存在: {backup_name}"}

    kind, dest = _restore_target(backup_name)
    if not dest:
        return {"ok": False, "error": f"无法识别的备份文件: {backup_name}"}

    try:
        if kind == "db":
            # 用 SQLite 在线备份 API 写回：直接 copy2 覆盖运行中的库会与 WAL 冲突
            _sqlite_backup(src, dest)
        elif kind == "feedback_tar":
            # 解包 feedback_json.*.tar.gz 回反馈目录（仅还原白名单内三个 JSON，防路径穿越）
            import tarfile
            os.makedirs(dest, exist_ok=True)
            with tarfile.open(src, "r:gz") as _tf:
                for _m in _tf.getmembers():
                    if _m.name in ("pending.json", "reviewed.json", "whitelist_delta.json"):
                        _tf.extract(_m, dest)
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
        return {"ok": True, "restored": [{"from": backup_name, "to": dest}], "errors": []}
    except Exception as e:  # silent-except-ok: 恢复异常信息已随 errors 返回给调用方，无需另记日志
        return {"ok": False, "restored": [], "errors": [f"恢复失败: {e}"]}


# ─── 后台调度器 ──────────────────────────────────────────

_scheduler_thread: Optional[threading.Thread] = None
_scheduler_stop: threading.Event = threading.Event()
_last_run: float = 0.0


def _scheduler_loop() -> None:
    """后台线程：按间隔执行备份。"""
    global _last_run
    interval = _interval_days() * 86400  # 秒

    while not _scheduler_stop.is_set():
        # 首次运行延迟 60 秒（让系统启动完毕）
        time.sleep(60)
        if _scheduler_stop.is_set():
            break

        # 检查是否到期
        now = time.time()
        if now - _last_run >= interval:
            try:
                run_backup()
                _last_run = now
            except Exception:
                try:
                    import logger as _lm
                    _lm.log_error("backup._scheduler_loop", "备份调度异常")
                except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
                    pass

        # 每 5 分钟检查一次（避免长时间 sleep 导致无法响应停止信号）
        for _ in range(300):
            if _scheduler_stop.is_set():
                break
            time.sleep(1)


def start_scheduler() -> None:
    """启动后台备份调度器（幂等）。"""
    global _scheduler_thread
    if not _enabled():
        return
    if _scheduler_thread and _scheduler_thread.is_alive():
        return

    _scheduler_stop.clear()
    _scheduler_thread = threading.Thread(
        target=_scheduler_loop, daemon=True, name="QC_BackupScheduler")
    _scheduler_thread.start()

    try:
        import logger as _lm
        _lm.log_info("backup.start_scheduler",
                     f"自动备份调度器已启动，间隔 {_interval_days()} 天")
    except Exception:  # silent-except-ok: 最佳努力分支，失败不影响主流程返回值
        pass


def stop_scheduler() -> None:
    """停止后台备份调度器。"""
    _scheduler_stop.set()
    if _scheduler_thread:
        _scheduler_thread.join(timeout=10)
