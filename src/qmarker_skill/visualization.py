from __future__ import annotations

import math
from html import escape
from pathlib import Path
from typing import Any

from .content_evidence import load_content_evidence
from .deep_research import audit_research
from .scoring import SCORE_FIELDS, load_ranking
from .utils import write_text


PALETTE = ["#0f766e", "#2563eb", "#7c3aed", "#db2777", "#ea580c", "#65a30d"]
SCORE_LABELS = {
    "plant_and_extract_evidence": "Plant evidence",
    "content_and_marker_value": "Marker value",
    "scientific_value": "Scientific value",
    "commercial_potential": "Commercial",
    "development_feasibility": "Feasibility",
    "safety_and_regulatory_readiness": "Safety / regulatory",
}


def _svg(title: str, description: str, width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title desc" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>'
        '<style>text{font-family:Arial,"Microsoft YaHei",sans-serif;fill:#172033}'
        '.muted{fill:#64748b}.grid{stroke:#dbe3ef;stroke-width:1}.value{font-weight:700}</style>'
        f'<rect width="100%" height="100%" rx="18" fill="#ffffff"/>{body}</svg>'
    )


def _ranking_chart(ranking: list[dict[str, Any]]) -> str:
    rows = ranking[:12]
    width, row_h = 920, 38
    height = 90 + max(1, len(rows)) * row_h
    body = '<text x="28" y="34" font-size="20" font-weight="700">Candidate ranking</text>'
    body += '<text x="28" y="58" font-size="12" class="muted">Weighted score, 0–10</text>'
    for index, row in enumerate(rows):
        y = 78 + index * row_h
        score = max(0.0, min(10.0, float(row.get("overall_score") or 0)))
        label = escape(str(row.get("canonical_name") or "Unnamed"))
        body += f'<text x="28" y="{y + 17}" font-size="12">{index + 1}. {label}</text>'
        body += f'<rect x="290" y="{y + 4}" width="560" height="16" rx="8" fill="#edf2f7"/>'
        body += f'<rect x="290" y="{y + 4}" width="{56 * score:.1f}" height="16" rx="8" fill="{PALETTE[index % len(PALETTE)]}"/>'
        body += f'<text x="870" y="{y + 17}" text-anchor="end" font-size="12" class="value">{score:.2f}</text>'
    if not rows:
        body += '<text x="28" y="100" class="muted">No ranked candidates</text>'
    return _svg("Candidate ranking", "Horizontal bars compare weighted candidate scores.", width, height, body)


def _radar_chart(ranking: list[dict[str, Any]]) -> str:
    width = height = 620
    cx, cy, radius = 310, 320, 205
    top = ranking[0] if ranking else {}
    body = '<text x="28" y="34" font-size="20" font-weight="700">Top candidate score profile</text>'
    body += f'<text x="28" y="58" font-size="12" class="muted">{escape(str(top.get("canonical_name") or "No candidate"))}</text>'
    points: list[str] = []
    for level in range(2, 11, 2):
        ring = []
        for i in range(len(SCORE_FIELDS)):
            angle = -math.pi / 2 + 2 * math.pi * i / len(SCORE_FIELDS)
            scale = radius * level / 10
            ring.append(f"{cx + math.cos(angle) * scale:.1f},{cy + math.sin(angle) * scale:.1f}")
        body += f'<polygon points="{" ".join(ring)}" fill="none" class="grid"/>'
    for i, field in enumerate(SCORE_FIELDS):
        angle = -math.pi / 2 + 2 * math.pi * i / len(SCORE_FIELDS)
        x, y = cx + math.cos(angle) * radius, cy + math.sin(angle) * radius
        body += f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" class="grid"/>'
        label_x, label_y = cx + math.cos(angle) * (radius + 52), cy + math.sin(angle) * (radius + 52)
        anchor = "middle" if abs(math.cos(angle)) < 0.2 else ("start" if math.cos(angle) > 0 else "end")
        body += f'<text x="{label_x:.1f}" y="{label_y:.1f}" text-anchor="{anchor}" font-size="11">{escape(SCORE_LABELS[field])}</text>'
        value = max(0.0, min(10.0, float(top.get(field) or 0)))
        scale = radius * value / 10
        points.append(f"{cx + math.cos(angle) * scale:.1f},{cy + math.sin(angle) * scale:.1f}")
    if points:
        body += f'<polygon points="{" ".join(points)}" fill="#0f766e" fill-opacity="0.22" stroke="#0f766e" stroke-width="3"/>'
    return _svg("Top candidate score profile", "Radar chart of the six configurable QMarker scoring dimensions.", width, height, body)


def _evidence_chart(audit: dict[str, Any]) -> str:
    counts = (audit.get("project") or {}).get("domain_counts") or {}
    items = list(counts.items())
    width, height = 920, 130 + max(1, len(items)) * 42
    maximum = max([1, *[int(value or 0) for _, value in items]])
    body = '<text x="28" y="34" font-size="20" font-weight="700">Evidence domain coverage</text>'
    body += '<text x="28" y="58" font-size="12" class="muted">Usable study or document records by domain</text>'
    for index, (domain, value) in enumerate(items):
        y = 84 + index * 42
        count = int(value or 0)
        body += f'<text x="28" y="{y + 16}" font-size="12">{escape(str(domain))}</text>'
        body += f'<rect x="250" y="{y}" width="600" height="18" rx="9" fill="#edf2f7"/>'
        body += f'<rect x="250" y="{y}" width="{600 * count / maximum:.1f}" height="18" rx="9" fill="#2563eb"/>'
        body += f'<text x="875" y="{y + 15}" text-anchor="end" font-size="12" class="value">{count}</text>'
    if not items:
        body += '<text x="28" y="100" class="muted">Evidence audit not configured</text>'
    return _svg("Evidence domain coverage", "Bars show the number of usable records in each required evidence domain.", width, height, body)


