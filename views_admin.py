"""Consola de Dirección Deportiva y Administración (exclusiva para PIN admin)."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from data_loader import normalize_areas_asignadas
from db import (
    DatabaseError,
    create_action_item,
    create_area,
    create_ciclo,
    create_item,
    create_member,
    delete_action_item,
    delete_area,
    delete_item,
    delete_member,
    ensure_seeded_and_fetch_cuestionario,
    fetch_all_admin_data,
    fetch_ciclos,
    get_active_ciclo,
    save_config,
    save_kpis,
    save_members_areas,
    set_active_ciclo,
    update_action_items,
    update_area,
    update_item,
    update_item_kpi_labels,
    update_member,
)
from report import (
    build_area_bar_chart,
    build_area_radar_chart,
    build_consensus_scatter_chart,
    build_participation_html_table,
    compute_report_data,
    generate_html_report,
    generate_raw_csv,
)
from ui_styles import (
    escudo_img_html,
    get_escudo_base64,
    material_icon,
    render_area_glossary_chips,
    render_institutional_banner,
    render_kpi_card,
)


ADMIN_SECTIONS = [
    "1. Panel y Participación",
    "2. Miembros y Asignación",
    "3. Áreas y Preguntas",
    "4. Informe Ejecutivo",
    "5. Carga de KPIs Objetivos",
    "6. Plan de Acción",
]

PLOTLY_CONFIG = {"displayModeBar": False}


def _get_selected_ciclo() -> str:
    if "admin_selected_ciclo" not in st.session_state:
        try:
            st.session_state["admin_selected_ciclo"] = get_active_ciclo()
        except DatabaseError:
            st.session_state["admin_selected_ciclo"] = "1.ª Vuelta 2026/27"
    return st.session_state["admin_selected_ciclo"]


def _ensure_admin_data(ciclo: str, force: bool = False) -> dict[str, Any] | None:
    loaded_ciclo = st.session_state.get("admin_data_ciclo")
    if force or loaded_ciclo != ciclo or "admin_data" not in st.session_state:
        try:
            st.session_state["admin_data"] = fetch_all_admin_data(ciclo)
            st.session_state["admin_data_ciclo"] = ciclo
        except DatabaseError as exc:
            st.error(str(exc))
            return None
    return st.session_state["admin_data"]


def _refresh_all(ciclo: str | None = None) -> None:
    target_ciclo = ciclo or _get_selected_ciclo()
    try:
        st.session_state["cuestionario"] = ensure_seeded_and_fetch_cuestionario()
        st.session_state["admin_data"] = fetch_all_admin_data(target_ciclo)
        st.session_state["admin_data_ciclo"] = target_ciclo
    except DatabaseError as exc:
        st.error(str(exc))


# ====================================================================
# SECCIÓN 1 · PANEL Y CONTROL DE PARTICIPACIÓN
# ====================================================================

def _section_panel_participacion(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    table_html, stats = build_participation_html_table(cuestionario, admin_data)
    report_all = compute_report_data(cuestionario, admin_data, selected_area_id="ALL")

    global_mean_txt = (
        f"{report_all['global_mean_10']:.2f} / 10"
        if report_all["global_mean_10"] is not None
        else "—"
    )

    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        render_kpi_card(
            "Participación global",
            f"{stats['participation_pct']}%",
            "donut_large",
            f"{stats['total_completed']} de {stats['total_assigned']} áreas asignadas",
            accent="blue",
        )
    with k2:
        render_kpi_card(
            "Miembros completados",
            f"{stats['members_completed']} / {stats['members_with_assigned']}",
            "groups",
            f"{stats['total_members']} miembros registrados",
            accent="navy",
        )
    with k3:
        render_kpi_card(
            "Áreas completadas",
            str(stats["total_completed"]),
            "task_alt",
            f"{stats['total_draft']} en estado borrador",
            accent="blue",
        )
    with k4:
        render_kpi_card(
            "Nota media global",
            global_mean_txt,
            "analytics",
            f"{report_all['total_critical']} alertas críticas",
            accent="red" if report_all["total_critical"] > 0 else "navy",
        )

    st.markdown("#### Ajustes de la convocatoria")
    cfg = admin_data.get("config", {})
    cur_open = str(cfg.get("evaluacion_abierta", "true")).strip().lower() != "false"
    cur_title = str(cfg.get("titulo_evaluacion", "Evaluación Cuerpo Técnico — Temporada 2026/27"))

    with st.container(border=True):
        with st.form("admin_quick_config_form", border=False):
            c_left, c_right = st.columns([2.2, 1], vertical_alignment="bottom")
            with c_left:
                new_title = st.text_input("Título visible de la evaluación", value=cur_title)
            with c_right:
                new_open = st.toggle("Evaluación abierta al cuerpo técnico", value=cur_open)

            if st.form_submit_button("Guardar ajustes", icon=":material/save:", type="primary"):
                try:
                    save_config(
                        {
                            "titulo_evaluacion": new_title.strip() or cur_title,
                            "evaluacion_abierta": "true" if new_open else "false",
                        }
                    )
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success("Configuración actualizada.")
                    st.rerun()

    st.markdown("#### Matriz de participación por área")
    if not admin_data.get("miembros"):
        st.info("No hay miembros registrados actualmente.")
        return

    st.markdown(table_html, unsafe_allow_html=True)

    # 1. Leyenda de estados
    st.markdown(
        f"""
        <div class="sdc-legend-row">
          <span class="sdc-legend-item">
            {material_icon("check_circle", 17, "#059669")} Completada
          </span>
          <span class="sdc-legend-item">
            {material_icon("edit_note", 17, "#D97706")} Borrador
          </span>
          <span class="sdc-legend-item">
            {material_icon("schedule", 17, "#94A3B8")} Pendiente
          </span>
          <span class="sdc-legend-item">
            <span style="color:#94A3B8;font-weight:800;padding:0 4px;">—</span> No asignada
          </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Glosario de áreas estructurado en chips
    render_area_glossary_chips(cuestionario["areas"])


