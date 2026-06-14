"""密钥安全存储 (R5 新增)。

v1 把 passphrase_hex / api_key 明文存在 config.toml 里, 任何能读该文件的
进程/用户都能拿到 master key, 与"隐私优先"承诺矛盾。

v2 用 OS 密钥链 (Win Credential Manager / macOS Keychain / Linux Secret Service),
通过 ``keyring`` 库统一访问。``keyring`` 不可用时降级到 config (带告警)。

存储的密钥:
    - 微信 master key (passphrase_hex): ``silo://wechat/<db_dir_hash>``
    - LLM api_key: ``silo://llm/<provider>``

config.toml 只存"引用" (是否在 keyring 里), 不存明文。
"""

from __future__ import annotations

import hashlib
import logging

log = logging.getLogger(__name__)

SERVICE_NAME = "silo-assistant"

# 尝试 import keyring
try:
    import keyring  # type: ignore[import-not-found]
    import keyring.errors  # type: ignore[import-not-found]

    _KEYRING_AVAILABLE = True
except ImportError:
    _KEYRING_AVAILABLE = False
    log.info("keyring 库未安装, 密钥将退回 config.toml 明文存储")


def is_available() -> bool:
    """是否可用 OS 密钥链。"""
    return _KEYRING_AVAILABLE


def _key_for_wechat(db_dir: str) -> str:
    """构造微信 master key 的存储 key (带 db_dir 哈希, 区分多账号)。"""
    h = hashlib.sha256(db_dir.encode("utf-8")).hexdigest()[:12]
    return f"wechat-{h}"


def _key_for_llm(provider: str) -> str:
    """构造 LLM api_key 的存储 key。"""
    return f"llm-{provider}"


def store_wechat_passphrase(db_dir: str, passphrase_hex: str) -> bool:
    """安全存储微信 master key。

    Returns:
        True 成功存到 keyring; False 降级到 config (调用方应回退)。
    """
    if not _KEYRING_AVAILABLE:
        return False
    try:
        keyring.set_password(SERVICE_NAME, _key_for_wechat(db_dir), passphrase_hex)
        log.info("微信密钥已存入 OS 密钥链")
        return True
    except Exception:
        log.exception("存入密钥链失败")
        return False


def load_wechat_passphrase(db_dir: str) -> str | None:
    """从 OS 密钥链读取微信 master key。不存在返回 None。"""
    if not _KEYRING_AVAILABLE:
        return None
    try:
        return keyring.get_password(SERVICE_NAME, _key_for_wechat(db_dir))
    except Exception:
        log.debug("读取微信密钥失败", exc_info=True)
        return None


def delete_wechat_passphrase(db_dir: str) -> bool:
    """删除微信 master key。"""
    if not _KEYRING_AVAILABLE:
        return False
    try:
        keyring.delete_password(SERVICE_NAME, _key_for_wechat(db_dir))
        return True
    except keyring.errors.PasswordDeleteError:
        return False
    except Exception:
        log.debug("删除微信密钥失败", exc_info=True)
        return False


def store_llm_api_key(provider: str, api_key: str) -> bool:
    """安全存储 LLM api_key。"""
    if not _KEYRING_AVAILABLE:
        return False
    try:
        keyring.set_password(SERVICE_NAME, _key_for_llm(provider), api_key)
        return True
    except Exception:
        log.exception("存入 LLM api_key 到密钥链失败")
        return False


def load_llm_api_key(provider: str) -> str | None:
    """从 OS 密钥链读取 LLM api_key。"""
    if not _KEYRING_AVAILABLE:
        return None
    try:
        return keyring.get_password(SERVICE_NAME, _key_for_llm(provider))
    except Exception:
        log.debug("读取 LLM api_key 失败", exc_info=True)
        return None


def delete_llm_api_key(provider: str) -> bool:
    """删除 LLM api_key。"""
    if not _KEYRING_AVAILABLE:
        return False
    try:
        keyring.delete_password(SERVICE_NAME, _key_for_llm(provider))
        return True
    except keyring.errors.PasswordDeleteError:
        return False
    except Exception:
        log.debug("删除 LLM api_key 失败", exc_info=True)
        return False


__all__ = [
    "SERVICE_NAME",
    "delete_llm_api_key",
    "delete_wechat_passphrase",
    "is_available",
    "load_llm_api_key",
    "load_wechat_passphrase",
    "store_llm_api_key",
    "store_wechat_passphrase",
]
