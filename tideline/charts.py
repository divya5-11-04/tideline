"""Tiny server-side SVG charts so the dashboard needs no JavaScript or CDN."""
from markupsafe import Markup, escape


def bar_chart(labels, values, width=520, height=220):
    if not labels:
        return Markup('<p class="empty">No data in this period.</p>')
    top = max(values) or 1
    left, bottom, gap = 36, 44, 8
    bw = (width - left) / len(labels) - gap
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" class="chart">']
    parts.append(f'<text x="2" y="12" class="axis">{top}</text><text x="2" y="{height - bottom}" class="axis">0</text>')
    for i, (lab, val) in enumerate(zip(labels, values)):
        h = (height - bottom - 16) * val / top
        x = left + i * (bw + gap)
        parts.append(f'<rect x="{x:.1f}" y="{height - bottom - h:.1f}" width="{bw:.1f}" height="{h:.1f}" class="bar">'
                     f'<title>{escape(lab)}: {val}</title></rect>')
        parts.append(f'<text x="{x + bw / 2:.1f}" y="{height - bottom + 14}" text-anchor="middle" class="axis">{escape(lab)}</text>')
    parts.append("</svg>")
    return Markup("".join(parts))


def line_chart(labels, values, width=520, height=200):
    if not labels:
        return Markup('<p class="empty">No data in this period.</p>')
    top = max(values) or 1
    left, bottom, pad = 36, 24, 8
    step = (width - left - pad) / max(len(values) - 1, 1)
    pts = [(left + i * step, pad + (height - bottom - pad) * (1 - v / top)) for i, v in enumerate(values)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return Markup(
        f'<svg viewBox="0 0 {width} {height}" role="img" class="chart">'
        f'<text x="2" y="14" class="axis">{top}</text><text x="2" y="{height - bottom}" class="axis">0</text>'
        f'<polyline points="{path}" class="line" fill="none"/>'
        f'<text x="{left}" y="{height - 6}" class="axis">{escape(labels[0])}</text>'
        f'<text x="{width - pad}" y="{height - 6}" text-anchor="end" class="axis">{escape(labels[-1])}</text></svg>')
