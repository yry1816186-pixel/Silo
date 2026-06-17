"""LLM 模型推荐表 + 本地模型检测 helper。

提供:
- ``MODEL_CATALOG``: 按 provider 分类的推荐模型 (含中文名/参数量/内存需求/特点)
- ``list_ollama_models()``: 检测本地 Ollama 已安装的模型列表
- ``detect_device_tier()``: 检测设备内存, 返回 "low"/"mid"/"high" 分级
- ``recommend_models()``: 根据设备分级 + provider 推荐合适模型
- ``format_ollama_pull_cmd()``: 生成 ollama pull 命令

消除项目中 4 处重复的 /api/tags 调用。
"""

from __future__ import annotations

import json
import logging
import urllib.request
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """单个模型的推荐信息。"""

    id: str  # 模型 ID (如 "qwen2.5:7b-instruct-q4_K_M")
    name: str  # 中文名 (如 "Qwen2.5 7B")
    params: str  # 参数量 (如 "7B")
    ram_gb: int  # 最低系统内存需求 (GB)
    desc: str  # 特点简述
    recommended_for: str = ""  # 适用场景 (如 "日常待办/Agent 搜索")
    vram_gb: int = 0  # GPU 全卸载所需显存 GB (0=可纯 CPU 跑)


# ---------------------------------------------------------------------------
# 模型推荐目录
# ---------------------------------------------------------------------------

# Ollama 本地模型 (按性能从小到大)
OLLAMA_MODELS: list[ModelInfo] = [
    ModelInfo(
        id="qwen2.5:3b-instruct",
        name="Qwen2.5 3B",
        params="3B",
        ram_gb=4,
        desc="最轻量, 低配设备可用, 速度最快",
        recommended_for="4GB 内存设备 / 快速响应",
        vram_gb=2,
    ),
    ModelInfo(
        id="qwen2.5:7b-instruct-q4_K_M",
        name="Qwen2.5 7B (推荐)",
        params="7B",
        ram_gb=8,
        desc="性价比最优, 中文理解强, 待办提取+Agent 搜索都够用",
        recommended_for="8GB+ 内存 / 日常使用 (推荐)",
        vram_gb=5,
    ),
    ModelInfo(
        id="qwen2.5:14b-instruct-q4_K_M",
        name="Qwen2.5 14B",
        params="14B",
        ram_gb=16,
        desc="更强理解力, Agent 多轮搜索更准确",
        recommended_for="16GB+ 内存 / 追求质量",
        vram_gb=10,
    ),
    ModelInfo(
        id="qwen3:8b",
        name="Qwen3 8B",
        params="8B",
        ram_gb=10,
        desc="新一代, 原生支持 tool-use (Agent 功能更强)",
        recommended_for="10GB+ 内存 / Agent 最佳搭档",
        vram_gb=6,
    ),
    ModelInfo(
        id="deepseek-r1:8b",
        name="DeepSeek-R1 8B",
        params="8B",
        ram_gb=10,
        desc="推理能力强, 适合复杂分析",
        recommended_for="10GB+ 内存 / 复杂推理",
        vram_gb=6,
    ),
    ModelInfo(
        id="llama3.2:3b-instruct",
        name="Llama 3.2 3B",
        params="3B",
        ram_gb=4,
        desc="Meta 轻量模型, 英文强",
        recommended_for="4GB 内存 / 英文环境",
        vram_gb=2,
    ),
]

