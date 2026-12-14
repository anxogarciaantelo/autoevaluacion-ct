"""Consola de Administración e Informes exclusiva para el rol administrador."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from data_loader import normalize_areas_asignadas
from db import (
    DatabaseError,
    create_action_item,
    create_area,
    create_item,
    create_member,
    delete_action_item,
    delete_area,
    delete_item,
    delete_member,
    ensure_seeded_and_fetch_cuestionario,
    fetch_all_admin_data,
    save_config,
    save_kpis,
    save_members_areas,
    update_action_items,
    update_area,
    update_item,
    update_member,
)
from report import (
    build_area_bar_chart,
    build_area_radar_chart,
    build_participation_df,
    compute_report_data,
    generate_html_report,
    generate_raw_csv,
)
from ui_styles import (
    escudo_img_html,
    get_escudo_base64,
    render_institutional_header,
    render_kpi_card,
)


ADMIN_SECTIONS = [
    "1. Panel y Control de Participación",
    "2. Gestión de Miembros y Áreas",
    "3. Gestión de Áreas y Preguntas",
    "4. Carga de KPIs Objetivos",
    "5. Informe Ejecutivo y Exportación",
    "6. Plan de Acción",
]


def _ensure_admin_data(force: bool = False) -> dict[str, Any] | None:
    if force or "admin_data" not in st.session_state:
        try:
            st.session_state["admin_data"] = fetch_all_admin_data()
        except DatabaseError as exc:
            st.error(str(exc))
            return None
    return st.session_state["admin_data"]


def _refresh_all() -> None:
    """Refresca cuestionario dinámico y datos globales desde Supabase."""
    try:
        st.session_state["cuestionario"] = ensure_seeded_and_fetch_cuestionario()
        st.session_state["admin_data"] = fetch_all_admin_data()
    except DatabaseError as exc:
        st.error(str(exc))


def _section_panel_participacion(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    df, stats = build_participation_df(cuestionario, admin_data)
    report_all = compute_report_data(cuestionario, admin_data, selected_area_id="ALL")

    global_mean = (
        f"{report_all['global_mean']:.2f} / 4"
        if report_all["global_mean"] is not None
        else "—"
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Participación global",
            f"{stats['participation_pct']}%",
            f"{stats['total_completed']} de {stats['total_assigned']} áreas asignadas",
        )
    with k2:
        render_kpi_card(
            "Miembros completados",
            f"{stats['members_completed']} / {stats['members_with_assigned']}",
            f"{stats['total_members']} miembros registrados",
        )
    with k3:
        render_kpi_card(
            "Áreas completadas",
            f"{stats['total_completed']}",
            f"{stats['total_draft']} en borrador",
        )
    with k4:
        render_kpi_card(
            "Nota media global",
            global_mean,
            f"{report_all['total_critical']} ítems críticos",
            alert=report_all["total_critical"] > 0,
        )

    st.markdown("#### Ajustes rápidos de la convocatoria")
    cfg = admin_data.get("config", {})
    cur_open = str(cfg.get("evaluacion_abierta", "true")).strip().lower() != "false"
    cur_title = str(cfg.get("titulo_evaluacion", "Autoevaluación del Cuerpo Técnico"))

    with st.container(border=True):
        with st.form("admin_quick_config_form"):
            c_left, c_right = st.columns([2, 1], vertical_alignment="bottom")
            with c_left:
                new_title = st.text_input("Título de la evaluación", value=cur_title)
            with c_right:
                new_open = st.toggle("Evaluación abierta para el CT", value=cur_open)

            if st.form_submit_button("Guardar ajustes", type="primary"):
                try:
                    save_config(
                        {
                            "titulo_evaluacion": new_title.strip() or "Autoevaluación del Cuerpo Técnico",
                            "evaluacion_abierta": "true" if new_open else "false",
                        }
                    )
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all()
                    st.success("Configuración actualizada en Supabase.")
                    st.rerun()

    st.markdown("#### Matriz de estado (Miembros × Áreas)")
    if df.empty:
        st.info("No hay miembros registrados en `eval_miembros`.")
        return

    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Leyenda: ✅ Completada · 🟡 Borrador · ⏳ Pendiente · — No asignada")

    with st.expander("Glosario de códigos de áreas"):
        for area in cuestionario["areas"]:
            st.markdown(f"- **{area['id']}**: {area['nombre']}")


def _section_gestion_miembros(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    miembros = admin_data.get("miembros", [])
    areas = cuestionario["areas"]
    valid_area_ids = [a["id"] for a in areas]

    st.markdown("#### Matriz editable de asignación de áreas")
    st.caption("Marca o desmarca las áreas asignadas a cada miembro y pulsa **Guardar asignaciones**.")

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
        col_cfg = {"Miembro": st.column_config.TextColumn("Miembro", disabled=True)}
        for a in areas:
            col_cfg[a["id"]] = st.column_config.CheckboxColumn(
                a["id"],
                help=a["nombre"],
                default=False,
            )

        edited_df = st.data_editor(
            matrix_df,
            column_config=col_cfg,
            use_container_width=True,
            hide_index=True,
            key="admin_members_areas_editor",
        )

        if st.button("Guardar asignaciones de áreas", type="primary"):
            updates: dict[str, list[str]] = {}
            for _, row in edited_df.iterrows():
                nombre = str(row["Miembro"])
                updates[nombre] = [aid for aid in valid_area_ids if bool(row[aid])]
            try:
                save_members_areas(updates)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all()
                st.success("Asignaciones de áreas actualizadas correctamente.")
                st.rerun()
    else:
        st.info("Necesitas al menos un miembro y un área para gestionar la matriz.")

    st.divider()
    col_add, col_edit = st.columns(2)

    with col_add:
        st.markdown("#### Añadir nuevo miembro")
        with st.container(border=True):
            with st.form("admin_add_member_form", clear_on_submit=True):
                new_name = st.text_input("Nombre completo o identificador", placeholder="Ej. LUCAS")
                new_pin = st.text_input("PIN único", placeholder="Ej. 4829")
                init_areas = st.multiselect(
                    "Áreas iniciales asignadas",
                    options=valid_area_ids,
                    format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
                )
                if st.form_submit_button("Añadir miembro", type="primary", use_container_width=True):
                    try:
                        create_member(new_name, new_pin, init_areas)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all()
                        st.success(f"Miembro '{new_name.strip()}' creado.")
                        st.rerun()

    with col_edit:
        st.markdown("#### Editar o eliminar miembro")
        if not miembros:
            st.info("No hay miembros para editar.")
        else:
            member_names = [str(m.get("nombre", "")).strip() for m in miembros]
            member_by_name = {str(m.get("nombre", "")).strip(): m for m in miembros}
            selected_member = st.selectbox("Selecciona un miembro", options=member_names, key="admin_edit_member_sel")
            sel_data = member_by_name[selected_member]

            with st.container(border=True):
                with st.form("admin_edit_member_form"):
                    edited_name = st.text_input("Nombre", value=selected_member)
                    edited_pin = st.text_input("PIN personal", value=str(sel_data.get("pin") or ""))
                    if st.form_submit_button("Actualizar datos", use_container_width=True):
                        try:
                            update_member(selected_member, edited_name, edited_pin)
                        except DatabaseError as exc:
                            st.error(str(exc))
                        else:
                            _refresh_all()
                            st.success("Datos del miembro actualizados.")
                            st.rerun()

                st.markdown("---")
                confirm_del = st.checkbox(
                    f"Confirmo que quiero eliminar a '{selected_member}' y todas sus respuestas",
                    key=f"confirm_del_member_{selected_member}",
                )
                if st.button(
                    "Eliminar miembro",
                    disabled=not confirm_del,
                    use_container_width=True,
                ):
                    try:
                        delete_member(selected_member)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all()
                        st.success(f"Miembro '{selected_member}' eliminado.")
                        st.rerun()


def _section_gestion_areas_preguntas(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    areas = cuestionario["areas"]
    respuestas = admin_data.get("respuestas", [])

    resp_count_by_area: dict[str, int] = {}
    resp_count_by_item: dict[str, int] = {}
    for r in respuestas:
        aid = str(r.get("area_id", ""))
        iid = str(r.get("item_id", ""))
        resp_count_by_area[aid] = resp_count_by_area.get(aid, 0) + 1
        resp_count_by_item[iid] = resp_count_by_item.get(iid, 0) + 1

    st.markdown("#### Áreas de evaluación (`eval_areas`)")
    col_area_new, col_area_edit = st.columns(2)

    with col_area_new:
        with st.container(border=True):
            st.markdown("**Crear nueva área**")
            with st.form("admin_create_area_form", clear_on_submit=True):
                next_order = max([a["orden"] for a in areas], default=0) + 1
                new_area_id = st.text_input("Código / ID único", placeholder="Ej. ANUT")
                new_area_name = st.text_input("Nombre del área", placeholder="Ej. Área de Nutrición")
                new_area_order = st.number_input("Orden", min_value=1, value=next_order, step=1)
                if st.form_submit_button("Crear área", type="primary", use_container_width=True):
                    try:
                        create_area(new_area_id, new_area_name, int(new_area_order))
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all()
                        st.success(f"Área '{new_area_id.strip().upper()}' creada.")
                        st.rerun()

    with col_area_edit:
        with st.container(border=True):
            st.markdown("**Editar o eliminar área existente**")
            if not areas:
                st.info("No hay áreas creadas.")
            else:
                area_ids = [a["id"] for a in areas]
                sel_aid = st.selectbox(
                    "Área",
                    options=area_ids,
                    format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
                    key="admin_crud_area_select",
                )
                sel_area = cuestionario["areas_by_id"][sel_aid]
                with st.form("admin_edit_area_form"):
                    edit_aname = st.text_input("Nombre", value=sel_area["nombre"])
                    edit_aorder = st.number_input(
                        "Orden",
                        min_value=1,
                        value=max(1, int(sel_area.get("orden") or 1)),
                        step=1,
                    )
                    if st.form_submit_button("Guardar cambios del área", use_container_width=True):
                        try:
                            update_area(sel_aid, edit_aname, int(edit_aorder))
                        except DatabaseError as exc:
                            st.error(str(exc))
                        else:
                            _refresh_all()
                            st.success(f"Área '{sel_aid}' actualizada.")
                            st.rerun()

                assoc_count = resp_count_by_area.get(sel_aid, 0)
                if assoc_count > 0:
                    st.warning(
                        f"Atención: esta área tiene **{assoc_count}** respuestas registradas. "
                        "Eliminarla borrará sus preguntas, respuestas y KPIs asociados."
                    )
                confirm_del_area = st.checkbox(
                    f"Confirmo eliminar el área '{sel_aid}'",
                    key=f"confirm_del_area_{sel_aid}",
                )
                if st.button("Eliminar área", disabled=not confirm_del_area, use_container_width=True):
                    try:
                        delete_area(sel_aid)
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all()
                        st.success(f"Área '{sel_aid}' eliminada.")
                        st.rerun()

    st.divider()
    st.markdown("#### Preguntas / Ítems por área (`eval_items`)")

    if not areas:
        st.info("Crea primero un área para gestionar sus preguntas.")
        return

    target_aid = st.selectbox(
        "Selecciona área para gestionar sus preguntas",
        options=[a["id"] for a in areas],
        format_func=lambda aid: f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}",
        key="admin_crud_items_area_select",
    )
    target_area = cuestionario["areas_by_id"][target_aid]
    area_items = target_area["items"]

    with st.container(border=True):
        st.markdown(f"**Añadir nueva pregunta en {target_aid}**")
        with st.form("admin_add_item_form", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            suggested_num = len(area_items) + 1
            with c1:
                new_item_id = st.text_input(
                    "Código de la pregunta",
                    value=f"{target_aid}_{suggested_num:02d}",
                )
            with c2:
                new_item_order = st.number_input("Orden", min_value=1, value=suggested_num, step=1)
            new_item_texto = st.text_area("Texto de la afirmación", height=80)
            new_item_kpi = st.text_input(
                "Etiqueta KPI (opcional)",
                placeholder="Dejar vacío si no tiene KPI asociado",
            )
            if st.form_submit_button("Añadir pregunta", type="primary"):
                try:
                    create_item(new_item_id, target_aid, new_item_texto, new_item_kpi, int(new_item_order))
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all()
                    st.success(f"Pregunta '{new_item_id.strip().upper()}' añadida.")
                    st.rerun()

    if not area_items:
        st.info("Esta área todavía no tiene preguntas.")
        return

    st.markdown(f"**Preguntas existentes en {target_aid} ({len(area_items)})**")
    for item in area_items:
        iid = item["id"]
        with st.expander(f"{item['orden']}. {iid} — {item['texto']}", expanded=False):
            with st.form(f"admin_edit_item_form_{iid}"):
                c_ord, c_kpi = st.columns([1, 3])
                with c_ord:
                    ed_order = st.number_input(
                        "Orden",
                        min_value=1,
                        value=max(1, int(item.get("orden") or 1)),
                        step=1,
                        key=f"ed_item_ord_{iid}",
                    )
                with c_kpi:
                    ed_kpi = st.text_input(
                        "Etiqueta KPI (opcional)",
                        value=str(item.get("kpi_label") or ""),
                        key=f"ed_item_kpi_{iid}",
                    )
                ed_texto = st.text_area("Texto de la afirmación", value=item["texto"], key=f"ed_item_txt_{iid}", height=80)

                if st.form_submit_button("Guardar pregunta", type="primary"):
                    try:
                        update_item(iid, ed_texto, ed_kpi, int(ed_order))
                    except DatabaseError as exc:
                        st.error(str(exc))
                    else:
                        _refresh_all()
                        st.success(f"Pregunta '{iid}' actualizada.")
                        st.rerun()

            item_resps = resp_count_by_item.get(iid, 0)
            if item_resps > 0:
                st.caption(f"⚠️ Esta pregunta tiene {item_resps} respuestas guardadas que también se eliminarán.")
            confirm_del_item = st.checkbox(f"Confirmar eliminación de {iid}", key=f"conf_del_item_{iid}")
            if st.button(f"Eliminar {iid}", disabled=not confirm_del_item, key=f"btn_del_item_{iid}"):
                try:
                    delete_item(iid, target_aid)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all()
                    st.success(f"Pregunta '{iid}' eliminada.")
                    st.rerun()


def _section_carga_kpis(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    kpi_areas = cuestionario["kpi_areas"]
    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})

    if not kpi_areas:
        st.info("No hay preguntas con `kpi_label` definido actualmente.")
        return

    filter_opts = ["ALL"] + [a["id"] for a in kpi_areas]
    sel_kpi_area = st.selectbox(
        "Filtrar área de KPIs",
        options=filter_opts,
        format_func=lambda aid: (
            "Todas las áreas con KPIs"
            if aid == "ALL"
            else f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
        ),
        key="admin_kpi_area_filter",
    )

    visible_kpi_areas = (
        kpi_areas if sel_kpi_area == "ALL" else [a for a in kpi_areas if a["id"] == sel_kpi_area]
    )

    with st.form("admin_kpis_form"):
        for area in visible_kpi_areas:
            st.markdown(f"#### {area['id']} · {area['nombre']}")
            for item in area["items"]:
                aid = area["id"]
                iid = item["id"]
                saved_val = str(kpis_by_key.get((aid, iid), {}).get("valor_kpi") or "")
                with st.container(border=True):
                    st.markdown(f"**{iid}** — {item['texto']}")
                    st.text_area(
                        f"KPI: {item['kpi_label']}",
                        value=saved_val,
                        key=f"kpi_val_{aid}_{iid}",
                        height=72,
                        placeholder="Introduce el valor o métrica objetivo registrada...",
                    )

        if st.form_submit_button("Guardar KPIs", type="primary", use_container_width=True):
            rows_to_upsert = []
            for area in visible_kpi_areas:
                for item in area["items"]:
                    aid = area["id"]
                    iid = item["id"]
                    rows_to_upsert.append(
                        {
                            "area_id": aid,
                            "item_id": iid,
                            "valor_kpi": str(st.session_state.get(f"kpi_val_{aid}_{iid}") or "").strip(),
                        }
                    )
            try:
                save_kpis(rows_to_upsert)
            except DatabaseError as exc:
                st.error(str(exc))
            else:
                _refresh_all()
                st.success("KPIs guardados correctamente en Supabase.")
                st.rerun()


def _section_informe_ejecutivo(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    cfg = admin_data.get("config", {})
    titulo_eval = str(cfg.get("titulo_evaluacion", "Autoevaluación del Cuerpo Técnico"))

    col_tog, col_fil = st.columns([1.2, 1])
    with col_tog:
        anonymous = st.toggle(
            "Modo anónimo (ocultar nombres en motivos y textos)",
            value=False,
            key="admin_report_anon",
        )
    with col_fil:
        area_opts = ["ALL"] + [a["id"] for a in cuestionario["areas"]]
        selected_area_id = st.selectbox(
            "Filtrar por área",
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
            "Descargar Informe HTML (listo para imprimir/PDF)",
            data=html_bytes,
            file_name=f"informe_sd_compostela_{area_tag}_{date_tag}.html",
            mime="text/html",
            type="primary",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            "Descargar datos brutos (CSV)",
            data=csv_bytes,
            file_name=f"datos_sd_compostela_{area_tag}_{date_tag}.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.divider()

    m1, m2, m3 = st.columns(3)
    with m1:
        render_kpi_card(
            "Nota media global",
            f"{report_data['global_mean']:.2f} / 4" if report_data["global_mean"] is not None else "—",
        )
    with m2:
        render_kpi_card("Respuestas recibidas", str(report_data["total_respuestas"]))
    with m3:
        render_kpi_card(
            "Ítems críticos",
            str(report_data["total_critical"]),
            "Media < 3.0 o DT ≥ 0.8",
            alert=report_data["total_critical"] > 0,
        )

    ch_col1, ch_col2 = st.columns([1.15, 1])
    with ch_col1:
        with st.container(border=True):
            st.plotly_chart(build_area_bar_chart(report_data), use_container_width=True)
    with ch_col2:
        with st.container(border=True):
            st.plotly_chart(build_area_radar_chart(report_data), use_container_width=True)

    st.markdown("#### Alertas Críticas (media < 3.0 o desviación típica ≥ 0.8)")
    if report_data["critical_items"]:
        for crit in report_data["critical_items"]:
            reasons = " · ".join(crit["alert_reasons"])
            media_str = f"{crit['media']:.2f}" if crit["media"] is not None else "—"
            std_str = f"{crit['std']:.2f}" if crit["std"] is not None else "—"
            st.error(
                f"**{crit['item_id']}** ({crit['area_nombre']}) — **{reasons}**\n\n"
                f"{crit['texto']}\n\n"
                f"Media: **{media_str}** · DT: **{std_str}** · N: **{crit['n']}**"
            )
    else:
        st.success("No se detectaron ítems críticos para los filtros seleccionados.")

    st.divider()
    st.markdown("#### Desglose por área")
    for area in report_data["areas"]:
        media_area_str = f"{area['media_area']:.2f}" if area["media_area"] is not None else "—"
        with st.container(border=True):
            st.markdown(f"##### {area['area_id']} · {area['area_nombre']}")
            st.caption(
                f"Media del área: {media_area_str} · Respuestas: {area['n_respuestas']} · Evaluadores: {area['n_evaluadores']}"
            )

            table_rows = []
            for item in area["items"]:
                minmax = f"{item['min_nota']} / {item['max_nota']}" if item["min_nota"] is not None else "—"
                kpi_disp = (
                    (item["valor_kpi"] if item["valor_kpi"] else "Sin registrar")
                    if item["kpi_label"]
                    else "—"
                )
                table_rows.append(
                    {
                        "Código": item["item_id"],
                        "Ítem": item["texto"],
                        "Media": round(item["media"], 2) if item["media"] is not None else None,
                        "Mín/Máx": minmax,
                        "DT": round(item["std"], 2) if item["std"] is not None else None,
                        "N": item["n"],
                        "KPI objetivo": kpi_disp,
                        "Estado": ", ".join(item["alert_reasons"]) if item["is_critical"] else "OK",
                    }
                )
            st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

            motivos_items = [it for it in area["items"] if it["motivos"]]
            st.markdown("**Motivos registrados (nota < 4)**")
            if motivos_items:
                for it in motivos_items:
                    st.markdown(f"- **{it['item_id']}**: {it['texto']}")
                    for m in it["motivos"]:
                        autor = "Evaluador anónimo" if anonymous else m["miembro"]
                        st.markdown(
                            f"  - Nota **{m['nota']} ({m['escala_label']})** — *{autor}*: {m['motivo']}"
                        )
            else:
                st.caption("Sin motivos con nota inferior a 4.")

            c_deb, c_fort = st.columns(2)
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


def _section_plan_accion(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    areas = cuestionario["areas"]
    area_ids = [a["id"] for a in areas]
    area_choices = ["General", *area_ids]

    st.markdown("#### Registrar nuevo acuerdo de reunión")
    with st.container(border=True):
        with st.form("admin_add_action_form", clear_on_submit=True):
            c1, c2, c3 = st.columns([1.2, 1, 1])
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

            act_prob = st.text_area("Problema / Aspecto detectado", height=72)
            act_accion = st.text_area("Acción acordada", height=72)
            act_estado = st.selectbox("Estado inicial", options=["Pendiente", "En curso", "Completado"])

            if st.form_submit_button("Añadir acuerdo", type="primary"):
                try:
                    create_action_item(act_area, act_prob, act_accion, act_resp, act_fecha, act_estado)
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all()
                    st.success("Acuerdo añadido al Plan de Acción.")
                    st.rerun()

    st.markdown("#### Seguimiento de acuerdos (`eval_plan_accion`)")
    plan_rows = admin_data.get("plan_accion", [])
    if not plan_rows:
        st.info("No hay acuerdos registrados en el Plan de Acción.")
        return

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
            "ID": st.column_config.NumberColumn("ID", disabled=True),
            "Área": st.column_config.SelectboxColumn("Área", options=area_choices, required=True),
            "Problema": st.column_config.TextColumn("Problema", required=True),
            "Acción": st.column_config.TextColumn("Acción", required=True),
            "Responsable": st.column_config.TextColumn("Responsable"),
            "Fecha revisión": st.column_config.TextColumn("Fecha revisión"),
            "Estado": st.column_config.SelectboxColumn(
                "Estado",
                options=["Pendiente", "En curso", "Completado"],
                required=True,
            ),
        },
        use_container_width=True,
        hide_index=True,
        key="admin_plan_editor",
    )

    col_save_p, col_del_p = st.columns([1.2, 1])
    with col_save_p:
        if st.button("Guardar cambios del Plan de Acción", type="primary", use_container_width=True):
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
                _refresh_all()
                st.success("Plan de Acción actualizado.")
                st.rerun()

    with col_del_p:
        with st.expander("Eliminar acuerdo"):
            del_id = st.selectbox(
                "Selecciona ID a eliminar",
                options=[int(r["id"]) for r in plan_rows],
                key="admin_del_plan_id",
            )
            conf_del_plan = st.checkbox(f"Confirmar borrado del acuerdo #{del_id}", key="conf_del_plan_chk")
            if st.button("Eliminar acuerdo", disabled=not conf_del_plan, use_container_width=True):
                try:
                    delete_action_item(int(del_id))
                except DatabaseError as exc:
                    st.error(str(exc))
                else:
                    _refresh_all()
                    st.success(f"Acuerdo #{del_id} eliminado.")
                    st.rerun()


def render_admin_console(
    cuestionario: dict[str, Any],
    on_logout: Any,
) -> None:
    """Renderiza exclusivamente la Consola de Administración e Informes."""
    with st.sidebar:
        st.markdown(
            f"""
            <div class="sdc-sidebar-brand">
              {escudo_img_html(38)}
              <div>
                <div class="sdc-sidebar-name">Administración</div>
                <div class="sdc-sidebar-role">SD Compostela</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        section = st.radio(
            "Consola de Administración",
            options=ADMIN_SECTIONS,
            key="admin_nav_section",
        )

        st.divider()
        if st.button("🔄 Actualizar datos", use_container_width=True):
            _refresh_all()
            st.rerun()
        if st.button("Cerrar sesión", use_container_width=True, key="admin_logout_btn"):
            on_logout()

    admin_data = _ensure_admin_data()
    if admin_data is None:
        return

    cfg = admin_data.get("config", {})
    titulo_eval = str(cfg.get("titulo_evaluacion", "Autoevaluación del Cuerpo Técnico"))
    is_open = str(cfg.get("evaluacion_abierta", "true")).strip().lower() != "false"

    render_institutional_header(
        subtitle=f"{titulo_eval} · Consola de Administración",
        badge_text="Evaluación cerrada" if not is_open else "",
    )

    if section == ADMIN_SECTIONS[0]:
        _section_panel_participacion(cuestionario, admin_data)
    elif section == ADMIN_SECTIONS[1]:
        _section_gestion_miembros(cuestionario, admin_data)
    elif section == ADMIN_SECTIONS[2]:
        _section_gestion_areas_preguntas(cuestionario, admin_data)
    elif section == ADMIN_SECTIONS[3]:
        _section_carga_kpis(cuestionario, admin_data)
    elif section == ADMIN_SECTIONS[4]:
        _section_informe_ejecutivo(cuestionario, admin_data)
    elif section == ADMIN_SECTIONS[5]:
        _section_plan_accion(cuestionario, admin_data)
