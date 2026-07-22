from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

from .activity_research import activity_for_candidate, load_activity_evidence
from .candidate_discovery import load_candidates
from .compound_normalization import name_key
from .content_evidence import load_content_evidence
from .deep_research import audit_research, load_appraised_evidence
from .input_parser import load_project, record_list
from .risk_and_judgement import build_judgement, build_risk_register
from .scoring import SCORE_FIELDS, load_ranking
from .utils import json_default, load_yaml, resolve_config, write_text


def _commercial_records(rows: list[dict[str, Any]], compound_name: str) -> list[dict[str, Any]]:
    return [row for row in rows if name_key(row.get("compound_name")) == name_key(compound_name)]


def _source_catalog(payload: dict[str, Any]) -> list[dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}

    def add(url: Any, title: Any, source_type: str) -> None:
        url_text = str(url or "").strip()
        if url_text.lower().startswith("doi:"):
            url_text = "https://doi.org/" + url_text[4:].lstrip("/")
        if not url_text.startswith(("https://", "http://")):
            return
        catalog.setdefault(
            url_text,
            {"url": url_text, "title": str(title or url_text), "source_type": source_type},
        )

    for row in payload.get("studies", []):
        add(row.get("url"), row.get("citation") or row.get("study_id"), str(row.get("evidence_level") or "study"))
    for compound in payload.get("compounds", []):
        for url in compound.get("identity", {}).get("source_refs", []):
            add(url, f"{compound['name']} identity source", "candidate_source")
        for group, source_type in (("content", "content_evidence"), ("activities", "activity_evidence"), ("commercial", "commercial_evidence")):
            for row in compound.get(group, []):
                add(row.get("source_id") or row.get("source_url"), row.get("citation") or row.get("summary") or row.get("finding"), source_type)
    return list(catalog.values())


