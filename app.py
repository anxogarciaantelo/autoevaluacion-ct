"""Punto de entrada principal: SD Compostela | Autoevaluación del Cuerpo Técnico."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from db import (
    DatabaseError,
    authenticate_member_by_pin,
    ensure_seeded_and_fetch_cuestionario,
    fetch_config,
    get_admin_pin,
)
from ui_styles import escudo_img_html, inject_global_styles
from views_admin import render_admin_console
from views_eval import render_member_evaluation

PAGE_ICON = "assets/escudo.png" if Path("assets/escudo.png").is_file() else "⚽"

st.set_page_config(
    page_title="SD Compostela | Autoevaluación CT",
    page_icon=PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)


def _logout() -> None:
    """Limpia el estado de sesión y vuelve a la pantalla de acceso."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.rerun()


def _bootstrap_cuestionario_if_needed() -> dict | None:
    """Ejecuta la carga/seed inicial desde Supabase una vez por sesión."""
    if "cuestionario" not in st.session_state:
        try:
            st.session_state["cuestionario"] = ensure_seeded_and_fetch_cuestionario()
        except DatabaseError as exc:
            st.session_state["bootstrap_db_error"] = str(exc)
            return None
        st.session_state.pop("bootstrap_db_error", None)
    return st.session_state["cuestionario"]


def _render_login() -> None:
    """Pantalla de acceso corporativa centrada sin exponer datos ni nombres."""
    st.markdown("<div style='height: 2.2rem;'></div>", unsafe_allow_html=True)
    _, center_col, _ = st.columns([1, 1.3, 1])
    with center_col:
        st.markdown(
            f"""
            <div class="sdc-login-card">
              {escudo_img_html(76)}
              <div class="sdc-login-club">SD COMPOSTELA</div>
              <div class="sdc-login-sub">Evaluación del Cuerpo Técnico · Acceso privado</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.session_state.get("bootstrap_db_error"):
            st.error(st.session_state["bootstrap_db_error"])

        with st.form("sdc_login_form", clear_on_submit=False):
            pin_input = st.text_input(
                "PIN de acceso personal",
                type="password",
                placeholder="Introduce tu PIN",
                autocomplete="current-password",
            )
            submitted = st.form_submit_button("Entrar", type="primary", use_container_width=True)

        if submitted:
            clean_pin = (pin_input or "").strip()
            if not clean_pin:
                st.error("Introduce tu PIN personal para continuar.")
                return

            # Ruta 1: Acceso exclusivo de Administración
            if clean_pin == get_admin_pin():
                cuestionario = _bootstrap_cuestionario_if_needed()
                if cuestionario is None:
                    st.error(st.session_state.get("bootstrap_db_error", "Error de conexión con Supabase."))
                    return
                st.session_state["auth_role"] = "admin"
                st.session_state["auth_user"] = {"nombre": "Administrador"}
                st.rerun()
                return

            # Ruta 2: Acceso exclusivo de Cuerpo Técnico (nunca muestra consola admin)
            try:
                member = authenticate_member_by_pin(clean_pin)
            except DatabaseError as exc:
                st.error(str(exc))
                return

            if not member:
                st.error("PIN incorrecto. Verifica tu código personal e inténtalo de nuevo.")
                return

            cuestionario = _bootstrap_cuestionario_if_needed()
            if cuestionario is None:
                st.error(st.session_state.get("bootstrap_db_error", "Error de conexión con Supabase."))
                return

            st.session_state["auth_role"] = "member"
            st.session_state["auth_user"] = member
            st.session_state["loaded_areas"] = set()
            st.rerun()


def main() -> None:
    inject_global_styles()
    cuestionario = _bootstrap_cuestionario_if_needed()

    auth_role = st.session_state.get("auth_role")
    auth_user = st.session_state.get("auth_user")

    if not auth_role or not auth_user:
        _render_login()
        return

    if cuestionario is None:
        st.error(st.session_state.get("bootstrap_db_error", "No se pudo cargar el cuestionario desde Supabase."))
        if st.button("Cerrar sesión"):
            _logout()
        return

    # Rutas estrictamente separadas y excluyentes
    if auth_role == "admin":
        render_admin_console(cuestionario=cuestionario, on_logout=_logout)
    elif auth_role == "member":
        try:
            config = fetch_config()
        except DatabaseError as exc:
            st.error(str(exc))
            if st.button("Cerrar sesión"):
                _logout()
            return
        render_member_evaluation(
            user=auth_user,
            cuestionario=cuestionario,
            config=config,
            on_logout=_logout,
        )
    else:
        _logout()


if __name__ == "__main__":
    main()