# 云端 provider 推荐模型
CLOUD_MODELS: dict[str, list[ModelInfo]] = {
    "deepseek": [
        ModelInfo("deepseek-chat", "DeepSeek V3", "-", 0, "性价比最高, 中文优秀", "日常使用"),
        ModelInfo("deepseek-reasoner", "DeepSeek R1", "-", 0, "强推理, 复杂分析", "复杂推理"),
    ],
    "qwen": [
        ModelInfo("qwen-plus", "通义千问 Plus", "-", 0, "阿里 DashScope, 中文优秀", "日常使用"),
        ModelInfo("qwen-turbo", "通义千问 Turbo", "-", 0, "更快更便宜", "快速响应"),
        ModelInfo("qwen-max", "通义千问 Max", "-", 0, "最强, 贵", "追求质量"),
    ],
    "glm": [
        ModelInfo("glm-4-flash", "智谱 GLM-4 Flash", "-", 0, "免费额度, 入门", "入门免费"),
        ModelInfo("glm-4-plus", "智谱 GLM-4 Plus", "-", 0, "能力全面", "日常使用"),
        ModelInfo("glm-4-air", "智谱 GLM-4 Air", "-", 0, "轻量快速", "快速响应"),
    ],
    "moonshot": [
        ModelInfo("moonshot-v1-8k", "Kimi 8K", "-", 0, "长上下文 8K", "日常使用"),
        ModelInfo("moonshot-v1-32k", "Kimi 32K", "-", 0, "超长上下文 32K", "长文档分析"),
        ModelInfo("moonshot-v1-128k", "Kimi 128K", "-", 0, "极致长上下文 128K", "超长文档"),
    ],
    "openai": [
        ModelInfo("gpt-4o-mini", "GPT-4o mini", "-", 0, "OpenAI 性价比", "日常使用"),
        ModelInfo("gpt-4o", "GPT-4o", "-", 0, "OpenAI 旗舰", "追求质量"),
    ],
}


def get_models_for_provider(provider: str) -> list[ModelInfo]:
    """获取某个 provider 的推荐模型列表。

    Args:
        provider: provider 名称 (ollama/deepseek/qwen/glm/moonshot/openai)

    Returns:
        推荐模型列表。
    """
    if provider == "ollama":
        return list(OLLAMA_MODELS)
    return list(CLOUD_MODELS.get(provider, []))


# ---------------------------------------------------------------------------
# 设备检测
# ---------------------------------------------------------------------------


def detect_device_tier() -> str:
    """检测设备内存分级, 用于推荐合适的本地模型。

    Returns:
        "low" (<8GB), "mid" (8-15GB), "high" (>=16GB)
    """
    try:
        import psutil

        total = psutil.virtual_memory().total / (1024**3)
    except ImportError:
        # psutil 不可用时, 用 os 近似 (Windows)
        try:
            import sys

            if sys.platform == "win32":
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(stat)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
                total = stat.ullTotalPhys / (1024**3)
            else:
                return "mid"  # 未知平台默认中等
        except Exception:
            return "mid"

    if total < 8:
        return "low"
    if total < 16:
        return "mid"
    return "high"


def get_device_ram_gb() -> int:
    """获取设备总内存 (GB), 取整。"""
    try:
        import psutil

        return int(psutil.virtual_memory().total / (1024**3))
    except ImportError:
        try:
            import ctypes
            import sys

            if sys.platform != "win32":
                return 0

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return int(stat.ullTotalPhys / (1024**3))
        except Exception:
            return 0


def recommend_models(provider: str) -> list[ModelInfo]:
    """根据设备分级 (RAM + VRAM) + provider 推荐合适模型。

    本地 Ollama 模型:
    - 有 NVIDIA/AMD 独显时优先按 VRAM 过滤 (GPU 全卸载更快), 取能放进显存的最大模型;
    - 无独显或检测失败时降级到按系统 RAM 过滤。
    - 返回列表按"质量从高到低"排序 (最优在前), 供 UI 默认选第一个。
    云端 provider 返回全部。
    """
    if provider != "ollama":
        return get_models_for_provider(provider)

    vram = get_device_vram_gb()
    get_device_ram_gb()
    tier = detect_device_tier()
    max_ram = {"low": 6, "mid": 16, "high": 999}[tier]

    if vram >= 2:
        # 有可用独显: 优先 GPU 全卸载 (VRAM 装得下的), 不足的退到 RAM 判断
        gpu_ok = [m for m in OLLAMA_MODELS if m.vram_gb <= vram]
        cpu_ok = [m for m in OLLAMA_MODELS if m.ram_gb <= max_ram and m not in gpu_ok]
        # GPU 能跑的按质量降序 (大模型优先), CPU 兜底的也降序, GPU 在前
        gpu_sorted = sorted(gpu_ok, key=lambda m: (-m.vram_gb, -m.ram_gb))
        cpu_sorted = sorted(cpu_ok, key=lambda m: -m.ram_gb)
        result = gpu_sorted + cpu_sorted
    else:
        # 无独显: 纯按 RAM
        result = sorted(
            [m for m in OLLAMA_MODELS if m.ram_gb <= max_ram], key=lambda m: -m.ram_gb
        )
    return result


