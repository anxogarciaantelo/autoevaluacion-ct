"""Analítica de participación, gráficos Plotly, informe HTML corporativo y CSV."""

from __future__ import annotations

import csv
import html
import io
import statistics
from datetime import datetime
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from data_loader import get_area_status, normalize_areas_asignadas

CRITICAL_MEAN_THRESHOLD = 3.0
CRITICAL_STD_THRESHOLD = 0.8

SDC_NAVY = "#0B2545"
SDC_BLUE = "#0072CE"
SDC_RED = "#C8102E"
SDC_SLATE = "#334155"


def _esc(value: Any) -> str:
    """Escapa cualquier texto dinámico para prevenir XSS en HTML."""
    return html.escape(str(value if value is not None else ""), quote=True)


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}" if value is not None else "—"


def build_participation_df(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Construye matriz miembros × áreas (✅ / 🟡 / ⏳ / —) y métricas globales."""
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

    rows: list[dict[str, str]] = []
    total_assigned = 0
    total_completed = 0
    total_draft = 0
    members_with_assigned = 0
    members_completed = 0

    for member in miembros:
        nombre = str(member.get("nombre", "")).strip()
        assigned_ids = normalize_areas_asignadas(member.get("areas_asignadas"), valid_area_ids)
        assigned_set = set(assigned_ids)
        row_dict: dict[str, str] = {"Miembro": nombre}
        member_done = 0

        if assigned_set:
            members_with_assigned += 1

        for area in areas:
            area_id = area["id"]
            if area_id not in assigned_set:
                row_dict[area_id] = "—"
                continue

            total_assigned += 1
            resp_map = resp_by_member_area.get((nombre, area_id), {})
            res_map = resumen_by_member_area.get((nombre, area_id))
            status = get_area_status(area, resp_map, res_map)
            if status == "completada":
                row_dict[area_id] = "✅"
                member_done += 1
                total_completed += 1
            elif status == "borrador":
                row_dict[area_id] = "🟡"
                total_draft += 1
            else:
                row_dict[area_id] = "⏳"

        if assigned_set and member_done == len(assigned_set):
            members_completed += 1

        row_dict["Progreso"] = f"{member_done}/{len(assigned_set)}"
        rows.append(row_dict)

    participation_pct = round((total_completed / total_assigned) * 100) if total_assigned > 0 else 0
    columns = ["Miembro", *valid_area_ids, "Progreso"]
    df = pd.DataFrame(rows, columns=columns)
    stats = {
        "total_members": len(miembros),
        "members_with_assigned": members_with_assigned,
        "members_completed": members_completed,
        "total_assigned": total_assigned,
        "total_completed": total_completed,
        "total_draft": total_draft,
        "participation_pct": participation_pct,
    }
    return df, stats


def compute_report_data(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
) -> dict[str, Any]:
    """Calcula estadísticas, alertas críticas, motivos, resúmenes y plan de acción."""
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
    all_notas: list[int] = []
    total_respuestas = 0

    for area in areas:
        area_id = area["id"]
        area_nombre = area["nombre"]
        area_notas: list[int] = []
        area_resp_count = 0
        area_critical_count = 0
        items_data: list[dict[str, Any]] = []

        for item in area["items"]:
            item_id = item["id"]
            item_resps = resp_by_item.get((area_id, item_id), [])
            notas = [
                int(r["nota"])
                for r in item_resps
                if r.get("nota") is not None and int(r["nota"]) in (1, 2, 3, 4)
            ]

            n = len(notas)
            media = statistics.mean(notas) if n > 0 else None
            min_nota = min(notas) if n > 0 else None
            max_nota = max(notas) if n > 0 else None
            std = statistics.pstdev(notas) if n >= 2 else (0.0 if n == 1 else None)

            area_notas.extend(notas)
            all_notas.extend(notas)
            area_resp_count += n
            total_respuestas += n

            is_low_mean = media is not None and media < CRITICAL_MEAN_THRESHOLD
            is_high_std = n >= 2 and std is not None and std >= CRITICAL_STD_THRESHOLD
            is_critical = is_low_mean or is_high_std

            alert_reasons: list[str] = []
            if is_low_mean:
                alert_reasons.append(f"Media < {CRITICAL_MEAN_THRESHOLD:.1f}")
            if is_high_std:
                alert_reasons.append(f"DT ≥ {CRITICAL_STD_THRESHOLD:.1f}")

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
                                "nota": nota_val,
                                "escala_label": escala.get(nota_val, str(nota_val)),
                                "motivo": motivo_txt,
                            }
                        )
            motivos_list.sort(key=lambda m: (m["nota"], m["miembro"]))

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
                "media": media,
                "min_nota": min_nota,
                "max_nota": max_nota,
                "std": std,
                "is_critical": is_critical,
                "alert_reasons": alert_reasons,
                "motivos": motivos_list,
            }
            items_data.append(item_summary)
            if is_critical:
                critical_items.append(item_summary)

        area_media = statistics.mean(area_notas) if area_notas else None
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
                "media_area": area_media,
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
                "Media": round(area_media, 2) if area_media is not None else None,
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

    global_mean = statistics.mean(all_notas) if all_notas else None

    return {
        "areas": area_blocks,
        "area_summary_rows": area_summary_rows,
        "critical_items": critical_items,
        "plan_accion": plan_accion_filtered,
        "global_mean": global_mean,
        "total_respuestas": total_respuestas,
        "total_critical": len(critical_items),
    }


def build_area_bar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico de barras horizontales con la nota media por área y referencia en 3.0."""
    rows = [r for r in report_data["area_summary_rows"] if r["Media"] is not None]
    fig = go.Figure()

    if not rows:
        fig.add_annotation(
            text="Sin datos suficientes para graficar",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=14, color="#64748B"),
        )
        fig.update_layout(height=280, paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF")
        return fig

    ordered = list(reversed(rows))
    labels = [f"{r['Código']} · {r['Área']}" for r in ordered]
    values = [float(r["Media"]) for r in ordered]
    colors = [SDC_RED if v < CRITICAL_MEAN_THRESHOLD else SDC_BLUE for v in values]

    fig.add_trace(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker=dict(color=colors, line=dict(width=0)),
            text=[f"{v:.2f}" for v in values],
            textposition="outside",
            hovertemplate="<b>%{y}</b><br>Nota media: %{x:.2f} / 4.00<extra></extra>",
        )
    )
    fig.add_vline(
        x=CRITICAL_MEAN_THRESHOLD,
        line_dash="dash",
        line_color=SDC_RED,
        line_width=1.8,
        annotation_text="Umbral 3.0",
        annotation_position="top right",
        annotation_font_color=SDC_RED,
    )
    fig.update_layout(
        title=dict(text="Nota media por área", font=dict(size=15, color=SDC_NAVY)),
        xaxis=dict(range=[0, 4.4], tickvals=[0, 1, 2, 3, 4], gridcolor="#E2E8F0", title="Media (1–4)"),
        yaxis=dict(automargin=True),
        height=max(300, 40 * len(rows) + 90),
        margin=dict(l=12, r=24, t=48, b=36),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def build_area_radar_chart(report_data: dict[str, Any]) -> go.Figure:
    """Gráfico de radar comparativo entre áreas con referencia en 3.0."""
    rows = [r for r in report_data["area_summary_rows"] if r["Media"] is not None]
    fig = go.Figure()

    if len(rows) < 3:
        fig.add_annotation(
            text="Se necesitan al menos 3 áreas evaluadas para el radar",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=13, color="#64748B"),
        )
        fig.update_layout(height=340, paper_bgcolor="#FFFFFF")
        return fig

    theta = [r["Código"] for r in rows] + [rows[0]["Código"]]
    values = [float(r["Media"]) for r in rows] + [float(rows[0]["Media"])]
    ref_vals = [CRITICAL_MEAN_THRESHOLD] * len(theta)

    fig.add_trace(
        go.Scatterpolar(
            r=ref_vals,
            theta=theta,
            mode="lines",
            name="Referencia (3.0)",
            line=dict(color=SDC_RED, dash="dash", width=1.5),
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatterpolar(
            r=values,
            theta=theta,
            fill="toself",
            fillcolor="rgba(0, 114, 206, 0.20)",
            line=dict(color=SDC_BLUE, width=2.5),
            marker=dict(size=6, color=SDC_NAVY),
            name="Media área",
            hovertemplate="<b>%{theta}</b><br>Media: %{r:.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=dict(text="Radar comparativo por área", font=dict(size=15, color=SDC_NAVY)),
        polar=dict(
            bgcolor="#F8FAFC",
            radialaxis=dict(visible=True, range=[0, 4], tickvals=[1, 2, 3, 4], gridcolor="#CBD5E1"),
            angularaxis=dict(gridcolor="#CBD5E1"),
        ),
        height=380,
        margin=dict(l=36, r=36, t=54, b=36),
        paper_bgcolor="#FFFFFF",
        legend=dict(orientation="h", yanchor="bottom", y=-0.15, xanchor="center", x=0.5),
    )
    return fig


def generate_html_report(
    report_data: dict[str, Any],
    anonymous: bool,
    filter_label: str,
    titulo_evaluacion: str = "Autoevaluación del Cuerpo Técnico",
    escudo_b64: str | None = None,
) -> str:
    """Genera informe HTML corporativo SD Compostela listo para imprimir/PDF, escapado contra XSS."""
    generated_at = datetime.now().strftime("%d/%m/%Y %H:%M")
    mode_label = "Modo anónimo (identidades ocultas)" if anonymous else "Modo nominal"

    if escudo_b64:
        logo_html = (
            f'<img src="data:image/png;base64,{escudo_b64}" alt="Escudo SD Compostela" '
            f'style="width:58px;height:58px;object-fit:contain;flex-shrink:0;" />'
        )
    else:
        logo_html = (
            '<div style="width:54px;height:54px;border-radius:50%;background:#FFFFFF;color:#0B2545;'
            'display:flex;align-items:center;justify-content:center;font-weight:800;font-size:17px;">SDC</div>'
        )

    summary_rows_html = []
    for row in report_data["area_summary_rows"]:
        media = row["Media"]
        media_str = _fmt_num(media)
        pct = min(100, max(0, round((media / 4.0) * 100))) if media is not None else 0
        bar_color = SDC_RED if (media is not None and media < CRITICAL_MEAN_THRESHOLD) else SDC_BLUE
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
            f"<td class='num'><strong>{_esc(media_str)}</strong></td>"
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
                f"<div class='alert-head'><strong>{_esc(item['item_id'])}</strong> · {_esc(item['area_nombre'])}"
                f" <span class='badge badge-alert'>{_esc(reasons)}</span></div>"
                f"<div class='alert-text'>{_esc(item['texto'])}</div>"
                f"<div class='alert-meta'>Media: <strong>{_esc(_fmt_num(item['media']))}</strong>"
                f" | DT: <strong>{_esc(_fmt_num(item['std']))}</strong>"
                f" | N: <strong>{_esc(item['n'])}</strong></div>"
                "</div>"
            )
        alerts_section_html = (
            "<section class='section'>"
            "<h2>Alertas Críticas (media &lt; 3.0 o desviación típica ≥ 0.8)</h2>"
            + "".join(crit_cards)
            + "</section>"
        )
    else:
        alerts_section_html = (
            "<section class='section'>"
            "<h2>Alertas Críticas</h2>"
            "<p class='muted'>No se detectaron ítems críticos para los filtros seleccionados.</p>"
            "</section>"
        )

    areas_sections_html = []
    for area in report_data["areas"]:
        item_rows = []
        motivos_blocks = []

        for item in area["items"]:
            minmax = f"{item['min_nota']} / {item['max_nota']}" if item["min_nota"] is not None else "—"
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
                else "<span class='badge badge-ok'>OK</span>"
            )

            item_rows.append(
                "<tr>"
                f"<td><strong>{_esc(item['item_id'])}</strong></td>"
                f"<td>{_esc(item['texto'])}{kpi_text}</td>"
                f"<td class='num'><strong>{_esc(_fmt_num(item['media']))}</strong></td>"
                f"<td class='num'>{_esc(minmax)}</td>"
                f"<td class='num'>{_esc(_fmt_num(item['std']))}</td>"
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
                        f"<span class='nota-pill'>Nota {_esc(m['nota'])} ({_esc(m['escala_label'])})</span> "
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
            motivos_html = f"<h3>Motivos registrados (nota &lt; 4)</h3>{''.join(motivos_blocks)}"
        else:
            motivos_html = "<h3>Motivos registrados (nota &lt; 4)</h3><p class='muted'>Sin motivos con nota inferior a 4.</p>"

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
            resumen_html = "<p class='muted'>Sin resúmenes cualitativos registrados en esta área.</p>"

        areas_sections_html.append(
            "<section class='area-section'>"
            "<div class='area-header'>"
            f"<h2>{_esc(area['area_id'])} · {_esc(area['area_nombre'])}</h2>"
            f"<div class='area-meta'>Media: <strong>{_esc(_fmt_num(area['media_area']))}</strong> · "
            f"Respuestas: <strong>{_esc(area['n_respuestas'])}</strong> · "
            f"Evaluadores: <strong>{_esc(area['n_evaluadores'])}</strong></div>"
            "</div>"
            "<table>"
            "<thead><tr>"
            "<th style='width:9%'>Cód.</th>"
            "<th style='width:48%'>Ítem y KPI objetivo</th>"
            "<th style='width:8%' class='num'>Media</th>"
            "<th style='width:10%' class='num'>Mín/Máx</th>"
            "<th style='width:8%' class='num'>DT</th>"
            "<th style='width:6%' class='num'>N</th>"
            "<th style='width:11%'>Estado</th>"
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
            estado_cls = "badge-ok" if estado == "Completado" else ("badge-blue" if estado == "En curso" else "badge-alert")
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
            "<p class='muted'>Sin acuerdos registrados para este filtro.</p>"
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SD Compostela · {_esc(titulo_evaluacion)}</title>
  <style>
    :root {{
      --navy: #0B2545;
      --blue: #0072CE;
      --red: #C8102E;
      --ink: #0F172A;
      --muted: #475569;
      --line: #CBD5E1;
      --bg-soft: #F4F7FB;
      --alert-bg: #FFF5F6;
      --alert-line: #FECACA;
      --ok-bg: #ECFDF5;
      --ok-ink: #065F46;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      color: var(--ink);
      background: #FFFFFF;
      margin: 0;
      padding: 20px;
      line-height: 1.45;
      font-size: 12.5px;
    }}
    .container {{ max-width: 1080px; margin: 0 auto; }}
    header.club-header {{
      background: linear-gradient(125deg, var(--navy) 0%, var(--blue) 100%);
      color: #FFFFFF;
      border-radius: 12px;
      padding: 18px 22px;
      margin-bottom: 18px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 14px;
    }}
    .club-left {{ display: flex; align-items: center; gap: 14px; }}
    .club-kicker {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; opacity: 0.85; font-weight: 700; }}
    h1 {{ margin: 2px 0 4px 0; font-size: 20px; color: #FFFFFF; }}
    .meta-line {{ color: rgba(255,255,255,0.9); font-size: 12px; }}
    .meta-right {{ text-align: right; font-size: 11.5px; color: rgba(255,255,255,0.9); }}
    h2 {{ font-size: 15.5px; color: var(--navy); margin: 16px 0 10px 0; break-after: avoid; border-left: 4px solid var(--blue); padding-left: 8px; }}
    h3 {{ font-size: 13px; color: var(--ink); margin: 12px 0 7px 0; break-after: avoid; }}
    .kpis-bar {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }}
    .kpi-card {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-left: 4px solid var(--blue);
      border-radius: 8px;
      padding: 10px 14px;
      break-inside: avoid;
    }}
    .kpi-card.is-red {{ border-left-color: var(--red); }}
    .kpi-card .label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; font-weight: 700; letter-spacing: 0.03em; }}
    .kpi-card .value {{ font-size: 20px; font-weight: 800; color: var(--navy); margin-top: 3px; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 11.8px; }}
    thead {{ display: table-header-group; }}
    th, td {{ border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }}
    th {{ background: var(--bg-soft); font-weight: 700; color: var(--navy); }}
    tr {{ break-inside: avoid; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .bar-track {{ width: 100%; height: 9px; background: #E2E8F0; border-radius: 999px; overflow: hidden; margin-top: 4px; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10.5px; font-weight: 700; white-space: nowrap; }}
    .badge-alert {{ background: var(--alert-bg); color: var(--red); border: 1px solid var(--alert-line); }}
    .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
    .badge-blue {{ background: #EFF6FF; color: var(--blue); border: 1px solid #BFDBFE; }}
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
    .nota-pill {{ display: inline-block; background: #DBEAFE; color: var(--navy); border-radius: 4px; padding: 1px 6px; font-size: 10.5px; font-weight: 700; }}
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
          <div class="club-kicker">SD Compostela · Informe Ejecutivo</div>
          <h1>{_esc(titulo_evaluacion)}</h1>
          <div class="meta-line">Ámbito: <strong>{_esc(filter_label)}</strong> · {_esc(mode_label)}</div>
        </div>
      </div>
      <div class="meta-right">
        <div>Generado: <strong>{_esc(generated_at)}</strong></div>
        <div>Escala: 1 Deficiente · 4 Excelente</div>
      </div>
    </header>

    <div class="kpis-bar">
      <div class="kpi-card">
        <div class="label">Nota media global</div>
        <div class="value">{_esc(_fmt_num(report_data['global_mean']))} / 4.00</div>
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
            <th style="width:9%">Cód.</th>
            <th style="width:34%">Área</th>
            <th style="width:21%">Nivel (0–4)</th>
            <th style="width:8%" class="num">Media</th>
            <th style="width:10%" class="num">Respuestas</th>
            <th style="width:10%" class="num">Evaluadores</th>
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
    """Exporta los datos brutos en CSV UTF-8 con BOM compatible con Excel."""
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
            "area_id",
            "area_nombre",
            "item_id",
            "item_texto",
            "miembro",
            "nota",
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

        area_obj = areas_by_id.get(area_id, {})
        item_obj = items_by_id.get(item_id, {})
        kpi_row = kpis_by_key.get((area_id, item_id), {})
        resumen_row = resumen_by_key.get((miembro_real, area_id), {})

        writer.writerow(
            [
                area_id,
                area_obj.get("nombre", ""),
                item_id,
                item_obj.get("texto", ""),
                "Anónimo" if anonymous else miembro_real,
                nota_int if nota_int is not None else "",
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
