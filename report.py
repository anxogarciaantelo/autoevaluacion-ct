"""Cálculos de participación, analítica de informe, alertas, HTML imprimible y CSV."""

from __future__ import annotations

import csv
import html
import io
import statistics
from datetime import datetime
from typing import Any

import pandas as pd

from data_loader import is_area_completed, normalize_areas_asignadas

CRITICAL_MEAN_THRESHOLD = 3.0
CRITICAL_STD_THRESHOLD = 0.8


def _esc(value: Any) -> str:
    """Escapa cualquier texto dinámico para prevenir inyección XSS en HTML."""
    return html.escape(str(value if value is not None else ""), quote=True)


def build_participation_df(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Construye la tabla cruzada miembros × áreas (✅ / ⏳ / —) y métricas de avance."""
    areas = cuestionario["areas"]
    valid_area_ids = [a["id"] for a in areas]
    miembros = admin_data.get("miembros", [])
    respuestas = admin_data.get("respuestas", [])
    resumenes = admin_data.get("resumenes", [])

    # Indexar respuestas por (miembro, area_id) -> {item_id: row}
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

    for member in miembros:
        nombre = str(member.get("nombre", "")).strip()
        assigned_ids = set(
            normalize_areas_asignadas(member.get("areas_asignadas"), valid_area_ids)
        )
        row_dict: dict[str, str] = {"Miembro": nombre}
        member_done = 0

        for area in areas:
            area_id = area["id"]
            if area_id not in assigned_ids:
                row_dict[area_id] = "—"
                continue

            total_assigned += 1
            resp_map = resp_by_member_area.get((nombre, area_id), {})
            res_map = resumen_by_member_area.get((nombre, area_id))
            if is_area_completed(area, resp_map, res_map):
                row_dict[area_id] = "✅"
                member_done += 1
                total_completed += 1
            else:
                row_dict[area_id] = "⏳"

        row_dict["Progreso"] = f"{member_done}/{len(assigned_ids)}"
        rows.append(row_dict)

    columns = ["Miembro", *valid_area_ids, "Progreso"]
    df = pd.DataFrame(rows, columns=columns)
    stats = {
        "total_members": len(miembros),
        "total_assigned": total_assigned,
        "total_completed": total_completed,
    }
    return df, stats


def compute_report_data(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    selected_area_id: str = "ALL",
) -> dict[str, Any]:
    """Agrega medias, desviaciones típicas, alertas críticas, motivos y resúmenes."""
    escala: dict[int, str] = cuestionario["escala"]
    areas = cuestionario["areas"]
    if selected_area_id != "ALL":
        areas = [a for a in areas if a["id"] == selected_area_id]

    respuestas = admin_data.get("respuestas", [])
    resumenes = admin_data.get("resumenes", [])
    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})

    # Agrupar respuestas por (area_id, item_id)
    resp_by_item: dict[tuple[str, str], list[dict[str, Any]]] = {}
    evaluadores_by_area: dict[str, set[str]] = {}
    for r in respuestas:
        area_id = str(r["area_id"])
        item_id = str(r["item_id"])
        resp_by_item.setdefault((area_id, item_id), []).append(r)
        evaluadores_by_area.setdefault(area_id, set()).add(str(r["miembro"]))

    # Agrupar resúmenes por area_id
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

    global_mean = statistics.mean(all_notas) if all_notas else None

    return {
        "areas": area_blocks,
        "area_summary_rows": area_summary_rows,
        "critical_items": critical_items,
        "global_mean": global_mean,
        "total_respuestas": total_respuestas,
        "total_critical": len(critical_items),
    }


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}" if value is not None else "—"


def generate_html_report(
    report_data: dict[str, Any],
    anonymous: bool,
    filter_label: str,
) -> str:
    """Genera un informe HTML autocontenido listo para imprimir en PDF, escapado contra XSS."""
    generated_at = datetime.now().strftime("%d/%m/%Y %H:%M")
    mode_label = "Modo anónimo (identidades ocultas)" if anonymous else "Modo nominal"

    summary_rows_html = []
    for row in report_data["area_summary_rows"]:
        media_str = _fmt_num(row["Media"])
        crit = row["Ítems críticos"]
        crit_badge = (
            f'<span class="badge badge-alert">{crit}</span>'
            if crit > 0
            else '<span class="badge badge-ok">0</span>'
        )
        summary_rows_html.append(
            "<tr>"
            f"<td><strong>{_esc(row['Código'])}</strong></td>"
            f"<td>{_esc(row['Área'])}</td>"
            f"<td class='num'>{_esc(media_str)}</td>"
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
            "<h2>Alertas automáticas (media &lt; 3.0 o desviación típica ≥ 0.8)</h2>"
            + "".join(crit_cards)
            + "</section>"
        )
    else:
        alerts_section_html = (
            "<section class='section'>"
            "<h2>Alertas automáticas</h2>"
            "<p class='muted'>No se detectaron ítems críticos para los filtros seleccionados.</p>"
            "</section>"
        )

    areas_sections_html = []
    for area in report_data["areas"]:
        item_rows = []
        motivos_blocks = []

        for item in area["items"]:
            minmax = (
                f"{item['min_nota']} / {item['max_nota']}"
                if item["min_nota"] is not None
                else "—"
            )
            kpi_text = ""
            if item["kpi_label"]:
                kpi_val = item["valor_kpi"] if item["valor_kpi"] else "Sin registrar"
                kpi_text = f"<div class='kpi-line'><strong>KPI ({_esc(item['kpi_label'])}):</strong> {_esc(kpi_val)}</div>"
            else:
                kpi_text = "<span class='muted'>—</span>"

            alert_cell = (
                f"<span class='badge badge-alert'>{_esc(' / '.join(item['alert_reasons']))}</span>"
                if item["is_critical"]
                else "<span class='badge badge-ok'>OK</span>"
            )

            item_rows.append(
                "<tr>"
                f"<td><strong>{_esc(item['item_id'])}</strong></td>"
                f"<td>{_esc(item['texto'])}{kpi_text if item['kpi_label'] else ''}</td>"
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
                        f"<span class='nota-pill'>Nota { _esc(m['nota']) } ({_esc(m['escala_label'])})</span> "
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
            "<th style='width:48%'>Ítem y KPI asociado</th>"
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

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Informe Ejecutivo de Autoevaluación</title>
  <style>
    :root {{
      --ink: #0f172a;
      --muted: #475569;
      --line: #cbd5e1;
      --bg-soft: #f8fafc;
      --accent: #1b4332;
      --alert-bg: #fef2f2;
      --alert-ink: #991b1b;
      --alert-line: #fecaca;
      --ok-bg: #ecfdf5;
      --ok-ink: #065f46;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      color: var(--ink);
      background: #ffffff;
      margin: 0;
      padding: 24px;
      line-height: 1.45;
      font-size: 13px;
    }}
    .container {{ max-width: 1050px; margin: 0 auto; }}
    header.report-header {{
      border-bottom: 2px solid var(--accent);
      padding-bottom: 12px;
      margin-bottom: 18px;
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      flex-wrap: wrap;
      gap: 12px;
    }}
    h1 {{ margin: 0 0 4px 0; font-size: 22px; color: var(--accent); }}
    h2 {{ font-size: 16px; color: var(--accent); margin: 18px 0 10px 0; break-after: avoid; }}
    h3 {{ font-size: 13px; color: var(--ink); margin: 14px 0 8px 0; break-after: avoid; }}
    .meta-line {{ color: var(--muted); font-size: 12px; }}
    .kpis-bar {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 18px;
    }}
    .kpi-card {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 10px 12px;
      break-inside: avoid;
    }}
    .kpi-card .label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; }}
    .kpi-card .value {{ font-size: 20px; font-weight: 700; color: var(--ink); margin-top: 2px; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 12px; }}
    thead {{ display: table-header-group; }}
    th, td {{ border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }}
    th {{ background: var(--bg-soft); font-weight: 600; color: var(--ink); }}
    tr {{ break-inside: avoid; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .badge {{
      display: inline-block;
      padding: 2px 7px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
    }}
    .badge-alert {{ background: var(--alert-bg); color: var(--alert-ink); border: 1px solid var(--alert-line); }}
    .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
    .alert-card {{
      background: var(--alert-bg);
      border: 1px solid var(--alert-line);
      border-left: 4px solid var(--alert-ink);
      border-radius: 6px;
      padding: 8px 12px;
      margin-bottom: 8px;
      break-inside: avoid;
    }}
    .alert-head {{ margin-bottom: 3px; }}
    .alert-text {{ margin-bottom: 3px; }}
    .alert-meta {{ font-size: 11.5px; color: var(--muted); }}
    .area-section {{
      margin-top: 22px;
      padding-top: 10px;
      border-top: 1px solid var(--line);
    }}
    .area-header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 8px;
      break-after: avoid;
    }}
    .area-meta {{ font-size: 12px; color: var(--muted); }}
    .kpi-line {{ margin-top: 5px; font-size: 11.5px; color: var(--muted); background: var(--bg-soft); padding: 4px 6px; border-radius: 4px; }}
    .motivo-box {{
      background: var(--bg-soft);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 12px;
      margin-bottom: 8px;
      break-inside: avoid;
    }}
    .motivo-title {{ font-weight: 600; margin-bottom: 5px; font-size: 12px; }}
    .motivo-box ul {{ margin: 0; padding-left: 18px; }}
    .motivo-box li {{ margin-bottom: 4px; }}
    .nota-pill {{
      display: inline-block;
      background: #e2e8f0;
      color: var(--ink);
      border-radius: 4px;
      padding: 1px 5px;
      font-size: 11px;
      font-weight: 600;
    }}
    .two-cols {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      margin-top: 8px;
    }}
    .text-card {{
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 10px;
      margin-bottom: 8px;
      background: #ffffff;
      break-inside: avoid;
    }}
    .card-author {{ font-weight: 600; font-size: 11.5px; color: var(--accent); margin-bottom: 3px; }}
    .pre {{ white-space: pre-line; }}
    .muted {{ color: var(--muted); font-style: italic; }}
    @page {{ size: A4; margin: 14mm; }}
    @media print {{
      body {{ padding: 0; font-size: 11.5px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
      .area-section {{ break-inside: auto; }}
      .two-cols {{ grid-template-columns: 1fr 1fr; }}
    }}
    @media (max-width: 700px) {{
      body {{ padding: 12px; }}
      .kpis-bar, .two-cols {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <header class="report-header">
      <div>
        <h1>Informe Ejecutivo de Autoevaluación</h1>
        <div class="meta-line">Ámbito: <strong>{_esc(filter_label)}</strong> · {_esc(mode_label)}</div>
      </div>
      <div class="meta-line">Generado: {_esc(generated_at)}</div>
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
      <div class="kpi-card">
        <div class="label">Ítems críticos detectados</div>
        <div class="value">{_esc(report_data['total_critical'])}</div>
      </div>
    </div>

    <section class="section">
      <h2>Resumen por área</h2>
      <table>
        <thead>
          <tr>
            <th style="width:10%">Código</th>
            <th style="width:46%">Área</th>
            <th style="width:11%" class="num">Media</th>
            <th style="width:11%" class="num">Respuestas</th>
            <th style="width:11%" class="num">Evaluadores</th>
            <th style="width:11%" class="num">Críticos</th>
          </tr>
        </thead>
        <tbody>{''.join(summary_rows_html)}</tbody>
      </table>
    </section>

    {alerts_section_html}
    {''.join(areas_sections_html)}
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
                str(row.get("updated_at") or ""),
            ]
        )

    return buffer.getvalue().encode("utf-8-sig")
