"""Vista de evaluación exclusiva para miembros del Cuerpo Técnico."""

from __future__ import annotations

import html
import re
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from data_loader import get_area_status, normalize_areas_asignadas
from db import DatabaseError, change_member_pin, fetch_member_data, save_area_evaluation
from ui_styles import (
    escudo_img_html,
    material_icon,
    render_empty_state,
    render_institutional_banner,
)


def _safe_css_key(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", raw)


def _ensure_member_data(miembro: str, ciclo: str, force: bool = False) -> tuple[dict, dict] | None:
    loaded_ciclo = st.session_state.get("member_data_ciclo")
    if (
        force
        or loaded_ciclo != ciclo
        or "member_respuestas" not in st.session_state
        or "member_resumenes" not in st.session_state
    ):
        try:
            resp_idx, res_idx = fetch_member_data(miembro, ciclo)
        except DatabaseError as exc:
            st.error(str(exc))
            return None
        st.session_state["member_respuestas"] = resp_idx
        st.session_state["member_resumenes"] = res_idx
        st.session_state["member_data_ciclo"] = ciclo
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
    ciclo: str,
    area: dict[str, Any],
    respuestas_idx: dict[tuple[str, str], dict[str, Any]],
    resumen_idx: dict[str, dict[str, Any]],
) -> None:
    loaded_areas: set[str] = st.session_state.setdefault("loaded_areas", set())
    area_id = area["id"]
    cache_tag = f"{ciclo}::{area_id}"
    if cache_tag in loaded_areas:
        return

    for item in area["items"]:
        item_id = item["id"]
        saved = respuestas_idx.get((area_id, item_id), {})
        nota_val = saved.get("nota")
        nota_clean = int(nota_val) if nota_val in (1, 2, 3, 4) else None
        motivo_clean = str(saved.get("motivo") or "")

        nota_key = f"nota_{miembro}_{ciclo}_{area_id}_{item_id}"
        motivo_key = f"motivo_{miembro}_{ciclo}_{area_id}_{item_id}"
        if nota_key not in st.session_state:
            st.session_state[nota_key] = nota_clean
        if motivo_key not in st.session_state:
            st.session_state[motivo_key] = motivo_clean

    resumen_saved = resumen_idx.get(area_id, {})
    deb_key = f"deb_{miembro}_{ciclo}_{area_id}"
    fort_key = f"fort_{miembro}_{ciclo}_{area_id}"
    if deb_key not in st.session_state:
        st.session_state[deb_key] = str(resumen_saved.get("debilidades") or "")
    if fort_key not in st.session_state:
        st.session_state[fort_key] = str(resumen_saved.get("fortalezas") or "")

    loaded_areas.add(cache_tag)


def _scroll_to_top_if_needed() -> None:
    if st.session_state.pop("eval_scroll_top", False):
        components.html(
            """
            <script>
              window.parent.scrollTo({top: 0, behavior: 'smooth'});
              const mainEl = window.parent.document.querySelector('section.main');
              if (mainEl) { mainEl.scrollTo({top: 0, behavior: 'smooth'}); }
            </script>
            """,
            height=0,
        )


@st.dialog("Cambiar mi PIN personal")
def _open_change_pin_dialog(miembro: str) -> None:
    """Modal para que el miembro actualice su PIN personal sin salir del área actual."""
    st.caption("El nuevo PIN debe tener al menos 4 caracteres, sin espacios, y ser único.")
    with st.form("ct_change_pin_form", border=False, clear_on_submit=False):
        cur_pin = st.text_input("PIN actual", type="password", autocomplete="current-password")
        new_pin = st.text_input("Nuevo PIN", type="password", autocomplete="new-password")
        confirm_pin = st.text_input("Confirmar nuevo PIN", type="password", autocomplete="new-password")
        submitted = st.form_submit_button(
            "Guardar nuevo PIN",
            icon=":material/key:",
            type="primary",
            width="stretch",
        )

    if submitted:
        clean_cur = (cur_pin or "").strip()
        clean_new = (new_pin or "").strip()
        clean_conf = (confirm_pin or "").strip()

        if not clean_cur or not clean_new or not clean_conf:
            st.error("Completa los tres campos para actualizar tu PIN.")
            return
        if len(clean_new) < 4:
            st.error("El nuevo PIN debe tener al menos 4 caracteres.")
            return
        if any(ch.isspace() for ch in clean_new):
            st.error("El nuevo PIN no puede contener espacios.")
            return
        if clean_new != clean_conf:
            st.error("La confirmación del nuevo PIN no coincide.")
            return
        if clean_new == clean_cur:
            st.error("El nuevo PIN debe ser distinto al PIN actual.")
            return

        try:
            change_member_pin(miembro=miembro, current_pin=clean_cur, new_pin=clean_new)
        except DatabaseError as exc:
            st.error(str(exc))
            return

        auth_user = st.session_state.get("auth_user")
        if isinstance(auth_user, dict) and "pin" in auth_user:
            auth_user["pin"] = clean_new

        st.session_state["eval_flash_success"] = "Tu PIN se ha actualizado correctamente."
        st.rerun()


