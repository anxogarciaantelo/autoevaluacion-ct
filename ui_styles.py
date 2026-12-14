"""Sistema visual premium SD Compostela: tipografía, Material Icons, CSS y componentes."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

import streamlit as st

ESCUDO_PATH = Path(__file__).parent / "assets" / "escudo.png"

COLOR_CELESTE = "#2DA9E1"
COLOR_CELESTE_HOVER = "#1C8EC4"
COLOR_CELESTE_TINT = "#EBF7FD"
COLOR_NAVY = "#0B2239"
COLOR_NAVY_SEC = "#143554"
COLOR_RED = "#E01E26"
COLOR_RED_TINT = "#FEF2F2"
COLOR_GOLD = "#F2C21A"
COLOR_BG = "#F4F7FA"
COLOR_CARD = "#FFFFFF"
COLOR_BORDER = "#E2E8F0"
COLOR_INK = "#0F172A"
COLOR_MUTED = "#64748B"


@st.cache_resource(show_spinner=False)
def get_escudo_base64(path_str: str = str(ESCUDO_PATH)) -> str | None:
    """Lee y codifica el escudo en Base64 para incrustarlo con nitidez en HTML."""
    p = Path(path_str)
    if not p.is_file():
        return None
    try:
        return base64.b64encode(p.read_bytes()).decode("ascii")
    except Exception:
        return None


def escudo_img_html(size_px: int = 52, css_class: str = "") -> str:
    """Genera etiqueta <img> del escudo o un monograma institucional de respaldo."""
    b64 = get_escudo_base64()
    cls_attr = f' class="{html.escape(css_class, quote=True)}"' if css_class else ""
    if b64:
        return (
            f'<img src="data:image/png;base64,{b64}" alt="SD Compostela"{cls_attr} '
            f'style="width:{int(size_px)}px;height:{int(size_px)}px;object-fit:contain;flex-shrink:0;" />'
        )
    return (
        f'<div{cls_attr} style="width:{int(size_px)}px;height:{int(size_px)}px;border-radius:50%;'
        f'background:#FFFFFF;color:{COLOR_NAVY};border:2px solid {COLOR_CELESTE};display:inline-flex;'
        f'align-items:center;justify-content:center;font-weight:800;font-size:{max(12, int(size_px * 0.34))}px;'
        f'letter-spacing:0.04em;flex-shrink:0;">SDC</div>'
    )


def material_icon(name: str, size_px: int = 18, color: str = "inherit") -> str:
    """Renderiza un icono Google Material Symbols Rounded."""
    return (
        f'<span class="material-symbols-rounded" '
        f'style="font-size:{int(size_px)}px;color:{html.escape(color, quote=True)};'
        f'vertical-align:middle;line-height:1;">{html.escape(name)}</span>'
    )


def _base_fonts_and_icons_css() -> str:
    return """
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap');
      @import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400..600,0..1,-50..200');

      html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      }

      .material-symbols-rounded {
        font-family: 'Material Symbols Rounded';
        font-weight: 500;
        font-style: normal;
        display: inline-block;
        line-height: 1;
        text-transform: none;
        letter-spacing: normal;
        word-wrap: normal;
        white-space: nowrap;
        direction: ltr;
        -webkit-font-smoothing: antialiased;
      }

      #MainMenu, footer, [data-testid="stDecoration"], [data-testid="stToolbar"] {
        display: none !important;
        visibility: hidden !important;
      }
    """


def inject_login_styles() -> None:
    """Estilos exclusivos para pantalla de acceso split-screen 50/50 sin sidebar."""
    st.markdown(
        f"""
        <style>
          {_base_fonts_and_icons_css()}

          section[data-testid="stSidebar"],
          [data-testid="collapsedControl"],
          header[data-testid="stHeader"] {{
            display: none !important;
          }}

          .stApp {{
            background: #FFFFFF;
          }}

          .block-container {{
            padding: 0 !important;
            max-width: 100% !important;
          }}

          .sdc-split-left {{
            min-height: 100vh;
            background:
              radial-gradient(circle at 88% 12%, rgba(45, 169, 225, 0.28) 0%, transparent 45%),
              linear-gradient(140deg, #0B2239 0%, #123A5C 52%, #2DA9E1 100%);
            color: #FFFFFF;
            padding: 3.5rem 3.25rem;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            position: relative;
            overflow: hidden;
          }}
          .sdc-split-left::before {{
            content: "";
            position: absolute;
            inset: 0;
            background-image: linear-gradient(30deg, rgba(255,255,255,0.03) 12%, transparent 12.5%, transparent 87%, rgba(255,255,255,0.03) 87.5%),
                              linear-gradient(150deg, rgba(255,255,255,0.03) 12%, transparent 12.5%, transparent 87%, rgba(255,255,255,0.03) 87.5%);
            background-size: 64px 110px;
            pointer-events: none;
          }}
          .sdc-split-accent-bar {{
            height: 4px;
            width: 88px;
            border-radius: 999px;
            background: linear-gradient(90deg, #F2C21A 0%, #F2C21A 65%, #E01E26 65%, #E01E26 100%);
            margin: 1.4rem 0;
          }}
          .sdc-split-club {{
            font-size: 2.1rem;
            font-weight: 800;
            letter-spacing: 0.04em;
            line-height: 1.1;
            margin: 1.25rem 0 0.5rem 0;
            color: #FFFFFF;
          }}
          .sdc-split-sub {{
            font-size: 1.05rem;
            color: rgba(255, 255, 255, 0.88);
            max-width: 440px;
            line-height: 1.5;
          }}
          .sdc-split-cycle {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: rgba(11, 34, 57, 0.55);
            border: 1px solid rgba(255, 255, 255, 0.22);
            border-radius: 999px;
            padding: 7px 14px;
            font-size: 0.84rem;
            font-weight: 600;
            color: #FFFFFF;
            margin-top: 1.5rem;
          }}
          .sdc-split-footer {{
            position: relative;
            z-index: 1;
            font-size: 0.82rem;
            color: rgba(255, 255, 255, 0.72);
            display: flex;
            align-items: center;
            gap: 8px;
          }}
          .sdc-login-right-head {{
            margin-top: 14vh;
            margin-bottom: 1.1rem;
          }}
          .sdc-login-title {{
            font-size: 1.65rem;
            font-weight: 800;
            color: #0B2239;
            margin: 0 0 0.35rem 0;
          }}
          .sdc-login-desc {{
            font-size: 0.94rem;
            color: #64748B;
            margin: 0;
          }}
          .sdc-login-conf {{
            margin-top: 1rem;
            padding: 10px 12px;
            border-radius: 10px;
            background: #F4F7FA;
            border: 1px solid #E2E8F0;
            font-size: 0.8rem;
            color: #64748B;
            display: flex;
            align-items: center;
            gap: 8px;
          }}

          @media (max-width: 768px) {{
            .sdc-split-left {{
              min-height: auto;
              padding: 2rem 1.5rem;
            }}
            .sdc-split-club {{
              font-size: 1.55rem;
            }}
            .sdc-login-right-head {{
              margin-top: 1.25rem;
              padding: 0 1.25rem;
            }}
            div[data-testid="stForm"] {{
              padding: 0 1.25rem;
            }}
            .sdc-login-conf {{
              margin: 1rem 1.25rem 2rem 1.25rem;
            }}
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def inject_global_styles() -> None:
    """Inyecta el sistema visual SaaS deportivo para las vistas autenticadas."""
    st.markdown(
        f"""
        <style>
          {_base_fonts_and_icons_css()}

          /* Ocultar barra superior de Streamlit en escritorio sin recortar banner */
          @media (min-width: 769px) {{
            header[data-testid="stHeader"] {{
              display: none !important;
            }}
          }}

          @media (max-width: 768px) {{
            header[data-testid="stHeader"] {{
              background: transparent !important;
            }}
          }}

          .block-container {{
            padding-top: 1.25rem;
            padding-left: 2rem;
            padding-right: 2rem;
            padding-bottom: 3rem;
            max-width: 100%;
          }}

          section[data-testid="stSidebar"] {{
            background-color: #FFFFFF;
            border-right: 1px solid #E2E8F0;
          }}

          /* Botón primario celeste */
          .stButton > button[kind="primary"],
          .stDownloadButton > button[kind="primary"],
          .stFormSubmitButton > button[kind="primary"] {{
            background-color: #2DA9E1;
            border-color: #2DA9E1;
            color: #FFFFFF;
            font-weight: 600;
            border-radius: 10px;
          }}
          .stButton > button[kind="primary"]:hover,
          .stDownloadButton > button[kind="primary"]:hover,
          .stFormSubmitButton > button[kind="primary"]:hover {{
            background-color: #1C8EC4;
            border-color: #1C8EC4;
          }}

          .stButton > button,
          .stDownloadButton > button {{
            border-radius: 10px;
            font-weight: 600;
          }}

          /* Banner institucional superior */
          .sdc-banner {{
            background: linear-gradient(125deg, #0B2239 0%, #143554 52%, #1B6DA8 100%);
            color: #FFFFFF;
            border-radius: 14px;
            border-bottom: 3px solid #2DA9E1;
            padding: 18px 24px;
            margin-bottom: 1.25rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            box-shadow: 0 8px 24px rgba(11, 34, 57, 0.14);
            position: relative;
            overflow: hidden;
          }}
          .sdc-banner::after {{
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 2px;
            background: linear-gradient(90deg, #F2C21A 0%, #2DA9E1 45%, transparent 100%);
          }}
          .sdc-banner-left {{
            display: flex;
            align-items: center;
            gap: 16px;
            min-width: 0;
          }}
          .sdc-banner-kicker {{
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #93D5F6;
          }}
          .sdc-banner-title {{
            font-size: 1.22rem;
            font-weight: 800;
            color: #FFFFFF;
            line-height: 1.25;
            margin: 2px 0;
          }}
          .sdc-banner-sub {{
            font-size: 0.88rem;
            color: rgba(255, 255, 255, 0.88);
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 12px;
          }}
          .sdc-banner-badges {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
          }}
          .sdc-pill {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 6px 12px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            white-space: nowrap;
          }}
          .sdc-pill-celeste {{
            background: rgba(45, 169, 225, 0.22);
            border: 1px solid rgba(45, 169, 225, 0.55);
            color: #FFFFFF;
          }}
          .sdc-pill-green {{
            background: #ECFDF5;
            border: 1px solid #A7F3D0;
            color: #065F46;
          }}
          .sdc-pill-amber {{
            background: #FFFBEB;
            border: 1px solid #FDE68A;
            color: #92400E;
          }}
          .sdc-pill-red {{
            background: #E01E26;
            border: 1px solid #B91C1C;
            color: #FFFFFF;
          }}
          .sdc-pill-slate {{
            background: #F1F5F9;
            border: 1px solid #CBD5E1;
            color: #334155;
          }}

          /* Tarjetas KPI */
          .sdc-kpi-card {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 3px solid #2DA9E1;
            border-radius: 12px;
            padding: 15px 16px;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
            margin-bottom: 0.85rem;
          }}
          .sdc-kpi-card.accent-navy {{ border-top-color: #0B2239; }}
          .sdc-kpi-card.accent-red {{ border-top-color: #E01E26; }}
          .sdc-kpi-top {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
          }}
          .sdc-kpi-label {{
            font-size: 0.74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
          }}
          .sdc-kpi-icon {{
            width: 32px;
            height: 32px;
            border-radius: 8px;
            background: #EBF7FD;
            color: #2DA9E1;
            display: inline-flex;
            align-items: center;
            justify-content: center;
          }}
          .sdc-kpi-card.accent-red .sdc-kpi-icon {{
            background: #FEF2F2;
            color: #E01E26;
          }}
          .sdc-kpi-card.accent-navy .sdc-kpi-icon {{
            background: #EFF3F8;
            color: #0B2239;
          }}
          .sdc-kpi-value {{
            font-size: 1.65rem;
            font-weight: 800;
            color: #0B2239;
            margin-top: 6px;
            line-height: 1.15;
          }}
          .sdc-kpi-sub {{
            font-size: 0.78rem;
            color: #64748B;
            margin-top: 4px;
          }}

          /* Tarjetas Streamlit */
          div[data-testid="stVerticalBlockBorderWrapper"] {{
            background: #FFFFFF;
            border-radius: 12px !important;
            border: 1px solid #E2E8F0 !important;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
          }}

          /* Tarjeta ítem evaluación (2 columnas) */
          .sdc-q-num {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.72rem;
            font-weight: 800;
            color: #0B2239;
            background: #EBF7FD;
            border: 1px solid #BAE6FD;
            border-radius: 6px;
            padding: 2px 8px;
            letter-spacing: 0.04em;
            margin-bottom: 8px;
          }}
          .sdc-q-text {{
            font-size: 0.96rem;
            font-weight: 600;
            color: #0F172A;
            line-height: 1.45;
            min-height: 2.8rem;
            margin-bottom: 10px;
          }}

          /* Etiquetas íntegras en segmented control */
          div[data-testid="stSegmentedControl"] {{
            width: 100%;
          }}
          div[data-testid="stSegmentedControl"] > div {{
            display: flex !important;
            flex-wrap: wrap !important;
            gap: 4px !important;
            width: 100%;
          }}
          div[data-testid="stSegmentedControl"] button {{
            flex: 1 1 auto !important;
            white-space: nowrap !important;
            padding: 0.42rem 0.55rem !important;
            font-size: 0.8rem !important;
            font-weight: 600 !important;
            min-height: 2.35rem !important;
          }}

          .sdc-motivo-flag {{
            border-left: 3px solid #E01E26;
            background: #FEF2F2;
            padding: 6px 10px;
            border-radius: 6px;
            font-size: 0.8rem;
            font-weight: 700;
            color: #991B1B;
            margin-top: 8px;
            margin-bottom: 4px;
            display: flex;
            align-items: center;
            gap: 6px;
          }}

          .sdc-scale-strip {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 4px solid #2DA9E1;
            border-radius: 10px;
            padding: 10px 16px;
            font-size: 0.86rem;
            color: #334155;
            margin-bottom: 1rem;
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
          }}

          .sdc-readonly-banner {{
            background: #FEF2F2;
            border: 1px solid #FECACA;
            border-left: 4px solid #E01E26;
            color: #7F1D1D;
            border-radius: 10px;
            padding: 12px 16px;
            margin-bottom: 1rem;
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 0.92rem;
          }}

          /* Sidebar */
          .sdc-sidebar-brand {{
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 6px 4px 12px 4px;
            border-bottom: 1px solid #E2E8F0;
            margin-bottom: 12px;
          }}
          .sdc-sidebar-name {{
            font-weight: 800;
            font-size: 0.96rem;
            color: #0B2239;
            line-height: 1.2;
          }}
          .sdc-sidebar-role {{
            font-size: 0.76rem;
            color: #2DA9E1;
            font-weight: 700;
          }}
          .sdc-legend-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 14px;
            align-items: center;
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 9px 14px;
            font-size: 0.82rem;
            color: #334155;
            margin-top: 0.65rem;
          }}
          .sdc-legend-item {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            font-weight: 600;
          }}

          /* Chips glosario de áreas */
          .sdc-glossary-wrap {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 10px 14px;
            margin-top: 0.55rem;
          }}
          .sdc-glossary-title {{
            font-size: 0.74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
            margin-bottom: 7px;
          }}
          .sdc-chips-list {{
            display: flex;
            flex-wrap: wrap;
            gap: 7px;
          }}
          .sdc-area-chip {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: #F4F7FA;
            border: 1px solid #E2E8F0;
            border-radius: 999px;
            padding: 4px 10px;
            font-size: 0.78rem;
            color: #0F172A;
          }}
          .sdc-area-chip-code {{
            font-weight: 800;
            color: #0B2239;
            background: #EBF7FD;
            border-radius: 999px;
            padding: 1px 7px;
            font-size: 0.72rem;
          }}

          /* Matriz HTML de participación sin scroll */
          .sdc-matrix-wrap {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            overflow: hidden;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
          }}
          table.sdc-matrix {{
            width: 100%;
            border-collapse: collapse;
            table-layout: auto;
            font-size: 0.83rem;
          }}
          table.sdc-matrix thead th {{
            background: #0B2239;
            color: #FFFFFF;
            font-weight: 700;
            padding: 10px 8px;
            text-align: center;
            border-bottom: 2px solid #2DA9E1;
            white-space: nowrap;
          }}
          table.sdc-matrix thead th:first-child {{
            text-align: left;
            padding-left: 14px;
          }}
          table.sdc-matrix tbody td {{
            padding: 8px 6px;
            text-align: center;
            border-bottom: 1px solid #E2E8F0;
            color: #0F172A;
          }}
          table.sdc-matrix tbody td:first-child {{
            text-align: left;
            padding-left: 14px;
            font-weight: 700;
            color: #0B2239;
            white-space: nowrap;
          }}
          table.sdc-matrix tbody tr:nth-child(even) {{
            background: #F8FAFC;
          }}
          table.sdc-matrix tbody tr:hover {{
            background: #EBF7FD;
          }}
          .sdc-prog-pill {{
            display: inline-block;
            background: #EBF7FD;
            color: #0B2239;
            border: 1px solid #BAE6FD;
            border-radius: 999px;
            padding: 2px 9px;
            font-size: 0.76rem;
            font-weight: 700;
          }}

          /* Alerta crítica */
          .sdc-alert-card {{
            background: #FFFFFF;
            border: 1px solid #FECACA;
            border-left: 4px solid #E01E26;
            border-radius: 10px;
            padding: 12px 14px;
            margin-bottom: 8px;
          }}
          .sdc-alert-title {{
            font-weight: 700;
            color: #991B1B;
            font-size: 0.9rem;
            display: flex;
            align-items: center;
            gap: 6px;
            flex-wrap: wrap;
          }}
          .sdc-alert-body {{
            color: #0F172A;
            margin-top: 4px;
            font-size: 0.9rem;
          }}
          .sdc-alert-meta {{
            color: #64748B;
            font-size: 0.8rem;
            margin-top: 5px;
          }}

          /* Tarjetas de subvista Sección 3 */
          .sdc-hub-card {{
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 3px solid #2DA9E1;
            border-radius: 12px;
            padding: 18px 18px 12px 18px;
            min-height: 150px;
            margin-bottom: 8px;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
          }}
          .sdc-hub-title {{
            font-size: 1.04rem;
            font-weight: 800;
            color: #0B2239;
            margin-top: 10px;
            margin-bottom: 4px;
          }}
          .sdc-hub-desc {{
            font-size: 0.85rem;
            color: #64748B;
            line-height: 1.45;
          }}

          @media (max-width: 768px) {{
            .block-container {{
              padding-top: 3rem;
              padding-left: 0.85rem;
              padding-right: 0.85rem;
            }}
            .sdc-banner {{
              flex-direction: column;
              align-items: flex-start;
              padding: 14px 16px;
            }}
            .sdc-banner-title {{
              font-size: 1.02rem;
            }}
            .sdc-q-text {{
              min-height: auto;
            }}
            .sdc-matrix-wrap {{
              overflow-x: auto;
            }}
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_institutional_banner(
    title: str,
    subtitle: str = "",
    ciclo: str = "",
    badge_html: str = "",
) -> None:
    """Renderiza el banner superior institucional de la SD Compostela."""
    ciclo_html = (
        f'<span>{material_icon("event_repeat", 15, "#93D5F6")} {html.escape(ciclo)}</span>'
        if ciclo
        else ""
    )
    sub_part = f"<span>{html.escape(subtitle)}</span>" if subtitle else ""
    st.markdown(
        f"""
        <div class="sdc-banner">
          <div class="sdc-banner-left">
            {escudo_img_html(52)}
            <div>
              <div class="sdc-banner-kicker">SD Compostela · Dirección Deportiva</div>
              <div class="sdc-banner-title">{html.escape(title)}</div>
              <div class="sdc-banner-sub">{sub_part}{ciclo_html}</div>
            </div>
          </div>
          <div class="sdc-banner-badges">{badge_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    icon_name: str,
    sublabel: str = "",
    accent: str = "blue",
) -> None:
    """Renderiza una tarjeta KPI estilizada con icono Google Material."""
    accent_cls = (
        "accent-red" if accent == "red" else ("accent-navy" if accent == "navy" else "")
    )
    icon_color = (
        COLOR_RED if accent == "red" else (COLOR_NAVY if accent == "navy" else COLOR_CELESTE)
    )
    sub_html = f'<div class="sdc-kpi-sub">{html.escape(sublabel)}</div>' if sublabel else ""
    st.markdown(
        f"""
        <div class="sdc-kpi-card {accent_cls}">
          <div class="sdc-kpi-top">
            <div class="sdc-kpi-label">{html.escape(label)}</div>
            <div class="sdc-kpi-icon">{material_icon(icon_name, 19, icon_color)}</div>
          </div>
          <div class="sdc-kpi-value">{html.escape(value)}</div>
          {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_area_glossary_chips(areas: list[dict[str, Any]]) -> None:
    """Muestra el glosario de áreas estructurado en chips visuales limpios."""
    if not areas:
        return
    chips = "".join(
        f'<span class="sdc-area-chip">'
        f'<span class="sdc-area-chip-code">{html.escape(str(a["id"]))}</span>'
        f'<span>{html.escape(str(a["nombre"]))}</span>'
        f"</span>"
        for a in areas
    )
    st.markdown(
        f"""
        <div class="sdc-glossary-wrap">
          <div class="sdc-glossary-title">Glosario de áreas</div>
          <div class="sdc-chips-list">{chips}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