def build_report_payload(project: str | Path, summary: dict[str, Any]) -> dict[str, Any]:
    project_path = Path(project).resolve()
    context = load_project(project_path)
    config = load_yaml(resolve_config(project_path, "reporting.yaml"))
    max_candidates = int((config.get("html") or {}).get("max_candidates", 100))
    ranking = load_ranking(project_path)[:max_candidates]
    candidates = load_candidates(project_path)
    candidate_map = {name_key(row.get("canonical_name")): row for row in candidates}
    all_content = load_content_evidence(project_path)
    all_activities = load_activity_evidence(project_path)
    all_commercial = record_list(context["inputs"].get("commercial_evidence"))
    all_studies = load_appraised_evidence(project_path)
    compounds: list[dict[str, Any]] = []
    for score in ranking:
        name = str(score.get("canonical_name"))
        candidate = candidate_map.get(name_key(name), {"canonical_name": name, "aliases": []})
        keys = {name_key(name), *[name_key(alias) for alias in candidate.get("aliases", [])]}
        content = [row for row in all_content if row.get("compound_key") in keys]
        activities = activity_for_candidate(candidate, all_activities)
        commercial = _commercial_records(all_commercial, name)
        studies = [
            row
            for row in all_studies
            if name_key(row.get("compound_name")) == name_key(name)
            or str(row.get("compound_name") or "") in {"whole_extract", "project_level"}
        ]
        compounds.append(
            {
                "name": name,
                "identity": candidate,
                "score": score,
                "content": content,
                "activities": activities,
                "commercial": commercial,
                "studies": studies,
                "risks": build_risk_register(candidate, score, content, activities, commercial),
                "judgement": build_judgement(candidate, score, content, activities),
            }
        )
    payload = {
        "schema_version": 1,
        "generated_from": "source-bearing project inputs",
        "reporting": config,
        "project": context["manifest"],
        "ranking": ranking,
        "compounds": compounds,
        "studies": all_studies,
        "evidence_audit": audit_research(project_path),
        "route": summary.get("route") or {},
        "specification": summary.get("specification") or {},
        "economics": summary.get("economics") or {},
    }
    payload["sources"] = _source_catalog(payload)
    return payload


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='14' fill='%230f766e'/%3E%3Cpath d='M9 17c7-8 14-7 14-7-1 9-7 13-14 7Z' fill='white'/%3E%3C/svg%3E">
<title>__TITLE__ · QMarker Research</title>
<style>
:root{--bg:#f4f7fb;--panel:#fff;--text:#172033;--muted:#64748b;--line:#dce4ef;--brand:#0f766e;--brand2:#2563eb;--warn:#c2410c;--bad:#b91c1c;--good:#15803d;--shadow:0 10px 28px rgba(31,45,61,.08)}
[data-theme="dark"]{--bg:#0b1220;--panel:#111c2e;--text:#e5edf8;--muted:#9aabc2;--line:#25344b;--brand:#2dd4bf;--brand2:#60a5fa;--warn:#fb923c;--bad:#f87171;--good:#4ade80;--shadow:none}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.55 Inter,ui-sans-serif,system-ui,"Microsoft YaHei",sans-serif}button,input,select{font:inherit}.app{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}.sidebar{position:sticky;top:0;height:100vh;padding:24px 18px;background:#0c2631;color:#e8fbf8;overflow:auto}.brand{font-size:18px;font-weight:800;letter-spacing:.02em}.brand small{display:block;margin-top:5px;color:#99c8c2;font-size:11px;font-weight:500}.nav{display:grid;gap:5px;margin-top:26px}.nav button{display:flex;gap:10px;align-items:center;width:100%;padding:10px 12px;border:0;border-radius:10px;color:#c9e4e0;background:transparent;text-align:left;cursor:pointer}.nav button:hover,.nav button.active{color:#fff;background:rgba(255,255,255,.11)}.nav svg{width:17px;height:17px}.sidebar-note{margin-top:24px;padding:12px;border:1px solid rgba(255,255,255,.13);border-radius:12px;color:#a9cbc7;font-size:11px}.main{min-width:0}.topbar{position:sticky;top:0;z-index:20;display:flex;justify-content:flex-end;gap:8px;padding:12px 28px;background:color-mix(in srgb,var(--bg) 90%,transparent);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}.btn{border:1px solid var(--line);border-radius:9px;padding:8px 11px;background:var(--panel);color:var(--text);cursor:pointer}.btn:hover{border-color:var(--brand)}main{max-width:1440px;margin:auto;padding:10px 30px 70px}.hero{padding:34px 0 18px}.eyebrow{color:var(--brand);font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.12em}.hero h1{max-width:920px;margin:8px 0 10px;font-size:clamp(28px,4vw,48px);line-height:1.08}.hero p{max-width:920px;margin:0;color:var(--muted);font-size:15px}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:20px 0}.metric,.panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow)}.metric{display:flex;gap:12px;align-items:center;padding:18px}.metric-icon{display:grid;place-items:center;width:42px;height:42px;border-radius:12px;background:color-mix(in srgb,var(--brand) 13%,transparent);color:var(--brand)}.metric-icon svg{width:22px}.metric strong{display:block;font-size:22px}.metric span{color:var(--muted);font-size:11px}.section{scroll-margin-top:75px;margin-top:22px}.section-head{display:flex;justify-content:space-between;gap:14px;align-items:end;margin:0 2px 11px}.section h2{margin:0;font-size:21px}.section-head p{margin:0;color:var(--muted);font-size:12px}.grid-2{display:grid;grid-template-columns:1.15fr .85fr;gap:15px}.panel{padding:18px;min-width:0}.panel h3{margin:0 0 12px;font-size:15px}.chart{min-height:280px;overflow:auto}.chart svg{width:100%;height:auto;min-width:520px}.controls{display:flex;flex-wrap:wrap;gap:9px;margin-bottom:12px}.controls input,.controls select{min-height:38px;border:1px solid var(--line);border-radius:9px;padding:7px 10px;background:var(--panel);color:var(--text)}.controls input{min-width:230px;flex:1}.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:12px}table{width:100%;border-collapse:collapse}th,td{padding:10px 11px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{position:sticky;top:0;background:var(--panel);color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.05em}tbody tr{cursor:pointer}tbody tr:hover{background:color-mix(in srgb,var(--brand) 7%,transparent)}.score{font-weight:800;color:var(--brand)}.pill{display:inline-block;padding:3px 8px;border-radius:999px;background:color-mix(in srgb,var(--brand2) 11%,transparent);color:var(--brand2);font-size:11px}.pill.good{color:var(--good);background:color-mix(in srgb,var(--good) 12%,transparent)}.pill.bad{color:var(--bad);background:color-mix(in srgb,var(--bad) 12%,transparent)}.detail-title{display:flex;justify-content:space-between;gap:12px;align-items:start}.detail-title h3{font-size:20px}.tabs{display:flex;gap:5px;margin:14px 0;border-bottom:1px solid var(--line)}.tabs button{border:0;border-bottom:2px solid transparent;padding:8px 10px;background:none;color:var(--muted);cursor:pointer}.tabs button.active{border-color:var(--brand);color:var(--brand);font-weight:700}.tab-panel{display:none}.tab-panel.active{display:block}.kv{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}.kv div,.gate{padding:10px;border:1px solid var(--line);border-radius:10px}.kv small{display:block;color:var(--muted)}.bar-row{display:grid;grid-template-columns:minmax(125px,1.1fr) 3fr 52px;align-items:center;gap:9px;margin:8px 0}.bar-track{height:11px;background:var(--line);border-radius:99px;overflow:hidden}.bar-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,var(--brand),var(--brand2))}.study{margin:9px 0;border:1px solid var(--line);border-radius:12px;background:var(--panel)}.study summary{padding:12px;cursor:pointer;font-weight:700}.study-body{padding:0 12px 13px;color:var(--text)}.study-body p{margin:7px 0}.citation{font-size:12px;color:var(--brand2);text-decoration:none}.citation:hover{text-decoration:underline}.muted{color:var(--muted)}.callout{padding:12px 14px;border-left:4px solid var(--warn);border-radius:8px;background:color-mix(in srgb,var(--warn) 8%,transparent)}.gate-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.gate{display:flex;justify-content:space-between;gap:10px}.status-dot{width:10px;height:10px;border-radius:50%;background:var(--bad);margin-top:5px}.status-dot.pass{background:var(--good)}.source-list{display:grid;gap:8px}.source-row{padding:10px;border-bottom:1px solid var(--line)}.source-row a{color:var(--brand2);word-break:break-all}.empty{padding:30px;text-align:center;color:var(--muted)}.footer{margin-top:38px;padding:20px 0;border-top:1px solid var(--line);color:var(--muted);font-size:11px}
@media(max-width:980px){.app{grid-template-columns:1fr}.sidebar{position:static;height:auto}.nav{grid-template-columns:repeat(3,1fr)}.sidebar-note{display:none}.metrics{grid-template-columns:repeat(2,1fr)}.grid-2{grid-template-columns:1fr}.topbar{top:0}.kv{grid-template-columns:1fr 1fr}}
@media(max-width:600px){main{padding:8px 14px 50px}.metrics{grid-template-columns:1fr}.nav{grid-template-columns:1fr 1fr}.gate-grid,.kv{grid-template-columns:1fr}.section-head{display:block}}
@media print{.sidebar,.topbar,.controls{display:none!important}.app{display:block}main{max-width:none;padding:0}.panel,.metric{box-shadow:none;break-inside:avoid}.section{break-before:auto}.study{break-inside:avoid}}
</style>
</head>
<body>
<div class="app">
<aside class="sidebar"><div class="brand">QMarker Research<small>Auditable interactive report</small></div><nav class="nav" id="nav"></nav><div class="sidebar-note">所有事实性结论必须来自嵌入的项目证据。图表用于比较与导航，不提高证据等级。</div></aside>
<div class="main"><div class="topbar"><button class="btn" id="theme-btn">切换主题</button><button class="btn" id="download-btn">下载数据</button><button class="btn" onclick="window.print()">打印 / PDF</button></div>
<main>
<header class="hero" id="overview"><div class="eyebrow">Plant extract decision support</div><h1 id="report-title"></h1><p id="project-scope"></p></header>
<div class="metrics" id="metrics"></div>
<section class="section" id="ranking"><div class="section-head"><div><h2>候选排序与评分轮廓</h2><p>加权分与证据置信度分开呈现；点击候选可查看详细证据。</p></div></div><div class="grid-2"><div class="panel"><h3>综合排名</h3><div class="chart" id="ranking-chart"></div></div><div class="panel"><h3>六维评分</h3><div class="controls"><select id="radar-select" aria-label="选择候选成分"></select></div><div class="chart" id="radar-chart"></div></div></div></section>
<section class="section" id="candidates"><div class="section-head"><div><h2>候选成分详情</h2><p>支持搜索、建议筛选、联动图表及多页签详细查看。</p></div></div><div class="panel"><div class="controls"><input id="candidate-search" placeholder="搜索名称、别名、CAS 或类别"><select id="recommendation-filter"><option value="">全部建议</option></select></div><div class="table-wrap"><table><thead><tr><th>排名</th><th>候选</th><th>综合分</th><th>置信度</th><th>建议</th><th>证据记录</th></tr></thead><tbody id="candidate-rows"></tbody></table></div></div><div class="panel" id="candidate-detail" style="margin-top:15px"></div></section>
<section class="section" id="evidence"><div class="section-head"><div><h2>证据审阅台</h2><p>筛选研究领域与评价状态；展开记录查看设计、结果、局限和句后来源。</p></div></div><div class="grid-2"><div class="panel"><h3>证据域覆盖</h3><div class="chart" id="evidence-chart"></div></div><div class="panel"><h3>证据成熟度</h3><div id="evidence-summary"></div></div></div><div class="panel" style="margin-top:15px"><div class="controls"><input id="evidence-search" placeholder="搜索研究、结果、结论或成分"><select id="domain-filter"><option value="">全部领域</option></select><select id="status-filter"><option value="">全部评价状态</option></select></div><div id="study-list"></div></div></section>
<section class="section" id="content"><div class="section-head"><div><h2>含量与质量标志物证据</h2><p>仅绝对质量含量进入数值图；相对峰面积保留审计但不参与物料计算。</p></div></div><div class="grid-2"><div class="panel"><h3>可比较质量分数</h3><div class="chart" id="content-chart"></div></div><div class="panel"><h3>标准化提取物建议</h3><div id="specification"></div></div></div></section>
<section class="section" id="route"><div class="section-head"><div><h2>商业化路线门控</h2><p>允许功能配置、证据、安全、标准化和商业意义分别审查。</p></div></div><div class="grid-2"><div class="panel"><h3>保健食品路线</h3><div class="gate-grid" id="health-gates"></div></div><div class="panel"><h3>化妆品路线</h3><div class="gate-grid" id="cosmetic-gates"></div></div></div></section>
<section class="section" id="economics"><div class="section-head"><div><h2>生产与成本情景</h2><p>保守、基准和乐观情景；信息不足时不输出虚假精确图。</p></div></div><div class="grid-2"><div class="panel"><h3>每 kg 成本</h3><div class="chart" id="economics-chart"></div></div><div class="panel"><h3>物料、批次与敏感参数</h3><div id="economics-detail"></div></div></div></section>
<section class="section" id="sources"><div class="section-head"><div><h2>主要参考来源</h2><p>正文证据卡片已句后标注；此处用于全集核查与跳转。</p></div></div><div class="panel"><div class="controls"><input id="source-search" placeholder="搜索标题、网址或来源类型"></div><div class="source-list" id="source-list"></div></div></section>
<footer class="footer">QMarker Research Skill · 预可行性与决策支持输出，不替代法规、临床、安全、专利自由实施或工程定案。</footer>
</main></div></div>
<script id="report-data" type="application/json">__REPORT_JSON__</script>
<script>
const DATA=JSON.parse(document.getElementById('report-data').textContent);const NS='http://www.w3.org/2000/svg';let selected=DATA.compounds[0]?.name||'';
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];const esc=v=>String(v??'信息不足').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const safeUrl=u=>/^https?:\/\//i.test(String(u||''))?String(u):'';const cite=r=>{const u=safeUrl(r.url||r.source_id||r.source_url),t=esc(r.citation||r.study_id||r.source_id||'来源');return u?` <a class="citation" href="${esc(u)}" target="_blank" rel="noopener">[${t}]</a>`:` <span class="muted">[来源未提供]</span>`};
const icon=n=>({overview:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M4 19V9m6 10V5m6 14v-7m4 7H2"/></svg>',candidates:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="9" cy="8" r="3"/><path d="M3 20c0-4 2-6 6-6s6 2 6 6M17 5h4m-2-2v4"/></svg>',evidence:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M5 3h14v18H5zM8 8h8M8 12h8M8 16h5"/></svg>',content:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M9 3h6v5l4 9a3 3 0 0 1-3 4H8a3 3 0 0 1-3-4l4-9zM7 15h10"/></svg>',route:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M5 20V7m0 0 4 4M5 7l4-4m10 17V7m0 0-4 4m4-4-4-4"/></svg>',economics:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><circle cx="12" cy="12" r="9"/><path d="M15 8.5c-.7-.7-1.5-1-3-1-2 0-3 .8-3 2s1 2 3 2 3 .8 3 2-1 2-3 2c-1.5 0-2.4-.3-3-1M12 5v14"/></svg>',sources:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1m3 6a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/></svg>'})[n]||'';
const navItems=[['overview','总览'],['ranking','评分可视化'],['candidates','候选详情'],['evidence','证据审阅'],['content','含量与标志物'],['route','商业路线'],['economics','生产成本'],['sources','参考来源']];
$('#nav').innerHTML=navItems.map(([id,label])=>`<button data-target="${id}">${icon(id==='ranking'?'overview':id)}<span>${label}</span></button>`).join('');$$('#nav button').forEach(b=>b.onclick=()=>document.getElementById(b.dataset.target).scrollIntoView());
const observer=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){$$('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.target===e.target.id))}}),{rootMargin:'-25% 0px -65%'});$$('.section,header').forEach(s=>observer.observe(s));
const project=DATA.project||{},plant=project.plant||{};$('#report-title').textContent=project.project_name||`${plant.name||'植物提取物'} QMarker 调研`;$('#project-scope').textContent=`植物：${plant.name||'信息不足'} ｜ 部位：${plant.part||'信息不足'} ｜ 提取：${plant.extraction_method||'信息不足'}。报告只呈现项目中可追溯的证据与明确标记的分析判断。`;
const audit=DATA.evidence_audit?.project||{},econ=DATA.economics||{};const metricData=[['candidates',DATA.ranking.length,'候选成分'],['evidence',audit.usable_records||0,'可用证据记录'],['overview',audit.coverage==null?'—':`${Math.round(audit.coverage*100)}%`,'证据域覆盖'],['economics',econ.estimate_status||'信息不足','经济模型状态']];$('#metrics').innerHTML=metricData.map(([i,v,l])=>`<div class="metric"><div class="metric-icon">${icon(i)}</div><div><strong>${esc(v)}</strong><span>${esc(l)}</span></div></div>`).join('');
function svgBox(w,h,label){const s=document.createElementNS(NS,'svg');s.setAttribute('viewBox',`0 0 ${w} ${h}`);s.setAttribute('role','img');s.setAttribute('aria-label',label);return s}function svgEl(tag,attrs={},text=''){const e=document.createElementNS(NS,tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,v));if(text)e.textContent=text;return e}
function rankingChart(){const rows=DATA.ranking.slice(0,12),s=svgBox(760,Math.max(250,70+rows.length*34),'候选成分排名图');rows.forEach((r,i)=>{const y=28+i*34,v=Number(r.overall_score||0);s.append(svgEl('text',{x:4,y:y+15,'font-size':11,fill:'currentColor'},`${i+1}. ${String(r.canonical_name).slice(0,24)}`));s.append(svgEl('rect',{x:230,y,width:450,height:17,rx:8,fill:'var(--line)'}));const bar=svgEl('rect',{x:230,y,width:45*v,height:17,rx:8,fill:i===0?'var(--brand)':'var(--brand2)','data-name':r.canonical_name});bar.append(svgEl('title',{},`${r.canonical_name}: ${v.toFixed(3)}`));bar.style.cursor='pointer';bar.onclick=()=>selectCandidate(r.canonical_name,true);s.append(bar);s.append(svgEl('text',{x:700,y:y+14,'font-size':11,fill:'currentColor'},v.toFixed(2)))});$('#ranking-chart').replaceChildren(s)}
function radarChart(){const c=DATA.compounds.find(x=>x.name===selected)||DATA.compounds[0];if(!c)return;const fields=['plant_and_extract_evidence','content_and_marker_value','scientific_value','commercial_potential','development_feasibility','safety_and_regulatory_readiness'],labels=['植物证据','标志物价值','科研价值','商业潜力','开发可行性','安全法规'],s=svgBox(520,410,`${c.name}六维评分雷达图`),cx=260,cy=210,R=130,pts=[];[2,4,6,8,10].forEach(level=>{const ps=fields.map((_,i)=>{const a=-Math.PI/2+i*Math.PI*2/6;return`${cx+Math.cos(a)*R*level/10},${cy+Math.sin(a)*R*level/10}`}).join(' ');s.append(svgEl('polygon',{points:ps,fill:'none',stroke:'var(--line)'}))});fields.forEach((f,i)=>{const a=-Math.PI/2+i*Math.PI*2/6,x=cx+Math.cos(a)*R,y=cy+Math.sin(a)*R;s.append(svgEl('line',{x1:cx,y1:cy,x2:x,y2:y,stroke:'var(--line)'}));const lx=cx+Math.cos(a)*(R+42),ly=cy+Math.sin(a)*(R+42);s.append(svgEl('text',{x:lx,y:ly,'text-anchor':Math.abs(Math.cos(a))<.2?'middle':Math.cos(a)>0?'start':'end','font-size':11,fill:'currentColor'},labels[i]));const v=Number(c.score[f]||0);pts.push(`${cx+Math.cos(a)*R*v/10},${cy+Math.sin(a)*R*v/10}`)});s.append(svgEl('polygon',{points:pts.join(' '),fill:'var(--brand)','fill-opacity':.24,stroke:'var(--brand)','stroke-width':3}));$('#radar-chart').replaceChildren(s)}
function evidenceChart(){const counts=audit.domain_counts||{},items=Object.entries(counts),max=Math.max(1,...items.map(x=>Number(x[1]))),s=svgBox(700,Math.max(250,55+items.length*34),'证据域覆盖图');items.forEach(([k,v],i)=>{const y=18+i*34;s.append(svgEl('text',{x:5,y:y+15,'font-size':11,fill:'currentColor'},k));s.append(svgEl('rect',{x:190,y,width:430,height:17,rx:8,fill:'var(--line)'}));const b=svgEl('rect',{x:190,y,width:430*Number(v)/max,height:17,rx:8,fill:'var(--brand2)'});b.append(svgEl('title',{},`${k}: ${v}`));s.append(b);s.append(svgEl('text',{x:640,y:y+14,'font-size':11,fill:'currentColor'},String(v)))});$('#evidence-chart').replaceChildren(s)}
function economicsChart(){const rows=econ.scenarios||[];if(!rows.length){$('#economics-chart').innerHTML='<div class="empty">关键数据不足，未生成虚假精确成本图。</div>';return}const max=Math.max(...rows.map(r=>Number(r.cost_per_kg||0)),1),s=svgBox(680,330,'三种成本情景图');rows.forEach((r,i)=>{const x=90+i*190,h=220*Number(r.cost_per_kg||0)/max;s.append(svgEl('rect',{x,y:260-h,width:105,height:h,rx:9,fill:['var(--warn)','var(--brand2)','var(--good)'][i%3]}));s.append(svgEl('text',{x:x+52,y:286,'text-anchor':'middle','font-size':12,fill:'currentColor'},r.scenario));s.append(svgEl('text',{x:x+52,y:248-h,'text-anchor':'middle','font-size':11,fill:'currentColor'},Number(r.cost_per_kg).toFixed(2)))});$('#economics-chart').replaceChildren(s)}
function contentChart(){const rows=DATA.compounds.flatMap(c=>c.content.map(r=>({...r,_name:c.name}))).filter(r=>r.quantitative_mass_content&&r.mass_fraction!==''&&r.mass_fraction!=null).sort((a,b)=>Number(b.mass_fraction)-Number(a.mass_fraction)).slice(0,15);if(!rows.length){$('#content-chart').innerHTML='<div class="empty">没有可比较的绝对质量含量记录。</div>';return}const max=Math.max(...rows.map(r=>Number(r.mass_fraction)),1e-9),s=svgBox(760,60+rows.length*31,'绝对质量含量证据图');rows.forEach((r,i)=>{const y=16+i*31,v=Number(r.mass_fraction);s.append(svgEl('text',{x:3,y:y+13,'font-size':10,fill:'currentColor'},`${r._name} · ${r.matrix||'matrix missing'}`.slice(0,38)));s.append(svgEl('rect',{x:285,y,width:390,height:15,rx:7,fill:'var(--line)'}));const b=svgEl('rect',{x:285,y,width:390*v/max,height:15,rx:7,fill:'var(--brand)'});b.append(svgEl('title',{},`${r._name}: ${(v*100).toFixed(4)}% · ${r.source_id||'来源未提供'}`));s.append(b);s.append(svgEl('text',{x:690,y:y+12,'font-size':10,fill:'currentColor'},`${(v*100).toFixed(4)}%`))});$('#content-chart').replaceChildren(s)}
const radarSelect=$('#radar-select');radarSelect.innerHTML=DATA.compounds.map(c=>`<option>${esc(c.name)}</option>`).join('');radarSelect.onchange=()=>selectCandidate(radarSelect.value,false);
const recommendations=[...new Set(DATA.ranking.map(r=>r.recommendation).filter(Boolean))];$('#recommendation-filter').innerHTML+recommendations.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('');
function renderCandidates(){const q=$('#candidate-search').value.toLowerCase(),f=$('#recommendation-filter').value;const rows=DATA.compounds.filter(c=>{const hay=[c.name,c.identity.cas,c.identity.chemical_class,...(c.identity.aliases||[])].join(' ').toLowerCase();return(!q||hay.includes(q))&&(!f||c.score.recommendation===f)});$('#candidate-rows').innerHTML=rows.map(c=>`<tr data-name="${esc(c.name)}"><td>${esc(c.score.rank)}</td><td><strong>${esc(c.name)}</strong><br><span class="muted">${esc(c.identity.chemical_class||'类别不足')}</span></td><td class="score">${Number(c.score.overall_score||0).toFixed(3)}</td><td>${Math.round(Number(c.score.evidence_confidence||0)*100)}%</td><td><span class="pill">${esc(c.score.recommendation)}</span></td><td>${c.studies.length}</td></tr>`).join('')||'<tr><td colspan="6" class="empty">没有匹配候选</td></tr>';$$('#candidate-rows tr[data-name]').forEach(r=>r.onclick=()=>selectCandidate(r.dataset.name,true))}
$('#candidate-search').oninput=renderCandidates;$('#recommendation-filter').onchange=renderCandidates;
function studyCard(r){return`<details class="study"><summary>${esc(r.study_id)} · ${esc(r.domain)} · <span class="pill ${r.appraisal_status==='ready'?'good':r.appraisal_status==='low_support_only'?'bad':''}">${esc(r.appraisal_status)}</span></summary><div class="study-body"><p><b>设计：</b>${esc(r.study_design)}；对象/模型：${esc(r.population_model)}；样本量：${esc(r.sample_size)}。${cite(r)}</p><p><b>暴露与终点：</b>${esc(r.dose_exposure)}；${esc(r.endpoint)}。${cite(r)}</p><p><b>结果：</b>${esc(r.result)} ${cite(r)}</p><p><b>可支持的窄结论：</b>${esc(r.supports)} ${cite(r)}</p><p><b>审阅：</b>直接性 ${esc(r.directness)}；偏倚风险 ${esc(r.risk_of_bias)}；质量分 ${Number(r.quality_score||0).toFixed(3)}。</p><p class="callout"><b>局限：</b>${esc(r.limitation)}；适用边界：${esc(r.applicability)}</p></div></details>`}
function renderDetail(){const c=DATA.compounds.find(x=>x.name===selected);if(!c){$('#candidate-detail').innerHTML='<div class="empty">请选择候选</div>';return}const j=c.judgement||{};$('#candidate-detail').innerHTML=`<div class="detail-title"><div><h3>${esc(c.name)}</h3><div><span class="pill">Top ${esc(c.score.rank)}</span> <span class="pill">${esc(c.score.recommendation)}</span></div></div><div class="score">${Number(c.score.overall_score||0).toFixed(3)} / 10</div></div><div class="tabs"><button class="active" data-tab="summary">概览</button><button data-tab="studies">研究证据 (${c.studies.length})</button><button data-tab="content">含量 (${c.content.length})</button><button data-tab="risk">风险与审判</button></div><div class="tab-panel active" data-panel="summary"><div class="kv"><div><small>CAS</small>${esc(c.identity.cas)}</div><div><small>PubChem</small>${esc(c.identity.pubchem_cid)}</div><div><small>化学类别</small>${esc(c.identity.chemical_class)}</div><div><small>证据置信度</small>${Math.round(Number(c.score.evidence_confidence||0)*100)}%</div><div><small>身份状态</small>${c.identity.needs_review?'needs_review':'provisional_identity'}</div><div><small>来源类型</small>${esc((c.identity.source_types||[]).join(', '))}</div></div><h4>缺失信息</h4><p>${esc((c.score.missing_information||[]).join('；')||'未记录')}</p><h4>审判性摘要</h4><p><b>最有力支持：</b>${esc(j.strongest_support)}</p><p><b>最脆弱假设：</b>${esc(j.weakest_assumption)}</p></div><div class="tab-panel" data-panel="studies">${c.studies.map(studyCard).join('')||'<div class="empty">没有研究级记录</div>'}</div><div class="tab-panel" data-panel="content">${c.content.map(r=>`<div class="source-row"><b>${esc(r.matrix)}</b> · ${esc(r.content_value)} ${esc(r.content_unit)} · 质量计算：${r.quantitative_mass_content?'是':'否'}<br><span class="muted">方法 ${esc(r.analytical_method)}；证据 ${esc(r.evidence_level)}</span>${cite(r)}</div>`).join('')||'<div class="empty">没有含量证据</div>'}</div><div class="tab-panel" data-panel="risk"><h4>风险登记</h4>${c.risks.map(r=>`<div class="source-row"><b>${esc(r.category)}</b> <span class="pill ${r.level==='high'?'bad':''}">${esc(r.level)}</span><br>${esc(r.rationale)}<br><span class="muted">缓解：${esc(r.mitigation)}</span></div>`).join('')}<h4>最终判断</h4><p><b>优先实验：</b>${esc(j.priority_experiment)}</p><p><b>可能过度解释：</b>${esc(j.possible_overinterpretation)}</p><p><b>暂停/终止：</b>${esc(j.pause_or_stop_conditions)}</p><p><b>建议：</b><span class="pill">${esc(j.final_recommendation)}</span></p></div>`;$$('#candidate-detail .tabs button').forEach(b=>b.onclick=()=>{$$('#candidate-detail .tabs button').forEach(x=>x.classList.toggle('active',x===b));$$('#candidate-detail .tab-panel').forEach(p=>p.classList.toggle('active',p.dataset.panel===b.dataset.tab))})}
function selectCandidate(name,scroll){selected=name;radarSelect.value=name;radarChart();renderDetail();if(scroll)$('#candidate-detail').scrollIntoView({behavior:'smooth',block:'start'})}
const domains=[...new Set(DATA.studies.map(r=>r.domain).filter(Boolean))],statuses=[...new Set(DATA.studies.map(r=>r.appraisal_status).filter(Boolean))];$('#domain-filter').innerHTML+=domains.map(x=>`<option>${esc(x)}</option>`).join('');$('#status-filter').innerHTML+=statuses.map(x=>`<option>${esc(x)}</option>`).join('');
function renderStudies(){const q=$('#evidence-search').value.toLowerCase(),d=$('#domain-filter').value,s=$('#status-filter').value;const rows=DATA.studies.filter(r=>{const hay=[r.study_id,r.citation,r.compound_name,r.result,r.supports].join(' ').toLowerCase();return(!q||hay.includes(q))&&(!d||r.domain===d)&&(!s||r.appraisal_status===s)});$('#study-list').innerHTML=rows.map(studyCard).join('')||'<div class="empty">没有匹配证据</div>'}['#evidence-search','#domain-filter','#status-filter'].forEach(id=>$(id).addEventListener(id.includes('search')?'input':'change',renderStudies));
$('#evidence-summary').innerHTML=`<div class="kv"><div><small>纳入记录</small>${esc(audit.included_records||0)}</div><div><small>可用记录</small>${esc(audit.usable_records||0)}</div><div><small>一级/原始记录</small>${esc(audit.primary_records||0)}</div><div><small>直接人体证据</small>${esc(audit.direct_human_records||0)}</div><div><small>平均质量分</small>${Number(audit.mean_quality||0).toFixed(3)}</div><div><small>缺失领域</small>${esc((audit.missing_domains||[]).join(', ')||'无')}</div></div>`;
function renderGates(id,group){const checks=group?.checks||{};$(id).innerHTML=Object.entries(checks).map(([k,v])=>{const state=String(v).toLowerCase(),label=state==='true'?'通过':state==='false'?'不通过':'未核查';return`<div class="gate"><span><i class="status-dot ${state==='true'?'pass':''}" style="display:inline-block;margin-right:7px"></i>${esc(k)}</span><b>${label}</b></div>`}).join('')||'<div class="empty">没有路线证据</div>'}renderGates('#health-gates',DATA.route.health_food);renderGates('#cosmetic-gates',DATA.route.cosmetic);
const spec=DATA.specification||{};$('#specification').innerHTML=`<p><b>${esc(spec.product_name||'标准化提取物')}</b></p><p>状态：<span class="pill">${esc(spec.status)}</span></p>${(spec.markers||[]).map(m=>`<div class="source-row"><b>${esc(m.role)} · ${esc(m.compound_name)}</b><br>建议范围：${esc(m.recommended_min_fraction)}–${esc(m.recommended_max_fraction)}；检测：${esc(m.analytical_method)}</div>`).join('')||'<div class="empty">标志物组合信息不足</div>'}`;
const baseline=(econ.scenarios||[]).find(x=>x.scenario==='baseline')||{};$('#economics-detail').innerHTML=econ.scenarios?.length?`<div class="kv"><div><small>估算状态</small>${esc(econ.estimate_status)}</div><div><small>目标产量</small>${esc(baseline.parameters?.target_output_kg)} kg</div><div><small>原料需求</small>${Number(baseline.raw_material_required_kg||0).toFixed(2)} kg</div><div><small>总批次</small>${esc(baseline.total_batches)}</div><div><small>人员工时</small>${Number(baseline.labor_hours||0).toFixed(1)} h</div><div><small>质量守恒</small>${baseline.mass_balance?.passes?'通过':'未通过'}</div></div><h4>敏感参数</h4>${(econ.key_cost_parameters||[]).map(x=>`<div class="bar-row"><span>${esc(x.parameter)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100,Math.abs(Number(x.plus_10_percent_cost_per_kg_impact||0))*5)}%"></div></div><b>${Number(x.plus_10_percent_cost_per_kg_impact||0).toFixed(2)}</b></div>`).join('')}`:`<div class="callout">信息不足：${esc((econ.missing_parameters||[]).join('、'))}</div>`;
function renderSources(){const q=$('#source-search').value.toLowerCase();const rows=DATA.sources.filter(r=>[r.title,r.url,r.source_type].join(' ').toLowerCase().includes(q));$('#source-list').innerHTML=rows.map((r,i)=>`<div class="source-row"><span class="pill">${esc(r.source_type)}</span> <b>${i+1}. ${esc(r.title)}</b><br><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></div>`).join('')||'<div class="empty">没有匹配来源</div>'}$('#source-search').oninput=renderSources;
$('#theme-btn').onclick=()=>{const root=document.documentElement;root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';localStorage.setItem('qmarker-theme',root.dataset.theme)};document.documentElement.dataset.theme=localStorage.getItem('qmarker-theme')||'light';$('#download-btn').onclick=()=>{const blob=new Blob([JSON.stringify(DATA,null,2)],{type:'application/json'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='qmarker_interactive_report_data.json';a.click();URL.revokeObjectURL(a.href)};
rankingChart();radarChart();evidenceChart();contentChart();economicsChart();renderCandidates();renderDetail();renderStudies();renderSources();
</script>
</body></html>'''


def generate_interactive_html(project: str | Path, summary: dict[str, Any]) -> Path:
    project_path = Path(project).resolve()
    config = load_yaml(resolve_config(project_path, "reporting.yaml"))
    html_config = config.get("html") or {}
    output_name = str(html_config.get("output_filename") or "interactive_report.html")
    payload = build_report_payload(project_path, summary)
    project_name = str(payload.get("project", {}).get("project_name") or "QMarker Research Report")
    encoded = json.dumps(payload, ensure_ascii=False, default=json_default).replace("</", "<\\/")
    rendered = HTML_TEMPLATE.replace("__TITLE__", escape(project_name)).replace("__REPORT_JSON__", encoded)
    output = project_path / "outputs" / output_name
    write_text(output, rendered)
    return output
