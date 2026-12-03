"""生成 Silo 应用图标 (R6 补齐)。

生成一个带 "S" 字母的盾牌图标, 多尺寸 (16/32/48/64/128/256),
保存为 installer/silo.ico (Inno Setup + PyInstaller 都需要)。

风格: 深蓝盾牌 + 白色 "S" 字母 + 右上角红色圆点 (呼应 tray badge)。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _get_font(size: int) -> ImageFont.FreeTypeFont:
    """获取字体 (Windows 优先 Segoe UI Bold, 兜口 Arial)。"""
    for name in ("segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f"C:/Windows/Fonts/{name}", size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_shield(draw: ImageDraw.ImageDraw, size: int) -> None:
    """绘制盾牌背景 (深蓝渐变感, 用纯色近似)。"""
    cx = size / 2
    # 盾牌顶宽, 底尖
    top = size * 0.1
    bottom = size * 0.9
    left = size * 0.15
    right = size * 0.85
    mid_y = size * 0.65
    points = [
        (cx, top),  # 顶
        (right, top + size * 0.12),
        (right, mid_y),
        (cx, bottom),  # 底尖
        (left, mid_y),
        (left, top + size * 0.12),
    ]
    # 主色: 深蓝
    draw.polygon(points, fill=(44, 95, 142))


def draw_s(draw: ImageDraw.ImageDraw, size: int) -> None:
    """绘制白色 "S" 字母居中。"""
    font = _get_font(int(size * 0.5))
    text = "S"
    # 计算 text 居中位置
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (size - tw) / 2 - bbox[0]
    y = (size - th) / 2 - bbox[1] - size * 0.05
    draw.text((x, y), text, fill=(255, 255, 255), font=font)


def draw_badge(draw: ImageDraw.ImageDraw, size: int) -> None:
    """右上角红色圆点 (呼应未读 badge)。"""
    r = size * 0.13
    cx = size * 0.78
    cy = size * 0.22
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(231, 76, 60))


def generate_icon(out_path: Path, sizes: list[int] | None = None) -> None:
    """生成多尺寸图标。"""
    sizes = sizes or [16, 32, 48, 64, 128, 256]
    images: list[Image.Image] = []
    for size in sizes:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw_shield(draw, size)
        draw_s(draw, size)
        if size >= 32:  # 小尺寸不画 badge (看不清)
            draw_badge(draw, size)
        images.append(img)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        out_path,
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=images[1:],
    )
    print(f"✓ 图标已生成: {out_path} ({len(sizes)} 个尺寸)")


if __name__ == "__main__":
    out = Path(__file__).parent.parent / "installer" / "silo.ico"
    generate_icon(out)