def render_member_evaluation(
    user: dict[str, Any],
    cuestionario: dict[str, Any],
    config: dict[str, str],
    ciclo: str,
    on_logout: Any,
) -> None:
    """Renderiza exclusivamente la Vista de Evaluación del Cuerpo Técnico."""
    miembro = user["nombre"]
    titulo_eval = config.get("titulo_evaluacion", "Evaluación Cuerpo Técnico")
    evaluacion_abierta = str(config.get("evaluacion_abierta", "true")).strip().lower() != "false"

    member_data = _ensure_member_data(miembro, ciclo)
    if member_data is None:
        with st.sidebar:
            with st.container(key="sidebar_footer"):
                if st.button("Cerrar sesión", icon=":material/logout:", width="stretch", key="eval_logout_err"):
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

    completed_count = sum(1 for s in area_statuses.values() if s == "completada")
    total_count = len(assigned_areas)

    nav_key = f"eval_active_area_{miembro}"
    pending_area = st.session_state.pop("pending_eval_area", None)
    if pending_area and pending_area in assigned_ids:
        st.session_state[nav_key] = pending_area
    elif assigned_ids and st.session_state.get(nav_key) not in assigned_ids:
        st.session_state[nav_key] = assigned_ids[0]

    selected_area_id = st.session_state.get(nav_key) if assigned_ids else None

    status_material_icon = {
        "completada": ":material/check_circle:",
        "borrador": ":material/edit_note:",
        "pendiente": ":material/radio_button_unchecked:",
    }

    with st.sidebar:
        st.markdown(
            f"""
            <div class="sdc-sidebar-brand">
              {escudo_img_html(40)}
              <div>
                <div class="sdc-sidebar-name">{html.escape(miembro)}</div>
                <div class="sdc-sidebar-role">Cuerpo Técnico · SD Compostela</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            f"<div style='font-size:0.78rem;color:#94A3B8;margin-bottom:8px;display:flex;align-items:center;gap:6px;'>"
            f"{material_icon('event_repeat', 15, '#2DA9E1')} "
            f"<span><strong style='color:#FFFFFF;'>Ciclo:</strong> {html.escape(ciclo)}</span></div>",
            unsafe_allow_html=True,
        )

        if total_count > 0:
            st.markdown(
                f"<div style='font-size:0.82rem;color:#E2E8F0;font-weight:600;margin-bottom:4px;'>"
                f"Progreso: <strong style='color:#FFFFFF;'>{completed_count} de {total_count}</strong> áreas completadas</div>",
                unsafe_allow_html=True,
            )
            st.progress(completed_count / total_count)

            st.markdown(
                "<div style='font-size:0.72rem;color:#94A3B8;font-weight:700;text-transform:uppercase;"
                "letter-spacing:0.05em;margin:10px 0 4px 2px;'>Tus áreas asignadas</div>",
                unsafe_allow_html=True,
            )

            with st.container(key="sidebar_nav"):
                for aid in assigned_ids:
                    area_obj = cuestionario["areas_by_id"][aid]
                    is_active = aid == selected_area_id
                    btn_label = f"{aid} · {area_obj['nombre']}"
                    if st.button(
                        btn_label,
                        icon=status_material_icon[area_statuses[aid]],
                        type="primary" if is_active else "secondary",
                        width="stretch",
                        key=f"eval_side_btn_{aid}",
                    ):
                        if not is_active:
                            st.session_state[nav_key] = aid
                            st.session_state["eval_scroll_top"] = True
                            st.rerun()

            st.markdown(
                f"""
                <div class="sdc-sidebar-legend">
                  <span>{material_icon("check_circle", 14, "#34D399")} Completada</span>
                  <span>{material_icon("edit_note", 14, "#FBBF24")} Borrador</span>
                  <span>{material_icon("radio_button_unchecked", 14, "#94A3B8")} Pendiente</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.divider()
        with st.container(key="sidebar_footer"):
            if st.button("Cambiar mi PIN", icon=":material/key:", width="stretch", key="eval_change_pin_btn"):
                _open_change_pin_dialog(miembro)
            if st.button("Cerrar sesión", icon=":material/logout:", width="stretch", key="eval_logout_btn"):
                on_logout()

    _scroll_to_top_if_needed()

    if not assigned_areas or selected_area_id is None:
        render_institutional_banner(
            title="SD COMPOSTELA · EVALUACIÓN DEL CUERPO TÉCNICO",
            subtitle=f"{titulo_eval} · {miembro}",
            ciclo=ciclo,
        )
        render_empty_state(
            "assignment_late",
            "Sin áreas asignadas",
            "Actualmente no tienes áreas asignadas para evaluar en este periodo.",
        )
        return

    cur_status = area_statuses[selected_area_id]
    status_badge_map = {
        "completada": (
            f'<span class="sdc-pill sdc-pill-green">'
            f'{material_icon("check_circle", 16, "#059669")} Área completada</span>'
        ),
        "borrador": (
            f'<span class="sdc-pill sdc-pill-amber">'
            f'{material_icon("edit_note", 16, "#D97706")} Borrador</span>'
        ),
        "pendiente": (
            f'<span class="sdc-pill sdc-pill-slate">'
            f'{material_icon("radio_button_unchecked", 16, "#64748B")} Pendiente</span>'
        ),
    }
    badge_html = status_badge_map[cur_status]
    if not evaluacion_abierta:
        badge_html += (
            f'<span class="sdc-pill sdc-pill-red">'
            f'{material_icon("lock", 15, "#FFFFFF")} Plazo cerrado</span>'
        )

    render_institutional_banner(
        title="SD COMPOSTELA · EVALUACIÓN DEL CUERPO TÉCNICO",
        subtitle=f"{titulo_eval} · Evaluador: {miembro}",
        ciclo=ciclo,
        badge_html=badge_html,
    )

    if not evaluacion_abierta:
        st.markdown(
            f"""
            <div class="sdc-readonly-banner">
              {material_icon("lock_clock", 22, "#E01E26")}
              <div>
                <strong>Plazo de evaluación cerrado.</strong>
                Puedes consultar tus respuestas guardadas en modo de solo lectura.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    flash_msg = st.session_state.pop("eval_flash_success", None)
    if flash_msg:
        st.success(flash_msg, icon=":material/check_circle:")

    area = cuestionario["areas_by_id"][selected_area_id]
    _preload_area_widgets(miembro, ciclo, area, respuestas_idx, resumen_idx)

    cur_idx = assigned_ids.index(selected_area_id)
    st.markdown(f"### {area['id']} · {area['nombre']}")
    st.markdown(
        f"""
        <div class="sdc-scale-strip">
          <div>
            <strong>Escala de valoración:</strong>
            &nbsp;<strong>1</strong> Deficiente &nbsp;·&nbsp;
            <strong>2</strong> Mejorable &nbsp;·&nbsp;
            <strong>3</strong> Correcto &nbsp;·&nbsp;
            <strong>4</strong> Excelente
          </div>
          <div style="color:#64748B;font-size:0.82rem;">
            Área {cur_idx + 1} de {total_count} · Notas inferiores a 4 requieren motivo
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not area["items"]:
        render_empty_state(
            "quiz",
            "Área sin afirmaciones",
            "Esta área todavía no tiene preguntas configuradas en el cuestionario.",
        )
        return

    items_list = area["items"]
    escala: dict[int, str] = cuestionario["escala"]
    scale_options = [1, 2, 3, 4]

    # Feedback visual inmediato en el borde izquierdo de cada tarjeta según nota
    nota_border_colors = {
        None: "#CBD5E1",
        1: "#E01E26",
        2: "#F59E0B",
        3: "#2DA9E1",
        4: "#0B2239",
    }
    card_css_rules = []
    for item in items_list:
        iid = item["id"]
        safe_iid = _safe_css_key(iid)
        cur_val = st.session_state.get(f"nota_{miembro}_{ciclo}_{selected_area_id}_{iid}")
        border_col = nota_border_colors.get(cur_val if cur_val in (1, 2, 3, 4) else None, "#CBD5E1")
        card_css_rules.append(
            f".st-key-card_{safe_iid} {{ border-left: 4px solid {border_col} !important; }}"
        )
    st.markdown(f"<style>{''.join(card_css_rules)}</style>", unsafe_allow_html=True)

    # Grid de 2 columnas en escritorio (apilado automático en móvil)
    for row_start in range(0, len(items_list), 2):
        row_items = items_list[row_start : row_start + 2]
        cols = st.columns(2, gap="medium")
        for col_idx, item in enumerate(row_items):
            q_num = row_start + col_idx + 1
            item_id = item["id"]
            safe_iid = _safe_css_key(item_id)
            nota_key = f"nota_{miembro}_{ciclo}_{selected_area_id}_{item_id}"
            motivo_key = f"motivo_{miembro}_{ciclo}_{selected_area_id}_{item_id}"

            with cols[col_idx]:
                with st.container(border=True, key=f"card_{safe_iid}"):
                    st.markdown(
                        f"<div class='sdc-q-num'>{q_num:02d} · {html.escape(item_id)}</div>"
                        f"<div class='sdc-q-text'>{html.escape(item['texto'])}</div>",
                        unsafe_allow_html=True,
                    )

                    nota_selected = st.segmented_control(
                        "Valoración",
                        options=scale_options,
                        format_func=lambda v: f"{v} · {escala[v]}",
                        selection_mode="single",
                        key=nota_key,
                        label_visibility="collapsed",
                        disabled=not evaluacion_abierta,
                    )

                    if nota_selected in (1, 2, 3):
                        st.markdown(
                            f"<div class='sdc-motivo-flag'>"
                            f"{material_icon('edit_note', 16, '#991B1B')} "
                            f"Motivo obligatorio (nota inferior a 4)</div>",
                            unsafe_allow_html=True,
                        )
                        st.text_area(
                            "Motivo obligatorio (nota inferior a 4)",
                            key=motivo_key,
                            height=88,
                            label_visibility="collapsed",
                            placeholder="Explica brevemente el motivo de esta valoración...",
                            disabled=not evaluacion_abierta,
                        )

    st.markdown("#### Síntesis cualitativa del área")
    deb_key = f"deb_{miembro}_{ciclo}_{selected_area_id}"
    fort_key = f"fort_{miembro}_{ciclo}_{selected_area_id}"

    col_deb, col_fort = st.columns(2, gap="medium")
    with col_deb:
        st.text_area(
            "Debilidades / Aspectos a mejorar + Propuesta de correcciones",
            key=deb_key,
            height=135,
            placeholder="Describe los aspectos a mejorar y qué medidas concretas propones...",
            disabled=not evaluacion_abierta,
        )
    with col_fort:
        st.text_area(
            "Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo",
            key=fort_key,
            height=135,
            placeholder="Describe los puntos fuertes del área y cómo consolidarlos...",
            disabled=not evaluacion_abierta,
        )

    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)

    has_prev = cur_idx > 0
    has_next = cur_idx < total_count - 1
    prev_area_id = assigned_ids[cur_idx - 1] if has_prev else None
    next_area_id = assigned_ids[cur_idx + 1] if has_next else None

    def _collect_payload(require_complete: bool) -> tuple[list[dict[str, Any]], list[str], str, str, list[str]]:
        rows_to_save: list[dict[str, Any]] = []
        cleared_ids: list[str] = []
        missing: list[str] = []

        for item in items_list:
            iid = item["id"]
            nota_val = st.session_state.get(f"nota_{miembro}_{ciclo}_{selected_area_id}_{iid}")
            motivo_val = (st.session_state.get(f"motivo_{miembro}_{ciclo}_{selected_area_id}_{iid}") or "").strip()

            if nota_val in (1, 2, 3, 4):
                if require_complete and nota_val < 4 and not motivo_val:
                    missing.append(f"**{iid}**: falta el motivo obligatorio (nota {nota_val}).")
                rows_to_save.append(
                    {
                        "item_id": iid,
                        "nota": int(nota_val),
                        "motivo": motivo_val if nota_val < 4 else "",
                    }
                )
            else:
                if require_complete:
                    missing.append(f"**{iid}**: falta seleccionar una puntuación.")
                elif (selected_area_id, iid) in respuestas_idx:
                    cleared_ids.append(iid)

        deb_val = (st.session_state.get(deb_key) or "").strip()
        fort_val = (st.session_state.get(fort_key) or "").strip()

        if require_complete:
            if not deb_val:
                missing.append("**Debilidades / Aspectos a mejorar + Propuesta de correcciones**: obligatorio.")
            if not fort_val:
                missing.append("**Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo**: obligatorio.")

        return rows_to_save, cleared_ids, deb_val, fort_val, missing

    if evaluacion_abierta:
        c_prev, c_draft, c_done, c_next = st.columns([0.9, 1.05, 1.35, 1.25], gap="small")
        with c_prev:
            go_prev = st.button(
                "Área anterior",
                icon=":material/arrow_back:",
                disabled=not has_prev,
                width="stretch",
            )
        with c_draft:
            save_draft = st.button(
                "Guardar borrador",
                icon=":material/save:",
                width="stretch",
            )
        with c_done:
            save_complete = st.button(
                "Guardar y completar área",
                icon=":material/check_circle:",
                type="primary",
                width="stretch",
            )
        with c_next:
            next_btn_label = "Siguiente área" if cur_status == "completada" else "Guardar y siguiente área"
            save_and_next = st.button(
                next_btn_label,
                icon=":material/arrow_forward:",
                disabled=not has_next,
                width="stretch",
            )

        if go_prev and prev_area_id:
            st.session_state["pending_eval_area"] = prev_area_id
            st.session_state["eval_scroll_top"] = True
            st.rerun()

        if save_draft:
            rows_s, cleared, deb_v, fort_v, _ = _collect_payload(require_complete=False)
            try:
                save_area_evaluation(
                    miembro=miembro,
                    area_id=selected_area_id,
                    ciclo=ciclo,
                    respuestas_rows=rows_s,
                    debilidades=deb_v,
                    fortalezas=fort_v,
                    completada=False,
                    cleared_item_ids=cleared,
                )
            except DatabaseError as exc:
                st.error(str(exc))
                return
            st.session_state.setdefault("loaded_areas", set()).discard(f"{ciclo}::{selected_area_id}")
            _ensure_member_data(miembro, ciclo, force=True)
            st.session_state["eval_flash_success"] = f"Borrador guardado en {selected_area_id}."
            st.rerun()

        if save_complete or save_and_next:
            if save_and_next and cur_status == "completada" and next_area_id:
                rows_s, cleared, deb_v, fort_v, missing = _collect_payload(require_complete=True)
                if not missing:
                    try:
                        save_area_evaluation(
                            miembro=miembro,
                            area_id=selected_area_id,
                            ciclo=ciclo,
                            respuestas_rows=rows_s,
                            debilidades=deb_v,
                            fortalezas=fort_v,
                            completada=True,
                            cleared_item_ids=cleared,
                        )
                    except DatabaseError as exc:
                        st.error(str(exc))
                        return
                    st.session_state.setdefault("loaded_areas", set()).discard(f"{ciclo}::{selected_area_id}")
                    _ensure_member_data(miembro, ciclo, force=True)
                    st.session_state["pending_eval_area"] = next_area_id
                    st.session_state["eval_scroll_top"] = True
                    st.rerun()

            rows_s, cleared, deb_v, fort_v, missing = _collect_payload(require_complete=True)
            if missing:
                err_txt = "\n".join(f"- {m}" for m in missing)
                st.error(f"Completa los campos obligatorios antes de finalizar:\n\n{err_txt}")
                return

            try:
                save_area_evaluation(
                    miembro=miembro,
                    area_id=selected_area_id,
                    ciclo=ciclo,
                    respuestas_rows=rows_s,
                    debilidades=deb_v,
                    fortalezas=fort_v,
                    completada=True,
                    cleared_item_ids=cleared,
                )
            except DatabaseError as exc:
                st.error(str(exc))
                return

            st.session_state.setdefault("loaded_areas", set()).discard(f"{ciclo}::{selected_area_id}")
            _ensure_member_data(miembro, ciclo, force=True)
            if save_and_next and next_area_id:
                st.session_state["pending_eval_area"] = next_area_id
                st.session_state["eval_scroll_top"] = True
                st.session_state["eval_flash_success"] = (
                    f"{selected_area_id} completada. Continuando con {next_area_id}."
                )
            else:
                st.session_state["eval_flash_success"] = (
                    f"Área {selected_area_id} · {area['nombre']} completada correctamente."
                )
            st.rerun()
    else:
        c_prev, _, c_next = st.columns([1, 2, 1])
        with c_prev:
            if st.button("Área anterior", icon=":material/arrow_back:", disabled=not has_prev, width="stretch"):
                if prev_area_id:
                    st.session_state["pending_eval_area"] = prev_area_id
                    st.session_state["eval_scroll_top"] = True
                    st.rerun()
        with c_next:
            if st.button("Siguiente área", icon=":material/arrow_forward:", disabled=not has_next, width="stretch"):
                if next_area_id:
                    st.session_state["pending_eval_area"] = next_area_id
                    st.session_state["eval_scroll_top"] = True
                    st.rerun()
