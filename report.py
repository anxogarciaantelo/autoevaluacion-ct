"""Analítica en escala sobre 10, matriz HTML sin scroll, 3 gráficos Plotly, HTML y CSV."""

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


def _esc(value: Any) -> str:
    """Escapa texto dinámico para prevenir inyección XSS."""
    return html.escape(str(value if value is not None else ""), quote=True)


def to_scale_10(nota_4: float) -> float:
    """Convierte puntuación de escala 1–4 a escala sobre 10 (1->2.5, 2->5.0, 3->7.5, 4->10.0)."""
    return (float(nota_4) / 4.0) * 10.0


def _fmt_10(value: float | None, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}" if value is not None else "—"


def build_participation_html_table(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Genera matriz HTML Miembros × Áreas a ancho completo sin scroll y métricas."""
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

        cells_html = [f"<td>{_esc(nombre)}</td>"]

        for area in areas:
            area_id = area["id"]
            if area_id not in assigned_set:
                cells_html.append('<td title="No asignada"><span style="color:#94A3B8;">—</span></td>')
                continue

            total_assigned += 1
            resp_map = resp_by_member_area.get((nombre, area_id), {})
            res_map = resumen_by_member_area.get((nombre, area_id))
            status = get_area_status(area, resp_map, res_map)
            if status == "completada":
                member_done += 1
                total_completed += 1
                cells_html.append(
                    '<td title="Completada">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#059669;">check_circle</span>'
                    "</td>"
                )
            elif status == "borrador":
                total_draft += 1
                cells_html.append(
                    '<td title="Borrador">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#D97706;">edit_note</span>'
                    "</td>"
                )
            else:
                cells_html.append(
                    '<td title="Pendiente">'
                    '<span class="material-symbols-rounded" style="font-size:19px;color:#94A3B8;">schedule</span>'
                    "</td>"
                )

        if assigned_set and member_done == len(assigned_set):
            members_completed += 1

        cells_html.append(
            f'<td><span class="sdc-prog-pill">{member_done}/{len(assigned_set)}</span></td>'
        )
        body_rows_html.append(f"<tr>{''.join(cells_html)}</tr>")

    header_cells = ["<th>Miembro</th>"]
    for area in areas:
        header_cells.append(f'<th title="{_esc(area["nombre"])}">{_esc(area["id"])}</th>')
    header_cells.append("<th>Progreso</th>")

    table_html = (
        '<div class="sdc-matrix-wrap">'
        '<table class="sdc-matrix">'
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


def compute_report_data(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
) -> dict[str, Any]:
    """Agrega resultados convertidos a escala sobre 10, alertas, motivos y plan de acción."""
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


def _color_for_score_10(score: float) -> str:
    if score < 6.0:
        return SDC_RED
    if score < 7.5:
        return SDC_AMBER_LIGHT
    if score < 9.0:
        return SDC_CELESTE
    return SDC_NAVY


def build_area_bar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico 1: Barras horizontales ordenadas por rendimiento (escala 0–10)."""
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
    colors = [_color_for_score_10(v) for v in values]

    fig.add_trace(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{v:.1f} / 10" for v in values],
            textposition="outside",
            textfont=dict(size=11.5, color=SDC_NAVY, family="Plus Jakarta Sans"),
            hovertemplate="<b>%{y}</b><br>Nota media: %{x:.2f} / 10<extra></extra>",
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
        xaxis=dict(
            range=[0, 11.4],
            tickvals=[0, 2.5, 5.0, 7.5, 10.0],
            gridcolor="#E2E8F0",
            zeroline=False,
            title="Puntuación media (/ 10)",
        ),
        yaxis=dict(automargin=True, tickfont=dict(size=11.5)),
        height=max(320, 40 * len(sorted_rows) + 95),
        margin=dict(l=12, r=28, t=52, b=38),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    return fig


def build_area_radar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico 2: Perfil Equilibrado del Cuerpo Técnico (Radar 0–10)."""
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
            line=dict(color=SDC_RED, dash="dot", width=1.6),
            hoverinfo="skip",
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
            name="Media del área",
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
        margin=dict(l=38, r=38, t=56, b=42),
        paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=-0.16, xanchor="center", x=0.5),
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

    # Cuadrantes sutiles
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


def generate_html_report(
    report_data: dict[str, Any],
    anonymous: bool,
    filter_label: str,
    titulo_evaluacion: str = "Evaluación del Cuerpo Técnico",
    ciclo: str = "",
    escudo_b64: str | None = None,
) -> str:
    """Genera informe HTML editorial SD Compostela sobre 10, cero emojis y @media print."""
    generated_at = datetime.now().strftime("%d/%m/%Y %H:%M")
    mode_label = "Modo anónimo (identidades ocultas)" if anonymous else "Modo nominal"
    ciclo_label = ciclo or "Periodo activo"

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

    summary_rows_html = []
    for row in report_data["area_summary_rows"]:
        media = row["Media (/10)"]
        media_str = _fmt_10(media)
        pct = min(100, max(0, round((media / 10.0) * 100))) if media is not None else 0
        bar_color = _color_for_score_10(media) if media is not None else "#CBD5E1"
        crit = row["Ítems críticos"]
        crit_badge = (
            f'<span class="badge badge-alert">{_esc(crit)}</span>'
            if crit > 0
            else '<span class="badge badge-ok">0</span>'
        )
        bar_html = (
            f"<div class='bar-track'><div class='bar-fill' style='width:{pct}%;background:{bar_color};'></div></div>"
            if media is not None
            else "<span class='muted'>—</span>"
        )
        summary_rows_html.append(
            "<tr>"
            f"<td><strong>{_esc(row['Código'])}</strong></td>"
            f"<td>{_esc(row['Área'])}</td>"
            f"<td>{bar_html}</td>"
            f"<td class='num'><strong>{_esc(media_str)} / 10</strong></td>"
            f"<td class='num'>{_esc(_fmt_10(row['DT (/10)']))}</td>"
            f"<td class='num'>{_esc(row['Respuestas'])}</td>"
            f"<td class='num'>{_esc(row['Evaluadores'])}</td>"
            f"<td class='num'>{crit_badge}</td>"
            "</tr>"
        )

    if report_data["critical_items"]:
        crit_cards = []
        for item in report_data["critical_items"]:
            reasons = " · ".join(item["alert_reasons"])
            crit_cards.append(
                "<div class='alert-card'>"
                f"<div class='alert-head'><span class='material-symbols-rounded' style='font-size:16px;color:#E01E26;vertical-align:middle;'>warning</span> "
                f"<strong>{_esc(item['item_id'])}</strong> · {_esc(item['area_nombre'])}"
                f" <span class='badge badge-alert'>{_esc(reasons)}</span></div>"
                f"<div class='alert-text'>{_esc(item['texto'])}</div>"
                f"<div class='alert-meta'>Media: <strong>{_esc(_fmt_10(item['media_10']))} / 10</strong>"
                f" | Discrepancia (DT): <strong>{_esc(_fmt_10(item['std_10']))}</strong>"
                f" | N: <strong>{_esc(item['n'])}</strong></div>"
                "</div>"
            )
        alerts_section_html = (
            "<section class='section'>"
            "<h2>Alertas Críticas (Media &lt; 7.5 / 10 o Discrepancia &ge; 2.0)</h2>"
            + "".join(crit_cards)
            + "</section>"
        )
    else:
        alerts_section_html = (
            "<section class='section'>"
            "<h2>Alertas Críticas</h2>"
            "<p class='muted'>No se detectaron puntos críticos bajo los umbrales establecidos.</p>"
            "</section>"
        )

    areas_sections_html = []
    for area in report_data["areas"]:
        item_rows = []
        motivos_blocks = []

        for item in area["items"]:
            minmax = (
                f"{_fmt_10(item['min_10'], 1)} / {_fmt_10(item['max_10'], 1)}"
                if item["min_10"] is not None
                else "—"
            )
            kpi_text = ""
            if item["kpi_label"]:
                kpi_val = item["valor_kpi"] if item["valor_kpi"] else "Sin registrar"
                kpi_text = (
                    f"<div class='kpi-line'><strong>KPI ({_esc(item['kpi_label'])}):</strong> "
                    f"{_esc(kpi_val)}</div>"
                )

            alert_cell = (
                f"<span class='badge badge-alert'>{_esc(' / '.join(item['alert_reasons']))}</span>"
                if item["is_critical"]
                else "<span class='badge badge-ok'>Correcto</span>"
            )

            item_rows.append(
                "<tr>"
                f"<td><strong>{_esc(item['item_id'])}</strong></td>"
                f"<td>{_esc(item['texto'])}{kpi_text}</td>"
                f"<td class='num'><strong>{_esc(_fmt_10(item['media_10']))}</strong></td>"
                f"<td class='num'>{_esc(minmax)}</td>"
                f"<td class='num'>{_esc(_fmt_10(item['std_10']))}</td>"
                f"<td class='num'>{_esc(item['n'])}</td>"
                f"<td>{alert_cell}</td>"
                "</tr>"
            )

            if item["motivos"]:
                motivo_entries = []
                for m in item["motivos"]:
                    autor = "Evaluador anónimo" if anonymous else m["miembro"]
                    motivo_entries.append(
                        "<li>"
                        f"<span class='nota-pill'>{_esc(_fmt_10(m['nota_10'], 1))} / 10 ({_esc(m['escala_label'])})</span> "
                        f"<strong>{_esc(autor)}:</strong> "
                        f"<span class='pre'>{_esc(m['motivo'])}</span>"
                        "</li>"
                    )
                motivos_blocks.append(
                    "<div class='motivo-box'>"
                    f"<div class='motivo-title'>{_esc(item['item_id'])} · {_esc(item['texto'])}</div>"
                    f"<ul>{''.join(motivo_entries)}</ul>"
                    "</div>"
                )

        if motivos_blocks:
            motivos_html = f"<h3>Observaciones registradas (puntuación inferior a 10)</h3>{''.join(motivos_blocks)}"
        else:
            motivos_html = "<h3>Observaciones registradas</h3><p class='muted'>Sin observaciones de mejora en esta área.</p>"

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

        areas_sections_html.append(
            "<section class='area-section'>"
            "<div class='area-header'>"
            f"<h2>{_esc(area['area_id'])} · {_esc(area['area_nombre'])}</h2>"
            f"<div class='area-meta'>Media: <strong>{_esc(_fmt_10(area['media_10']))} / 10</strong> · "
            f"Respuestas: <strong>{_esc(area['n_respuestas'])}</strong> · "
            f"Evaluadores: <strong>{_esc(area['n_evaluadores'])}</strong></div>"
            "</div>"
            "<table>"
            "<thead><tr>"
            "<th style='width:9%'>Cód.</th>"
            "<th style='width:46%'>Afirmación y KPI objetivo</th>"
            "<th style='width:9%' class='num'>Media (/10)</th>"
            "<th style='width:11%' class='num'>Mín/Máx</th>"
            "<th style='width:8%' class='num'>DT</th>"
            "<th style='width:5%' class='num'>N</th>"
            "<th style='width:12%'>Estado</th>"
            "</tr></thead>"
            f"<tbody>{''.join(item_rows)}</tbody>"
            "</table>"
            f"{motivos_html}"
            f"{resumen_html}"
            "</section>"
        )

    plan_items = report_data.get("plan_accion", [])
    if plan_items:
        plan_rows = []
        for p in plan_items:
            estado = p["estado"]
            estado_cls = (
                "badge-ok"
                if estado == "Completado"
                else ("badge-blue" if estado == "En curso" else "badge-alert")
            )
            plan_rows.append(
                "<tr>"
                f"<td><strong>{_esc(p['area_id'] or 'General')}</strong></td>"
                f"<td class='pre'>{_esc(p['problema'])}</td>"
                f"<td class='pre'>{_esc(p['accion'])}</td>"
                f"<td>{_esc(p['responsable'] or '—')}</td>"
                f"<td>{_esc(p['fecha_revision'] or '—')}</td>"
                f"<td><span class='badge {estado_cls}'>{_esc(estado)}</span></td>"
                "</tr>"
            )
        plan_html = (
            "<section class='area-section'>"
            "<h2>Plan de Acción (Acuerdos de Reunión)</h2>"
            "<table>"
            "<thead><tr>"
            "<th style='width:9%'>Área</th>"
            "<th style='width:27%'>Problema / Mejora</th>"
            "<th style='width:31%'>Acción acordada</th>"
            "<th style='width:13%'>Responsable</th>"
            "<th style='width:10%'>Revisión</th>"
            "<th style='width:10%'>Estado</th>"
            "</tr></thead>"
            f"<tbody>{''.join(plan_rows)}</tbody>"
            "</table>"
            "</section>"
        )
    else:
        plan_html = (
            "<section class='area-section'>"
            "<h2>Plan de Acción (Acuerdos de Reunión)</h2>"
            "<p class='muted'>Sin acuerdos registrados para este ámbito.</p>"
            "</section>"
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
      --line: #CBD5E1;
      --bg-soft: #F4F7FA;
      --alert-bg: #FEF2F2;
      --alert-line: #FECACA;
      --ok-bg: #ECFDF5;
      --ok-ink: #065F46;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      color: var(--ink);
      background: #FFFFFF;
      margin: 0;
      padding: 20px;
      line-height: 1.45;
      font-size: 12.5px;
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
      border-radius: 12px;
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
    h2 {{ font-size: 15.5px; color: var(--navy); margin: 16px 0 10px 0; break-after: avoid; border-left: 4px solid var(--blue); padding-left: 9px; font-weight: 800; }}
    h3 {{ font-size: 13px; color: var(--ink); margin: 12px 0 7px 0; break-after: avoid; font-weight: 700; }}
    .kpis-bar {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }}
    .kpi-card {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-top: 3px solid var(--blue);
      border-radius: 10px;
      padding: 11px 14px;
      break-inside: avoid;
    }}
    .kpi-card.is-red {{ border-top-color: var(--red); }}
    .kpi-card .label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; font-weight: 700; letter-spacing: 0.03em; }}
    .kpi-card .value {{ font-size: 21px; font-weight: 800; color: var(--navy); margin-top: 3px; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 11.7px; }}
    thead {{ display: table-header-group; }}
    th, td {{ border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }}
    th {{ background: var(--navy); color: #FFFFFF; font-weight: 700; }}
    tr {{ break-inside: avoid; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .bar-track {{ width: 100%; height: 9px; background: #E2E8F0; border-radius: 999px; overflow: hidden; margin-top: 4px; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10.5px; font-weight: 700; white-space: nowrap; }}
    .badge-alert {{ background: var(--alert-bg); color: var(--red); border: 1px solid var(--alert-line); }}
    .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
    .badge-blue {{ background: #EBF7FD; color: var(--navy); border: 1px solid #BAE6FD; }}
    .alert-card {{
      background: var(--alert-bg);
      border: 1px solid var(--alert-line);
      border-left: 4px solid var(--red);
      border-radius: 8px;
      padding: 8px 12px;
      margin-bottom: 8px;
      break-inside: avoid;
    }}
    .alert-head {{ margin-bottom: 3px; }}
    .alert-text {{ margin-bottom: 3px; }}
    .alert-meta {{ font-size: 11px; color: var(--muted); }}
    .area-section {{ margin-top: 20px; padding-top: 8px; border-top: 1px solid var(--line); }}
    .area-header {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px; break-after: avoid; }}
    .area-meta {{ font-size: 12px; color: var(--muted); }}
    .kpi-line {{ margin-top: 5px; font-size: 11px; color: var(--muted); background: var(--bg-soft); padding: 4px 7px; border-radius: 4px; }}
    .motivo-box {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 8px 12px;
      margin-bottom: 8px;
      break-inside: avoid;
    }}
    .motivo-title {{ font-weight: 700; margin-bottom: 5px; font-size: 11.8px; color: var(--navy); }}
    .motivo-box ul {{ margin: 0; padding-left: 18px; }}
    .motivo-box li {{ margin-bottom: 4px; }}
    .nota-pill {{ display: inline-block; background: #EBF7FD; color: var(--navy); border: 1px solid #BAE6FD; border-radius: 4px; padding: 1px 6px; font-size: 10.5px; font-weight: 700; }}
    .two-cols {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 8px; }}
    .text-card {{ border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; margin-bottom: 8px; background: #FFFFFF; break-inside: avoid; }}
    .card-author {{ font-weight: 700; font-size: 11px; color: var(--blue); margin-bottom: 3px; }}
    .pre {{ white-space: pre-line; }}
    .muted {{ color: var(--muted); font-style: italic; }}
    @page {{ size: A4; margin: 12mm; }}
    @media print {{
      body {{ padding: 0; font-size: 11px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
      .area-section {{ break-inside: auto; }}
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
    <header class="club-header">
      <div class="club-left">
        {logo_html}
        <div>
          <div class="club-kicker">SD Compostela · Dirección Deportiva</div>
          <h1>{_esc(titulo_evaluacion)}</h1>
          <div class="meta-line">Periodo: <strong>{_esc(ciclo_label)}</strong> · Ámbito: <strong>{_esc(filter_label)}</strong> · {_esc(mode_label)}</div>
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
        <div class="value">{_esc(_fmt_10(report_data['global_mean_10']))} / 10</div>
      </div>
      <div class="kpi-card">
        <div class="label">Respuestas recibidas</div>
        <div class="value">{_esc(report_data['total_respuestas'])}</div>
      </div>
      <div class="kpi-card {'is-red' if report_data['total_critical'] > 0 else ''}">
        <div class="label">Ítems críticos</div>
        <div class="value">{_esc(report_data['total_critical'])}</div>
      </div>
    </div>

    <section class="section">
      <h2>Resumen por área</h2>
      <table>
        <thead>
          <tr>
            <th style="width:8%">Cód.</th>
            <th style="width:32%">Área</th>
            <th style="width:20%">Nivel (0–10)</th>
            <th style="width:10%" class="num">Media</th>
            <th style="width:7%" class="num">DT</th>
            <th style="width:8%" class="num">Resp.</th>
            <th style="width:7%" class="num">Eval.</th>
            <th style="width:8%" class="num">Críticos</th>
          </tr>
        </thead>
        <tbody>{''.join(summary_rows_html)}</tbody>
      </table>
    </section>

    {alerts_section_html}
    {''.join(areas_sections_html)}
    {plan_html}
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
