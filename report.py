"""Analítica sobre 10, comparativa entre ciclos, tablas HTML con sparkbars, Plotly e informe."""

from __future__ import annotations

import csv
import html
import io
import statistics
from datetime import datetime
from typing import Any

import plotly.graph_objects as go

from data_loader import get_area_status, normalize_areas_asignadas

CRITICAL_MEAN_10 = 7.5
CRITICAL_STD_10 = 2.0

SDC_NAVY = "#0B2239"
SDC_CELESTE = "#2DA9E1"
SDC_RED = "#E01E26"
SDC_AMBER = "#D97706"
SDC_AMBER_LIGHT = "#F59E0B"
SDC_GREEN = "#059669"
SDC_GOLD = "#F2C21A"
SDC_SLATE = "#94A3B8"


def _esc(value: Any) -> str:
    """Escapa texto dinámico para prevenir inyección XSS."""
    return html.escape(str(value if value is not None else ""), quote=True)


def to_scale_10(nota_4: float) -> float:
    """Convierte puntuación de escala 1–4 a escala sobre 10."""
    return (float(nota_4) / 4.0) * 10.0


def _fmt_10(value: float | None, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}" if value is not None else "—"


def _score_color_10(score: float) -> str:
    if score < 6.0:
        return SDC_RED
    if score < 7.5:
        return SDC_AMBER_LIGHT
    if score < 8.5:
        return SDC_CELESTE
    return SDC_NAVY


def _score_pill_class(score: float) -> str:
    if score >= 8.5:
        return "sdc-score-exc"
    if score >= 7.5:
        return "sdc-score-ok"
    if score >= 6.0:
        return "sdc-score-warn"
    return "sdc-score-crit"


def score_pill_and_sparkbar_html(media_10: float | None) -> str:
    """Genera badge semántico sobre 10 acompañado de inline sparkbar de 64×6px."""
    if media_10 is None:
        return '<span style="color:#94A3B8;">—</span>'
    pct = min(100, max(0, round((float(media_10) / 10.0) * 100)))
    pill_cls = _score_pill_class(float(media_10))
    bar_color = _score_color_10(float(media_10))
    return (
        '<div class="sdc-score-cell">'
        f'<span class="sdc-score-pill {pill_cls}">{_esc(f"{media_10:.2f}")}</span>'
        '<span class="sdc-spark-track">'
        f'<span class="sdc-spark-fill" style="display:block;width:{pct}%;background:{bar_color};"></span>'
        "</span>"
        "</div>"
    )


def delta_badge_html(delta_10: float | None) -> str:
    """Genera badge de diferencial entre ciclos (+0.65 / -0.40 / 0.00)."""
    if delta_10 is None:
        return '<span style="color:#94A3B8;">—</span>'
    if delta_10 > 0.005:
        return f'<span class="sdc-delta-pill sdc-delta-pos">+{delta_10:.2f}</span>'
    if delta_10 < -0.005:
        return f'<span class="sdc-delta-pill sdc-delta-neg">{delta_10:.2f}</span>'
    return '<span class="sdc-delta-pill sdc-delta-neu">0.00</span>'


