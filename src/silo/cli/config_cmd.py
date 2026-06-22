"""``silo config`` — 配置管理 (脚本/自动化友好)。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from silo.ui.i18n import tr


def cmd_config(args: argparse.Namespace) -> int:
    """``silo config <get|set|list|path>`` — 配置管理。"""
    sub = getattr(args, "config_cmd", None)
    if sub is None:
        print(tr("用法: silo config {get|set|list|path}"), file=sys.stderr)
        return 1

    from silo.platform.paths import config_path

    if sub == "path":
        print(str(config_path()))
        return 0

    from silo.core.config import iter_flat, load_settings

    if sub == "list":
        settings = load_settings()
        for k, v in iter_flat(settings):
            print(tr("{k} = {v}").format(k=k, v=v))
        return 0

    if sub == "get":
        key = getattr(args, "key", None)
        if not key:
            print(tr("✗ 缺少 key"), file=sys.stderr)
            return 1
        settings = load_settings()
        for k, v in iter_flat(settings):
            if k == key:
                print(v)
                return 0
        print(tr("✗ 未找到配置项: {key}").format(key=key), file=sys.stderr)
        return 1

    if sub == "set":
        key = getattr(args, "key", None)
        value = getattr(args, "value", None)
        if not key or value is None:
            print(tr("✗ 用法: silo config set <key> <value>"), file=sys.stderr)
            return 1
        from silo.core.config import SiloSettings, save_settings

        settings = load_settings()
        obj: dict[str, Any] = settings.model_dump()
        parts = key.split(".")
        cur: object = obj
        for p in parts[:-1]:
            if not isinstance(cur, dict) or p not in cur:
                print(tr("✗ 无效路径: {key}").format(key=key), file=sys.stderr)
                return 1
            cur = cur[p]
        if not isinstance(cur, dict) or parts[-1] not in cur:
            print(tr("✗ 无效路径: {key}").format(key=key), file=sys.stderr)
            return 1
        # 类型自动转换
        old = cur[parts[-1]]
        new: object
        try:
            if isinstance(old, bool):
                new = value.lower() in {"1", "true", "yes", "on"}
            elif isinstance(old, int):
                new = int(value)
            elif isinstance(old, float):
                new = float(value)
            else:
                new = value
        except ValueError:
            new = value
        cur[parts[-1]] = new
        try:
            new_settings = SiloSettings(**obj)
        except Exception as e:
            print(tr("✗ 配置校验失败: {error}").format(error=e), file=sys.stderr)
            return 1
        save_settings(new_settings)
        print(tr("✓ {key} = {value}").format(key=key, value=new))
        return 0

    print(tr("未知子命令: {sub}").format(sub=sub), file=sys.stderr)
    return 1
