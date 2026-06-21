"""手动导入数据源 (JSON/CSV 文件)。

提供"无解密风险"的备用路径: 用户可手动导出聊天记录为 JSON/CSV,
通过此后端导入。适用于:
- 不愿/不能使用自动化数据源的用户
- 测试与演示
- 数据迁移场景

支持的文件格式:

JSON (每行一个消息对象, NDJSON)::

    {"timestamp": 1700000000, "chat_id": "wxid_xxx", "chat_display": "张三",
     "is_group": false, "sender_id": "u1", "sender_display": "李四",
     "msg_type": "text", "text": "明天交报告"}

CSV (标准 CSV, 列名同上字段)::

    timestamp,chat_id,chat_display,is_group,sender_id,sender_display,msg_type,text
    1700000000,wxid_xxx,张三,false,u1,李四,text,明天交报告
"""

from __future__ import annotations

import csv
import json
import logging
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
    MessageType,
    RawMessage,
)

log = logging.getLogger(__name__)

# G4: 支持的文件扩展名 (新增 .txt —— 微信/QQ 导出的纯文本聊天记录)
SUPPORTED_EXTS = {".json", ".jsonl", ".ndjson", ".csv", ".txt"}


def _read_text_robust(path: Path) -> str:
    """G4: 健壮读取文本 (UTF-8 → GBK → GB18030 回退)。

    Windows 下微信/QQ 导出的中文聊天记录常是 GBK/GB18030,
    原代码硬编码 UTF-8 会抛 UnicodeDecodeError 被静默吃掉。
    """
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    # 全部失败: 用 utf-8 + replace 兜底 (至少不崩)
    return raw.decode("utf-8", errors="replace")


