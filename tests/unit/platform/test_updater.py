"""``silo.platform.updater`` 单元测试 (R5 新增)。"""

from __future__ import annotations

import base64

import pytest

from silo.platform.updater import (
    MANIFEST_SIG_URL,
    MANIFEST_URL,
    UpdateCheckResult,
    UpdateInfo,
    _compare_versions,
    _parse_manifest,
    _release_download_url,
    _verify_signature,
)


@pytest.mark.unit
def test_compare_versions() -> None:
    """semver 比较。"""
    assert _compare_versions("1.0.0", "1.0.0") == 0
    assert _compare_versions("1.1.0", "1.0.0") == 1
    assert _compare_versions("1.0.0", "1.1.0") == -1
    assert _compare_versions("2.0.0", "1.9.9") == 1
    # 带 v 前缀
    assert _compare_versions("v1.2.3", "1.2.2") == 1
    # 预发布 (简化处理, 只比 major.minor.patch)
    assert _compare_versions("1.0.0a0", "1.0.0") == 0


@pytest.mark.unit
def test_parse_manifest() -> None:
    """latest.yml 解析。"""
    yaml_content = """
version: 1.2.3
releaseDate: 2026-06-15T00:00:00Z
path: Silo-Setup-1.2.3.exe
sha256: abc123
size: 12345678
notes: |
  Bug fixes and improvements
"""
    info = _parse_manifest(yaml_content)
    assert info is not None
    assert info.version == "1.2.3"
    assert info.sha256 == "abc123"
    assert info.size == 12345678
    assert "Bug fixes" in info.notes


@pytest.mark.unit
def test_parse_manifest_empty() -> None:
    """空/无 version 的 manifest 返回 None。"""
    assert _parse_manifest("") is None
    assert _parse_manifest("releaseDate: 2026") is None


@pytest.mark.unit
def test_manifest_urls_use_github_latest_release_redirect() -> None:
    """Updater must consume assets from the latest release, not a fake latest tag."""
    assert "/releases/latest/download/latest.yml" in MANIFEST_URL
    assert "/releases/latest/download/latest.sig" in MANIFEST_SIG_URL
    assert "/releases/download/latest/" not in MANIFEST_URL


@pytest.mark.unit
def test_release_download_url_uses_version_tag() -> None:
    """Manifest paths resolve to the real version tag asset URL."""
    info = UpdateInfo(
        version="4.0.0",
        released_at="",
        download_url="Silo-Setup-v4.0.0.exe",
        sha256="",
        size=0,
    )
    assert _release_download_url(info).endswith("/releases/download/v4.0.0/Silo-Setup-v4.0.0.exe")

    already_tagged = UpdateInfo(
        version="v4.0.0",
        released_at="",
        download_url="Silo-Setup-v4.0.0.exe",
        sha256="",
        size=0,
    )
    assert "/releases/download/v4.0.0/" in _release_download_url(already_tagged)


@pytest.mark.unit
def test_release_download_url_preserves_absolute_url() -> None:
    """Mirror or CDN URLs from the manifest are used unchanged."""
    url = "https://cdn.example.invalid/Silo-Setup-v4.0.0.exe"
    info = UpdateInfo(version="4.0.0", released_at="", download_url=url, sha256="", size=0)
    assert _release_download_url(info) == url


@pytest.mark.unit
def test_update_check_result_properties() -> None:
    """UpdateCheckResult.available 判断。"""
    # 无 latest
    r = UpdateCheckResult()
    assert r.available is False

    # latest 但不比当前新
    r = UpdateCheckResult(
        latest=UpdateInfo(version="1.0.0", released_at="", download_url="", sha256="", size=0),
        is_newer=False,
    )
    assert r.available is False

    # latest 且比当前新
    r = UpdateCheckResult(
        latest=UpdateInfo(version="2.0.0", released_at="", download_url="", sha256="", size=0),
        is_newer=True,
    )
    assert r.available is True


@pytest.mark.unit
def test_check_for_updates_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """网络不通时不抛, 返回带 error 的结果。"""
    from silo.platform import updater

    def _boom(*_args: object, **_kwargs: object) -> object:
        raise OSError("network down")

    monkeypatch.setattr(updater.urllib.request, "urlopen", _boom)

    result = updater.check_for_updates(current_version="99.99.99", timeout=1)
    # 应该返回 UpdateCheckResult (不抛), latest 为 None
    assert isinstance(result, UpdateCheckResult)
    assert result.latest is None
    assert result.error  # 有错误信息


