"""Capa de acceso a datos en Supabase para la autoevaluación del cuerpo técnico."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import streamlit as st
from supabase import Client, create_client


class DatabaseError(Exception):
    """Error controlado para mostrar mensajes amigables en la interfaz."""


@st.cache_resource(show_spinner=False)
def _build_supabase_client(url: str, service_key: str) -> Client:
    """Crea y cachea el cliente de Supabase."""
    return create_client(url, service_key)


def get_supabase_client() -> Client:
    """Obtiene el cliente de Supabase leyendo exclusivamente desde st.secrets."""
    try:
        url = str(st.secrets["SUPABASE_URL"]).strip()
        service_key = str(st.secrets["SUPABASE_SERVICE_KEY"]).strip()
    except Exception as exc:
        raise DatabaseError(
            "Falta la configuración de conexión (SUPABASE_URL / SUPABASE_SERVICE_KEY) en .streamlit/secrets.toml."
        ) from exc

    if not url or not service_key:
        raise DatabaseError(
            "Las credenciales de Supabase están vacías. Revisa .streamlit/secrets.toml."
        )

    try:
        return _build_supabase_client(url, service_key)
    except Exception as exc:
        raise DatabaseError(
            "No se pudo inicializar la conexión con la base de datos."
        ) from exc


def authenticate_by_pin(pin: str) -> dict[str, Any] | None:
    """Valida el PIN personal contra eval_miembros sin devolver el campo pin."""
    clean_pin = (pin or "").strip()
    if not clean_pin:
        return None

    client = get_supabase_client()
    try:
        resp = (
            client.table("eval_miembros")
            .select("nombre, areas_asignadas, es_admin")
            .eq("pin", clean_pin)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        raise DatabaseError(
            "No se pudo verificar el PIN en este momento. Inténtalo de nuevo."
        ) from exc

    rows = resp.data or []
    if not rows:
        return None

    row = rows[0]
    return {
        "nombre": str(row.get("nombre", "")).strip(),
        "areas_asignadas": row.get("areas_asignadas"),
        "es_admin": bool(row.get("es_admin", False)),
    }


def fetch_member_data(
    miembro: str,
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, dict[str, Any]]]:
    """Carga las respuestas y resúmenes de área guardados para un miembro."""
    client = get_supabase_client()
    try:
        resp_items = (
            client.table("eval_respuestas")
            .select("area_id, item_id, nota, motivo, updated_at")
            .eq("miembro", miembro)
            .execute()
        )
        resp_resumen = (
            client.table("eval_resumen_area")
            .select("area_id, debilidades, fortalezas, updated_at")
            .eq("miembro", miembro)
            .execute()
        )
    except Exception as exc:
        raise DatabaseError(
            "No se pudieron cargar tus respuestas guardadas desde la base de datos."
        ) from exc

    respuestas_idx: dict[tuple[str, str], dict[str, Any]] = {}
    for row in resp_items.data or []:
        area_id = str(row["area_id"])
        item_id = str(row["item_id"])
        respuestas_idx[(area_id, item_id)] = row

    resumen_idx: dict[str, dict[str, Any]] = {}
    for row in resp_resumen.data or []:
        resumen_idx[str(row["area_id"])] = row

    return respuestas_idx, resumen_idx


def save_area_evaluation(
    miembro: str,
    area_id: str,
    respuestas_rows: list[dict[str, Any]],
    debilidades: str,
    fortalezas: str,
) -> None:
    """Guarda respuestas de ítems y resumen del área mediante upsert."""
    client = get_supabase_client()
    now_iso = datetime.now(timezone.utc).isoformat()

    items_payload = [
        {
            "miembro": miembro,
            "area_id": area_id,
            "item_id": str(row["item_id"]),
            "nota": int(row["nota"]),
            "motivo": (str(row.get("motivo") or "").strip() if int(row["nota"]) < 4 else ""),
            "updated_at": now_iso,
        }
        for row in respuestas_rows
    ]

    resumen_payload = {
        "miembro": miembro,
        "area_id": area_id,
        "debilidades": debilidades.strip(),
        "fortalezas": fortalezas.strip(),
        "updated_at": now_iso,
    }

    try:
        if items_payload:
            client.table("eval_respuestas").upsert(
                items_payload,
                on_conflict="miembro,area_id,item_id",
            ).execute()

        client.table("eval_resumen_area").upsert(
            resumen_payload,
            on_conflict="miembro,area_id",
        ).execute()
    except Exception as exc:
        raise DatabaseError(
            "No se pudieron guardar los datos del área. Comprueba tu conexión e inténtalo de nuevo."
        ) from exc


def fetch_all_admin_data() -> dict[str, Any]:
    """Carga miembros (sin PIN), respuestas, resúmenes y KPIs para administración."""
    client = get_supabase_client()
    try:
        miembros_res = (
            client.table("eval_miembros")
            .select("nombre, areas_asignadas, es_admin")
            .order("nombre")
            .execute()
        )
        respuestas_res = (
            client.table("eval_respuestas")
            .select("miembro, area_id, item_id, nota, motivo, updated_at")
            .execute()
        )
        resumenes_res = (
            client.table("eval_resumen_area")
            .select("miembro, area_id, debilidades, fortalezas, updated_at")
            .execute()
        )
        kpis_res = (
            client.table("eval_kpis")
            .select("area_id, item_id, valor_kpi, updated_at")
            .execute()
        )
    except Exception as exc:
        raise DatabaseError(
            "No se pudieron cargar los datos de administración desde Supabase."
        ) from exc

    miembros = miembros_res.data or []
    respuestas = respuestas_res.data or []
    resumenes = resumenes_res.data or []
    kpis = kpis_res.data or []

    kpis_by_key: dict[tuple[str, str], dict[str, Any]] = {
        (str(r["area_id"]), str(r["item_id"])): r for r in kpis
    }

    return {
        "miembros": miembros,
        "respuestas": respuestas,
        "resumenes": resumenes,
        "kpis": kpis,
        "kpis_by_key": kpis_by_key,
    }


def save_kpis(kpi_rows: list[dict[str, Any]]) -> None:
    """Guarda o actualiza los valores de KPIs en eval_kpis mediante upsert."""
    if not kpi_rows:
        return

    client = get_supabase_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = [
        {
            "area_id": str(row["area_id"]),
            "item_id": str(row["item_id"]),
            "valor_kpi": str(row.get("valor_kpi") or "").strip(),
            "updated_at": now_iso,
        }
        for row in kpi_rows
    ]

    try:
        client.table("eval_kpis").upsert(
            payload,
            on_conflict="area_id,item_id",
        ).execute()
    except Exception as exc:
        raise DatabaseError(
            "No se pudieron guardar los KPIs. Inténtalo de nuevo."
        ) from exc