def build_participation_html_table(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Genera la matriz HTML unificada de participación (sin scroll)."""
    areas = cuestionario["areas"]
    valid_area_ids = [a["id"] for a in areas]
    miembros = admin_data.get("miembros", [])
    respuestas = admin_data.get("respuestas", [])
    resumenes = admin_data.get("resumenes", [])

    resp_by_member_area: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for row in respuestas:
        key = (str(row["miembro"]), str(row["area_id"]))
        resp_by_member_area.setdefault(key, {})[str(row["item_id"])] = row

    resumen_by_member_area: dict[tuple[str, str], dict[str, Any]] = {
        (str(r["miembro"]), str(r["area_id"])): r for r in resumenes
    }

    total_assigned = 0
    total_completed = 0
    total_draft = 0
    members_with_assigned = 0
    members_completed = 0
    body_rows_html: list[str] = []

    for member in miembros:
        nombre = str(member.get("nombre", "")).strip()
        assigned_ids = normalize_areas_asignadas(member.get("areas_asignadas"), valid_area_ids)
        assigned_set = set(assigned_ids)
        member_done = 0

        if assigned_set:
            members_with_assigned += 1

        cells_html = [f'<td style="font-weight:700;color:#0B2239;white-space:nowrap;">{_esc(nombre)}</td>']

        for area in areas:
            area_id = area["id"]
            if area_id not in assigned_set:
                cells_html.append('<td class="center" title="No asignada"><span style="color:#94A3B8;">—</span></td>')
                continue

            total_assigned += 1
            resp_map = resp_by_member_area.get((nombre, area_id), {})
            res_map = resumen_by_member_area.get((nombre, area_id))
            status = get_area_status(area, resp_map, res_map)
            if status == "completada":
                member_done += 1
                total_completed += 1
                cells_html.append(
                    '<td class="center" title="Completada">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#059669;">check_circle</span>'
                    "</td>"
                )
            elif status == "borrador":
                total_draft += 1
                cells_html.append(
                    '<td class="center" title="Borrador">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#D97706;">edit_note</span>'
                    "</td>"
                )
            else:
                cells_html.append(
                    '<td class="center" title="Pendiente">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#94A3B8;">schedule</span>'
                    "</td>"
                )

        if assigned_set and member_done == len(assigned_set):
            members_completed += 1

        cells_html.append(
            f'<td class="center"><span class="sdc-score-pill sdc-score-exc">{member_done}/{len(assigned_set)}</span></td>'
        )
        body_rows_html.append(f"<tr>{''.join(cells_html)}</tr>")

    header_cells = ["<th>Miembro</th>"]
    for area in areas:
        header_cells.append(f'<th class="center" title="{_esc(area["nombre"])}">{_esc(area["id"])}</th>')
    header_cells.append('<th class="center">Progreso</th>')

    table_html = (
        '<div class="sdc-table-wrap">'
        '<table class="sdc-table">'
        f"<thead><tr>{''.join(header_cells)}</tr></thead>"
        f"<tbody>{''.join(body_rows_html)}</tbody>"
        "</table>"
        "</div>"
    )

    participation_pct = round((total_completed / total_assigned) * 100) if total_assigned > 0 else 0
    stats = {
        "total_members": len(miembros),
        "members_with_assigned": members_with_assigned,
        "members_completed": members_completed,
        "total_assigned": total_assigned,
        "total_completed": total_completed,
        "total_draft": total_draft,
        "participation_pct": participation_pct,
    }
    return table_html, stats


def _compute_single_cycle(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
) -> dict[str, Any]:
    escala: dict[int, str] = cuestionario["escala"]
    areas = cuestionario["areas"]
    areas_by_id = cuestionario["areas_by_id"]
    if selected_area_id != "ALL":
        areas = [a for a in areas if a["id"] == selected_area_id]

    respuestas = admin_data.get("respuestas", [])
    resumenes = admin_data.get("resumenes", [])
    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})
    plan_accion_all = admin_data.get("plan_accion", [])

    resp_by_item: dict[tuple[str, str], list[dict[str, Any]]] = {}
    evaluadores_by_area: dict[str, set[str]] = {}
    for r in respuestas:
        area_id = str(r["area_id"])
        item_id = str(r["item_id"])
        resp_by_item.setdefault((area_id, item_id), []).append(r)
        evaluadores_by_area.setdefault(area_id, set()).add(str(r["miembro"]))

    resumen_by_area: dict[str, list[dict[str, Any]]] = {}
    for res in resumenes:
        area_id = str(res["area_id"])
        resumen_by_area.setdefault(area_id, []).append(res)
        evaluadores_by_area.setdefault(area_id, set()).add(str(res["miembro"]))

    area_blocks: list[dict[str, Any]] = []
    area_summary_rows: list[dict[str, Any]] = []
    critical_items: list[dict[str, Any]] = []
    all_notas_10: list[float] = []
    total_respuestas = 0

    for area in areas:
        area_id = area["id"]
        area_nombre = area["nombre"]
        area_notas_10: list[float] = []
        area_resp_count = 0
        area_critical_count = 0
        items_data: list[dict[str, Any]] = []

        for item in area["items"]:
            item_id = item["id"]
            item_resps = resp_by_item.get((area_id, item_id), [])
            notas_10 = [
                to_scale_10(int(r["nota"]))
                for r in item_resps
                if r.get("nota") is not None and int(r["nota"]) in (1, 2, 3, 4)
            ]

            n = len(notas_10)
            media_10 = statistics.mean(notas_10) if n > 0 else None
            min_10 = min(notas_10) if n > 0 else None
            max_10 = max(notas_10) if n > 0 else None
            std_10 = statistics.pstdev(notas_10) if n >= 2 else (0.0 if n == 1 else None)

            area_notas_10.extend(notas_10)
            all_notas_10.extend(notas_10)
            area_resp_count += n
            total_respuestas += n

            is_low_mean = media_10 is not None and media_10 < CRITICAL_MEAN_10
            is_high_std = n >= 2 and std_10 is not None and std_10 >= CRITICAL_STD_10
            is_critical = is_low_mean or is_high_std

            alert_reasons: list[str] = []
            if is_low_mean:
                alert_reasons.append(f"Media < {CRITICAL_MEAN_10:.1f} / 10")
            if is_high_std:
                alert_reasons.append(f"Discrepancia >= {CRITICAL_STD_10:.1f}")

            if is_critical:
                area_critical_count += 1

            motivos_list: list[dict[str, Any]] = []
            for r in item_resps:
                if r.get("nota") is None:
                    continue
                nota_val = int(r["nota"])
                if nota_val < 4:
                    motivo_txt = str(r.get("motivo") or "").strip()
                    if motivo_txt:
                        motivos_list.append(
                            {
                                "miembro": str(r.get("miembro", "")).strip(),
                                "nota_4": nota_val,
                                "nota_10": to_scale_10(nota_val),
                                "escala_label": escala.get(nota_val, str(nota_val)),
                                "motivo": motivo_txt,
                            }
                        )
            motivos_list.sort(key=lambda m: (m["nota_10"], m["miembro"]))

            kpi_row = kpis_by_key.get((area_id, item_id))
            valor_kpi = str(kpi_row.get("valor_kpi") or "").strip() if kpi_row else ""

            item_summary = {
                "area_id": area_id,
                "area_nombre": area_nombre,
                "item_id": item_id,
                "texto": item["texto"],
                "kpi_label": item.get("kpi_label"),
                "valor_kpi": valor_kpi,
                "n": n,
                "media_10": media_10,
                "min_10": min_10,
                "max_10": max_10,
                "std_10": std_10,
                "delta_10": None,
                "is_critical": is_critical,
                "alert_reasons": alert_reasons,
                "motivos": motivos_list,
            }
            items_data.append(item_summary)
            if is_critical:
                critical_items.append(item_summary)

        area_media_10 = statistics.mean(area_notas_10) if area_notas_10 else None
        area_std_10 = (
            statistics.pstdev(area_notas_10)
            if len(area_notas_10) >= 2
            else (0.0 if len(area_notas_10) == 1 else None)
        )
        n_evaluadores = len(evaluadores_by_area.get(area_id, set()))

        area_resumenes = sorted(
            [
                {
                    "miembro": str(r.get("miembro", "")).strip(),
                    "debilidades": str(r.get("debilidades") or "").strip(),
                    "fortalezas": str(r.get("fortalezas") or "").strip(),
                    "completada": r.get("completada"),
                }
                for r in resumen_by_area.get(area_id, [])
                if str(r.get("debilidades") or "").strip()
                or str(r.get("fortalezas") or "").strip()
            ],
            key=lambda r: r["miembro"],
        )

        area_blocks.append(
            {
                "area_id": area_id,
                "area_nombre": area_nombre,
                "media_10": area_media_10,
                "std_10": area_std_10,
                "delta_10": None,
                "n_respuestas": area_resp_count,
                "n_evaluadores": n_evaluadores,
                "n_critical": area_critical_count,
                "items": items_data,
                "resumenes": area_resumenes,
            }
        )

        area_summary_rows.append(
            {
                "Código": area_id,
                "Área": area_nombre,
                "Media (/10)": round(area_media_10, 2) if area_media_10 is not None else None,
                "DT (/10)": round(area_std_10, 2) if area_std_10 is not None else None,
                "Respuestas": area_resp_count,
                "Evaluadores": n_evaluadores,
                "Ítems críticos": area_critical_count,
                "delta_10": None,
            }
        )

    plan_accion_filtered = []
    for act in plan_accion_all:
        act_area = str(act.get("area_id") or "")
        if selected_area_id != "ALL" and act_area != selected_area_id:
            continue
        area_name = areas_by_id.get(act_area, {}).get("nombre", act_area or "General")
        plan_accion_filtered.append(
            {
                "id": act.get("id"),
                "area_id": act_area,
                "area_nombre": area_name,
                "problema": str(act.get("problema") or "").strip(),
                "accion": str(act.get("accion") or "").strip(),
                "responsable": str(act.get("responsable") or "").strip(),
                "fecha_revision": str(act.get("fecha_revision") or "").strip(),
                "estado": str(act.get("estado") or "Pendiente").strip(),
            }
        )

    global_mean_10 = statistics.mean(all_notas_10) if all_notas_10 else None
    return {
        "areas": area_blocks,
        "area_summary_rows": area_summary_rows,
        "critical_items": critical_items,
        "plan_accion": plan_accion_filtered,
        "global_mean_10": global_mean_10,
        "total_respuestas": total_respuestas,
        "total_critical": len(critical_items),
    }


def compute_report_data(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
    compare_admin_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Agrega resultados sobre 10 y calcula diferenciales opcionales frente a otro ciclo."""
    current = _compute_single_cycle(cuestionario, admin_data, selected_area_id=selected_area_id)
    current["has_comparison"] = False
    current["compare_ciclo"] = None
    current["global_delta_10"] = None
    current["compare_area_means"] = {}

    if not compare_admin_data:
        return current

    prev = _compute_single_cycle(cuestionario, compare_admin_data, selected_area_id=selected_area_id)
    prev_area_map = {a["area_id"]: a for a in prev["areas"]}
    prev_item_map = {
        (a["area_id"], it["item_id"]): it
        for a in prev["areas"]
        for it in a["items"]
    }

    current["has_comparison"] = True
    current["compare_ciclo"] = str(compare_admin_data.get("ciclo") or "Ciclo de referencia")
    current["compare_area_means"] = {
        aid: (round(a["media_10"], 2) if a["media_10"] is not None else None)
        for aid, a in prev_area_map.items()
    }

    if current["global_mean_10"] is not None and prev["global_mean_10"] is not None:
        current["global_delta_10"] = current["global_mean_10"] - prev["global_mean_10"]

    for area in current["areas"]:
        prev_a = prev_area_map.get(area["area_id"])
        if prev_a and area["media_10"] is not None and prev_a["media_10"] is not None:
            area["delta_10"] = area["media_10"] - prev_a["media_10"]
        for item in area["items"]:
            prev_it = prev_item_map.get((area["area_id"], item["item_id"]))
            if prev_it and item["media_10"] is not None and prev_it["media_10"] is not None:
                item["delta_10"] = item["media_10"] - prev_it["media_10"]

    area_delta_idx = {a["area_id"]: a["delta_10"] for a in current["areas"]}
    for row in current["area_summary_rows"]:
        row["delta_10"] = area_delta_idx.get(row["Código"])

    return current


def build_area_breakdown_html_table(
    area_block: dict[str, Any],
    anonymous: bool,
    show_delta: bool = False,
) -> str:
    """Tabla HTML unificada del desglose por área con sparkbars, KPI chips y motivos."""
    delta_th = '<th class="center" style="width:9%;">Δ Ciclo</th>' if show_delta else ""
    rows_html: list[str] = []

    for idx, item in enumerate(area_block["items"], start=1):
        minmax = (
            f"{item['min_10']:.1f} – {item['max_10']:.1f}"
            if item["min_10"] is not None
            else "—"
        )
        spark_cell = score_pill_and_sparkbar_html(item["media_10"])

        if item["kpi_label"]:
            kpi_val = item["valor_kpi"] if item["valor_kpi"] else "Pendiente de registro"
            kpi_cell = (
                f'<div class="sdc-kpi-chip">'
                f'<strong style="color:#0B2239;">{_esc(item["kpi_label"])}:</strong> {_esc(kpi_val)}'
                f"</div>"
            )
        else:
            kpi_cell = '<span style="color:#94A3B8;">—</span>'

        if item["motivos"]:
            items_li = []
            for m in item["motivos"]:
                autor = "Anónimo" if anonymous else m["miembro"]
                nota_str = f"{m['nota_10']:.1f}/10"
                items_li.append(
                    "<li>"
                    f"<strong>{_esc(nota_str)} ({_esc(autor)}):</strong> "
                    f"{_esc(m['motivo'])}"
                    "</li>"
                )
            motivos_cell = f'<ul class="sdc-motivo-list">{"".join(items_li)}</ul>'
        else:
            motivos_cell = '<span style="color:#94A3B8;">Sin observaciones</span>'

        delta_td = f'<td class="center">{delta_badge_html(item.get("delta_10"))}</td>' if show_delta else ""

        rows_html.append(
            "<tr>"
            f"<td>"
            f"<div style='font-weight:800;color:#0B2239;font-size:0.76rem;margin-bottom:2px;'>"
            f"{idx:02d} · {_esc(item['item_id'])}</div>"
            f"<div style='color:#0F172A;line-height:1.4;'>{_esc(item['texto'])}</div>"
            f"</td>"
            f"<td>{spark_cell}</td>"
            f'<td class="center" style="white-space:nowrap;color:#475569;font-weight:600;">{_esc(minmax)}</td>'
            f"{delta_td}"
            f"<td>{kpi_cell}</td>"
            f"<td>{motivos_cell}</td>"
            "</tr>"
        )

    return (
        '<div class="sdc-table-wrap">'
        '<table class="sdc-table">'
        "<thead><tr>"
        '<th style="width:33%;"># / Afirmación</th>'
        '<th style="width:15%;">Media (/10)</th>'
        '<th class="center" style="width:10%;">Mín – Máx</th>'
        f"{delta_th}"
        '<th style="width:19%;">KPI Objetivo</th>'
        '<th style="width:23%;">Motivos (&lt; 4)</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
        "</div>"
    )


def build_plan_accion_html_table(plan_items: list[dict[str, Any]]) -> str:
    """Tabla HTML unificada para el Plan de Acción."""
    rows_html: list[str] = []
    for idx, p in enumerate(plan_items, start=1):
        estado = p["estado"]
        if estado == "Completado":
            badge_cls = "sdc-pill sdc-pill-green"
        elif estado == "En curso":
            badge_cls = "sdc-pill sdc-pill-amber"
        else:
            badge_cls = "sdc-pill sdc-pill-red"

        rows_html.append(
            "<tr>"
            f'<td class="center" style="font-weight:700;color:#64748B;">{idx:02d}</td>'
            f'<td><span class="sdc-area-chip-code">{_esc(p["area_id"] or "General")}</span></td>'
            f'<td style="white-space:pre-line;">{_esc(p["problema"])}</td>'
            f'<td style="white-space:pre-line;">{_esc(p["accion"])}</td>'
            f'<td>{_esc(p["responsable"] or "—")}</td>'
            f'<td class="center" style="white-space:nowrap;">{_esc(p["fecha_revision"] or "—")}</td>'
            f'<td class="center"><span class="{badge_cls}" style="padding:3px 10px;font-size:0.74rem;">{_esc(estado)}</span></td>'
            "</tr>"
        )

    return (
        '<div class="sdc-table-wrap">'
        '<table class="sdc-table">'
        "<thead><tr>"
        '<th class="center" style="width:5%;">#</th>'
        '<th style="width:9%;">Área</th>'
        '<th style="width:26%;">Problema detectado</th>'
        '<th style="width:30%;">Acción acordada</th>'
        '<th style="width:12%;">Responsable</th>'
        '<th class="center" style="width:9%;">Revisión</th>'
        '<th class="center" style="width:9%;">Estado</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
        "</div>"
    )


# ====================================================================
# GRÁFICOS PLOTLY (ESCALA 10 + COMPARATIVA OPCIONAL)
# ====================================================================

def build_area_bar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico 1: Barras horizontales ordenadas (escala 0–10) con serie comparativa opcional."""
    rows = [r for r in report_data["area_summary_rows"] if r["Media (/10)"] is not None]
    fig = go.Figure()

    if not rows:
        fig.add_annotation(
            text="Sin evaluaciones registradas en este periodo",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=13, color="#64748B", family="Plus Jakarta Sans"),
        )
        fig.update_layout(height=300, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        return fig

    sorted_rows = sorted(rows, key=lambda r: float(r["Media (/10)"]))
    labels = [f"{r['Código']} · {r['Área']}" for r in sorted_rows]
    values = [float(r["Media (/10)"]) for r in sorted_rows]
    colors = [_score_color_10(v) for v in values]

    has_cmp = bool(report_data.get("has_comparison"))
    cmp_means = report_data.get("compare_area_means", {})
    cmp_label = str(report_data.get("compare_ciclo") or "Ciclo anterior")

    if has_cmp:
        prev_vals = [
            float(cmp_means[r["Código"]]) if cmp_means.get(r["Código"]) is not None else 0.0
            for r in sorted_rows
        ]
        prev_texts = [
            f"{cmp_means[r['Código']]:.1f}" if cmp_means.get(r["Código"]) is not None else "—"
            for r in sorted_rows
        ]
        fig.add_trace(
            go.Bar(
                x=prev_vals,
                y=labels,
                orientation="h",
                name=cmp_label,
                marker=dict(color=SDC_SLATE, line=dict(width=0)),
                text=prev_texts,
                textposition="outside",
                textfont=dict(size=10.5, color="#64748B", family="Plus Jakarta Sans"),
                hovertemplate="<b>%{y}</b><br>" + f"{_esc(cmp_label)}: " + "%{x:.2f} / 10<extra></extra>",
            )
        )

    fig.add_trace(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            name="Ciclo actual",
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{v:.1f} / 10" for v in values],
            textposition="outside",
            textfont=dict(size=11.5, color=SDC_NAVY, family="Plus Jakarta Sans"),
            hovertemplate="<b>%{y}</b><br>Ciclo actual: %{x:.2f} / 10<extra></extra>",
        )
    )

    fig.add_vline(
        x=CRITICAL_MEAN_10,
        line_dash="dot",
        line_color=SDC_NAVY,
        line_width=1.8,
        annotation_text="Estándar 7.5",
        annotation_position="top right",
        annotation_font=dict(size=11, color=SDC_NAVY, family="Plus Jakarta Sans"),
    )
    fig.update_layout(
        title=dict(
            text="Rendimiento por Área (sobre 10)",
            font=dict(size=15, color=SDC_NAVY, family="Plus Jakarta Sans"),
        ),
        font=dict(family="Plus Jakarta Sans, Inter, sans-serif", color="#0F172A"),
        barmode="group" if has_cmp else "relative",
        xaxis=dict(
            range=[0, 11.5],
            tickvals=[0, 2.5, 5.0, 7.5, 10.0],
            gridcolor="#E2E8F0",
            zeroline=False,
            title="Puntuación media (/ 10)",
        ),
        yaxis=dict(automargin=True, tickfont=dict(size=11.5)),
        height=max(330, (48 if has_cmp else 40) * len(sorted_rows) + 95),
        margin=dict(l=12, r=28, t=54, b=38),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=has_cmp,
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1.0),
    )
    return fig


def build_area_radar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico 2: Perfil Equilibrado del Cuerpo Técnico (Radar 0–10) con comparativa opcional."""
    rows = [r for r in report_data["area_summary_rows"] if r["Media (/10)"] is not None]
    fig = go.Figure()

    if len(rows) < 3:
        fig.add_annotation(
            text="Se requieren al menos 3 áreas con respuestas para el perfil radar",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=13, color="#64748B", family="Plus Jakarta Sans"),
        )
        fig.update_layout(height=360, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        return fig

    theta = [r["Código"] for r in rows] + [rows[0]["Código"]]
    values = [float(r["Media (/10)"]) for r in rows] + [float(rows[0]["Media (/10)"])]
    ref_vals = [CRITICAL_MEAN_10] * len(theta)

    fig.add_trace(
        go.Scatterpolar(
            r=ref_vals,
            theta=theta,
            mode="lines",
            name="Referencia 7.5 / 10",
            line=dict(color=SDC_RED, dash="dot", width=1.5),
            hoverinfo="skip",
        )
    )

    if report_data.get("has_comparison"):
        cmp_means = report_data.get("compare_area_means", {})
        cmp_label = str(report_data.get("compare_ciclo") or "Ciclo anterior")
        prev_values = [
            float(cmp_means[r["Código"]]) if cmp_means.get(r["Código"]) is not None else 0.0
            for r in rows
        ]
        prev_values.append(prev_values[0])
        fig.add_trace(
            go.Scatterpolar(
                r=prev_values,
                theta=theta,
                mode="lines+markers",
                name=cmp_label,
                line=dict(color=SDC_SLATE, dash="dash", width=2.0),
                marker=dict(size=5, color=SDC_SLATE),
                hovertemplate="<b>%{theta}</b><br>" + f"{_esc(cmp_label)}: " + "%{r:.2f} / 10<extra></extra>",
            )
        )

    fig.add_trace(
        go.Scatterpolar(
            r=values,
            theta=theta,
            fill="toself",
            fillcolor="rgba(45, 169, 225, 0.25)",
            line=dict(color=SDC_CELESTE, width=2.5),
            marker=dict(size=7, color=SDC_NAVY),
            name="Ciclo actual",
            hovertemplate="<b>%{theta}</b><br>Media: %{r:.2f} / 10<extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="Perfil Equilibrado del Cuerpo Técnico",
            font=dict(size=15, color=SDC_NAVY, family="Plus Jakarta Sans"),
        ),
        font=dict(family="Plus Jakarta Sans, Inter, sans-serif", color="#0F172A"),
        polar=dict(
            bgcolor="rgba(244, 247, 250, 0.55)",
            radialaxis=dict(
                visible=True,
                range=[0, 10],
                tickvals=[2.5, 5.0, 7.5, 10.0],
                gridcolor="#CBD5E1",
                tickfont=dict(size=10),
            ),
            angularaxis=dict(gridcolor="#CBD5E1", tickfont=dict(size=11.5, color=SDC_NAVY)),
        ),
        height=390,
        margin=dict(l=38, r=38, t=56, b=46),
        paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=-0.18, xanchor="center", x=0.5),
    )
    return fig


