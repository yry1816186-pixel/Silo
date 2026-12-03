"""微信数据源后端 (:class:`DataSource` 实现)。

整合 :mod:`key_provider` (密钥派生)、:mod:`rust_bridge` (db 解密)、
:mod:`message_parser` (消息解析) 三个子模块, 对外提供统一的
:class:`AbstractDataSource` 接口。

配置字段 (DataSourceEntry 的 extra):
    - ``db_dir``: 加密的 db_storage 目录路径
    - ``passphrase_hex``: 64hex 密钥 (从 wx_key 获取; 存 secrets/)
    - ``decrypted_dir``: 解密产物目录 (可选, 默认 cache 下)

工作流:
    1. ``health_check``: 检查 db_dir 存在 + Rust 后端可用
    2. ``fetch_incremental``:
       a. 调用 rust_bridge 解密 db_dir -> decrypted_dir
       b. 加载 contact.db 的 username -> display 映射
       c. 遍历 message_N.db 的 Msg_<md5> 表
       d. 按时间窗口过滤, 转换为 RawMessage
       e. 按 chat_id 聚合成 ChatWindow
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from silo.datasources.base import (
    AbstractDataSource,
    ChatWindow,
    Contact,
    DataSourceMeta,
    FieldSpec,
    HealthReport,
    HealthStatus,
    RawMessage,
)
from silo.datasources.wechat import message_parser, rust_bridge
from silo.platform.paths import cache_dir

log = logging.getLogger(__name__)


class WeChatDataSource(AbstractDataSource):
    """微信本地客户端数据源。

    从已解密的微信 SQLite 数据库增量读取消息, 转换为统一的
    :class:`RawMessage` / :class:`ChatWindow`。
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.db_dir: str = str(config.get("db_dir", ""))
        self.passphrase_hex: str = str(config.get("passphrase_hex", ""))
        self.decrypted_dir: str = str(
            config.get("decrypted_dir") or (cache_dir() / "wechat_decrypted")
        )
        self.include_chats: set[str] = set(config.get("include_chats", []))
        self.exclude_chats: set[str] = set(config.get("exclude_chats", []))
        self.analyze_groups: bool = bool(config.get("analyze_groups", True))

    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(
            id="wechat",
            name="微信 (本地客户端)",
            description="从本地微信 4.x 客户端的加密数据库增量读取消息",
            icon="💬",
            version="1.0",
            # Bug 修复: 微信数据源必须依赖微信客户端在运行, 否则读到的只是
            # 硬盘上的历史 db 快照 —— 会让 Silo 在微信没启动时也能"装作在工作",
            # 从旧数据生成新待办, 完全失去"读实时消息流"的产品价值。
            # 之前声明 requires_target_running=False 是错误的, 此处修正。
            requires_target_running=True,
            target_process_name="Weixin.exe",
            config_fields=[
                FieldSpec(
                    name="db_dir",
                    label="数据库目录",
                    type="path",
                    required=True,
                    help="微信 db_storage 目录 (通常在 xwechat_files/<wxid>/db_storage)",
                ),
                FieldSpec(
                    name="passphrase_hex",
                    label="解密密钥 (64hex)",
                    type="password",
                    required=True,
                    help="用 wx_key 或类似工具提取的 64 位十六进制密钥",
                ),
                FieldSpec(
                    name="decrypted_dir",
                    label="解密缓存目录",
                    type="path",
                    required=False,
                    help="解密产物存放目录 (留空使用默认缓存)",
                ),
            ],
        )

    # ---- 健康检查 ----

    def health_check(self) -> HealthReport:
        """检查数据源是否可用 (R3: 增强诊断 - 微信运行状态/版本/密钥验证)。"""
        details: dict[str, Any] = {}

        # 1. db_dir 检查
        if not self.db_dir:
            # 尝试自动发现, 把建议放进 details 供 UI 一键采用,
            # 但未配置本身仍是 ERROR (用户尚未确认数据源)
            from silo.datasources.wechat.discovery import suggest_db_dir

            suggested = suggest_db_dir()
            details["suggested_db_dir"] = str(suggested) if suggested else None
            if suggested:
                return HealthReport(
                    status=HealthStatus.ERROR,
                    message=f"未配置 db_dir, 发现可用目录: {suggested}",
                    details=details,
                )
            return HealthReport(status=HealthStatus.ERROR, message="未配置 db_dir")
        if not Path(self.db_dir).is_dir():
            return HealthReport(
                status=HealthStatus.ERROR,
                message=f"db_dir 不存在: {self.db_dir}",
            )
        details["db_dir"] = self.db_dir

        # 2. 微信安装/运行状态 (R3 新增)
        try:
            from silo.datasources.wechat.discovery import discover

            inst = discover()
            details["wechat_version"] = inst.version.value
            details["wechat_running"] = inst.is_running
            if not inst.found:
                details["wechat_note"] = "未发现微信安装 (手动配置 db_dir 仍可用)"
        except Exception:
            log.debug("微信发现失败 (非致命)", exc_info=True)

        # 3. passphrase 检查 + 验证 (R3 新增)
        if not self.passphrase_hex:
            return HealthReport(
                status=HealthStatus.WARNING,
                message="未配置 passphrase_hex, 需要先提取密钥 (用 wx_key 等工具)",
                details=details,
            )
        # R3: 验证密钥是否正确 (用 key_provider 的 verify_passphrase_against_dbs)
        # 修复 v3: 三重 bug
        #   1) glob 只扫顶层 -> 用 rglob (微信4.x db 在 contact/ message/ 子目录)
        #   2) collect_db_salts 传了 list -> 它期望单个 db_dir: str|Path
        #   3) verify_passphrase_against_dbs(key, db_dir) 第二参数是目录, 返回 tuple
        try:
            from silo.datasources.wechat.key_provider import (
                parse_passphrase,
                verify_passphrase_against_dbs,
            )

            key = parse_passphrase(self.passphrase_hex)
            db_files = [
                p
                for p in Path(self.db_dir).rglob("*.db")
                if not p.name.endswith(("-wal", "-shm", "-journal"))
            ]
            details["db_count"] = len(db_files)
            if db_files:
                result, _keys = verify_passphrase_against_dbs(key, self.db_dir)
                details["passphrase_valid"] = result.verified > 0
                details["passphrase_verified_count"] = result.verified
                details["passphrase_total"] = result.total
                if result.verified == 0:
                    return HealthReport(
                        status=HealthStatus.ERROR,
                        message="passphrase 验证失败 (密钥错误或 db 版本不匹配)",
                        details=details,
                    )
        except Exception as e:
            details["passphrase_verify_error"] = str(e)
            # 不阻断, 只记日志 (老版本 db 可能格式不同)

        # 4. 检查 Rust 后端
        try:
            backend_health = rust_bridge.backend_health()
            details.update(backend_health)
        except Exception as e:
            return HealthReport(
                status=HealthStatus.ERROR,
                message=f"后端检查异常: {e}",
            )
        if not backend_health.get("installed"):
            return HealthReport(
                status=HealthStatus.WARNING,
                message="Rust 解密后端未安装, 首次使用需下载",
                details=details,
            )
        return HealthReport(
            status=HealthStatus.OK,
            message="就绪",
            details=details,
        )

    # ---- 详细健康检查 (供重连向导用) ----

    def health_check_detailed(self) -> dict[str, Any]:
        """返回详细健康状态 (供重连向导 UI 用)。

        与 :meth:`health_check` 不同, 本方法:
        - 返回结构化字典, 含每一项检查的布尔结果与问题/建议列表
        - 不抛异常, 任何子检查失败都记入 ``issues``
        - 适合 UI 直接渲染 (✓/✗ 列表 + 修复建议)

        Returns:
            ::

                {
                    "healthy": bool,
                    "wechat_running": bool,
                    "db_accessible": bool,
                    "key_valid": bool,
                    "issues": list[str],         # ["wechat_not_running", ...]
                    "fix_suggestions": list[str] # ["启动微信", ...]
                }
        """
        issues: list[str] = []
        suggestions: list[str] = []

        # 1. 微信运行状态
        wechat_running = False
        try:
            wechat_running = bool(self._is_target_running())
        except Exception:
            log.debug("微信运行检测失败", exc_info=True)
        if not wechat_running:
            issues.append("wechat_not_running")
            suggestions.append("启动微信")

        # 2. db 可访问性 (目录存在 + 至少有一个 .db 文件)
        db_accessible = False
        try:
            if self.db_dir and Path(self.db_dir).is_dir():
                db_files = list(Path(self.db_dir).rglob("*.db"))
                db_accessible = len(db_files) > 0
        except Exception:
            log.debug("db 目录访问检查失败", exc_info=True)
        if not db_accessible:
            issues.append("db_locked")
            suggestions.append("关闭其他占用 db 的进程")

        # 3. 密钥有效性 (passphrase 非空 + 能验证至少一个 db)
        key_valid = False
        try:
            if self.passphrase_hex:
                from silo.datasources.wechat.key_provider import (
                    parse_passphrase,
                    verify_passphrase_against_dbs,
                )

                key = parse_passphrase(self.passphrase_hex)
                if db_accessible:
                    result, _keys = verify_passphrase_against_dbs(key, self.db_dir)
                    key_valid = result.verified > 0
                else:
                    # 无 db 可验证时, 仅检查格式合法
                    key_valid = len(key) == 32
        except Exception:
            log.debug("密钥验证失败", exc_info=True)
        if not key_valid:
            issues.append("key_invalid")
            suggestions.append("重新运行 silo setup")

        # 去重保序 (避免重复建议)
        seen: set[str] = set()
        unique_suggestions: list[str] = []
        for s in suggestions:
            if s not in seen:
                seen.add(s)
                unique_suggestions.append(s)

        healthy = wechat_running and db_accessible and key_valid
        return {
            "healthy": healthy,
            "wechat_running": wechat_running,
            "db_accessible": db_accessible,
            "key_valid": key_valid,
            "issues": issues,
            "fix_suggestions": unique_suggestions,
        }

    # ---- 增量读取 ----

    def _fetch_incremental_impl(
        self, cursor: int | None, lookback_seconds: int
    ) -> tuple[list[ChatWindow], int]:
        """实现增量读取 (由基类负责异常兜底)。"""
        import time

        now = int(time.time())
        end_ts = now

        # Bug 修复 (核心): 微信未运行时严禁从硬盘旧快照读数据。
        # 否则 Silo 会在微信没启动时把上次的历史消息当"新消息"灌进分析器,
        # 生成毫无意义的待办, 完全丧失产品价值。这里强制守门:
        # 微信没跑 → 直接返回空 + 发数据源离线事件, 不碰任何 db。
        if not self._is_target_running():
            log.warning("微信未运行, 跳过增量读取 (避免用历史 db 快照装作在工作)")
            self._publish_offline()
            return [], end_ts

        if cursor is None or cursor == 0:
            start_ts = now - lookback_seconds
        else:
            start_ts = max(cursor, now - lookback_seconds)

        # 1. 确保解密产物是最新的 (调用 Rust 后端)
        if self.passphrase_hex:
            try:
                result = rust_bridge.decrypt_databases(
                    db_dir=self.db_dir,
                    passphrase_hex=self.passphrase_hex,
                    output_dir=self.decrypted_dir,
                    incremental=True,
                )
                if not result.ok:
                    log.warning("增量解密失败: %s", result.error_summary)
            except rust_bridge.BackendError as e:
                log.warning("后端调用失败, 尝试用已有解密产物: %s", e)

        # 2. 解析消息
        windows = self._parse_messages(start_ts, end_ts)
        return windows, end_ts

    # ---- 进程守门 (Bug 修复) ----

    @staticmethod
    def _is_target_running() -> bool:
        """检查微信客户端是否在运行 (供增量读取守门)。

        复用 :mod:`companion` 的进程检测, 但本模块对它做软依赖
        (导入失败时 fail-safe 返回 False, 避免污染纯库调用)。
        """
        try:
            # 用 fast 版本 (psutil + 缓存, <1ms), 避免 tasklist 子进程开销
            from silo.platform.companion import is_wechat_running_fast

            return is_wechat_running_fast()
        except Exception:
            log.debug("微信进程检测失败, fail-safe 视为未运行", exc_info=True)
            return False

    def _publish_offline(self) -> None:
        """通知 UI: 微信离线, 当前展示的均为历史数据。"""
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(
                EventType.DATASOURCE_HEALTH_CHANGED,
                source_id="wechat",
                status="offline",
                message="微信未运行, 当前展示历史数据",
            )
        except Exception:
            log.debug("发布离线事件失败", exc_info=True)

    def _parse_messages(self, start_ts: int, end_ts: int) -> list[ChatWindow]:
        """从解密目录解析时间窗口内的消息。"""
        decrypted = Path(self.decrypted_dir)
        msg_dir = decrypted / "message"
        if not msg_dir.exists():
            log.warning("解密消息目录不存在: %s", msg_dir)
            return []

        # 加载联系人映射
        names = message_parser.load_names_from_contact_db(decrypted)
        self_username = message_parser.derive_self_username(self.db_dir, self.db_dir, names)
        log.info("加载 %d 个联系人; self=%s", len(names), self_username)

        # 会话过滤
        include_set = self.include_chats or None
        exclude_set = self.exclude_chats

        # 遍历 message_N.db
        msg_dbs = sorted(msg_dir.glob("message_*.db"))
        import re

        msg_dbs = [d for d in msg_dbs if re.fullmatch(r"message_\d+\.db", d.name)]
        if not msg_dbs:
            log.warning("未找到 message_N.db")
            return []

        windows: dict[str, ChatWindow] = {}

        for db_path in msg_dbs:
            try:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
            except sqlite3.Error as e:
                log.error("打开 %s 失败: %s", db_path.name, e)
                continue

            try:
                id2u = message_parser.load_name2id_cached(db_path)
                # 兜底: 把 Name2Id 的 username 也加入 names
                for u in id2u.values():
                    names.setdefault(u, u)

                # 预建 md5(wxid) -> (wxid, display, is_group) 反向索引
                hash_to_wxid = message_parser.build_hash_to_wxid(names)

                for table in message_parser.iter_msg_tables(conn):
                    table_hash = table[4:]  # 去 'Msg_'
                    info = hash_to_wxid.get(table_hash)
                    if not info:
                        continue
                    wxid, display, is_group = info

                    # 过滤
                    if include_set and wxid not in include_set and display not in include_set:
                        continue
                    if wxid in exclude_set or display in exclude_set:
                        continue
                    if is_group and not self.analyze_groups:
                        continue

                    try:
                        rows = conn.execute(
                            f"SELECT local_id, local_type, create_time, real_sender_id, "
                            f"message_content, WCDB_CT_message_content "
                            f"FROM [{table}] WHERE create_time>=? AND create_time<? "
                            f"ORDER BY create_time ASC",
                            (start_ts, end_ts),
                        ).fetchall()
                    except sqlite3.Error as e:
                        log.debug("查 %s.%s 失败: %s", db_path.name, table, e)
                        continue

                    if not rows:
                        continue

                    # display 兜底
                    if not display or display == wxid:
                        if is_group:
                            short = wxid.split("@")[0][-6:]
                            display = f"群_{short}"
                        else:
                            display = wxid
                        names[wxid] = display

                    win = windows.get(wxid)
                    if win is None:
                        win = ChatWindow(chat_id=wxid, chat_display=display, is_group=is_group)
                        windows[wxid] = win

                    for r in rows:
                        msg = message_parser.row_to_raw_message(
                            r,
                            db_path=str(db_path),
                            table=table,
                            chat_wxid=wxid,
                            chat_display=display,
                            is_group=is_group,
                            self_username=self_username,
                            names=names,
                            id2u=id2u,
                        )
                        win.messages.append(msg)
            finally:
                conn.close()

        log.info(
            "解析完成: %d 会话, %d 消息 (窗口 %d~%d)",
            len(windows),
            sum(w.msg_count for w in windows.values()),
            start_ts,
            end_ts,
        )
        return list(windows.values())

    # ---- 上下文读取 ----

    def _fetch_context_impl(
        self, chat_id: str, around_timestamp: int, count: int = 20
    ) -> list[RawMessage]:
        """读取某会话某时间点附近的原始消息。"""
        import re

        decrypted = Path(self.decrypted_dir)
        msg_dir = decrypted / "message"
        if not msg_dir.exists():
            return []

        names = message_parser.load_names_from_contact_db(decrypted)
        self_username = message_parser.derive_self_username(self.db_dir, self.db_dir, names)
        table_hash = hashlib.md5(chat_id.encode()).hexdigest()
        table_name = f"Msg_{table_hash}"

        half = count // 2
        start_ts = around_timestamp - half * 300  # 粗略: 每条间隔 5 分钟
        end_ts = around_timestamp + half * 300

        results: list[RawMessage] = []
        for db_path in sorted(msg_dir.glob("message_*.db")):
            if not re.fullmatch(r"message_\d+\.db", db_path.name):
                continue
            try:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
            except sqlite3.Error:
                continue
            try:
                id2u = message_parser.load_name2id_cached(db_path)
                for u in id2u.values():
                    names.setdefault(u, u)
                display = names.get(chat_id, chat_id)
                is_group = chat_id.endswith("@chatroom")

                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (table_name,),
                ).fetchone()
                if not exists:
                    continue

                rows = conn.execute(
                    f"SELECT local_id, local_type, create_time, real_sender_id, "
                    f"message_content, WCDB_CT_message_content "
                    f"FROM [{table_name}] WHERE create_time>=? AND create_time<? "
                    f"ORDER BY create_time ASC",
                    (start_ts, end_ts),
                ).fetchall()

                for r in rows:
                    results.append(
                        message_parser.row_to_raw_message(
                            r,
                            db_path=str(db_path),
                            table=table_name,
                            chat_wxid=chat_id,
                            chat_display=display,
                            is_group=is_group,
                            self_username=self_username,
                            names=names,
                            id2u=id2u,
                        )
                    )
            finally:
                conn.close()

        results.sort(key=lambda m: m.timestamp)
        return results[:count]

    # ---- 联系人 ----

    def _list_contacts_impl(self) -> Iterator[Contact]:
        """枚举联系人/群。"""
        names = message_parser.load_names_from_contact_db(self.decrypted_dir)
        for username, display in names.items():
            yield Contact(
                id=username,
                display=display,
                is_group=username.endswith("@chatroom"),
            )


__all__ = ["WeChatDataSource"]

# <<PATCH-BE-FAST-MARKER>>
