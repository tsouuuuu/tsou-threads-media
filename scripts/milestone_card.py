"""Draw a TSOU milestone card: python3 milestone_card.py <count> <out.png> [goal]"""
import sys
from PIL import Image, ImageDraw, ImageFont

BG, RED, GREEN, LINE = (243, 244, 234), (152, 67, 49), (33, 63, 53), (166, 180, 165)
SERIF_B = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"
SANS = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
SANS_M = "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc"
TC = 3  # Traditional Chinese face inside the Noto CJK .ttc files


def font(path, size):
    try:
        return ImageFont.truetype(path, size, index=TC)
    except Exception:
        return ImageFont.truetype(path.replace("-Medium", "-Regular"), size, index=TC)


def draw(count, out, goal=1000):
    W, H, M = 1080, 1350, 90
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((M, 92), "澳打指南針 by TSOU.", font=font(SERIF_B, 30), fill=GREEN)
    d.text((W - M, 92), "旅客里程碑", font=font(SANS_M, 28), fill=GREEN, anchor="ra")
    d.line((M, 158, W - M, 158), fill=LINE, width=2)

    d.text((M, 250), f"第 {count} 位旅客，", font=font(SERIF_B, 76), fill=GREEN)
    d.text((M, 350), "已經登機。", font=font(SERIF_B, 76), fill=RED)

    big = font(SERIF_B, 260)
    num = f"{count}"
    d.text((M - 8, 520), num, font=big, fill=RED)
    nw = d.textlength(num, font=big)
    d.text((M + nw + 20, 700), f"/ {goal:,}", font=font(SERIF_B, 84), fill=GREEN)

    y = 900
    d.rounded_rectangle((M, y, W - M, y + 28), radius=14, fill=(226, 230, 216))
    pct = max(0.0, min(1.0, count / goal))
    if pct > 0:
        d.rounded_rectangle((M, y, M + max(28, int((W - 2 * M) * pct)), y + 28), radius=14, fill=RED)
    d.text((M, y + 56), f"離 {goal:,} 份還差 {max(goal - count, 0):,} 份", font=font(SANS_M, 40), fill=GREEN)

    d.line((M, 1080, W - M, 1080), fill=LINE, width=2)
    small = font(SANS, 30)
    d.text((M, 1110), f"賣滿 {goal:,} 份，公開抽出 1 位送機票", font=small, fill=GREEN)
    d.text((M, 1158), "活動到 2027/5/29｜澳打指南針在主頁", font=small, fill=GREEN)

    d.line((M, 1238, W - M, 1238), fill=LINE, width=2)
    foot = font(SERIF_B, 24)
    d.text((M, 1262), "TSOU.  /  AUSTRALIAN DIARY", font=foot, fill=GREEN)
    d.text((W - M, 1262), f"{count:04d}", font=foot, fill=GREEN, anchor="ra")
    im.save(out)


if __name__ == "__main__":
    draw(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1000)