def build_consensus_scatter_chart(
    report_data: dict[str, Any],
    selected_area_id: str = "ALL",
) -> go.Figure:
    """Gráfico 3: Matriz de Consenso vs. Rendimiento (Media /10 vs. Desviación típica)."""
    fig = go.Figure()
    points: list[dict[str, Any]] = []

    if selected_area_id == "ALL":
        for area in report_data["areas"]:
            if area["media_10"] is not None and area["std_10"] is not None:
                points.append(
                    {
                        "label": area["area_id"],
                        "full_name": f"{area['area_id']} · {area['area_nombre']}",
                        "x": float(area["media_10"]),
                        "y": float(area["std_10"]),
                        "size": max(14, min(36, 10 + area["n_respuestas"])),
                        "n": area["n_respuestas"],
                    }
                )
        subtitle_scope = "por Áreas"
    else:
        for area in report_data["areas"]:
            for it in area["items"]:
                if it["media_10"] is not None and it["std_10"] is not None:
                    points.append(
                        {
                            "label": it["item_id"],
                            "full_name": f"{it['item_id']} · {it['texto'][:60]}",
                            "x": float(it["media_10"]),
                            "y": float(it["std_10"]),
                            "size": max(14, min(34, 10 + it["n"] * 2)),
                            "n": it["n"],
                        }
                    )
        subtitle_scope = f"por Ítems ({selected_area_id})"

    if not points:
        fig.add_annotation(
            text="Sin datos suficientes para analizar consenso y rendimiento",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=13, color="#64748B", family="Plus Jakarta Sans"),
        )
        fig.update_layout(height=340, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        return fig

    y_max = max(4.2, max(p["y"] for p in points) + 0.6)

    fig.add_shape(
        type="rect", x0=CRITICAL_MEAN_10, x1=10.3, y0=0, y1=CRITICAL_STD_10,
        fillcolor="rgba(45, 169, 225, 0.08)", line_width=0, layer="below",
    )
    fig.add_shape(
        type="rect", x0=0, x1=CRITICAL_MEAN_10, y0=CRITICAL_STD_10, y1=y_max,
        fillcolor="rgba(224, 30, 38, 0.07)", line_width=0, layer="below",
    )
    fig.add_vline(x=CRITICAL_MEAN_10, line_dash="dot", line_color="#94A3B8", line_width=1.4)
    fig.add_hline(y=CRITICAL_STD_10, line_dash="dot", line_color="#94A3B8", line_width=1.4)

    colors = [
        SDC_RED if (p["x"] < CRITICAL_MEAN_10 or p["y"] >= CRITICAL_STD_10) else SDC_CELESTE
        for p in points
    ]

    fig.add_trace(
        go.Scatter(
            x=[p["x"] for p in points],
            y=[p["y"] for p in points],
            mode="markers+text",
            text=[p["label"] for p in points],
            textposition="top center",
            textfont=dict(size=10.5, color=SDC_NAVY, family="Plus Jakarta Sans"),
            marker=dict(
                size=[p["size"] for p in points],
                color=colors,
                opacity=0.88,
                line=dict(color=SDC_NAVY, width=1.2),
            ),
            customdata=[[p["full_name"], p["n"]] for p in points],
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Media: %{x:.2f} / 10<br>"
                "Discrepancia (DT): %{y:.2f}<br>"
                "Respuestas: %{customdata[1]}<extra></extra>"
            ),
        )
    )

    fig.add_annotation(
        x=9.8, y=0.25, text="Fortaleza con consenso", showarrow=False,
        xanchor="right", font=dict(size=10.5, color="#0369A1"),
    )
    fig.add_annotation(
        x=0.4, y=y_max - 0.25, text="Riesgo crítico + Discrepancia", showarrow=False,
        xanchor="left", font=dict(size=10.5, color=SDC_RED),
    )

    fig.update_layout(
        title=dict(
            text=f"Matriz de Consenso vs. Rendimiento ({subtitle_scope})",
            font=dict(size=15, color=SDC_NAVY, family="Plus Jakarta Sans"),
        ),
        font=dict(family="Plus Jakarta Sans, Inter, sans-serif", color="#0F172A"),
        xaxis=dict(
            range=[0, 10.4],
            tickvals=[0, 2.5, 5.0, 7.5, 10.0],
            gridcolor="#E2E8F0",
            title="Nota media (/ 10)",
        ),
        yaxis=dict(
            range=[-0.1, y_max],
            gridcolor="#E2E8F0",
            title="Discrepancia interna (Desviación típica)",
        ),
        height=390,
        margin=dict(l=16, r=20, t=54, b=42),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    return fig


# ====================================================================
# INFORME HTML EDITORIAL (PÁGINA 1 RESUMEN + 1 PÁGINA/ÁREA + PLAN)
# ====================================================================

def generate_html_report(
    report_data: dict[str, Any],
    anonymous: bool,
    filter_label: str,
    titulo_evaluacion: str = "Evaluación del Cuerpo Técnico",
    ciclo: str = "",
    escudo_b64: str | None = None,
) -> str:
    """Genera informe HTML editorial listo para PDF, sin emojis, con sparkbars y saltos por área."""
    generated_at = datetime.now().strftime("%d/%m/%Y %H:%M")
    mode_label = "Modo anónimo (identidades ocultas)" if anonymous else "Modo nominal"
    ciclo_label = ciclo or "Periodo activo"
    has_cmp = bool(report_data.get("has_comparison"))
    cmp_ciclo = str(report_data.get("compare_ciclo") or "")

    if escudo_b64:
        logo_html = (
            f'<img src="data:image/png;base64,{escudo_b64}" alt="SD Compostela" '
            f'style="width:62px;height:62px;object-fit:contain;flex-shrink:0;" />'
        )
    else:
        logo_html = (
            '<div style="width:56px;height:56px;border-radius:50%;background:#FFFFFF;color:#0B2239;'
            'display:flex;align-items:center;justify-content:center;font-weight:800;font-size:17px;">SDC</div>'
        )

    cmp_header_line = (
        f" · Comparado con: <strong>{_esc(cmp_ciclo)}</strong>"
        if has_cmp and cmp_ciclo
        else ""
    )

    # Página 1: Resumen Ejecutivo (4 tarjetas KPI + Tabla Resumen de Áreas)
    global_delta_html = delta_badge_html(report_data.get("global_delta_10")) if has_cmp else ""
    summary_delta_th = '<th class="center" style="width:10%;">Δ Ciclo</th>' if has_cmp else ""
    summary_rows_html: list[str] = []

    for row in report_data["area_summary_rows"]:
        media = row["Media (/10)"]
        crit = row["Ítems críticos"]
        estado_badge = (
            f'<span class="sdc-pill sdc-pill-red" style="padding:2px 9px;font-size:0.72rem;">{_esc(crit)} alertas</span>'
            if crit > 0
            else (
                '<span class="sdc-pill sdc-pill-green" style="padding:2px 9px;font-size:0.72rem;">Correcto</span>'
                if media is not None
                else '<span style="color:#94A3B8;">Sin datos</span>'
            )
        )
        delta_td = f'<td class="center">{delta_badge_html(row.get("delta_10"))}</td>' if has_cmp else ""
        summary_rows_html.append(
            "<tr>"
            f"<td><strong>{_esc(row['Código'])}</strong></td>"
            f"<td>{_esc(row['Área'])}</td>"
            f"<td>{score_pill_and_sparkbar_html(media)}</td>"
            f'<td class="num">{_esc(_fmt_10(row["DT (/10)"]))}</td>'
            f"{delta_td}"
            f'<td class="num">{_esc(row["Respuestas"])}</td>'
            f'<td class="num">{_esc(row["Evaluadores"])}</td>'
            f'<td class="center">{estado_badge}</td>'
            "</tr>"
        )

    # Páginas siguientes: una por área (page-break-before: always en impresión)
    areas_pages_html: list[str] = []
    for area in report_data["areas"]:
        area_table_html = build_area_breakdown_html_table(
            area,
            anonymous=anonymous,
            show_delta=has_cmp,
        )
        area_delta_pill = (
            f" · Evolución: {delta_badge_html(area.get('delta_10'))}"
            if has_cmp
            else ""
        )

        if area["resumenes"]:
            deb_cards = []
            fort_cards = []
            for idx, res in enumerate(area["resumenes"], start=1):
                autor = f"Evaluador {idx}" if anonymous else res["miembro"]
                if res["debilidades"]:
                    deb_cards.append(
                        "<div class='text-card'>"
                        f"<div class='card-author'>{_esc(autor)}</div>"
                        f"<div class='pre'>{_esc(res['debilidades'])}</div>"
                        "</div>"
                    )
                if res["fortalezas"]:
                    fort_cards.append(
                        "<div class='text-card'>"
                        f"<div class='card-author'>{_esc(autor)}</div>"
                        f"<div class='pre'>{_esc(res['fortalezas'])}</div>"
                        "</div>"
                    )
            resumen_html = (
                "<div class='two-cols'>"
                "<div>"
                "<h3>Debilidades / Aspectos a mejorar + Propuesta de correcciones</h3>"
                + ("".join(deb_cards) if deb_cards else "<p class='muted'>Sin registros.</p>")
                + "</div>"
                "<div>"
                "<h3>Fortalezas / Aspectos a mantener + Propuesta de refuerzo</h3>"
                + ("".join(fort_cards) if fort_cards else "<p class='muted'>Sin registros.</p>")
                + "</div>"
                "</div>"
            )
        else:
            resumen_html = "<p class='muted'>Sin síntesis cualitativas registradas en esta área.</p>"

        areas_pages_html.append(
            "<section class='area-page'>"
            "<div class='area-header'>"
            f"<h2>{_esc(area['area_id'])} · {_esc(area['area_nombre'])}</h2>"
            f"<div class='area-meta'>Media: <strong>{_esc(_fmt_10(area['media_10']))} / 10</strong>"
            f"{area_delta_pill} · "
            f"Respuestas: <strong>{_esc(area['n_respuestas'])}</strong> · "
            f"Evaluadores: <strong>{_esc(area['n_evaluadores'])}</strong></div>"
            "</div>"
            f"{area_table_html}"
            f"{resumen_html}"
            "</section>"
        )

    # Última sección: Alertas Críticas + Plan de Acción
    if report_data["critical_items"]:
        crit_cards = []
        for item in report_data["critical_items"]:
            reasons = " · ".join(item["alert_reasons"])
            crit_cards.append(
                "<div class='alert-card'>"
                "<div class='alert-head'>"
                "<span class='material-symbols-rounded' style='font-size:16px;color:#E01E26;vertical-align:middle;'>warning</span> "
                f"<strong>{_esc(item['item_id'])}</strong> · {_esc(item['area_nombre'])} "
                f"<span class='sdc-pill sdc-pill-red' style='padding:2px 8px;font-size:10px;'>{_esc(reasons)}</span>"
                "</div>"
                f"<div class='alert-text'>{_esc(item['texto'])}</div>"
                f"<div class='alert-meta'>Media: <strong>{_esc(_fmt_10(item['media_10']))} / 10</strong>"
                f" | Discrepancia (DT): <strong>{_esc(_fmt_10(item['std_10']))}</strong>"
                f" | N: <strong>{_esc(item['n'])}</strong></div>"
                "</div>"
            )
        alerts_html = "".join(crit_cards)
    else:
        alerts_html = "<p class='muted'>No se detectaron puntos críticos bajo los umbrales establecidos.</p>"

    plan_items = report_data.get("plan_accion", [])
    plan_table_html = (
        build_plan_accion_html_table(plan_items)
        if plan_items
        else "<p class='muted'>Sin acuerdos registrados para este ámbito.</p>"
    )

    areas_evaluated_count = sum(
        1 for r in report_data["area_summary_rows"] if r["Media (/10)"] is not None
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SD Compostela · {_esc(titulo_evaluacion)}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet" />
  <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400..600,0..1,-50..200" rel="stylesheet" />
  <style>
    :root {{
      --navy: #0B2239;
      --blue: #2DA9E1;
      --red: #E01E26;
      --gold: #F2C21A;
      --ink: #0F172A;
      --muted: #64748B;
      --line: #E2E8F0;
      --bg-soft: #F4F7FA;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      color: var(--ink);
      background: #FFFFFF;
      margin: 0;
      padding: 20px;
      line-height: 1.45;
      font-size: 12px;
    }}
    .material-symbols-rounded {{
      font-family: 'Material Symbols Rounded';
      font-weight: 500;
      font-style: normal;
      display: inline-block;
      line-height: 1;
    }}
    .container {{ max-width: 1080px; margin: 0 auto; }}
    header.club-header {{
      background: linear-gradient(125deg, #0B2239 0%, #143554 55%, #1B6DA8 100%);
      color: #FFFFFF;
      border-radius: 14px;
      border-bottom: 4px solid var(--blue);
      padding: 20px 24px;
      margin-bottom: 18px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 14px;
      position: relative;
      overflow: hidden;
    }}
    header.club-header::before {{
      content: "";
      position: absolute;
      top: 0; left: 0; right: 0;
      height: 3px;
      background: linear-gradient(90deg, var(--gold) 0%, var(--blue) 50%, transparent 100%);
    }}
    .club-left {{ display: flex; align-items: center; gap: 15px; }}
    .club-kicker {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: #93D5F6; font-weight: 700; }}
    h1 {{ margin: 2px 0 4px 0; font-size: 20px; color: #FFFFFF; font-weight: 800; }}
    .meta-line {{ color: rgba(255,255,255,0.9); font-size: 12px; }}
    .meta-right {{ text-align: right; font-size: 11.5px; color: rgba(255,255,255,0.9); }}
    h2 {{ font-size: 15.5px; color: var(--navy); margin: 14px 0 10px 0; break-after: avoid; border-left: 4px solid var(--blue); padding-left: 9px; font-weight: 800; }}
    h3 {{ font-size: 12.5px; color: var(--ink); margin: 12px 0 7px 0; break-after: avoid; font-weight: 700; }}
    .kpis-bar {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }}
    .kpi-card {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-top: 3px solid var(--blue);
      border-radius: 12px;
      padding: 11px 14px;
      break-inside: avoid;
    }}
    .kpi-card.is-red {{ border-top-color: var(--red); }}
    .kpi-card .label {{ font-size: 10.5px; color: var(--muted); text-transform: uppercase; font-weight: 700; letter-spacing: 0.04em; }}
    .kpi-card .value {{ font-size: 19px; font-weight: 800; color: var(--navy); margin-top: 4px; font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}

    .sdc-table-wrap {{
      border: 1px solid var(--line);
      border-radius: 12px;
      overflow: hidden;
      margin-bottom: 14px;
    }}
    table.sdc-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 11.3px;
      font-variant-numeric: tabular-nums;
    }}
    table.sdc-table thead {{ display: table-header-group; }}
    table.sdc-table thead th {{
      background: var(--navy);
      color: #FFFFFF;
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      padding: 8px 8px;
      text-align: left;
      border-bottom: 2px solid var(--blue);
    }}
    table.sdc-table thead th.center, table.sdc-table tbody td.center {{ text-align: center; }}
    table.sdc-table thead th.num, table.sdc-table tbody td.num {{ text-align: right; white-space: nowrap; }}
    table.sdc-table tbody td {{
      padding: 7px 8px;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }}
    table.sdc-table tbody tr {{ break-inside: avoid; }}
    table.sdc-table tbody tr:last-child td {{ border-bottom: none; }}

    .sdc-score-cell {{ display: inline-flex; align-items: center; gap: 7px; white-space: nowrap; }}
    .sdc-score-pill {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10.5px; font-weight: 700; }}
    .sdc-score-exc {{ background: #EBF7FD; color: #0B2239; border: 1px solid #2DA9E1; }}
    .sdc-score-ok {{ background: #F0F9FF; color: #0369A1; border: 1px solid #BAE6FD; }}
    .sdc-score-warn {{ background: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }}
    .sdc-score-crit {{ background: #FEF2F2; color: #E01E26; border: 1px solid #FECACA; }}
    .sdc-spark-track {{ display: inline-block; width: 64px; height: 6px; background: #E2E8F0; border-radius: 999px; overflow: hidden; }}
    .sdc-spark-fill {{ height: 100%; border-radius: 999px; }}

    .sdc-delta-pill {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10px; font-weight: 700; white-space: nowrap; }}
    .sdc-delta-pos {{ background: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0; }}
    .sdc-delta-neg {{ background: #FEF2F2; color: #E01E26; border: 1px solid #FECACA; }}
    .sdc-delta-neu {{ background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }}

    .sdc-pill {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 700; white-space: nowrap; }}
    .sdc-pill-green {{ background: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0; }}
    .sdc-pill-amber {{ background: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; }}
    .sdc-pill-red {{ background: #FEF2F2; color: #E01E26; border: 1px solid #FECACA; }}
    .sdc-area-chip-code {{ font-weight: 800; color: #0B2239; background: #EBF7FD; border-radius: 999px; padding: 2px 7px; font-size: 10px; }}

    .sdc-kpi-chip {{ background: var(--bg-soft); border: 1px solid var(--line); border-radius: 6px; padding: 4px 7px; font-size: 10.5px; }}
    .sdc-motivo-list {{ margin: 0; padding-left: 15px; font-size: 10.5px; color: #334155; }}
    .sdc-motivo-list li {{ margin-bottom: 2px; }}

    .area-page {{ margin-top: 22px; }}
    .area-header {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px; break-after: avoid; margin-bottom: 8px; }}
    .area-meta {{ font-size: 11.5px; color: var(--muted); }}
    .two-cols {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 8px; }}
    .text-card {{ border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; margin-bottom: 8px; background: #FFFFFF; break-inside: avoid; }}
    .card-author {{ font-weight: 700; font-size: 10.8px; color: var(--blue); margin-bottom: 3px; }}
    .pre {{ white-space: pre-line; }}
    .muted {{ color: var(--muted); font-style: italic; }}
    .alert-card {{ background: #FEF2F2; border: 1px solid #FECACA; border-top: 3px solid var(--red); border-radius: 10px; padding: 9px 12px; margin-bottom: 8px; break-inside: avoid; }}
    .alert-head {{ margin-bottom: 3px; }}
    .alert-text {{ margin-bottom: 3px; }}
    .alert-meta {{ font-size: 10.5px; color: var(--muted); }}

    @page {{ size: A4; margin: 12mm; }}
    @media print {{
      body {{ padding: 0; font-size: 11px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
      .area-page {{ page-break-before: always; break-before: page; margin-top: 0; }}
      .closing-section {{ page-break-before: always; break-before: page; margin-top: 0; }}
      .two-cols {{ grid-template-columns: 1fr 1fr; }}
    }}
    @media (max-width: 700px) {{
      body {{ padding: 10px; }}
      .kpis-bar, .two-cols {{ grid-template-columns: 1fr; }}
      .meta-right {{ text-align: left; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <section class="summary-page">
      <header class="club-header">
        <div class="club-left">
          {logo_html}
          <div>
            <div class="club-kicker">SD Compostela · Dirección Deportiva</div>
            <h1>{_esc(titulo_evaluacion)}</h1>
            <div class="meta-line">
              Periodo: <strong>{_esc(ciclo_label)}</strong>{cmp_header_line} · Ámbito: <strong>{_esc(filter_label)}</strong> · {_esc(mode_label)}
            </div>
          </div>
        </div>
        <div class="meta-right">
          <div>Generado: <strong>{_esc(generated_at)}</strong></div>
          <div>Escala ejecutiva sobre 10</div>
        </div>
      </header>

      <div class="kpis-bar">
        <div class="kpi-card">
          <div class="label">Nota media global</div>
          <div class="value">{_esc(_fmt_10(report_data['global_mean_10']))} / 10 {global_delta_html}</div>
        </div>
        <div class="kpi-card">
          <div class="label">Áreas evaluadas</div>
          <div class="value">{_esc(areas_evaluated_count)} / {_esc(len(report_data['area_summary_rows']))}</div>
        </div>
        <div class="kpi-card">
          <div class="label">Respuestas recibidas</div>
          <div class="value">{_esc(report_data['total_respuestas'])}</div>
        </div>
        <div class="kpi-card {'is-red' if report_data['total_critical'] > 0 else ''}">
          <div class="label">Alertas críticas</div>
          <div class="value">{_esc(report_data['total_critical'])}</div>
        </div>
      </div>

      <h2>Resumen Ejecutivo por Área</h2>
      <div class="sdc-table-wrap">
        <table class="sdc-table">
          <thead>
            <tr>
              <th style="width:8%">Cód.</th>
              <th style="width:28%">Área</th>
              <th style="width:20%">Media (/10)</th>
              <th class="num" style="width:8%">DT</th>
              {summary_delta_th}
              <th class="num" style="width:8%">Resp.</th>
              <th class="num" style="width:8%">Eval.</th>
              <th class="center" style="width:12%">Estado</th>
            </tr>
          </thead>
          <tbody>{''.join(summary_rows_html)}</tbody>
        </table>
      </div>
    </section>

    {''.join(areas_pages_html)}

    <section class="closing-section">
      <h2>Alertas Críticas (Media &lt; 7.5 / 10 o Discrepancia &ge; 2.0)</h2>
      {alerts_html}
      <h2 style="margin-top:18px;">Plan de Acción (Acuerdos de Reunión)</h2>
      {plan_table_html}
    </section>
  </div>
</body>
</html>
"""


def generate_raw_csv(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
    anonymous: bool = False,
) -> bytes:
    """Exporta los datos brutos en CSV UTF-8 con BOM e incluye ciclo y nota sobre 10."""
    escala = cuestionario["escala"]
    areas_by_id = cuestionario["areas_by_id"]
    items_by_id = cuestionario["items_by_id"]
    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})
    resumen_by_key: dict[tuple[str, str], dict[str, Any]] = {
        (str(r["miembro"]), str(r["area_id"])): r for r in admin_data.get("resumenes", [])
    }

    respuestas = sorted(
        admin_data.get("respuestas", []),
        key=lambda r: (str(r.get("area_id", "")), str(r.get("item_id", "")), str(r.get("miembro", ""))),
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ciclo",
            "area_id",
            "area_nombre",
            "item_id",
            "item_texto",
            "miembro",
            "nota_1_4",
            "nota_sobre_10",
            "escala",
            "motivo",
            "kpi_label",
            "valor_kpi",
            "debilidades_area",
            "fortalezas_area",
            "completada",
            "updated_at",
        ]
    )

    for row in respuestas:
        area_id = str(row.get("area_id", ""))
        if selected_area_id != "ALL" and area_id != selected_area_id:
            continue

        item_id = str(row.get("item_id", ""))
        miembro_real = str(row.get("miembro", ""))
        nota = row.get("nota")
        nota_int = int(nota) if nota is not None else None
        nota_10 = f"{to_scale_10(nota_int):.2f}" if nota_int is not None else ""

        area_obj = areas_by_id.get(area_id, {})
        item_obj = items_by_id.get(item_id, {})
        kpi_row = kpis_by_key.get((area_id, item_id), {})
        resumen_row = resumen_by_key.get((miembro_real, area_id), {})

        writer.writerow(
            [
                str(row.get("ciclo") or admin_data.get("ciclo", "")),
                area_id,
                area_obj.get("nombre", ""),
                item_id,
                item_obj.get("texto", ""),
                "Anónimo" if anonymous else miembro_real,
                nota_int if nota_int is not None else "",
                nota_10,
                escala.get(nota_int, "") if nota_int is not None else "",
                str(row.get("motivo") or "").strip(),
                item_obj.get("kpi_label") or "",
                str(kpi_row.get("valor_kpi") or "").strip(),
                str(resumen_row.get("debilidades") or "").strip(),
                str(resumen_row.get("fortalezas") or "").strip(),
                resumen_row.get("completada", ""),
                str(row.get("updated_at") or ""),
            ]
        )

    return buffer.getvalue().encode("utf-8-sig")
