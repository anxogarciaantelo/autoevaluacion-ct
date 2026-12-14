"""Punto de entrada principal: SD Compostela | Plataforma Interna de Evaluación del CT."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from db import (
    DEFAULT_CICLO,
    DatabaseError,
    authenticate_member_by_pin,
    ensure_seeded_and_fetch_cuestionario,
    fetch_config,
    get_active_ciclo,
    get_admin_pin,
)
from ui_styles import (
    escudo_img_html,
    inject_global_styles,
    inject_login_styles,
    material_icon,
)
from views_admin import render_admin_console
from views_eval import render_member_evaluation

PAGE_ICON = "assets/escudo.png" if Path("assets/escudo.png").is_file() else ":material/shield:"

st.set_page_config(
    page_title="SD Compostela | Autoevaluación CT",
    page_icon=PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)


def _logout() -> None:
    """Cierra la sesión y limpia el estado almacenado."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.rerun()


def _bootstrap_cuestionario_if_needed() -> dict | None:
    if "cuestionario" not in st.session_state:
        try:
            st.session_state["cuestionario"] = ensure_seeded_and_fetch_cuestionario()
        except DatabaseError as exc:
            st.session_state["bootstrap_db_error"] = str(exc)
            return None
        st.session_state.pop("bootstrap_db_error", None)
    return st.session_state["cuestionario"]


def _get_login_ciclo_label() -> str:
    if "login_ciclo_label" not in st.session_state:
        try:
            st.session_state["login_ciclo_label"] = get_active_ciclo()
        except DatabaseError:
            st.session_state["login_ciclo_label"] = DEFAULT_CICLO
    return st.session_state["login_ciclo_label"]


def _render_login() -> None:
    """Renderiza pantalla completa split-screen 50/50 corporativa sin exponer datos."""
    inject_login_styles()
    ciclo_label = _get_login_ciclo_label()

    col_brand, col_form = st.columns([1.05, 1], gap="large")

    with col_brand:
        st.markdown(
            f"""
            <div class="sdc-split-left">
              <div style="position:relative;z-index:1;">
                {escudo_img_html(84)}
                <div class="sdc-split-accent-bar"></div>
                <div class="sdc-split-club">SD COMPOSTELA</div>
                <div class="sdc-split-sub">
                  Plataforma Interna de Evaluación del Cuerpo Técnico
                </div>
                <div class="sdc-split-cycle">
                  {material_icon("event_repeat", 17, "#2DA9E1")}
                  <span>Ciclo activo: {html.escape(ciclo_label)}</span>
                </div>
              </div>
              <div class="sdc-split-footer">
                {material_icon("verified_user", 16, "#93D5F6")}
                <span>Dirección Deportiva · Uso interno exclusivo del cuerpo técnico</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_form:
        _, form_box, _ = st.columns([0.15, 1, 0.15])
        with form_box:
            st.markdown(
                """
                <div class="sdc-login-right-head">
                  <div class="sdc-login-title">Acceso privado</div>
                  <p class="sdc-login-desc">
                    Introduce tu PIN personal para acceder a tu panel correspondiente.
                  </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if st.session_state.get("bootstrap_db_error"):
                st.error(st.session_state["bootstrap_db_error"])

            with st.form("sdc_login_form", border=False, clear_on_submit=False):
                pin_input = st.text_input(
                    "PIN personal",
                    type="password",
                    placeholder="Introduce tu código PIN",
                    autocomplete="current-password",
                )
                submitted = st.form_submit_button(
                    "Acceder",
                    icon=":material/login:",
                    type="primary",
                    use_container_width=True,
                )

            if submitted:
                clean_pin = (pin_input or "").strip()
                if not clean_pin:
                    st.error("Introduce tu PIN personal para continuar.")
                elif clean_pin == get_admin_pin():
                    cuestionario = _bootstrap_cuestionario_if_needed()
                    if cuestionario is None:
                        st.error(
                            st.session_state.get(
                                "bootstrap_db_error",
                                "No se pudo conectar con la plataforma de datos.",
                            )
                        )
                    else:
                        st.session_state["auth_role"] = "admin"
                        st.session_state["auth_user"] = {"nombre": "Dirección Deportiva"}
                        st.rerun()
                else:
                    try:
                        member = authenticate_member_by_pin(clean_pin)
                    except DatabaseError as exc:
                        st.error(str(exc))
                        member = None
                    else:
                        if not member:
                            st.error("PIN incorrecto. Revisa tu código personal e inténtalo de nuevo.")
                        else:
                            cuestionario = _bootstrap_cuestionario_if_needed()
                            if cuestionario is None:
                                st.error(
                                    st.session_state.get(
                                        "bootstrap_db_error",
                                        "No se pudo conectar con la plataforma de datos.",
                                    )
                                )
                            else:
                                st.session_state["auth_role"] = "member"
                                st.session_state["auth_user"] = member
                                st.session_state["loaded_areas"] = set()
                                st.rerun()

            st.markdown(
                f"""
                <div class="sdc-login-conf">
                  {material_icon("lock", 16, "#64748B")}
                  <span>Tus respuestas se guardan de forma confidencial bajo tu código personal.</span>
                </div>
                """,
                unsafe_allow_html=True,
            )


def main() -> None:
    auth_role = st.session_state.get("auth_role")
    auth_user = st.session_state.get("auth_user")

    if not auth_role or not auth_user:
        _render_login()
        return

    inject_global_styles()
    cuestionario = _bootstrap_cuestionario_if_needed()
    if cuestionario is None:
        st.error(
            st.session_state.get(
                "bootstrap_db_error",
                "No se pudieron cargar las áreas de evaluación.",
            )
        )
        if st.button("Cerrar sesión", icon=":material/logout:"):
            _logout()
        return

    if auth_role == "admin":
        render_admin_console(cuestionario=cuestionario, on_logout=_logout)
    elif auth_role == "member":
        try:
            config = fetch_config()
            ciclo_activo = get_active_ciclo()
        except DatabaseError as exc:
            st.error(str(exc))
            if st.button("Cerrar sesión", icon=":material/logout:"):
                _logout()
            return

        render_member_evaluation(
            user=auth_user,
            cuestionario=cuestionario,
            config=config,
            ciclo=ciclo_activo,
            on_logout=_logout,
        )
    else:
        _logout()


if __name__ == "__main__":
    main()
