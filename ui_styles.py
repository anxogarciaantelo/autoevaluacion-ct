"""Estilos CSS e identidad visual institucional de la SD Compostela."""

from __future__ import annotations

import base64
import html
from pathlib import Path

import streamlit as st

ESCUDO_PATH = Path(__file__).parent / "assets" / "escudo.png"

COLOR_NAVY = "#0B2545"
COLOR_BLUE = "#0072CE"
COLOR_BG = "#F4F7FB"
COLOR_CARD = "#FFFFFF"
COLOR_INK = "#0F172A"
COLOR_MUTED = "#475569"
COLOR_BORDER = "#E2E8F0"
COLOR_ALERT_RED = "#C8102E"


@st.cache_resource(show_spinner=False)
def get_escudo_base64(path_str: str = str(ESCUDO_PATH)) -> str | None:
    """Devuelve el escudo en Base64 para incrustar en HTML/cabeceras o None si no existe."""
    p = Path(path_str)
    if not p.is_file():
        return None
    try:
        return base64.b64encode(p.read_bytes()).decode("ascii")
    except Exception:
        return None


def escudo_img_html(size_px: int = 52, css_class: str = "") -> str:
    """Genera el HTML del escudo o un monograma SVG blanquiazul de respaldo."""
    b64 = get_escudo_base64()
    cls_attr = f' class="{html.escape(css_class, quote=True)}"' if css_class else ""
    if b64:
        return (
            f'<img src="data:image/png;base64,{b64}" alt="Escudo SD Compostela"{cls_attr} '
            f'style="width:{int(size_px)}px;height:{int(size_px)}px;object-fit:contain;flex-shrink:0;" />'
        )
    return (
        f'<div{cls_attr} style="width:{int(size_px)}px;height:{int(size_px)}px;border-radius:50%;'
        f'background:#FFFFFF;color:{COLOR_NAVY};border:2px solid {COLOR_BLUE};display:inline-flex;'
        f'align-items:center;justify-content:center;font-weight:800;font-size:{max(12, int(size_px * 0.34))}px;'
        f'letter-spacing:0.04em;flex-shrink:0;">SDC</div>'
    )


