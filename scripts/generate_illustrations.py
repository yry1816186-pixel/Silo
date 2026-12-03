"""生成 Silo 空状态双色调插图 (v4.0.0)。

替换原 56px emoji 空状态, 提供专业感的双色调 SVG 插图。
使用 ``currentColor`` + ``#C8C8C8`` (浅灰), 运行时按 palette 注入。

风格: 极简线条 + 半透明色块, 120x120 viewBox。
"""

from __future__ import annotations

from pathlib import Path

# 每个插图: (filename, svg_inner)
# 用 var(--accent) 占位主色, #C8C8C8 占位次要色 — 渲染时替换
_ILLUSTRATIONS: dict[str, str] = {
    "empty-todos": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <rect x="20" y="28" width="80" height="64" rx="8" stroke="__SUB__" stroke-width="2" stroke-dasharray="4 4"/>
      <circle cx="40" cy="50" r="6" stroke="__ACCENT__" stroke-width="2"/>
      <path d="M37 50l2 2 4-4" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
      <line x1="54" y1="50" x2="84" y2="50" stroke="__SUB__" stroke-width="2" stroke-linecap="round"/>
      <circle cx="40" cy="70" r="6" stroke="__SUB__" stroke-width="2"/>
      <line x1="54" y1="70" x2="78" y2="70" stroke="__SUB__" stroke-width="2" stroke-linecap="round"/>
      <circle cx="100" cy="28" r="10" fill="__ACCENT__" fill-opacity="0.15"/>
      <path d="M97 28l2.5 2.5L103 26" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",
    "empty-files": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <path d="M40 28h24l12 12v52a4 4 0 0 1-4 4H40a4 4 0 0 1-4-4V32a4 4 0 0 1 4-4z" stroke="__SUB__" stroke-width="2" stroke-linejoin="round"/>
      <path d="M64 28v12h12" stroke="__SUB__" stroke-width="2" stroke-linejoin="round"/>
      <rect x="46" y="54" width="28" height="22" rx="2" fill="__ACCENT__" fill-opacity="0.12" stroke="__ACCENT__" stroke-width="2"/>
      <line x1="52" y1="62" x2="68" y2="62" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round"/>
      <line x1="52" y1="68" x2="64" y2="68" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round"/>
    </svg>""",
    "empty-sessions": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <path d="M22 34h76a4 4 0 0 1 4 4v34a4 4 0 0 1-4 4H50l-14 12v-12H22a4 4 0 0 1-4-4V38a4 4 0 0 1 4-4z" stroke="__SUB__" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="40" cy="55" r="4" fill="__ACCENT__" fill-opacity="0.4"/>
      <circle cx="60" cy="55" r="4" fill="__ACCENT__" fill-opacity="0.6"/>
      <circle cx="80" cy="55" r="4" fill="__ACCENT__"/>
    </svg>""",
    "empty-search": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <circle cx="52" cy="52" r="26" stroke="__SUB__" stroke-width="2"/>
      <line x1="71" y1="71" x2="92" y2="92" stroke="__ACCENT__" stroke-width="3" stroke-linecap="round"/>
      <line x1="44" y1="52" x2="60" y2="52" stroke="__SUB__" stroke-width="2" stroke-linecap="round"/>
      <line x1="52" y1="44" x2="52" y2="60" stroke="__SUB__" stroke-width="2" stroke-linecap="round"/>
    </svg>""",
    "empty-error": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <path d="M60 24l34 60H26l34-60z" stroke="__ACCENT__" stroke-width="2" stroke-linejoin="round"/>
      <line x1="60" y1="50" x2="60" y2="68" stroke="__ACCENT__" stroke-width="3" stroke-linecap="round"/>
      <circle cx="60" cy="78" r="2.5" fill="__ACCENT__"/>
    </svg>""",
    "empty-general": """
    <svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120" fill="none">
      <rect x="30" y="30" width="60" height="60" rx="8" stroke="__SUB__" stroke-width="2" stroke-dasharray="5 5"/>
      <circle cx="60" cy="60" r="14" stroke="__ACCENT__" stroke-width="2"/>
      <line x1="60" y1="53" x2="60" y2="67" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round"/>
      <line x1="53" y1="60" x2="67" y2="60" stroke="__ACCENT__" stroke-width="2" stroke-linecap="round"/>
    </svg>""",
}


def main() -> None:
    out_dir = Path(__file__).parent.parent / "src" / "silo" / "ui" / "resources" / "illustrations"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, svg in _ILLUSTRATIONS.items():
        svg_clean = svg.strip()
        (out_dir / f"{name}.svg").write_text(svg_clean, encoding="utf-8")
    print(f"✓ 已生成 {len(_ILLUSTRATIONS)} 张插图到 {out_dir}")


if __name__ == "__main__":
    main()