def get_device_vram_gb() -> int:
    """获取主 GPU 的显存 (GB), 取整; 无独显或检测失败返回 0。

    无新依赖 (纯 stdlib subprocess)。检测顺序 (任一成功即返回):
    1. ``nvidia-smi`` (全平台, NVIDIA 显卡秒级返回, 精确不溢出)
    2. Windows: PowerShell ``Get-WmiObject Win32_VideoController`` (fallback, CIM 较慢)
    3. macOS: ``ioreg -l`` (Apple Silicon / AMD)
    """
    # 1. nvidia-smi (全平台最快最准, 4GB+ 显卡不溢出)
    v = _vram_nvidia_smi()
    if v > 0:
        return v
    # 2. 平台 fallback
    import sys

    try:
        if sys.platform == "win32":
            return _vram_windows()
        if sys.platform == "darwin":  # type: ignore[unreachable]
            return _vram_macos()
        return 0  # Linux 非 NVIDIA 已被 nvidia-smi 覆盖
    except Exception:
        log.debug("VRAM fallback 检测失败, 返回 0 (降级到纯 RAM 推荐)", exc_info=True)
        return 0


def _vram_nvidia_smi() -> int:
    """nvidia-smi 查总显存 (全平台, NVIDIA 显卡)。无 NVIDIA 返回 0。

    比 PowerShell CIM 快 10 倍 (<1s vs 8s+), 且不溢出 (CIM 的 AdapterRAM 是 uint32)。
    """
    import shutil
    import subprocess

    exe = shutil.which("nvidia-smi")
    if exe is None:
        # Windows 常在 System32
        for cand in ("C:\\Windows\\System32\\nvidia-smi.exe", "/usr/bin/nvidia-smi"):
            from pathlib import Path

            if Path(cand).exists():
                exe = cand
                break
    if exe is None:
        return 0
    try:
        out = subprocess.check_output(
            [exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            timeout=5,
            text=True,
            errors="replace",
        )
    except (subprocess.SubprocessError, OSError):
        return 0
    max_mib = 0
    for raw_line in out.strip().splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            mib = int(stripped)
        except ValueError:
            continue
        max_mib = max(max_mib, mib)
    return max(1, max_mib // 1024) if max_mib > 0 else 0


def _vram_windows() -> int:
    """Windows: PowerShell 查显卡显存 (取最大的一张, 即主 GPU)。"""
    import subprocess

    # -Properties 取 AdapterRAM (字节); 多张卡各一行
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-CimInstance Win32_VideoController | "
        "ForEach-Object { $_.AdapterRAM } | "
        "ForEach-Object { [math]::Max(0, $_) }",
    ]
    try:
        out = subprocess.check_output(cmd, timeout=8, text=True, errors="replace")
    except (subprocess.SubprocessError, OSError):
        return 0

    max_bytes = 0
    for raw_line in out.strip().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            val = int(line)
        except ValueError:
            continue
        max_bytes = max(max_bytes, val)
    if max_bytes <= 0:
        return 0
    # Win32_VideoController.AdapterRAM 是 uint32, >4GB 显卡会回绕溢出
    # (如 8GB 卡报 4GB, 6GB 卡报 2GB)。已知问题, 没有纯 stdlib 的完美解法;
    # 这里取报告值, 配合 ram 兜底: 若 vram=0 或偏小, recommend 会自动降级。
    return max(1, int(max_bytes / (1024**3)))


def _vram_macos() -> int:
    """macOS: ioreg 查 VRAM (Apple Silicon 共享内存也走这里)。"""
    import subprocess

    try:
        out = subprocess.check_output(
            ["ioreg", "-r", "-c", "IOPCIDevice", "-d", "2"],
            timeout=8,
            text=True,
            errors="replace",
        )
    except (subprocess.SubprocessError, OSError):
        return 0
    # 找 "VRAM,total" = <number> 或 "ATY,Vram" 等
    import re

    for line in out.splitlines():
        m = re.search(r'"VRAM(?:,total)?"\s*=\s*(\d+)', line)
        if m:
            return max(1, int(m.group(1)) // (1024**3))
    return 0


def _vram_linux() -> int:
    """Linux: nvidia-smi 查总显存 (仅 NVIDIA)。"""
    import subprocess

    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            timeout=8,
            text=True,
            errors="replace",
        )
    except (subprocess.SubprocessError, OSError):
        return 0
    # 输出每行一个 GPU 的显存 MiB
    max_mib = 0
    for raw_line in out.strip().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            mib = int(line)
        except ValueError:
            continue
        max_mib = max(max_mib, mib)
    return max(1, max_mib // 1024) if max_mib > 0 else 0


def pick_best_ollama_model(host: str = "http://localhost:11434") -> ModelInfo | None:
    """综合硬件 (VRAM/RAM) 推荐最优 Ollama 模型。

    若已装模型中有满足硬件要求的最优档, 返回它 (避免无谓重下);
    否则返回 recommend_models 的第一名。

    Args:
        host: Ollama 服务地址 (查已装列表用)。

    Returns:
        最优 ModelInfo, 或 None (模型目录空)。
    """
    recommended = recommend_models("ollama")
    if not recommended:
        return None
    installed = list_ollama_models(host, timeout=2.0)
    installed_set = set(installed)
    # 已装且在推荐里 → 优先用已装的 (质量最高的那个)
    for m in recommended:
        if m.id in installed_set:
            return m
    # 没装任何推荐的 → 返回最优推荐 (需要下载)
    return recommended[0]


# ---------------------------------------------------------------------------
# Ollama 本地模型检测
# ---------------------------------------------------------------------------


def list_ollama_models(host: str = "http://localhost:11434", timeout: float = 3.0) -> list[str]:
    """检测本地 Ollama 已安装的模型列表。

    消除项目中 cli_handlers / app.py / doctor 等 4 处重复代码。

    Args:
        host: Ollama 服务地址。
        timeout: 超时秒数。

    Returns:
        已安装的模型名列表 (如 ["qwen2.5:7b-instruct-q4_K_M"]), 空列表 = 不可达/无模型。
    """
    base = host.rstrip("/")
    try:
        req = urllib.request.Request(f"{base}/api/tags", headers={"User-Agent": "silo-models"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return []
            data = json.loads(resp.read().decode("utf-8"))
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


def is_ollama_running(host: str = "http://localhost:11434") -> bool:
    """检测 Ollama 服务是否在运行。"""
    return len(list_ollama_models(host, timeout=2.0)) >= 0 and _ping(host)


def _ping(host: str) -> bool:
    try:
        req = urllib.request.Request(f"{host.rstrip('/')}/api/tags")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return bool(resp.status == 200)
    except Exception:
        return False


def format_ollama_pull_cmd(model_id: str) -> str:
    """生成 ollama pull 命令文本。"""
    return f"ollama pull {model_id}"


__all__ = [
    "CLOUD_MODELS",
    "OLLAMA_MODELS",
    "ModelInfo",
    "detect_device_tier",
    "format_ollama_pull_cmd",
    "get_device_ram_gb",
    "get_device_vram_gb",
    "get_models_for_provider",
    "is_ollama_running",
    "list_ollama_models",
    "pick_best_ollama_model",
    "recommend_models",
]
