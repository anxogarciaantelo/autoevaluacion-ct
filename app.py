"""Aplicación Streamlit minimalista para la autoevaluación del cuerpo técnico."""

from __future__ import annotations

from datetime import datetime
import html
from typing import Any

import pandas as pd
import streamlit as st

from data_loader import is_area_completed, load_cuestionario, normalize_areas_asignadas
from db import (
    DatabaseError,
    authenticate_by_pin,
    fetch_all_admin_data,
    fetch_member_data,
    save_area_evaluation,
    save_kpis,
)
from report import (
    build_participation_df,
    compute_report_data,
    generate_html_report,
    generate_raw_csv,
)


st.set_page_config(
    page_title="Autoevaluación",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _inject_styles() -> None:
    """Aplica estilos minimalistas y adaptados a pantallas móviles."""
    st.markdown(
        """
        <style>
          .block-container {
            max-width: 980px;
            padding-top: 1.5rem;
            padding-bottom: 3rem;
          }
          .item-code {
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            color: #1B4332;
            text-transform: uppercase;
            margin-bottom: 0.2rem;
          }
          .item-text {
            font-size: 1rem;
            font-weight: 500;
            color: #0F172A;
            margin-bottom: 0.45rem;
            line-height: 1.4;
          }
          .subtle-caption {
            font-size: 0.84rem;
            color: #475569;
          }
          div[data-testid="stSegmentedControl"] button {
            min-height: 2.4rem;
          }
          @media (max-width: 640px) {
            .block-container {
              padding-left: 0.85rem;
              padding-right: 0.85rem;
              padding-top: 1rem;
            }
            div[data-testid="stSegmentedControl"] {
              width: 100%;
            }
            div[data-testid="stSegmentedControl"] > div {
              flex-wrap: wrap;
              gap: 0.25rem;
            }
            div[data-testid="stSegmentedControl"] button {
              flex: 1 1 46%;
              font-size: 0.82rem;
              padding: 0.35rem 0.4rem;
            }
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_resource(show_spinner=False)
def _get_cuestionario() -> dict[str, Any]:
    return load_cuestionario()


def _reset_session() -> None:
    """Limpia todo el estado de sesión al cerrar sesión."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def _render_login() -> None:
    """Pantalla limpia de acceso privado por PIN sin datos del club."""
    _, center_col, _ = st.columns([1, 1.4, 1])
    with center_col:
        st.markdown("### Acceso privado")
        st.caption("Introduce tu PIN personal para acceder a tu evaluación.")
        with st.form("login_form", clear_on_submit=False):
            pin_input = st.text_input(
                "PIN personal",
                type="password",
                placeholder="••••",
                autocomplete="current-password",
            )
            submitted = st.form_submit_button("Entrar", type="primary", use_container_width=True)

        if submitted:
            clean_pin = (pin_input or "").strip()
            if not clean_pin:
                st.error("Introduce tu PIN personal.")
                return
            try:
                user = authenticate_by_pin(clean_pin)
            except DatabaseError as exc:
                st.error(str(exc))
                return

            if not user:
                st.error("PIN incorrecto. Verifica tu código e inténtalo de nuevo.")
                return

            st.session_state["user"] = user
            st.session_state["loaded_areas"] = set()
            st.rerun()


def _ensure_member_data(miembro: str, force: bool = False) -> tuple[dict, dict] | None:
    """Carga y cachea en session_state las respuestas del miembro autenticado."""
    if force or "member_respuestas" not in st.session_state or "member_resumenes" not in st.session_state:
        try:
            resp_idx, res_idx = fetch_member_data(miembro)
        except DatabaseError as exc:
            st.error(str(exc))
            return None
        st.session_state["member_respuestas"] = resp_idx
        st.session_state["member_resumenes"] = res_idx
    return st.session_state["member_respuestas"], st.session_state["member_resumenes"]


def _preload_area_widgets(
    miembro: str,
    area: dict[str, Any],
    respuestas_idx: dict[tuple[str, str], dict[str, Any]],
    resumen_idx: dict[str, dict[str, Any]],
) -> None:
    """Precarga en session_state las respuestas previas del área una sola vez."""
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


def _area_respuestas_map(
    area_id: str,
    respuestas_idx: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {
        item_id: row
        for (a_id, item_id), row in respuestas_idx.items()
        if a_id == area_id
    }


def _render_evaluation_view(user: dict[str, Any], cuestionario: dict[str, Any]) -> None:
    """Vista principal de autoevaluación para cualquier miembro autenticado."""
    miembro = user["nombre"]
    member_data = _ensure_member_data(miembro)
    if member_data is None:
        return
    respuestas_idx, resumen_idx = member_data

    valid_area_ids = [a["id"] for a in cuestionario["areas"]]
    assigned_ids = normalize_areas_asignadas(user.get("areas_asignadas"), valid_area_ids)
    assigned_areas = [cuestionario["areas_by_id"][aid] for aid in assigned_ids]

    if not assigned_areas:
        st.info("No tienes áreas asignadas para evaluar en este momento.")
        return

    # Calcular progreso general
    area_status: dict[str, bool] = {}
    for area in assigned_areas:
        aid = area["id"]
        area_status[aid] = is_area_completed(
            area,
            _area_respuestas_map(aid, respuestas_idx),
            resumen_idx.get(aid),
        )

    completed_count = sum(1 for done in area_status.values() if done)
    total_count = len(assigned_areas)

    st.markdown(f"**Progreso general:** {completed_count} de {total_count} áreas completadas")
    st.progress(completed_count / total_count)

    flash_msg = st.session_state.pop("eval_flash_success", None)
    if flash_msg:
        st.success(flash_msg)

    # Selector de área asignada con icono ✅ / ⏳
    selected_area_id = st.selectbox(
        "Área a evaluar",
        options=assigned_ids,
        format_func=lambda aid: (
            f"{'✅' if area_status[aid] else '⏳'} {aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
        ),
        key=f"selected_area_{miembro}",
    )

    area = cuestionario["areas_by_id"][selected_area_id]
    _preload_area_widgets(miembro, area, respuestas_idx, resumen_idx)

    st.divider()
    st.subheader(f"{area['id']} · {area['nombre']}")
    st.caption(
        "Valora cada afirmación del 1 al 4. Si seleccionas 1, 2 o 3, es obligatorio indicar el motivo."
    )

    escala: dict[int, str] = cuestionario["escala"]
    scale_options = [1, 2, 3, 4]

    for idx, item in enumerate(area["items"], start=1):
        item_id = item["id"]
        nota_key = f"nota_{miembro}_{selected_area_id}_{item_id}"
        motivo_key = f"motivo_{miembro}_{selected_area_id}_{item_id}"

        with st.container(border=True):
            st.markdown(
                f"<div class='item-code'>{idx}. {html.escape(item_id)}</div>"
                f"<div class='item-text'>{html.escape(item['texto'])}</div>",
                unsafe_allow_html=True,
            )

            nota_selected = st.segmented_control(
                "Valoración",
                options=scale_options,
                format_func=lambda v: f"{v} · {escala[v]}",
                selection_mode="single",
                key=nota_key,
                label_visibility="collapsed",
            )

            if nota_selected in (1, 2, 3):
                st.text_area(
                    "Motivo obligatorio (nota < 4)",
                    key=motivo_key,
                    height=88,
                    placeholder="Explica brevemente el motivo de la valoración...",
                )

    st.markdown("#### Valoración global del área")
    deb_key = f"deb_{miembro}_{selected_area_id}"
    fort_key = f"fort_{miembro}_{selected_area_id}"

    st.text_area(
        "Debilidades / Aspectos a mejorar + Propuesta de correcciones",
        key=deb_key,
        height=115,
        placeholder="Describe los aspectos a mejorar y qué medidas concretas propones...",
    )
    st.text_area(
        "Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo",
        key=fort_key,
        height=115,
        placeholder="Describe los puntos fuertes del área y cómo consolidarlos...",
    )

    if st.button("Guardar área", type="primary", use_container_width=True):
        missing: list[str] = []
        rows_to_save: list[dict[str, Any]] = []

        for item in area["items"]:
            item_id = item["id"]
            nota_val = st.session_state.get(f"nota_{miembro}_{selected_area_id}_{item_id}")
            motivo_val = (st.session_state.get(f"motivo_{miembro}_{selected_area_id}_{item_id}") or "").strip()

            if nota_val not in (1, 2, 3, 4):
                missing.append(f"**{item_id}**: falta seleccionar una nota (1 a 4).")
                continue

            if nota_val < 4 and not motivo_val:
                missing.append(f"**{item_id}**: falta el motivo obligatorio (nota {nota_val} < 4).")

            rows_to_save.append(
                {
                    "item_id": item_id,
                    "nota": int(nota_val),
                    "motivo": motivo_val if nota_val < 4 else "",
                }
            )

        debilidades_val = (st.session_state.get(deb_key) or "").strip()
        fortalezas_val = (st.session_state.get(fort_key) or "").strip()

        if not debilidades_val:
            missing.append(
                "**Debilidades / Aspectos a mejorar + Propuesta de correcciones**: el campo es obligatorio."
            )
        if not fortalezas_val:
            missing.append(
                "**Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo**: el campo es obligatorio."
            )

        if missing:
            error_lines = "\n".join(f"- {m}" for m in missing)
            st.error(f"No se pudo guardar el área porque faltan datos obligatorios:\n\n{error_lines}")
            return

        try:
            save_area_evaluation(
                miembro=miembro,
                area_id=selected_area_id,
                respuestas_rows=rows_to_save,
                debilidades=debilidades_val,
                fortalezas=fortalezas_val,
            )
        except DatabaseError as exc:
            st.error(str(exc))
            return

        # Refrescar estado local desde Supabase y re-renderizar progreso e icono
        st.session_state.setdefault("loaded_areas", set()).discard(selected_area_id)
        _ensure_member_data(miembro, force=True)
        st.session_state["eval_flash_success"] = (
            f"Área **{selected_area_id} · {area['nombre']}** guardada correctamente."
        )
        st.rerun()


def _ensure_admin_data(force: bool = False) -> dict[str, Any] | None:
    """Carga y cachea los datos globales para las pestañas de administración."""
    if force or "admin_data" not in st.session_state:
        try:
            st.session_state["admin_data"] = fetch_all_admin_data()
        except DatabaseError as exc:
            st.error(str(exc))
            return None
    return st.session_state["admin_data"]


def _render_admin_participation_tab(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    df, stats = build_participation_df(cuestionario, admin_data)
    pct = (
        round((stats["total_completed"] / stats["total_assigned"]) * 100)
        if stats["total_assigned"] > 0
        else 0
    )

    c1, c2, c3 = st.columns(3)
    c1.metric("Miembros", stats["total_members"])
    c2.metric("Áreas completadas", f"{stats['total_completed']} / {stats['total_assigned']}")
    c3.metric("Avance global", f"{pct}%")

    if df.empty:
        st.info("No hay miembros registrados en eval_miembros.")
        return

    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Leyenda: ✅ Área completada y guardada · ⏳ Pendiente · — No asignada")

    with st.expander("Ver códigos de áreas"):
        for area in cuestionario["areas"]:
            st.markdown(f"- **{area['id']}**: {area['nombre']}")


def _render_admin_kpis_tab(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    st.caption(
        "Registra o actualiza los valores objetivos de los ítems con KPI definido. Estos datos se integran automáticamente en el informe ejecutivo."
    )

    flash_kpi = st.session_state.pop("kpi_flash_success", None)
    if flash_kpi:
        st.success(flash_kpi)

    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = admin_data.get("kpis_by_key", {})
    kpi_areas = cuestionario["kpi_areas"]

    if not kpi_areas:
        st.info("No hay ítems con kpi_label definido en preguntas.json.")
        return

    with st.form("admin_kpis_form"):
        for area in kpi_areas:
            st.markdown(f"#### {area['id']} · {area['nombre']}")
            for item in area["items"]:
                area_id = area["id"]
                item_id = item["id"]
                saved_val = str(kpis_by_key.get((area_id, item_id), {}).get("valor_kpi") or "")

                with st.container(border=True):
                    st.markdown(f"**{item_id}** — {item['texto']}")
                    st.text_area(
                        f"KPI: {item['kpi_label']}",
                        value=saved_val,
                        key=f"kpi_input_{area_id}_{item_id}",
                        height=72,
                        placeholder="Introduce el dato o métrica registrada...",
                    )

        saved_btn = st.form_submit_button("Guardar KPIs", type="primary", use_container_width=True)

    if saved_btn:
        rows_to_upsert: list[dict[str, Any]] = []
        for area in kpi_areas:
            for item in area["items"]:
                area_id = area["id"]
                item_id = item["id"]
                val = str(st.session_state.get(f"kpi_input_{area_id}_{item_id}") or "").strip()
                rows_to_upsert.append(
                    {
                        "area_id": area_id,
                        "item_id": item_id,
                        "valor_kpi": val,
                    }
                )

        try:
            save_kpis(rows_to_upsert)
        except DatabaseError as exc:
            st.error(str(exc))
            return

        _ensure_admin_data(force=True)
        st.session_state["kpi_flash_success"] = "KPIs guardados correctamente."
        st.rerun()


def _render_admin_report_tab(
    cuestionario: dict[str, Any],
    admin_data: dict[str, Any],
) -> None:
    col_toggle, col_filter = st.columns([1.2, 1])
    with col_toggle:
        anonymous = st.toggle(
            "Modo anónimo (ocultar nombres en motivos y textos)",
            value=False,
            key="report_anonymous_mode",
        )
    with col_filter:
        area_options = ["ALL"] + [a["id"] for a in cuestionario["areas"]]
        selected_area_id = st.selectbox(
            "Filtrar por área",
            options=area_options,
            format_func=lambda aid: (
                "Todas las áreas"
                if aid == "ALL"
                else f"{aid} · {cuestionario['areas_by_id'][aid]['nombre']}"
            ),
            key="report_area_filter",
        )

    filter_label = (
        "Todas las áreas"
        if selected_area_id == "ALL"
        else f"{selected_area_id} · {cuestionario['areas_by_id'][selected_area_id]['nombre']}"
    )
    report_data = compute_report_data(cuestionario, admin_data, selected_area_id=selected_area_id)

    # Botones de exportación
    date_tag = datetime.now().strftime("%Y%m%d")
    area_tag = "todas" if selected_area_id == "ALL" else selected_area_id.lower()
    html_bytes = generate_html_report(report_data, anonymous=anonymous, filter_label=filter_label).encode("utf-8")
    csv_bytes = generate_raw_csv(
        cuestionario,
        admin_data,
        selected_area_id=selected_area_id,
        anonymous=anonymous,
    )

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "Descargar Informe HTML (listo para imprimir en PDF)",
            data=html_bytes,
            file_name=f"informe_autoevaluacion_{area_tag}_{date_tag}.html",
            mime="text/html",
            type="primary",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            "Descargar datos brutos (CSV)",
            data=csv_bytes,
            file_name=f"datos_autoevaluacion_{area_tag}_{date_tag}.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.divider()

    # Resumen visual global
    m1, m2, m3 = st.columns(3)
    global_mean_txt = f"{report_data['global_mean']:.2f} / 4" if report_data["global_mean"] is not None else "—"
    m1.metric("Nota media global", global_mean_txt)
    m2.metric("Respuestas recibidas", report_data["total_respuestas"])
    m3.metric("Ítems críticos", report_data["total_critical"])

    st.markdown("#### Resumen por área")
    summary_df = pd.DataFrame(report_data["area_summary_rows"])
    if not summary_df.empty:
        st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.markdown("#### Alertas automáticas (media < 3.0 o desviación típica ≥ 0.8)")
    if report_data["critical_items"]:
        for crit in report_data["critical_items"]:
            reasons = " · ".join(crit["alert_reasons"])
            media_str = f"{crit['media']:.2f}" if crit["media"] is not None else "—"
            std_str = f"{crit['std']:.2f}" if crit["std"] is not None else "—"
            st.warning(
                f"**{crit['item_id']}** ({crit['area_nombre']}) — **{reasons}**\n\n"
                f"{crit['texto']}\n\n"
                f"Media: **{media_str}** · DT: **{std_str}** · N: **{crit['n']}**"
            )
    else:
        st.success("No hay ítems críticos según los umbrales configurados.")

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
                minmax = (
                    f"{item['min_nota']} / {item['max_nota']}"
                    if item["min_nota"] is not None
                    else "—"
                )
                kpi_display = "—"
                if item["kpi_label"]:
                    kpi_display = item["valor_kpi"] if item["valor_kpi"] else "Sin registrar"

                table_rows.append(
                    {
                        "Código": item["item_id"],
                        "Ítem": item["texto"],
                        "Media": round(item["media"], 2) if item["media"] is not None else None,
                        "Mín/Máx": minmax,
                        "DT": round(item["std"], 2) if item["std"] is not None else None,
                        "N": item["n"],
                        "KPI registrado": kpi_display,
                        "Alerta": ", ".join(item["alert_reasons"]) if item["is_critical"] else "OK",
                    }
                )

            st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

            # Lista ordenada de motivos (< 4)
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
                st.caption("Sin motivos con nota inferior a 4 en esta área.")

            # Debilidades y Fortalezas
            col_deb, col_fort = st.columns(2)
            with col_deb:
                st.markdown("**Debilidades / Aspectos a mejorar + Propuesta de correcciones**")
                if area["resumenes"]:
                    for idx, res in enumerate(area["resumenes"], start=1):
                        if res["debilidades"]:
                            autor = f"Evaluador {idx}" if anonymous else res["miembro"]
                            with st.container(border=True):
                                st.caption(autor)
                                st.write(res["debilidades"])
                else:
                    st.caption("Sin registros.")

            with col_fort:
                st.markdown("**Fortalezas / Aspectos a mantener + Propuesta de mantenimiento / refuerzo**")
                if area["resumenes"]:
                    for idx, res in enumerate(area["resumenes"], start=1):
                        if res["fortalezas"]:
                            autor = f"Evaluador {idx}" if anonymous else res["miembro"]
                            with st.container(border=True):
                                st.caption(autor)
                                st.write(res["fortalezas"])
                else:
                    st.caption("Sin registros.")


def _render_admin_view(cuestionario: dict[str, Any]) -> None:
    """Vista de administración con las 3 pestañas obligatorias."""
    top_left, top_right = st.columns([3, 1])
    with top_left:
        st.subheader("Panel de Administración e Informe")
    with top_right:
        if st.button("🔄 Actualizar datos", use_container_width=True):
            _ensure_admin_data(force=True)
            st.rerun()

    admin_data = _ensure_admin_data()
    if admin_data is None:
        return

    tab_part, tab_kpis, tab_report = st.tabs(
        [
            "📋 Control de participación",
            "📈 Cargar KPIs",
            "📊 Informe Ejecutivo y Exportación",
        ]
    )

    with tab_part:
        _render_admin_participation_tab(cuestionario, admin_data)
    with tab_kpis:
        _render_admin_kpis_tab(cuestionario, admin_data)
    with tab_report:
        _render_admin_report_tab(cuestionario, admin_data)


def main() -> None:
    _inject_styles()

    try:
        cuestionario = _get_cuestionario()
    except Exception:
        st.error("No se pudo cargar el archivo preguntas.json.")
        return

    user = st.session_state.get("user")
    if not user:
        _render_login()
        return

    # Cabecera autenticada
    head_left, head_right = st.columns([3.5, 1])
    with head_left:
        rol_badge = " · Administrador" if user.get("es_admin") else ""
        st.markdown(f"### Autoevaluación CT")
        st.caption(f"Sesión iniciada como **{user['nombre']}**{rol_badge}")
    with head_right:
        if st.button("Cerrar sesión", use_container_width=True):
            _reset_session()
            st.rerun()

    if user.get("es_admin"):
        mode = st.segmented_control(
            "Modo de vista",
            options=["📝 Evaluación", "📊 Administración e Informe"],
            default="📝 Evaluación",
            selection_mode="single",
            label_visibility="collapsed",
            key="admin_top_mode",
        )
        if mode == "📊 Administración e Informe":
            _render_admin_view(cuestionario)
        else:
            _render_evaluation_view(user, cuestionario)
    else:
        _render_evaluation_view(user, cuestionario)


if __name__ == "__main__":
    main()