class ManualDataSource(AbstractDataSource):
    """手动物理导入数据源 (JSON/CSV)。

    配置字段:
        - ``import_dir``: 导入文件所在目录 (扫描所有 .json/.csv)
        - ``import_file``: 单个导入文件 (与 import_dir 二选一)
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.import_file: str = str(config.get("import_file", ""))
        # R3: mtime 缓存, 避免每次刷新都全文重解析
        # key = 文件路径, value = (mtime, 解析后的 messages 列表)
        self._file_cache: dict[str, tuple[float, list[RawMessage]]] = {}
        self.import_dir: str = str(config.get("import_dir", ""))

    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(
            id="manual",
            name="手动导入 (JSON/CSV)",
            description="从 JSON/CSV 文件手动物理导入消息 (无解密风险)",
            icon="📁",
            version="1.0",
            requires_target_running=False,
            config_fields=[
                FieldSpec(
                    name="import_dir",
                    label="导入目录",
                    type="path",
                    required=False,
                    help="扫描此目录下所有 .json/.csv 文件",
                ),
                FieldSpec(
                    name="import_file",
                    label="或单个文件",
                    type="path",
                    required=False,
                    help="指定单个 JSON/CSV 文件",
                ),
            ],
        )

    def health_check(self) -> HealthReport:
        """检查导入文件是否存在。"""
        files = self._collect_files()
        if not files:
            return HealthReport(
                status=HealthStatus.WARNING,
                message="未找到任何可导入的 JSON/CSV 文件",
            )
        return HealthReport(
            status=HealthStatus.OK,
            message=f"找到 {len(files)} 个文件",
            details={"files": [str(f) for f in files]},
        )

    def _collect_files(self) -> list[Path]:
        """收集所有要导入的文件。"""
        files: list[Path] = []
        if self.import_file:
            p = Path(self.import_file)
            if p.exists():
                files.append(p)
        if self.import_dir:
            d = Path(self.import_dir)
            if d.is_dir():
                for ext in SUPPORTED_EXTS:
                    files.extend(d.glob(f"*{ext}"))
        # 去重
        seen: set[Path] = set()
        unique: list[Path] = []
        for f in files:
            rp = f.resolve()
            if rp not in seen:
                seen.add(rp)
                unique.append(f)
        return unique

    def _fetch_incremental_impl(
        self, cursor: int | None, lookback_seconds: int
    ) -> tuple[list[ChatWindow], int]:
        """读取所有消息, 按时间窗口过滤。"""
        import time

        now = int(time.time())
        end_ts = now
        start_ts = (
            now - lookback_seconds
            if cursor is None or cursor == 0
            else max(cursor, now - lookback_seconds)
        )

        all_msgs = self._read_all_messages()
        # 时间窗口过滤
        filtered = [m for m in all_msgs if start_ts <= m.timestamp < end_ts]

        # 按 chat_id 聚合
        windows: dict[str, ChatWindow] = {}
        for m in filtered:
            win = windows.get(m.chat_id)
            if win is None:
                win = ChatWindow(
                    chat_id=m.chat_id,
                    chat_display=m.chat_display,
                    is_group=m.is_group,
                )
                windows[m.chat_id] = win
            win.messages.append(m)

        # 排序每个窗口的消息
        for win in windows.values():
            win.messages.sort(key=lambda m: m.timestamp)

        return list(windows.values()), end_ts

    def _read_all_messages(self) -> list[RawMessage]:
        """读取所有文件的所有消息 (R3: 带 mtime 缓存)。

        v1 每次刷新都全文重解析, 50MB JSON 在每个 tick 都重读;
        v2 缓存 (path, mtime) → messages, 仅文件变更时重新解析。
        同时清理已被删除文件的陈旧缓存。
        """
        msgs: list[RawMessage] = []
        seen_keys: set[str] = set()
        for f in self._collect_files():
            cache_key = str(f)
            seen_keys.add(cache_key)
            try:
                mtime = f.stat().st_mtime
                cached = self._file_cache.get(cache_key)
                if cached and cached[0] == mtime:
                    msgs.extend(cached[1])
                else:
                    parsed = self._read_file(f)
                    self._file_cache[cache_key] = (mtime, parsed)
                    msgs.extend(parsed)
            except OSError as e:
                log.warning("读取 %s 失败: %s", f, e)
                # 文件不存在/不可读, 清缓存
                self._file_cache.pop(cache_key, None)
            except Exception as e:
                log.warning("解析 %s 失败: %s", f, e)
        # 清理已被删除文件的陈旧缓存 (避免内存泄漏)
        stale = set(self._file_cache) - seen_keys
        for key in stale:
            self._file_cache.pop(key, None)
        return msgs

    def _read_file(self, path: Path) -> list[RawMessage]:
        """读取单个文件 (按扩展名分发)。"""
        ext = path.suffix.lower()
        if ext in {".json", ".jsonl", ".ndjson"}:
            return self._read_jsonl(path)
        if ext == ".csv":
            return self._read_csv(path)
        if ext == ".txt":  # G4: 支持纯文本聊天记录
            return self._read_txt(path)
        log.warning("不支持的文件类型: %s", path)
        return []

    def _read_jsonl(self, path: Path) -> list[RawMessage]:
        """读取 NDJSON 文件 (每行一个 JSON 对象)。

        也支持单个 JSON 数组。
        """
        msgs: list[RawMessage] = []
        content = _read_text_robust(path)  # G4: 多编码回退

        # 尝试作为 JSON 数组解析
        try:
            data = json.loads(content)
            if isinstance(data, list):
                for item in data:
                    m = self._dict_to_message(item)
                    if m:
                        msgs.append(m)
                return msgs
        except json.JSONDecodeError:
            pass  # 不是单个 JSON, 按 NDJSON 处理

        # NDJSON
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            m = self._dict_to_message(item)
            if m:
                msgs.append(m)
        return msgs

    def _read_csv(self, path: Path) -> list[RawMessage]:
        """读取 CSV 文件 (G4: 多编码回退)。"""
        import io

        msgs: list[RawMessage] = []
        content = _read_text_robust(path)
        with io.StringIO(content, newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                m = self._dict_to_message(row)
                if m:
                    msgs.append(m)
        return msgs

    def _read_txt(self, path: Path) -> list[RawMessage]:
        """G4: 读取纯文本聊天记录 (微信/QQ 导出的 .txt)。

        支持常见格式:
        - "2026-01-01 12:00:00 张三\\n内容"
        - "2026-01-01 12:00 张三:内容"
        要求行首有 "日期 时间" 才视为消息头 (避免误判正文行)。
        无法解析的行作为单个无发送者消息。
        """
        import re

        msgs: list[RawMessage] = []
        content = _read_text_robust(path)
        # 严格的消息头: 必须有 "日期 时间 发送者" (日期/时间至少有一个)
        header_re = re.compile(
            r"^(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2})?\s*"
            r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s*"
            r"(?P<sender>.+?)$"
        )

        lines = content.splitlines()
        i = 0
        default_sender = "unknown"
        ts = int(path.stat().st_mtime)
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue
            m = header_re.match(line)
            if m and m.group("sender"):
                sender = m.group("sender").strip().rstrip(":：")
                # 收集后续非空行作为正文, 直到下一个消息头
                body_lines: list[str] = []
                j = i + 1
                while j < len(lines):
                    nxt = lines[j].strip()
                    if nxt and header_re.match(nxt):
                        break  # 遇到下一个消息头, 停止
                    if nxt:
                        body_lines.append(nxt)
                    j += 1
                body = "\n".join(body_lines)
                if body:
                    msgs.append(
                        RawMessage(
                            source_id=f"txt:{path.name}:{i}",
                            fingerprint=f"txt:{path.name}:{i}",
                            timestamp=ts,
                            chat_id=path.name,
                            chat_display=path.stem,
                            sender_display=sender,
                            text=body,
                            raw_content=body,
                            msg_type=MessageType.TEXT,
                        )
                    )
                i = j
            else:
                # 无法解析的行: 作为无发送者消息
                msgs.append(
                    RawMessage(
                        source_id=f"txt:{path.name}:raw:{i}",
                        fingerprint=f"txt:{path.name}:raw:{i}",
                        timestamp=ts,
                        chat_id=path.name,
                        chat_display=path.stem,
                        sender_display=default_sender,
                        text=line,
                        raw_content=line,
                        msg_type=MessageType.TEXT,
                    )
                )
                i += 1
        log.info("从 %s 解析出 %d 条文本消息", path.name, len(msgs))
        return msgs

    def _dict_to_message(self, d: dict[str, Any]) -> RawMessage | None:
        """字典转 :class:`RawMessage`。"""
        try:
            import hashlib

            ts = int(d.get("timestamp", 0))
            chat_id = str(d.get("chat_id", ""))
            sender_id = str(d.get("sender_id", ""))
            text = str(d.get("text", ""))

            # msg_type 容错
            mt = d.get("msg_type", "text")
            try:
                msg_type = MessageType(str(mt))
            except ValueError:
                msg_type = MessageType.TEXT

            return RawMessage(
                source_id=f"manual:{d.get('source_id', text[:20])}",
                fingerprint=hashlib.sha1(f"{chat_id}|{ts}|{sender_id}|{text}".encode()).hexdigest(),
                timestamp=ts,
                chat_id=chat_id,
                chat_display=str(d.get("chat_display", chat_id)),
                is_group=bool(d.get("is_group", False)),
                sender_id=sender_id,
                sender_display=str(d.get("sender_display", sender_id)),
                msg_type=msg_type,
                text=text,
                raw_content=text,
                file_name=str(d.get("file_name", "")),
                file_size=int(d.get("file_size", 0)),
            )
        except (ValueError, TypeError) as e:
            log.debug("跳过无效消息: %s (err=%s)", d, e)
            return None

    def _list_contacts_impl(self) -> Iterator[Contact]:
        """枚举联系人 (从消息中提取)。"""
        seen: dict[str, Contact] = {}
        for m in self._read_all_messages():
            if m.chat_id not in seen:
                seen[m.chat_id] = Contact(
                    id=m.chat_id,
                    display=m.chat_display,
                    is_group=m.is_group,
                )
        yield from seen.values()

    def _fetch_context_impl(
        self, chat_id: str, around_timestamp: int, count: int = 20
    ) -> list[RawMessage]:
        """读取某会话某时间点附近的原始消息。

        Bug 3 修复: 原实现继承默认的 ``return []``, 导致手动导入的待办
        "查看原文"永远显示"无法加载"。现在从已导入的消息里按 chat_id +
        时间窗口过滤, 让手动导入的数据源也能查看原文。
        """
        if not chat_id or around_timestamp <= 0:
            return []

        # 时间窗口: count 条 ≈ 每条间隔 5 分钟 (与 wechat backend 一致的粗略估计)
        half = max(1, count // 2)
        start_ts = around_timestamp - half * 300
        end_ts = around_timestamp + half * 300

        results: list[RawMessage] = []
        for m in self._read_all_messages():
            if m.chat_id != chat_id:
                continue
            if start_ts <= m.timestamp <= end_ts:
                results.append(m)

        results.sort(key=lambda x: x.timestamp)
        return results[:count]


__all__ = ["SUPPORTED_EXTS", "ManualDataSource"]