def _content_chart(content: list[dict[str, Any]]) -> str:
    rows = [row for row in content if row.get("quantitative_mass_content") and row.get("mass_fraction") not in (None, "")]
    rows.sort(key=lambda row: float(row.get("mass_fraction") or 0), reverse=True)
    rows = rows[:15]
    width, height = 920, 130 + max(1, len(rows)) * 38
    values = [float(row.get("mass_fraction") or 0) for row in rows]
    maximum = max([1e-12, *values])
    body = '<text x="28" y="34" font-size="20" font-weight="700">Quantitative content evidence</text>'
    body += '<text x="28" y="58" font-size="12" class="muted">Comparable mass-fraction records only; relative peak area is excluded</text>'
    for index, row in enumerate(rows):
        y = 82 + index * 38
        value = float(row.get("mass_fraction") or 0)
        label = f'{row.get("compound_name") or "Unknown"} · {row.get("matrix") or "matrix missing"}'
        body += f'<text x="28" y="{y + 16}" font-size="11">{escape(label[:40])}</text>'
        body += f'<rect x="330" y="{y}" width="500" height="17" rx="8" fill="#edf2f7"/>'
        body += f'<rect x="330" y="{y}" width="{500 * value / maximum:.1f}" height="17" rx="8" fill="#7c3aed"/>'
        body += f'<text x="882" y="{y + 15}" text-anchor="end" font-size="11" class="value">{value:.4%}</text>'
    if not rows:
        body += '<text x="28" y="100" class="muted">No comparable absolute mass-content records</text>'
    return _svg("Quantitative content evidence", "Mass-fraction chart excludes relative peak-area observations.", width, height, body)


def _route_chart(route: dict[str, Any]) -> str:
    groups = [("Health food", route.get("health_food") or {}), ("Cosmetic", route.get("cosmetic") or {})]
    checks = [(label, key, value) for label, group in groups for key, value in (group.get("checks") or {}).items()]
    width, height = 920, 150 + max(1, len(checks)) * 34
    body = '<text x="28" y="34" font-size="20" font-weight="700">Product route gates</text>'
    body += f'<text x="28" y="58" font-size="12" class="muted">Selected route: {escape(str(route.get("selected_route") or "information insufficient"))}</text>'
    current = None
    offset = 82
    for label, key, value in checks:
        if label != current:
            body += f'<text x="28" y="{offset + 15}" font-size="13" font-weight="700">{escape(label)}</text>'
            offset += 27
            current = label
        normalized = str(value).lower()
        color = "#16a34a" if normalized == "true" else "#dc2626" if normalized == "false" else "#d97706"
        status = "PASS" if normalized == "true" else "FAIL" if normalized == "false" else "UNKNOWN"
        body += f'<circle cx="45" cy="{offset + 8}" r="7" fill="{color}"/>'
        body += f'<text x="62" y="{offset + 13}" font-size="12">{escape(str(key))}</text>'
        body += f'<text x="870" y="{offset + 13}" text-anchor="end" font-size="11" fill="{color}">{status}</text>'
        offset += 28
    if not checks:
        body += '<text x="28" y="100" class="muted">No route checks available</text>'
    return _svg("Product route gates", "Pass and gap status for health-food and cosmetic route criteria.", width, max(height, offset + 35), body)


def _economics_chart(economics: dict[str, Any]) -> str:
    rows = economics.get("scenarios") or []
    width, height = 920, 430
    maximum = max([1.0, *[float(row.get("cost_per_kg") or 0) for row in rows]])
    body = '<text x="28" y="34" font-size="20" font-weight="700">Economics scenarios</text>'
    body += f'<text x="28" y="58" font-size="12" class="muted">Cost per kg · {escape(str(economics.get("currency") or "currency missing"))}</text>'
    for index, row in enumerate(rows):
        value = float(row.get("cost_per_kg") or 0)
        x = 130 + index * 230
        bar_h = 260 * value / maximum
        body += f'<rect x="{x}" y="{350 - bar_h:.1f}" width="120" height="{bar_h:.1f}" rx="10" fill="{PALETTE[index % len(PALETTE)]}"/>'
        body += f'<text x="{x + 60}" y="{375}" text-anchor="middle" font-size="12">{escape(str(row.get("scenario") or "scenario"))}</text>'
        body += f'<text x="{x + 60}" y="{338 - bar_h:.1f}" text-anchor="middle" font-size="12" class="value">{value:,.2f}</text>'
    if not rows:
        body += '<text x="28" y="100" class="muted">Information insufficient; no false-precision cost chart generated</text>'
    return _svg("Economics scenarios", "Bars compare conservative, baseline and optimistic preliminary cost per kilogram.", width, height, body)


def generate_static_visualizations(project: str | Path, summary: dict[str, Any]) -> list[Path]:
    project_path = Path(project).resolve()
    output = project_path / "outputs" / "charts"
    output.mkdir(parents=True, exist_ok=True)
    ranking = load_ranking(project_path)
    audit = audit_research(project_path)
    content = load_content_evidence(project_path)
    charts = {
        "candidate_ranking.svg": _ranking_chart(ranking),
        "top_candidate_score_profile.svg": _radar_chart(ranking),
        "evidence_domain_coverage.svg": _evidence_chart(audit),
        "content_mass_fraction.svg": _content_chart(content),
        "product_route_gates.svg": _route_chart(summary.get("route") or {}),
        "economics_scenarios.svg": _economics_chart(summary.get("economics") or {}),
    }
    paths: list[Path] = []
    for filename, svg in charts.items():
        path = output / filename
        write_text(path, svg)
        paths.append(path)
    return paths