# ====================================================================
# SECCIÓN 2 · GESTIÓN DE MIEMBROS Y ASIGNACIÓN DE ÁREAS
# ====================================================================

def _section_gestion_miembros(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    miembros = admin_data.get("miembros", [])
    areas = cuestionario["areas"]
    valid_area_ids = [a["id"] for a in areas]

    st.markdown("#### Asignación de áreas por miembro")
    st.caption("Marca las áreas asignadas a cada integrante del cuerpo técnico y guarda los cambios.")

    if miembros and valid_area_ids:
        matrix_rows = []
        for m in miembros:
            nombre = str(m.get("nombre", "")).strip()
            assigned = set(normalize_areas_asignadas(m.get("areas_asignadas"), valid_area_ids))
            row: dict[str, Any] = {"Miembro": nombre}
            for aid in valid_area_ids:
                row[aid] = aid in assigned
            matrix_rows.append(row)

        matrix_df = pd.DataFrame(matrix_rows)
        col_cfg: dict[str, Any] = {
            "Miembro": st.column_config.TextColumn("Miembro", width="medium", disabled=True),
        }
        for a in areas:
            col_cfg[a["id"]] = st.column_config.CheckboxColumn(
                a["id"],
                help=a["nombre"],
                width="small",
                default=False,
            )

        dynamic_height = (len(matrix_df) + 1) * 38 + 14
        edited_df = st.data_editor(
            matrix_df,
            column_config=col_cfg,
            use_container_width=True,
            height=dynamic_height,
            hide_index=True,
            key="admin_members_areas_editor",
        )

        render_area_glossary_chips(areas)
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

        if st.button("Guardar asignaciones", icon=":material/save:", type="primary"):
            updates: dict[str, list[str]] = {}
            for _, row in edited_df.iterrows():
                nombre = str(row["Miembro"])
                updates[nombre] = [aid for aid in valid_area_ids if bool(row[aid])]
            try:
                save_members_areas(updates)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all(ciclo)
                st.success("Asignaciones guardadas correctamente.")
                st.rerun()
    else:
        st.info("Registra al menos un miembro y un área para configurar asignaciones.")

    st.divider()
    st.markdown("#### Administración de altas, edición y bajas")

    # 3 desplegables cerrados por defecto
    with st.expander("Añadir nuevo miembro", icon=":material/person_add:", expanded=False):
        with st.form("admin_add_member_form", border=False, clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                new_name = st.text_input("Nombre del integrante", placeholder="Ej. LUCAS")
            with c2:
                new_pin = st.text_input("PIN personal único", placeholder="Ej. 4829")
            init_areas = st.multiselect(
                "Áreas iniciales asignadas",
                options=valid_area_ids,
                format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
            )
            if st.form_submit_button("Registrar miembro", icon=":material/person_add:", type="primary"):
                try:
                    create_member(new_name, new_pin, init_areas)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success(f"Miembro '{new_name.strip()}' registrado.")
                    st.rerun()

    with st.expander("Editar miembro existente (nombre y PIN)", icon=":material/manage_accounts:", expanded=False):
        if not miembros:
            st.info("No hay miembros disponibles para editar.")
        else:
            member_names = [str(m.get("nombre", "")).strip() for m in miembros]
            member_by_name = {str(m.get("nombre", "")).strip(): m for m in miembros}
            selected_member = st.selectbox("Selecciona integrante", options=member_names, key="admin_edit_member_sel")
            sel_data = member_by_name[selected_member]

            with st.form("admin_edit_member_form", border=False):
                c1, c2 = st.columns(2)
                with c1:
                    edited_name = st.text_input("Nombre", value=selected_member)
                with c2:
                    edited_pin = st.text_input("PIN personal", value=str(sel_data.get("pin") or ""))
                if st.form_submit_button("Actualizar datos", icon=":material/save:", type="primary"):
                    try:
                        update_member(selected_member, edited_name, edited_pin)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all(ciclo)
                        st.success("Datos actualizados.")
                        st.rerun()

    with st.expander("Eliminar miembro", icon=":material/person_remove:", expanded=False):
        if not miembros:
            st.info("No hay miembros disponibles para eliminar.")
        else:
            member_names = [str(m.get("nombre", "")).strip() for m in miembros]
            del_member_sel = st.selectbox("Integrante a dar de baja", options=member_names, key="admin_del_member_sel")
            confirm_del = st.checkbox(
                f"Confirmo que deseo eliminar a '{del_member_sel}' y sus valoraciones históricas",
                key=f"confirm_del_member_{del_member_sel}",
            )
            if st.button(
                "Eliminar miembro definitivamente",
                icon=":material/delete:",
                disabled=not confirm_del,
            ):
                try:
                    delete_member(del_member_sel)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success(f"Integrante '{del_member_sel}' eliminado.")
                    st.rerun()


# ====================================================================
# SECCIÓN 3 · GESTIÓN DE ÁREAS Y PREGUNTAS (3 BOTONES EN PÁGINA)
# ====================================================================

def _subvista_gestion_areas(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    areas = cuestionario["areas"]
    resp_count_by_area: dict[str, int] = {}
    for r in admin_data.get("respuestas", []):
        aid = str(r.get("area_id", ""))
        resp_count_by_area[aid] = resp_count_by_area.get(aid, 0) + 1

    st.markdown("### Gestionar Áreas")
    col_new, col_edit = st.columns(2, gap="medium")

    with col_new:
        with st.container(border=True):
            st.markdown("#### Nueva área de evaluación")
            with st.form("admin_create_area_form", border=False, clear_on_submit=True):
                next_order = max([a["orden"] for a in areas], default=0) + 1
                new_area_id = st.text_input("Código corto", placeholder="Ej. ANUT")
                new_area_name = st.text_input("Nombre del área", placeholder="Ej. Área de Nutrición")
                new_area_order = st.number_input("Orden de aparición", min_value=1, value=next_order, step=1)
                if st.form_submit_button("Crear área", icon=":material/add_circle:", type="primary", use_container_width=True):
                    try:
                        create_area(new_area_id, new_area_name, int(new_area_order))
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all(ciclo)
                        st.success(f"Área '{new_area_id.strip().upper()}' creada.")
                        st.rerun()

    with col_edit:
        with st.container(border=True):
            st.markdown("#### Renombrar, reordenar o eliminar")
            if not areas:
                st.info("No hay áreas registradas.")
            else:
                area_ids = [a["id"] for a in areas]
                sel_aid = st.selectbox(
                    "Selecciona área",
                    options=area_ids,
                    format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
                    key="admin_crud_area_select",
                )
                sel_area = cuestionario["areas_by_id"][sel_aid]
                with st.form("admin_edit_area_form", border=False):
                    edit_aname = st.text_input("Nombre del área", value=sel_area["nombre"])
                    edit_aorder = st.number_input(
                        "Orden",
                        min_value=1,
                        value=max(1, int(sel_area.get("orden") or 1)),
                        step=1,
                    )
                    if st.form_submit_button("Guardar cambios", icon=":material/save:", type="primary", use_container_width=True):
                        try:
                            update_area(sel_aid, edit_aname, int(edit_aorder))
                        except DatabaseError as exc:
                            st.error(str(exc))
                        else:
                            _refresh_all(ciclo)
                            st.success(f"Área '{sel_aid}' actualizada.")
                            st.rerun()

                assoc_count = resp_count_by_area.get(sel_aid, 0)
                if assoc_count > 0:
                    st.warning(
                        f"Esta área cuenta con {assoc_count} respuestas registradas en el ciclo actual.",
                        icon=":material/warning:",
                    )
                confirm_del_area = st.checkbox(
                    f"Confirmo eliminar el área '{sel_aid}' y todo su contenido",
                    key=f"confirm_del_area_{sel_aid}",
                )
                if st.button("Eliminar área", icon=":material/delete:", disabled=not confirm_del_area, use_container_width=True):
                    try:
                        delete_area(sel_aid)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all(ciclo)
                        st.success(f"Área '{sel_aid}' eliminada.")
                        st.rerun()


def _subvista_gestion_preguntas(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    areas = cuestionario["areas"]
    st.markdown("### Gestionar Preguntas por Área")

    if not areas:
        st.info("Crea primero al menos un área para añadir preguntas.")
        return

    resp_count_by_item: dict[str, int] = {}
    for r in admin_data.get("respuestas", []):
        iid = str(r.get("item_id", ""))
        resp_count_by_item[iid] = resp_count_by_item.get(iid, 0) + 1

    target_aid = st.selectbox(
        "Área seleccionada",
        options=[a["id"] for a in areas],
        format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
        key="admin_crud_items_area_select",
    )
    target_area = cuestionario["areas_by_id"][target_aid]
    area_items = target_area["items"]

    with st.expander(f"Añadir nueva afirmación en {target_aid}", icon=":material/add_circle:", expanded=False):
        with st.form("admin_add_item_form", border=False, clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            suggested_num = len(area_items) + 1
            with c1:
                new_item_id = st.text_input("Código de pregunta", value=f"{target_aid}_{suggested_num:02d}")
            with c2:
                new_item_order = st.number_input("Orden", min_value=1, value=suggested_num, step=1)
            new_item_texto = st.text_area("Texto de la afirmación", height=85)
            new_item_kpi = st.text_input(
                "Indicador KPI asociado (opcional)",
                placeholder="Dejar en blanco si no requiere métrica objetiva",
            )
            if st.form_submit_button("Añadir pregunta", icon=":material/save:", type="primary"):
                try:
                    create_item(new_item_id, target_aid, new_item_texto, new_item_kpi, int(new_item_order))
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success(f"Pregunta '{new_item_id.strip().upper()}' añadida.")
                    st.rerun()

    if not area_items:
        st.info("Esta área aún no tiene preguntas registradas.")
        return

    st.markdown(f"#### Preguntas del área ({len(area_items)})")
    for item in area_items:
        iid = item["id"]
        with st.expander(f"{item['orden']:02d}. {iid} — {item['texto']}", expanded=False):
            with st.form(f"admin_edit_item_form_{iid}", border=False):
                ed_order = st.number_input(
                    "Orden",
                    min_value=1,
                    value=max(1, int(item.get("orden") or 1)),
                    step=1,
                    key=f"ed_item_ord_{iid}",
                )
                ed_texto = st.text_area("Texto de la afirmación", value=item["texto"], key=f"ed_item_txt_{iid}", height=80)
                if st.form_submit_button("Guardar pregunta", icon=":material/save:", type="primary"):
                    try:
                        update_item(iid, ed_texto, item.get("kpi_label"), int(ed_order))
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all(ciclo)
                        st.success(f"Pregunta '{iid}' actualizada.")
                        st.rerun()

            item_resps = resp_count_by_item.get(iid, 0)
            if item_resps > 0:
                st.caption(f"Esta pregunta tiene {item_resps} valoraciones registradas en el ciclo actual.")
            confirm_del_item = st.checkbox(f"Confirmar borrado de {iid}", key=f"conf_del_item_{iid}")
            if st.button(f"Eliminar {iid}", icon=":material/delete:", disabled=not confirm_del_item, key=f"btn_del_item_{iid}"):
                try:
                    delete_item(iid, target_aid)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success(f"Pregunta '{iid}' eliminada.")
                    st.rerun()


def _subvista_indicadores_kpi(
    cuestionario: dict[str, Any],
    ciclo: str,
) -> None:
    areas = cuestionario["areas"]
    st.markdown("### Indicadores KPI por Pregunta")
    st.caption(
        "Activa, modifica o retira la etiqueta de indicador objetivo vinculada a cada afirmación."
    )

    if not areas:
        st.info("No hay áreas configuradas.")
        return

    target_aid = st.selectbox(
        "Selecciona área",
        options=[a["id"] for a in areas],
        format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
        key="admin_kpi_labels_area_sel",
    )
    target_area = cuestionario["areas_by_id"][target_aid]
    items = target_area["items"]

    if not items:
        st.info("Esta área no contiene preguntas.")
        return

    with st.form(f"admin_kpi_labels_form_{target_aid}", border=False):
        for idx, item in enumerate(items, start=1):
            iid = item["id"]
            cur_kpi = str(item.get("kpi_label") or "")
            with st.container(border=True):
                st.markdown(f"**{idx:02d}. {iid}** — {item['texto']}")
                st.text_input(
                    "Etiqueta KPI objetivo (dejar vacío para desactivar)",
                    value=cur_kpi,
                    key=f"kpi_lbl_input_{iid}",
                    placeholder="Ej. % de sesiones planificadas con antelación",
                )

        if st.form_submit_button("Guardar indicadores KPI", icon=":material/save:", type="primary", use_container_width=True):
            updates = [
                {
                    "id": item["id"],
                    "kpi_label": str(st.session_state.get(f"kpi_lbl_input_{item['id']}") or "").strip(),
                }
                for item in items
            ]
            try:
                update_item_kpi_labels(updates)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all(ciclo)
                st.success(f"Indicadores KPI de {target_aid} actualizados.")
                st.rerun()


def _section_gestion_areas_preguntas(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    subvista = st.session_state.get("gestion_subvista")

    if not subvista:
        st.markdown("#### Centro de configuración del cuestionario")
        st.caption("Elige el bloque que deseas gestionar.")

        c1, c2, c3 = st.columns(3, gap="medium")
        with c1:
            st.markdown(
                f"""
                <div class="sdc-hub-card">
                  {material_icon("folder_open", 28, "#2DA9E1")}
                  <div class="sdc-hub-title">Gestionar Áreas</div>
                  <div class="sdc-hub-desc">
                    Crear nuevas áreas, renombrar títulos, ajustar el orden o retirar áreas obsoletas.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Abrir Áreas", icon=":material/arrow_forward:", type="primary", use_container_width=True, key="hub_btn_areas"):
                st.session_state["gestion_subvista"] = "areas"
                st.rerun()

        with c2:
            st.markdown(
                f"""
                <div class="sdc-hub-card">
                  {material_icon("quiz", 28, "#2DA9E1")}
                  <div class="sdc-hub-title">Gestionar Preguntas</div>
                  <div class="sdc-hub-desc">
                    Seleccionar un área para añadir afirmaciones, editar su redacción, reordenarlas o eliminarlas.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Abrir Preguntas", icon=":material/arrow_forward:", type="primary", use_container_width=True, key="hub_btn_preg"):
                st.session_state["gestion_subvista"] = "preguntas"
                st.rerun()

        with c3:
            st.markdown(
                f"""
                <div class="sdc-hub-card">
                  {material_icon("speed", 28, "#2DA9E1")}
                  <div class="sdc-hub-title">Indicadores KPI por Pregunta</div>
                  <div class="sdc-hub-desc">
                    Activar, editar o desvincular la métrica objetiva asociada a cada pregunta del cuestionario.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Abrir Indicadores", icon=":material/arrow_forward:", type="primary", use_container_width=True, key="hub_btn_kpis"):
                st.session_state["gestion_subvista"] = "kpis_preguntas"
                st.rerun()
        return

    if st.button("Volver a Gestión de Áreas y Preguntas", icon=":material/arrow_back:"):
        st.session_state["gestion_subvista"] = None
        st.rerun()

    st.divider()
    if subvista == "areas":
        _subvista_gestion_areas(cuestionario, admin_data, ciclo)
    elif subvista == "preguntas":
        _subvista_gestion_preguntas(cuestionario, admin_data, ciclo)
    elif subvista == "kpis_preguntas":
        _subvista_indicadores_kpi(cuestionario, ciclo)


# ====================================================================
# SECCIÓN 4 · INFORME EJECUTIVO, GRÁFICOS Y EXPORTACIÓN (ESCALA 10)
# ====================================================================

def _section_informe_ejecutivo(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    cfg = admin_data.get("config", {})
    titulo_eval = str(cfg.get("titulo_evaluacion", "Evaluación Cuerpo Técnico"))

    with st.container(border=True):
        c_tog, c_fil = st.columns([1.2, 1], vertical_alignment="center")
        with c_tog:
            anonymous = st.toggle(
                "Modo anónimo (ocultar nombres en observaciones y textos)",
                value=False,
                key="admin_report_anon",
            )
        with c_fil:
            area_opts = ["ALL"] + [a["id"] for a in cuestionario["areas"]]
            selected_area_id = st.selectbox(
                "Filtrar ámbito del informe",
                options=area_opts,
                format_func=lambda aid: (
                    "Todas las áreas"
                    if aid == "ALL"
                    else f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
                ),
                key="admin_report_area_filter",
            )

        filter_label = (
            "Todas las áreas"
            if selected_area_id == "ALL"
            else f"{selected_area_id} · {cuestionario['areas_by_id'][selected_area_id]['nombre']}"
        )
        report_data = compute_report_data(cuestionario, admin_data, selected_area_id=selected_area_id)

        date_tag = datetime.now().strftime("%Y%m%d")
        area_tag = "todas" if selected_area_id == "ALL" else selected_area_id.lower()
        html_bytes = generate_html_report(
            report_data=report_data,
            anonymous=anonymous,
            filter_label=filter_label,
            titulo_evaluacion=titulo_eval,
            ciclo=ciclo,
            escudo_b64=get_escudo_base64(),
        ).encode("utf-8")
        csv_bytes = generate_raw_csv(
            cuestionario,
            admin_data,
            selected_area_id=selected_area_id,
            anonymous=anonymous,
        )

        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                "Descargar Informe HTML (listo para imprimir / PDF)",
                data=html_bytes,
                file_name=f"informe_sd_compostela_{area_tag}_{date_tag}.html",
                mime="text/html",
                icon=":material/description:",
                type="primary",
                use_container_width=True,
            )
        with dl2:
            st.download_button(
                "Exportar datos brutos (CSV)",
                data=csv_bytes,
                file_name=f"datos_sd_compostela_{area_tag}_{date_tag}.csv",
                mime="text/csv",
                icon=":material/download:",
                use_container_width=True,
            )

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    m1, m2, m3 = st.columns(3, gap="medium")
    with m1:
        render_kpi_card(
            "Nota media global",
            f"{report_data['global_mean_10']:.2f} / 10" if report_data["global_mean_10"] is not None else "—",
            "grade",
            "Conversión directa sobre 10",
            accent="navy",
        )
    with m2:
        render_kpi_card(
            "Respuestas recibidas",
            str(report_data["total_respuestas"]),
            "fact_check",
            f"Ciclo: {ciclo}",
            accent="blue",
        )
    with m3:
        render_kpi_card(
            "Alertas críticas",
            str(report_data["total_critical"]),
            "warning",
            "Media < 7.5 / 10 o Discrepancia >= 2.0",
            accent="red" if report_data["total_critical"] > 0 else "blue",
        )

    # Gráficos Plotly (escala sobre 10)
    g1, g2 = st.columns([1.15, 1], gap="medium")
    with g1:
        with st.container(border=True):
            st.plotly_chart(build_area_bar_chart(report_data), use_container_width=True, config=PLOTLY_CONFIG)
    with g2:
        with st.container(border=True):
            st.plotly_chart(build_area_radar_chart(report_data), use_container_width=True, config=PLOTLY_CONFIG)

    with st.container(border=True):
        st.plotly_chart(
            build_consensus_scatter_chart(report_data, selected_area_id=selected_area_id),
            use_container_width=True,
            config=PLOTLY_CONFIG,
        )

    st.markdown("#### Alertas Críticas (Media < 7.5 / 10 o Discrepancia >= 2.0)")
    if report_data["critical_items"]:
        for crit in report_data["critical_items"]:
            reasons = " · ".join(crit["alert_reasons"])
            media_str = f"{crit['media_10']:.2f} / 10" if crit["media_10"] is not None else "—"
            std_str = f"{crit['std_10']:.2f}" if crit["std_10"] is not None else "—"
            st.markdown(
                f"""
                <div class="sdc-alert-card">
                  <div class="sdc-alert-title">
                    {material_icon("warning", 18, "#E01E26")}
                    <span>{html.escape(crit['item_id'])} · {html.escape(crit['area_nombre'])}</span>
                    <span class="sdc-pill sdc-pill-red" style="font-size:0.72rem;padding:2px 8px;">{html.escape(reasons)}</span>
                  </div>
                  <div class="sdc-alert-body">{html.escape(crit['texto'])}</div>
                  <div class="sdc-alert-meta">
                    Media: <strong>{media_str}</strong> · Discrepancia (DT): <strong>{std_str}</strong> · Respuestas: <strong>{crit['n']}</strong>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        st.success("No se detectaron puntos críticos bajo los umbrales establecidos.", icon=":material/check_circle:")

    st.divider()
    st.markdown("#### Desglose detallado por área")
    for area in report_data["areas"]:
        media_area_str = f"{area['media_10']:.2f} / 10" if area["media_10"] is not None else "—"
        with st.container(border=True):
            st.markdown(f"##### {area['area_id']} · {area['area_nombre']}")
            st.caption(
                f"Media del área: {media_area_str} · Respuestas: {area['n_respuestas']} · Evaluadores: {area['n_evaluadores']}"
            )

            table_rows = []
            for item in area["items"]:
                minmax = (
                    f"{item['min_10']:.1f} / {item['max_10']:.1f}"
                    if item["min_10"] is not None
                    else "—"
                )
                kpi_disp = (
                    (item["valor_kpi"] if item["valor_kpi"] else "Sin registrar")
                    if item["kpi_label"]
                    else "—"
                )
                table_rows.append(
                    {
                        "Código": item["item_id"],
                        "Afirmación": item["texto"],
                        "Media (/10)": round(item["media_10"], 2) if item["media_10"] is not None else None,
                        "Mín / Máx": minmax,
                        "DT": round(item["std_10"], 2) if item["std_10"] is not None else None,
                        "N": item["n"],
                        "KPI objetivo": kpi_disp,
                        "Estado": ", ".join(item["alert_reasons"]) if item["is_critical"] else "Correcto",
                    }
                )
            st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

            motivos_items = [it for it in area["items"] if it["motivos"]]
            st.markdown("**Observaciones registradas (puntuación inferior a 10)**")
            if motivos_items:
                for it in motivos_items:
                    st.markdown(f"- **{it['item_id']}**: {it['texto']}")
                    for m in it["motivos"]:
                        autor = "Evaluador anónimo" if anonymous else m["miembro"]
                        st.markdown(
                            f"  - **{m['nota_10']:.1f} / 10 ({m['escala_label']})** — *{autor}*: {m['motivo']}"
                        )
            else:
                st.caption("Sin observaciones de mejora en esta área.")

            c_deb, c_fort = st.columns(2, gap="medium")
            with c_deb:
                st.markdown("**Debilidades / Mejora + Correcciones**")
                if area["resumenes"]:
                    for idx, res in enumerate(area["resumenes"], start=1):
                        if res["debilidades"]:
                            autor = f"Evaluador {idx}" if anonymous else res["miembro"]
                            with st.container(border=True):
                                st.caption(autor)
                                st.write(res["debilidades"])
                else:
                    st.caption("Sin registros.")
            with c_fort:
                st.markdown("**Fortalezas / Mantener + Refuerzo**")
                if area["resumenes"]:
                    for idx, res in enumerate(area["resumenes"], start=1):
                        if res["fortalezas"]:
                            autor = f"Evaluador {idx}" if anonymous else res["miembro"]
                            with st.container(border=True):
                                st.caption(autor)
                                st.write(res["fortalezas"])
                else:
                    st.caption("Sin registros.")


# ====================================================================
# SECCIÓN 5 · CARGA DE KPIS OBJETIVOS
# ====================================================================

def _section_carga_kpis(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    kpi_areas = cuestionario["kpi_areas"]
    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})

    if not kpi_areas:
        st.info("No hay indicadores KPI definidos en las preguntas del cuestionario.")
        return

    st.caption(f"Registra las métricas objetivas correspondientes al periodo **{ciclo}**.")
    filter_opts = ["ALL"] + [a["id"] for a in kpi_areas]
    sel_kpi_area = st.selectbox(
        "Filtrar por área",
        options=filter_opts,
        format_func=lambda aid: (
            "Todas las áreas con indicadores KPI"
            if aid == "ALL"
            else f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
        ),
        key="admin_kpi_area_filter",
    )

    visible_kpi_areas = (
        kpi_areas if sel_kpi_area == "ALL" else [a for a in kpi_areas if a["id"] == sel_kpi_area]
    )

    with st.form("admin_kpis_form", border=False):
        for area in visible_kpi_areas:
            st.markdown(f"#### {area['id']} · {area['nombre']}")
            for item in area["items"]:
                aid = area["id"]
                iid = item["id"]
                saved_val = str(kpis_by_key.get((aid, iid), {}).get("valor_kpi") or "")
                with st.container(border=True):
                    st.markdown(f"**{iid}** — {item['texto']}")
                    st.text_area(
                        f"Métrica: {item['kpi_label']}",
                        value=saved_val,
                        key=f"kpi_val_{ciclo}_{aid}_{iid}",
                        height=72,
                        placeholder="Introduce el dato objetivo medido en el periodo...",
                    )

        if st.form_submit_button("Guardar indicadores KPI", icon=":material/save:", type="primary", use_container_width=True):
            rows_to_upsert = []
            for area in visible_kpi_areas:
                for item in area["items"]:
                    aid = area["id"]
                    iid = item["id"]
                    rows_to_upsert.append(
                        {
                            "area_id": aid,
                            "item_id": iid,
                            "valor_kpi": str(st.session_state.get(f"kpi_val_{ciclo}_{aid}_{iid}") or "").strip(),
                        }
                    )
            try:
                save_kpis(ciclo, rows_to_upsert)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all(ciclo)
                st.success("Indicadores KPI guardados correctamente.")
                st.rerun()


# ====================================================================
# SECCIÓN 6 · PLAN DE ACCIÓN (ACUERDOS DE REUNIÓN)
# ====================================================================

def _section_plan_accion(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
    ciclo: str,
) -> None:
    areas = cuestionario["areas"]
    area_ids = [a["id"] for a in areas]
    area_choices = ["General", *area_ids]

    st.markdown("#### Nuevo acuerdo de reunión")
    with st.container(border=True):
        with st.form("admin_add_action_form", border=False, clear_on_submit=True):
            c1, c2, c3, c4 = st.columns([1.2, 1, 0.9, 0.9])
            with c1:
                act_area = st.selectbox(
                    "Área",
                    options=area_choices,
                    format_func=lambda aid: (
                        "General / Club"
                        if aid == "General"
                        else f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
                    ),
                )
            with c2:
                act_resp = st.text_input("Responsable", placeholder="Ej. Primer Entrenador")
            with c3:
                act_fecha = st.text_input("Fecha revisión", placeholder="Ej. 15/01/2027")
            with c4:
                act_estado = st.selectbox("Estado", options=["Pendiente", "En curso", "Completado"])

            p1, p2 = st.columns(2)
            with p1:
                act_prob = st.text_area("Problema detectado", height=76)
            with p2:
                act_accion = st.text_area("Acción concreta acordada", height=76)

            if st.form_submit_button("Registrar acuerdo", icon=":material/add_task:", type="primary"):
                try:
                    create_action_item(ciclo, act_area, act_prob, act_accion, act_resp, act_fecha, act_estado)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success("Acuerdo incorporado al plan de acción.")
                    st.rerun()

    st.markdown(f"#### Acuerdos registrados — {ciclo}")
    plan_rows = admin_data.get("plan_accion", [])
    if not plan_rows:
        st.info("No hay acuerdos registrados en este periodo.")
        return

    # Resumen visual con badges de estado
    badge_cols = st.columns(3, gap="small")
    cnt_pend = sum(1 for r in plan_rows if str(r.get("estado")) == "Pendiente")
    cnt_prog = sum(1 for r in plan_rows if str(r.get("estado")) == "En curso")
    cnt_done = sum(1 for r in plan_rows if str(r.get("estado")) == "Completado")
    with badge_cols[0]:
        st.markdown(
            f'<div class="sdc-pill sdc-pill-red" style="width:100%;justify-content:center;">'
            f'{material_icon("schedule", 16, "#FFFFFF")} Pendiente: {cnt_pend}</div>',
            unsafe_allow_html=True,
        )
    with badge_cols[1]:
        st.markdown(
            f'<div class="sdc-pill sdc-pill-amber" style="width:100%;justify-content:center;">'
            f'{material_icon("sync", 16, "#92400E")} En curso: {cnt_prog}</div>',
            unsafe_allow_html=True,
        )
    with badge_cols[2]:
        st.markdown(
            f'<div class="sdc-pill sdc-pill-green" style="width:100%;justify-content:center;">'
            f'{material_icon("check_circle", 16, "#059669")} Completado: {cnt_done}</div>',
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    df_plan = pd.DataFrame(
        [
            {
                "ID": int(r["id"]),
                "Área": str(r.get("area_id") or "General"),
                "Problema": str(r.get("problema") or ""),
                "Acción": str(r.get("accion") or ""),
                "Responsable": str(r.get("responsable") or ""),
                "Fecha revisión": str(r.get("fecha_revision") or ""),
                "Estado": str(r.get("estado") or "Pendiente"),
            }
            for r in plan_rows
        ]
    )

    edited_plan = st.data_editor(
        df_plan,
        column_config={
            "ID": st.column_config.NumberColumn("N.º", width="small", disabled=True),
            "Área": st.column_config.SelectboxColumn("Área", options=area_choices, width="small", required=True),
            "Problema": st.column_config.TextColumn("Problema detectado", required=True),
            "Acción": st.column_config.TextColumn("Acción acordada", required=True),
            "Responsable": st.column_config.TextColumn("Responsable"),
            "Fecha revisión": st.column_config.TextColumn("Revisión"),
            "Estado": st.column_config.SelectboxColumn(
                "Estado",
                options=["Pendiente", "En curso", "Completado"],
                required=True,
            ),
        },
        use_container_width=True,
        height=(len(df_plan) + 1) * 38 + 14,
        hide_index=True,
        key="admin_plan_editor",
    )

    col_save_p, col_del_p = st.columns([1.2, 1])
    with col_save_p:
        if st.button("Guardar cambios del plan", icon=":material/save:", type="primary", use_container_width=True):
            payload = [
                {
                    "id": int(row["ID"]),
                    "area_id": str(row["Área"]),
                    "problema": str(row["Problema"]),
                    "accion": str(row["Acción"]),
                    "responsable": str(row["Responsable"]),
                    "fecha_revision": str(row["Fecha revisión"]),
                    "estado": str(row["Estado"]),
                }
                for _, row in edited_plan.iterrows()
            ]
            try:
                update_action_items(payload)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all(ciclo)
                st.success("Plan de acción actualizado.")
                st.rerun()

    with col_del_p:
        with st.expander("Eliminar acuerdo", icon=":material/delete:", expanded=False):
            del_id = st.selectbox(
                "Selecciona número de acuerdo",
                options=[int(r["id"]) for r in plan_rows],
                key="admin_del_plan_id",
            )
            conf_del_plan = st.checkbox(f"Confirmar borrado del acuerdo #{del_id}", key="conf_del_plan_chk")
            if st.button("Eliminar acuerdo", icon=":material/delete:", disabled=not conf_del_plan, use_container_width=True):
                try:
                    delete_action_item(int(del_id))
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all(ciclo)
                    st.success(f"Acuerdo #{del_id} eliminado.")
                    st.rerun()


# ====================================================================
# CONSOLA PRINCIPAL ADMIN
# ====================================================================

def render_admin_console(
    cuestionario: dict[str, Any],
    on_logout: Any,
) -> None:
    """Renderiza exclusivamente la Consola de Dirección Deportiva y Administración."""
    try:
        ciclos = fetch_ciclos()
    except DatabaseError as exc:
        st.error(str(exc))
        with st.sidebar:
            if st.button("Cerrar sesión", icon=":material/logout:", use_container_width=True, key="adm_out_err"):
                on_logout()
        return

    ciclo_names = [str(c["nombre"]) for c in ciclos]
    active_name = next((str(c["nombre"]) for c in ciclos if c.get("activo")), ciclo_names[0])

    if st.session_state.get("admin_selected_ciclo") not in ciclo_names:
        st.session_state["admin_selected_ciclo"] = active_name

    with st.sidebar:
        st.markdown(
            f"""
            <div class="sdc-sidebar-brand">
              {escudo_img_html(40)}
              <div>
                <div class="sdc-sidebar-name">Dirección Deportiva</div>
                <div class="sdc-sidebar-role">SD Compostela · Administración</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        selected_ciclo = st.selectbox(
            "Periodo / Ciclo visualizado",
            options=ciclo_names,
            format_func=lambda n: f"{n} (Activo)" if n == active_name else n,
            key="admin_selected_ciclo",
        )

        with st.expander("Gestionar ciclos", icon=":material/add_circle:", expanded=False):
            if selected_ciclo != active_name:
                if st.button(
                    f"Activar '{selected_ciclo}' para el CT",
                    icon=":material/check_circle:",
                    use_container_width=True,
                ):
                    try:
                        set_active_ciclo(selected_ciclo)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        st.session_state.pop("login_ciclo_label", None)
                        _refresh_all(selected_ciclo)
                        st.success(f"Periodo activo cambiado a '{selected_ciclo}'.")
                        st.rerun()

            with st.form("admin_new_ciclo_form", border=False, clear_on_submit=True):
                new_ciclo_name = st.text_input("Nuevo periodo", placeholder="Ej. 2.ª Vuelta 2026/27")
                activate_now = st.checkbox("Establecer como ciclo activo", value=True)
                if st.form_submit_button("Crear ciclo", icon=":material/add:", type="primary", use_container_width=True):
                    try:
                        create_ciclo(new_ciclo_name, activar=activate_now)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        clean_c = new_ciclo_name.strip()
                        st.session_state["admin_selected_ciclo"] = clean_c
                        st.session_state.pop("login_ciclo_label", None)
                        _refresh_all(clean_c)
                        st.success(f"Periodo '{clean_c}' creado.")
                        st.rerun()

        st.divider()
        section = st.radio(
            "Navegación",
            options=ADMIN_SECTIONS,
            key="admin_nav_section",
        )

        st.divider()
        if st.button("Actualizar datos", icon=":material/refresh:", use_container_width=True):
            _refresh_all(selected_ciclo)
            st.rerun()
        if st.button("Cerrar sesión", icon=":material/logout:", use_container_width=True, key="admin_logout_btn"):
            on_logout()

    admin_data = _ensure_admin_data(selected_ciclo)
    if admin_data is None:
        return

    cfg = admin_data.get("config", {})
    titulo_eval = str(cfg.get("titulo_evaluacion", "Evaluación Cuerpo Técnico"))
    is_open = str(cfg.get("evaluacion_abierta", "true")).strip().lower() != "false"

    badge_html = (
        f'<span class="sdc-pill sdc-pill-celeste">'
        f'{material_icon("verified", 15, "#FFFFFF")} Ciclo activo</span>'
        if selected_ciclo == active_name
        else f'<span class="sdc-pill sdc-pill-slate">'
             f'{material_icon("history", 15, "#334155")} Histórico</span>'
    )
    if not is_open:
        badge_html += (
            f'<span class="sdc-pill sdc-pill-red">'
            f'{material_icon("lock", 15, "#FFFFFF")} Evaluación cerrada</span>'
        )

    render_institutional_banner(
        title="SD COMPOSTELA · DIRECCIÓN DEPORTIVA",
        subtitle=titulo_eval,
        ciclo=selected_ciclo,
        badge_html=badge_html,
    )

    if section == ADMIN_SECTIONS[0]:
        _section_panel_participacion(cuestionario, admin_data, selected_ciclo)
    elif section == ADMIN_SECTIONS[1]:
        _section_gestion_miembros(cuestionario, admin_data, selected_ciclo)
    elif section == ADMIN_SECTIONS[2]:
        _section_gestion_areas_preguntas(cuestionario, admin_data, selected_ciclo)
    elif section == ADMIN_SECTIONS[3]:
        _section_informe_ejecutivo(cuestionario, admin_data, selected_ciclo)
    elif section == ADMIN_SECTIONS[4]:
        _section_carga_kpis(cuestionario, admin_data, selected_ciclo)
    elif section == ADMIN_SECTIONS[5]:
        _section_plan_accion(cuestionario, admin_data, selected_ciclo)