# ---------------------------------------------------------------------------
# _verify_signature — Ed25519 验签 (P0-5)
#
# README 宣传的 Ed25519 签名校验在 v2 形同虚设 (默认宽松返回 True)。
# v3 改为 fail-closed: 公钥缺失 / 验签失败 / 签名缺失 → False。
# 此组测试锁定该安全契约, 防止回归到 "空头支票" 状态。
# ---------------------------------------------------------------------------


def _gen_ed25519_keypair_and_sig(message: bytes) -> tuple[str, str]:
    """生成临时 Ed25519 密钥对并对 ``message`` 签名。

    Returns:
        ``(pub_b64, sig_b64)`` — 公钥与签名的 base64 编码。
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    priv = Ed25519PrivateKey.generate()
    pub_bytes = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    sig_bytes = priv.sign(message)
    return base64.b64encode(pub_bytes).decode(), base64.b64encode(sig_bytes).decode()


@pytest.mark.unit
def test_verify_signature_valid() -> None:
    """有效 Ed25519 签名 → True (显式公钥)。"""
    manifest = b"version: 1.2.3\nsha256: abc123\n"
    pub_b64, sig_b64 = _gen_ed25519_keypair_and_sig(manifest)
    assert _verify_signature(manifest, sig_b64, pub_b64) is True


@pytest.mark.unit
def test_verify_signature_tampered_manifest() -> None:
    """manifest 被篡改 → False (verify 抛 InvalidSignature 被捕获)。"""
    original = b"version: 1.2.3\n"
    pub_b64, sig_b64 = _gen_ed25519_keypair_and_sig(original)
    tampered = b"version: 9.9.9\n"
    assert _verify_signature(tampered, sig_b64, pub_b64) is False


@pytest.mark.unit
def test_verify_signature_missing_both_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """公钥+签名都缺且无 ALLOW_UNSIGNED → False (fail-closed, 生产安全默认)。"""
    monkeypatch.delenv("SILO_UPDATE_ALLOW_UNSIGNED", raising=False)
    assert _verify_signature(b"manifest", "", None) is False


@pytest.mark.unit
def test_verify_signature_allow_unsigned_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """公钥缺失 + SILO_UPDATE_ALLOW_UNSIGNED=1 → True (仅开发显式放行)。"""
    monkeypatch.setenv("SILO_UPDATE_ALLOW_UNSIGNED", "1")
    assert _verify_signature(b"manifest", "", None) is True


@pytest.mark.unit
def test_verify_signature_missing_sig_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """有公钥但签名缺失 → False (fail-closed)。"""
    monkeypatch.delenv("SILO_UPDATE_ALLOW_UNSIGNED", raising=False)
    pub_b64, _sig_b64 = _gen_ed25519_keypair_and_sig(b"x")
    assert _verify_signature(b"manifest", "", pub_b64) is False


@pytest.mark.unit
def test_verify_signature_malformed_sig() -> None:
    """签名非合法 base64 → False (异常被捕获, 不外抛)。"""
    pub_b64, _sig_b64 = _gen_ed25519_keypair_and_sig(b"x")
    assert _verify_signature(b"manifest", "!!!not-base64!!!", pub_b64) is False


@pytest.mark.unit
def test_verify_signature_malformed_pubkey() -> None:
    """公钥非 32 字节 → False (from_public_bytes 抛 ValueError 被捕获)。"""
    bad_pub = base64.b64encode(b"too-short-not-32-bytes").decode()
    sig_b64 = base64.b64encode(b"x" * 64).decode()
    assert _verify_signature(b"manifest", sig_b64, bad_pub) is False


@pytest.mark.unit
def test_verify_signature_uses_default_key_when_none_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """public_key_b64=None 时回退到模块常量 DEFAULT_PUBLIC_KEY_B64。"""
    manifest = b"version: 1.2.3\n"
    pub_b64, sig_b64 = _gen_ed25519_keypair_and_sig(manifest)
    monkeypatch.setattr("silo.platform.updater.DEFAULT_PUBLIC_KEY_B64", pub_b64)
    assert _verify_signature(manifest, sig_b64, None) is True
