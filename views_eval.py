"""Vista de evaluación exclusiva para miembros del Cuerpo Técnico."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from data_loader import get_area_status, normalize_areas_asignadas
from db import DatabaseError, fetch_member_data, save_area_evaluation
from ui_styles import escudo_img_html, render_institutional_header


def _ensure_member_data(miembro: str, force: bool = False) -> tuple[dict, dict] | None:
    if force or "member_respuestas" not in st.session_state or "member_resumenes" not in st.session_state:
        try:
            resp_idx, res_idx = fetch_member_data(miembro)
        except DatabaseError as exc:
            st.error(str(exc))
            return None
        st.session_state["member_respuestas"] = resp_idx
        st.session_state["member_resumenes"] = res_idx
    return st.session_state["member_respuestas"], st.session_state["member_resumenes"]


def _area_respuestas_map(
    area_id: str,
    respuestas_idx: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {
        item_id: row
        for (a_id, item_id), row in respuestas_idx.items()
        if a_id == area_id
    }


def _preload_area_widgets(
    miembro: str,
    area: dict[str, Any],
    respuestas_idx: dict[tuple[str, str], dict[str, Any]],
    resumen_idx: dict[str, dict[str, Any]],
) -> None:
    loaded_areas: set[str] = st.session_state.setdefault("loaded_areas", set())
    area_id = area["id"]
    if area_id in loaded_areas:
        return

    for item in area["items"]:
        item_id = item["id"]
        saved = respuestas_idx.get((area_id, item_id), {})
        nota_val = saved.get("nota")
        nota_clean = int(nota_val) if nota_val in (1, 2, 3, 4) else None
        motivo_clean = str(saved.get("motivo") or "")

        nota_key = f"nota_{miembro}_{area_id}_{item_id}"
        motivo_key = f"motivo_{miembro}_{area_id}_{item_id}"
        if nota_key not in st.session_state:
            st.session_state[nota_key] = nota_clean
        if motivo_key not in st.session_state:
            st.session_state[motivo_key] = motivo_clean

    resumen_saved = resumen_idx.get(area_id, {})
    deb_key = f"deb_{miembro}_{area_id}"
    fort_key = f"fort_{miembro}_{area_id}"
    if deb_key not in st.session_state:
        st.session_state[deb_key] = str(resumen_saved.get("debilidades") or "")
    if fort_key not in st.session_state:
        st.session_state[fort_key] = str(resumen_saved.get("fortalezas") or "")

    loaded_areas.add(area_id)


def render_member_evaluation(
    user: dict[str, Any],
    cuestionario: dict[str, Any],
    config: dict[str, str],
    on_logout: Any,
) -> None:
    """Renderiza exclusivamente la vista de autoevaluación para el miembro."""
    miembro = user["nombre"]
    titulo_eval = config.get("titulo_evaluacion", "Autoevaluación del Cuerpo Técnico")
    evaluacion_abierta = str(config.get("evaluacion_abierta", "true")).strip().lower() != "false"

    member_data = _ensure_member_data(miembro)
    if member_data is None:
        with st.sidebar:
            if st.button("Cerrar sesión", use_container_width=True, key="eval_logout_err"):
                on_logout()
        return
    respuestas_idx, resumen_idx = member_data

    valid_area_ids = [a["id"] for a in cuestionario["areas"]]
    assigned_ids = normalize_areas_asignadas(user.get("areas_asignadas"), valid_area_ids)
    assigned_areas = [cuestionario["areas_by_id"][aid] for aid in assigned_ids]

    area_statuses: dict[str, str] = {}
    for area in assigned_areas:
        aid = area["id"]
        area_statuses[aid] = get_area_status(
            area,
            _area_respuestas_map(aid, respuestas_idx),
            resumen_idx.get(aid),
        )

    completed_count = sum(1 for st_val in area_statuses.values() if st_val == "completada")
    total_count = len(assigned_areas)

    status_icon = {
        "completada": "✅",
        "borrador": "🟡",
        "pendiente": "⚪",
    }

    with st.sidebar:
        st.markdown(
            f"""
            <div class="sdc-sidebar-brand">
              {escudo_img_html(38)}
              <div>
                <div class="sdc-sidebar-name">{html.escape(miembro)}</div>
                <div class="sdc-sidebar-role">Cuerpo Técnico · SD Compostela</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if total_count > 0:
            st.markdown(f"**Progreso:** {completed_count} de {total_count} áreas completadas")
            st.progress(completed_count / total_count)
            st.caption("✅ Completada · 🟡 Borrador · ⚪ Pendiente")

            selected_area_id = st.radio(
                "Tus áreas asignadas",
                options=assigned_ids,
                format_func=lambda aid: (
                    f"{status_icon[area_statuses[aid]]} {aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
                ),
                key=f"eval_nav_area_{miembro}",
            )
        else:
            selected_area_id = None

        st.divider()
        if st.button("Cerrar sesión", use_container_width=True, key="eval_logout_btn"):
            on_logout()

    render_institutional_header(
        subtitle=f"{titulo_eval} · Evaluador: {miembro}",
        badge_text="Plazo cerrado" if not evaluacion_abierta else "",
    )

    if not evaluacion_abierta:
        st.markdown(
            """
            <div class="sdc-closed-banner">
              <strong>El plazo de evaluación está cerrado.</strong>
              Puedes consultar tus respuestas guardadas en modo de solo lectura, pero no realizar modificaciones.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if not assigned_areas or selected_area_id is None:
        st.info("No tienes áreas asignadas para evaluar en este momento.")
        return

    flash_msg = st.session_state.pop("eval_flash_success", None)
    if flash_msg:
        st.success(flash_msg)

    area = cuestionario["areas_by_id"][selected_area_id]
    _preload_area_widgets(miembro, area, respuestas_idx, resumen_idx)

    cur_status = area_statuses[selected_area_id]
    status_label = {
        "completada": "✅ Completada",
        "borrador": "🟡 Borrador guardado",
        "pendiente": "⚪ Pendiente",
    }[cur_status]

    st.markdown(f"### {area['id']} · {area['nombre']}  \n<span style='color:#475569;font-size:0.9rem;'>Estado actual: <strong>{status_label}</strong></span>", unsafe_allow_html=True)
    st.markdown(
        """
        <div class="sdc-scale-bar">
          <strong>Escala de valoración:</strong>
          &nbsp;1 = Deficiente &nbsp;·&nbsp; 2 = Mejorable &nbsp;·&nbsp; 3 = Correcto &nbsp;·&nbsp; 4 = Excelente.
          &nbsp;<em>Las notas inferiores a 4 requieren indicar el motivo.</em>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not area["items"]:
        st.info("Esta área aún no tiene preguntas registradas.")
        return

    escala_corta: dict[int, str] = cuestionario["escala_corta"]
    scale_options = [1, 2, 3, 4]

    for idx, item in enumerate(area["items"], start=1):
        item_id = item["id"]
        nota_key = f"nota_{miembro}_{selected_area_id}_{item_id}"
        motivo_key = f"motivo_{miembro}_{selected_area_id}_{item_id}"

        with st.container(border=True):
            col_txt, col_ctrl = st.columns([1.38, 1], vertical_alignment="center")
            with col_txt:
                st.markdown(
                    f"<div class='sdc-item-code'>{idx}. {html.escape(item_id)}</div>"
                    f"<div class='sdc-item-text'>{html.escape(item['texto'])}</div>",
                    unsafe_allow_html=True,
                )
            with col_ctrl:
                nota_selected = st.segmented_control(
                    "Nota",
                    options=scale_options,
                    format_func=lambda v: f"{v} {escala_corta[v]}",
                    selection_mode="single",
                    key=nota_key,
                    label_visibility="collapsed",
                    disabled=not evaluacion_abierta,
                )

            if nota_selected in (1, 2, 3):
                st.markdown(
                    "<div class='sdc-motivo-flag'>Motivo obligatorio (nota &lt; 4)</div>",
                    unsafe_allow_html=True,
                )
                st.text_area(
                    "Motivo obligatorio (nota < 4)",
                    key=motivo_key,
                    height=84,
                    label_visibility="collapsed",
                    placeholder="Describe brevemente el motivo de esta valoración...",
                    disabled=not evaluacion_abierta,
                )

    st.markdown("#### Valoración cualitativa del área")
    deb_key = f"deb_{miembro}_{selected_area_id}"
    fort_key = f"fort_{miembro}_{selected_area_id}"

    col_deb, col_fort = st.columns(2)
    with col_deb:
        st.text_area(
            "Debilidades / Aspectos a mejorar + Propuesta de correcciones",
            key=deb_key,
            height=130,
            placeholder="Aspectos a mejorar y medidas concretas propuestas...",
            disabled=not evaluacion_abierta,
        )
    with col_fort:
        st.text_area(
            "Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo",
            key=fort_key,
            height=130,
            placeholder="Puntos fuertes del área y cómo consolidarlos...",
            disabled=not evaluacion_abierta,
        )

    if not evaluacion_abierta:
        return

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    btn_draft_col, btn_done_col = st.columns([1, 1.35])
    with btn_draft_col:
        save_draft = st.button("Guardar borrador", use_container_width=True)
    with btn_done_col:
        save_complete = st.button("Guardar y completar área", type="primary", use_container_width=True)

    if save_draft or save_complete:
        rows_to_save: list[dict[str, Any]] = []
        cleared_ids: list[str] = []
        missing: list[str] = []

        for item in area["items"]:
            item_id = item["id"]
            nota_val = st.session_state.get(f"nota_{miembro}_{selected_area_id}_{item_id}")
            motivo_val = (st.session_state.get(f"motivo_{miembro}_{selected_area_id}_{item_id}") or "").strip()

            if nota_val in (1, 2, 3, 4):
                if save_complete and nota_val < 4 and not motivo_val:
                    missing.append(f"**{item_id}**: falta el motivo obligatorio (nota {nota_val} < 4).")
                rows_to_save.append(
                    {
                        "item_id": item_id,
                        "nota": int(nota_val),
                        "motivo": motivo_val if nota_val < 4 else "",
                    }
                )
            else:
                if save_complete:
                    missing.append(f"**{item_id}**: falta seleccionar una nota (1 a 4).")
                elif (selected_area_id, item_id) in respuestas_idx:
                    cleared_ids.append(item_id)

        debilidades_val = (st.session_state.get(deb_key) or "").strip()
        fortalezas_val = (st.session_state.get(fort_key) or "").strip()

        if save_complete:
            if not debilidades_val:
                missing.append("**Debilidades / Aspectos a mejorar + Propuesta de correcciones**: obligatorio.")
            if not fortalezas_val:
                missing.append("**Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo**: obligatorio.")

            if missing:
                err_txt = "\n".join(f"- {m}" for m in missing)
                st.error(f"No se puede completar el área porque faltan campos obligatorios:\n\n{err_txt}")
                return

        try:
            save_area_evaluation(
                miembro=miembro,
                area_id=selected_area_id,
                respuestas_rows=rows_to_save,
                debilidades=debilidades_val,
                fortalezas=fortalezas_val,
                completada=bool(save_complete),
                cleared_item_ids=cleared_ids,
            )
        except DatabaseError as exc:
            st.error(str(exc))
            return

        st.session_state.setdefault("loaded_areas", set()).discard(selected_area_id)
        _ensure_member_data(miembro, force=True)
        if save_complete:
            st.session_state["eval_flash_success"] = (
                f"Área **{selected_area_id} · {area['nombre']}** guardada y completada."
            )
        else:
            st.session_state["eval_flash_success"] = (
                f"Borrador de **{selected_area_id} · {area['nombre']}** guardado."
            )
        st.rerun()
