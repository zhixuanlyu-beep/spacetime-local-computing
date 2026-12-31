"""Rebuild the M68 static, network-free chart from the frozen integer counts."""
import argparse
import gzip
from hashlib import sha256
from math import log2, sqrt

from .evidence import check, parse
from .protocol import ROOT

DESTINATION = ROOT/"docs/counts.svg"
INK, GRAY, RULE = "#172d3b", "#496273", "#d6e0e3"
GREEN, COPPER = "#006e68", "#b6451d"


def draw(data):
    rows, n = data["line"], 1024
    size = 2 << n
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 820" role="img" '
           'aria-labelledby="heading details">',
           '<title id="heading">初始相位与中心站的累计触发</title>',
           '<desc id="details">相位为零或 π。1024 圈后每圈平均触发为 7.64628 和 7.35372。'
           '两侧都存在宽分布。第二行展示平均差与相对标准差。</desc>',
           '<rect width="1280" height="820" fill="#fff"/>',
           '<g font-family="Noto Sans CJK SC, Microsoft YaHei, sans-serif">']

    def label(x, y, text, size=18, color=INK, anchor="start", weight=400):
        out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{color}" '
                   f'text-anchor="{anchor}" font-weight="{weight}">{text}</text>')

    def line(x, y, x2, y2, color=RULE, dash="", width=1):
        attr = f' stroke-dasharray="{dash}"' if dash else ""
        out.append(f'<path d="M{x:.2f},{y:.2f} L{x2:.2f},{y2:.2f}" stroke="{color}"'
                   f' stroke-width="{width}"{attr}/>')

    label(60, 45, "M68   /   累计钟读数", 17, GREEN, weight=700)
    label(60, 99, "只改初始相位，平均触发数分开了", 37, weight=700)
    label(60, 137, "同一座环，1,024 次回返。每组并列柱合并 25 个相邻的计数值，柱高为落在该组的概率。", 19, GRAY)
    for x, color, tag in ((928, GREEN, "相位 0"), (1090, COPPER, "相位 π")):
        out.append(f'<rect x="{x}" y="72" width="18" height="18" fill="{color}"/>')
        label(x+28, 89, tag, 20, color, weight=700)

    def xpos(rate):
        return 105+(rate-7)*1105

    for tick in range(4):
        y = 440-80*tick
        line(105, y, 1210, y, GRAY if tick == 0 else RULE)
        label(90, y+6, str(10*tick)+"%", 16, GRAY, "end")
    for k in range(11):
        rate = 7+k/10
        label(xpos(rate), 469, f"{rate:.1f}", 17, GRAY, "middle")
    for j, color, dx in (("0", GREEN, -10), ("2", COPPER, 1)):
        row = rows[j]
        values = row["weights"][str(n)]
        for i in range(0, n+1, 25):
            x = xpos(8-(i+12)/n)
            height = sum(values[i:i+25])/size*800
            out.append(f'<rect x="{x+dx:.2f}" y="{440-height:.3f}" width="9.4" '
                       f'height="{height:.3f}" fill="{color}"/>')
        mean = 7.5+row["Y"][n-1]/(2*n*size)
        x = xpos(mean)
        line(x, 195, x, 440, color, "6 4", 1.6)
        label(x, 183, f"均值 {mean:.5f}", 18, color, "middle", 700)
    label(658, 505, "中心站的实际触发数 / 回返次数", 19, INK, "middle")
    line(60, 535, 1220, 535)
    line(633, 556, 633, 789)

    def small(x0, title, footer, start=0):
        label(x0-45, 584, title, 23, weight=700)
        for tick in range(4):
            y = 736-42*tick
            line(x0, y, x0+468, y)
            label(x0-11, y+5, f"{tick/10:.1f}", 15, GRAY, "end")
        for tick in range(start, 11, 2):
            label(x0+468*(tick-start)/(10-start), 760, str(1 << tick), 15, GRAY, "middle")
        label(x0+234, 795, footer, 16, GRAY, "middle")

    def curve(x0, vals, color, start=0):
        pairs = []
        for q, v in vals:
            x, y = x0+468*(log2(q)-start)/(10-start), 736-420*v
            pairs.append(f"{x:.2f},{y:.2f}")
        out.append(f'<polyline points="{" ".join(pairs)}" fill="none" stroke="{color}" '
                   'stroke-width="2.7" stroke-linejoin="round"/>')

    small(105, "两种相位的每圈平均触发数之差", "回返次数（对数刻度）")
    small(706, "累计触发数除以圈数后的标准差", "回返次数（对数刻度）", 2)
    mean_gap, spread, tagged = [], [], []
    for i in range(1, n+1):
        mass = 2 << i
        delta = (rows["0"]["Y"][i-1]-rows["2"]["Y"][i-1])/(2*i*mass)
        first = rows["0"]["Y"][i-1]/mass
        second = rows["0"]["Y2"][i-1]/mass
        mean_gap.append((i, delta))
        spread.append((i, sqrt(second-first*first)/(2*i)))
        if i >= 4:
            tagged.append((i, 0.5/sqrt(i)))
    limit = 736-420*(1-1/sqrt(2))
    line(105, limit, 573, limit, COPPER, "4 4", 1.5)
    curve(105, mean_gap, GREEN)
    label(563, 653, "极限 0.29289", 17, COPPER, "end", 700)
    curve(706, [(i, x) for i, x in spread if i >= 4], GREEN, 2)
    curve(706, tagged, COPPER, 2)
    label(1166, 631, "只存累计数", 16, GREEN, "end", 700)
    label(1166, 708, "每次独立留痕", 16, COPPER, "end", 700)
    out.append("</g></svg>")
    return ("\n".join(out)+"\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    raw = gzip.decompress((ROOT/"results/M68-counts.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), parse((ROOT/"experiments/m68_current.json").read_bytes())["primary"])
    chart = draw(parse(raw))
    if args.write:
        DESTINATION.write_bytes(chart)
    elif DESTINATION.read_bytes() != chart:
        raise ValueError("M68 chart changed")
    print("M68 chart verified", len(chart))


if __name__ == "__main__":
    main()