def inject_global_styles() -> None:
    """Inyecta CSS profesional desktop-first y responsive para móvil."""
    st.markdown(
        """
        <style>
          @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

          html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
          }

          #MainMenu { visibility: hidden; }
          footer { visibility: hidden; }
          [data-testid="stDecoration"] { display: none; }

          .block-container {
            max-width: 1080px;
            padding-top: 1.25rem;
            padding-bottom: 3rem;
          }

          section[data-testid="stSidebar"] {
            background-color: #FFFFFF;
            border-right: 1px solid #E2E8F0;
          }

          /* Cabecera institucional SD Compostela */
          .sdc-hero {
            background: linear-gradient(125deg, #0B2545 0%, #0072CE 100%);
            color: #FFFFFF;
            border-radius: 14px;
            padding: 18px 24px;
            margin-bottom: 1.25rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            box-shadow: 0 6px 18px rgba(11, 37, 69, 0.14);
          }
          .sdc-hero-left {
            display: flex;
            align-items: center;
            gap: 16px;
            min-width: 0;
          }
          .sdc-hero-title {
            font-size: 1.15rem;
            font-weight: 800;
            letter-spacing: 0.03em;
            line-height: 1.25;
            margin: 0;
            color: #FFFFFF;
          }
          .sdc-hero-sub {
            font-size: 0.88rem;
            color: rgba(255, 255, 255, 0.88);
            margin-top: 3px;
          }
          .sdc-badge-santiago {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: rgba(200, 16, 46, 0.92);
            color: #FFFFFF;
            font-size: 0.74rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            padding: 5px 11px;
            border-radius: 999px;
            white-space: nowrap;
          }

          /* Tarjeta de login corporativa */
          .sdc-login-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 4px solid #0072CE;
            border-radius: 14px;
            padding: 26px 24px 18px 24px;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.07);
            text-align: center;
            margin-bottom: 0.75rem;
          }
          .sdc-login-club {
            font-size: 1.2rem;
            font-weight: 800;
            color: #0B2545;
            letter-spacing: 0.03em;
            margin-top: 10px;
          }
          .sdc-login-sub {
            font-size: 0.88rem;
            color: #475569;
            margin-top: 4px;
          }

          /* Tarjetas KPI */
          .sdc-kpi-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 4px solid #0072CE;
            border-radius: 12px;
            padding: 14px 16px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
            margin-bottom: 0.75rem;
          }
          .sdc-kpi-card.is-alert {
            border-left-color: #C8102E;
          }
          .sdc-kpi-label {
            font-size: 0.75rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #475569;
          }
          .sdc-kpi-value {
            font-size: 1.6rem;
            font-weight: 800;
            color: #0F172A;
            margin-top: 4px;
            line-height: 1.15;
          }
          .sdc-kpi-sub {
            font-size: 0.78rem;
            color: #64748B;
            margin-top: 4px;
          }

          /* Tarjeta de ítem de evaluación */
          div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #FFFFFF;
            border-radius: 12px !important;
            border: 1px solid #E2E8F0 !important;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
          }

          .sdc-item-code {
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            color: #0072CE;
            background: #EFF6FF;
            border: 1px solid #BFDBFE;
            border-radius: 6px;
            padding: 2px 8px;
            letter-spacing: 0.03em;
            margin-bottom: 6px;
          }
          .sdc-item-text {
            font-size: 0.97rem;
            font-weight: 500;
            color: #0F172A;
            line-height: 1.45;
          }

          .sdc-scale-bar {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 0.84rem;
            color: #334155;
            margin-bottom: 1rem;
          }

          .sdc-motivo-flag {
            border-left: 3px solid #C8102E;
            background: #FFF5F6;
            padding: 6px 10px;
            border-radius: 6px;
            font-size: 0.8rem;
            font-weight: 600;
            color: #991B1B;
            margin-top: 8px;
            margin-bottom: 4px;
          }

          .sdc-closed-banner {
            background: #FFF5F6;
            border: 1px solid #FECACA;
            border-left: 4px solid #C8102E;
            color: #7F1D1D;
            border-radius: 10px;
            padding: 12px 16px;
            margin-bottom: 1rem;
            font-size: 0.92rem;
          }

          .sdc-sidebar-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 6px 4px 12px 4px;
            border-bottom: 1px solid #E2E8F0;
            margin-bottom: 12px;
          }
          .sdc-sidebar-name {
            font-weight: 700;
            font-size: 0.95rem;
            color: #0B2545;
            line-height: 1.2;
          }
          .sdc-sidebar-role {
            font-size: 0.76rem;
            color: #0072CE;
            font-weight: 600;
          }

          div[data-testid="stSegmentedControl"] button {
            min-height: 2.35rem;
          }

          @media (max-width: 768px) {
            .block-container {
              padding-left: 0.85rem;
              padding-right: 0.85rem;
              padding-top: 0.85rem;
            }
            .sdc-hero {
              padding: 14px 16px;
              flex-direction: column;
              align-items: flex-start;
            }
            .sdc-hero-title {
              font-size: 1rem;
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
            }
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_institutional_header(
    subtitle: str = "",
    badge_text: str = "",
) -> None:
    """Renderiza la cabecera institucional blanquiazul de la SD Compostela."""
    sub_html = f'<div class="sdc-hero-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    badge_html = (
        f'<div class="sdc-badge-santiago">{html.escape(badge_text)}</div>'
        if badge_text
        else ""
    )
    st.markdown(
        f"""
        <div class="sdc-hero">
          <div class="sdc-hero-left">
            {escudo_img_html(52)}
            <div>
              <div class="sdc-hero-title">SD COMPOSTELA · EVALUACIÓN DEL CUERPO TÉCNICO</div>
              {sub_html}
            </div>
          </div>
          {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    sublabel: str = "",
    alert: bool = False,
) -> None:
    """Renderiza una tarjeta KPI blanca con borde lateral azul o rojo crítico."""
    cls = "sdc-kpi-card is-alert" if alert else "sdc-kpi-card"
    sub_html = f'<div class="sdc-kpi-sub">{html.escape(sublabel)}</div>' if sublabel else ""
    st.markdown(
        f"""
        <div class="{cls}">
          <div class="sdc-kpi-label">{html.escape(label)}</div>
          <div class="sdc-kpi-value">{html.escape(value)}</div>
          {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
