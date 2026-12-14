"""Capa de acceso a datos en Supabase: seed automático, evaluación y CRUD completo."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import streamlit as st
from supabase import Client, create_client

from data_loader import build_cuestionario_from_rows, load_preguntas_json

DEFAULT_CONFIG: dict[str, str] = {
    "evaluacion_abierta": "true",
    "titulo_evaluacion": "Autoevaluación del Cuerpo Técnico",
}


class DatabaseError(Exception):
    """Error controlado para mostrar mensajes amigables en la interfaz."""


def _raise_db_error(friendly_msg: str, exc: Exception) -> None:
    """Traduce errores de Supabase/PostgREST (incluido 42501) a DatabaseError sin filtrar secretos."""
    raw = str(exc)
    if "42501" in raw or "permission denied" in raw.lower():
        raise DatabaseError(
            f"{friendly_msg} Permiso denegado en Supabase (código 42501). "
            "Ejecuta en el SQL Editor de Supabase: "
            "`GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO service_role; "
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;`"
        ) from exc
    raise DatabaseError(friendly_msg) from exc


@st.cache_resource(show_spinner=False)
def _build_supabase_client(url: str, service_key: str) -> Client:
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
        raise DatabaseError("No se pudo inicializar la conexión con Supabase.") from exc


def get_admin_pin() -> str:
    """Lee ADMIN_PIN de st.secrets con valor por defecto 'admin'."""
    try:
        return str(st.secrets.get("ADMIN_PIN", "admin")).strip()
    except Exception:
        return "admin"


def authenticate_member_by_pin(pin: str) -> dict[str, Any] | None:
    """Valida el PIN personal contra eval_miembros (excluye ruta admin)."""
    clean_pin = (pin or "").strip()
    if not clean_pin:
        return None

    client = get_supabase_client()
    try:
        resp = (
            client.table("eval_miembros")
            .select("nombre, areas_asignadas")
            .eq("pin", clean_pin)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        _raise_db_error("No se pudo verificar el PIN en este momento.", exc)

    rows = resp.data or []
    if not rows:
        return None

    row = rows[0]
    return {
        "nombre": str(row.get("nombre", "")).strip(),
        "areas_asignadas": row.get("areas_asignadas"),
    }


def fetch_config() -> dict[str, str]:
    """Lee eval_config aplicando valores por defecto seguros."""
    client = get_supabase_client()
    config = dict(DEFAULT_CONFIG)
    try:
        res = client.table("eval_config").select("clave, valor").execute()
    except Exception as exc:
        _raise_db_error("No se pudo cargar la configuración de evaluación.", exc)

    for row in res.data or []:
        clave = str(row.get("clave", "")).strip()
        if clave:
            config[clave] = str(row.get("valor") if row.get("valor") is not None else "")
    return config


def save_config(updates: dict[str, str]) -> None:
    """Guarda claves de configuración en eval_config."""
    if not updates:
        return
    client = get_supabase_client()
    payload = [{"clave": str(k), "valor": str(v)} for k, v in updates.items()]
    try:
        client.table("eval_config").upsert(payload, on_conflict="clave").execute()
    except Exception as exc:
        _raise_db_error("No se pudo guardar la configuración en Supabase.", exc)


def ensure_seeded_and_fetch_cuestionario() -> dict[str, Any]:
    """Si eval_areas está vacía, importa preguntas.json y luego lee todo desde Supabase."""
    client = get_supabase_client()
    try:
        areas_res = client.table("eval_areas").select("id, nombre, orden").order("orden").execute()
    except Exception as exc:
        _raise_db_error("No se pudieron cargar las áreas desde Supabase.", exc)

    areas_rows = areas_res.data or []
    if not areas_rows:
        raw = load_preguntas_json()
        seed_areas: list[dict[str, Any]] = []
        seed_items: list[dict[str, Any]] = []

        for a_idx, area in enumerate(raw.get("areas", []), start=1):
            area_id = str(area["id"]).strip()
            seed_areas.append(
                {
                    "id": area_id,
                    "nombre": str(area["nombre"]).strip(),
                    "orden": a_idx,
                }
            )
            for i_idx, item in enumerate(area.get("items", []), start=1):
                raw_kpi = item.get("kpi_label")
                seed_items.append(
                    {
                        "id": str(item["id"]).strip(),
                        "area_id": area_id,
                        "texto": str(item["texto"]).strip(),
                        "kpi_label": str(raw_kpi).strip() if raw_kpi is not None and str(raw_kpi).strip() else None,
                        "orden": i_idx,
                    }
                )

        try:
            if seed_areas:
                client.table("eval_areas").upsert(seed_areas, on_conflict="id").execute()
            if seed_items:
                client.table("eval_items").upsert(seed_items, on_conflict="id").execute()
            # Asegurar claves iniciales de config si no existen
            cfg_res = client.table("eval_config").select("clave").execute()
            existing_keys = {str(r["clave"]) for r in (cfg_res.data or [])}
            missing_cfg = [
                {"clave": k, "valor": v}
                for k, v in DEFAULT_CONFIG.items()
                if k not in existing_keys
            ]
            if missing_cfg:
                client.table("eval_config").upsert(missing_cfg, on_conflict="clave").execute()

            areas_res = client.table("eval_areas").select("id, nombre, orden").order("orden").execute()
            areas_rows = areas_res.data or []
        except Exception as exc:
            _raise_db_error(
                "No se pudo realizar la carga inicial automática desde preguntas.json hacia Supabase.",
                exc,
            )

    try:
        items_res = (
            client.table("eval_items")
            .select("id, area_id, texto, kpi_label, orden")
            .order("orden")
            .execute()
        )
    except Exception as exc:
        _raise_db_error("No se pudieron cargar las preguntas desde Supabase.", exc)

    return build_cuestionario_from_rows(areas_rows, items_res.data or [])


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
            .select("area_id, debilidades, fortalezas, completada, updated_at")
            .eq("miembro", miembro)
            .execute()
        )
    except Exception as exc:
        _raise_db_error("No se pudieron cargar tus respuestas guardadas desde Supabase.", exc)

    respuestas_idx: dict[tuple[str, str], dict[str, Any]] = {
        (str(row["area_id"]), str(row["item_id"])): row for row in (resp_items.data or [])
    }
    resumen_idx: dict[str, dict[str, Any]] = {
        str(row["area_id"]): row for row in (resp_resumen.data or [])
    }
    return respuestas_idx, resumen_idx


def save_area_evaluation(
    miembro: str,
    area_id: str,
    respuestas_rows: list[dict[str, Any]],
    debilidades: str,
    fortalezas: str,
    completada: bool = True,
    cleared_item_ids: list[str] | None = None,
) -> None:
    """Guarda respuestas parciales (borrador) o completas del área en Supabase."""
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
        if row.get("nota") in (1, 2, 3, 4)
    ]

    resumen_payload = {
        "miembro": miembro,
        "area_id": area_id,
        "debilidades": debilidades.strip(),
        "fortalezas": fortalezas.strip(),
        "completada": bool(completada),
        "updated_at": now_iso,
    }

    try:
        if items_payload:
            client.table("eval_respuestas").upsert(
                items_payload,
                on_conflict="miembro,area_id,item_id",
            ).execute()

        if cleared_item_ids:
            for item_id in cleared_item_ids:
                (
                    client.table("eval_respuestas")
                    .delete()
                    .eq("miembro", miembro)
                    .eq("area_id", area_id)
                    .eq("item_id", str(item_id))
                    .execute()
                )

        client.table("eval_resumen_area").upsert(
            resumen_payload,
            on_conflict="miembro,area_id",
        ).execute()
    except Exception as exc:
        _raise_db_error(
            "No se pudieron guardar los datos del área. Comprueba tu conexión e inténtalo de nuevo.",
            exc,
        )


def fetch_all_admin_data() -> dict[str, Any]:
    """Carga miembros, respuestas, resúmenes, KPIs, configuración y plan de acción."""
    client = get_supabase_client()
    try:
        miembros_res = (
            client.table("eval_miembros")
            .select("nombre, pin, areas_asignadas, es_admin")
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
            .select("miembro, area_id, debilidades, fortalezas, completada, updated_at")
            .execute()
        )
        kpis_res = (
            client.table("eval_kpis")
            .select("area_id, item_id, valor_kpi, updated_at")
            .execute()
        )
        config_res = client.table("eval_config").select("clave, valor").execute()
        plan_res = (
            client.table("eval_plan_accion")
            .select("id, area_id, problema, accion, responsable, fecha_revision, estado, updated_at")
            .order("id")
            .execute()
        )
    except Exception as exc:
        _raise_db_error("No se pudieron cargar los datos de administración desde Supabase.", exc)

    config = dict(DEFAULT_CONFIG)
    for row in config_res.data or []:
        clave = str(row.get("clave", "")).strip()
        if clave:
            config[clave] = str(row.get("valor") if row.get("valor") is not None else "")

    kpis = kpis_res.data or []
    kpis_by_key = {(str(r["area_id"]), str(r["item_id"])): r for r in kpis}

    return {
        "miembros": miembros_res.data or [],
        "respuestas": respuestas_res.data or [],
        "resumenes": resumenes_res.data or [],
        "kpis": kpis,
        "kpis_by_key": kpis_by_key,
        "config": config,
        "plan_accion": plan_res.data or [],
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
        client.table("eval_kpis").upsert(payload, on_conflict="area_id,item_id").execute()
    except Exception as exc:
        _raise_db_error("No se pudieron guardar los KPIs en Supabase.", exc)


# --- Gestión de Miembros ---

def save_members_areas(updates: dict[str, list[str]]) -> None:
    """Actualiza areas_asignadas para cada miembro indicado."""
    client = get_supabase_client()
    try:
        for nombre, areas_list in updates.items():
            (
                client.table("eval_miembros")
                .update({"areas_asignadas": areas_list})
                .eq("nombre", nombre)
                .execute()
            )
    except Exception as exc:
        _raise_db_error("No se pudo actualizar la asignación de áreas de los miembros.", exc)


def create_member(nombre: str, pin: str, areas_asignadas: list[str]) -> None:
    """Crea un nuevo miembro del cuerpo técnico en eval_miembros."""
    clean_name = nombre.strip()
    clean_pin = pin.strip()
    if not clean_name or not clean_pin:
        raise DatabaseError("El nombre y el PIN son obligatorios.")
    if clean_pin == get_admin_pin():
        raise DatabaseError("El PIN de un miembro no puede coincidir con el PIN de administración.")

    client = get_supabase_client()
    try:
        existing_name = client.table("eval_miembros").select("nombre").eq("nombre", clean_name).limit(1).execute()
        if existing_name.data:
            raise DatabaseError(f"Ya existe un miembro llamado '{clean_name}'.")
        existing_pin = client.table("eval_miembros").select("nombre").eq("pin", clean_pin).limit(1).execute()
        if existing_pin.data:
            raise DatabaseError("Ese PIN ya está asignado a otro miembro.")

        client.table("eval_miembros").insert(
            {
                "nombre": clean_name,
                "pin": clean_pin,
                "areas_asignadas": areas_asignadas,
                "es_admin": False,
            }
        ).execute()
    except DatabaseError:
        raise
    except Exception as exc:
        _raise_db_error("No se pudo crear el nuevo miembro.", exc)


def update_member(old_nombre: str, new_nombre: str, new_pin: str) -> None:
    """Edita el nombre y/o PIN de un miembro existente."""
    clean_new = new_nombre.strip()
    clean_pin = new_pin.strip()
    if not clean_new or not clean_pin:
        raise DatabaseError("El nombre y el PIN no pueden estar vacíos.")
    if clean_pin == get_admin_pin():
        raise DatabaseError("El PIN de un miembro no puede coincidir con el PIN de administración.")

    client = get_supabase_client()
    try:
        pin_check = client.table("eval_miembros").select("nombre").eq("pin", clean_pin).execute()
        for row in pin_check.data or []:
            if str(row["nombre"]) != old_nombre:
                raise DatabaseError("Ese PIN ya pertenece a otro miembro.")

        if clean_new != old_nombre:
            name_check = client.table("eval_miembros").select("nombre").eq("nombre", clean_new).execute()
            if name_check.data:
                raise DatabaseError(f"Ya existe otro miembro llamado '{clean_new}'.")

        client.table("eval_miembros").update(
            {"nombre": clean_new, "pin": clean_pin}
        ).eq("nombre", old_nombre).execute()

        if clean_new != old_nombre:
            client.table("eval_respuestas").update({"miembro": clean_new}).eq("miembro", old_nombre).execute()
            client.table("eval_resumen_area").update({"miembro": clean_new}).eq("miembro", old_nombre).execute()
    except DatabaseError:
        raise
    except Exception as exc:
        _raise_db_error("No se pudieron actualizar los datos del miembro.", exc)


def delete_member(nombre: str) -> None:
    """Elimina un miembro y sus evaluaciones asociadas."""
    client = get_supabase_client()
    try:
        client.table("eval_respuestas").delete().eq("miembro", nombre).execute()
        client.table("eval_resumen_area").delete().eq("miembro", nombre).execute()
        client.table("eval_miembros").delete().eq("nombre", nombre).execute()
    except Exception as exc:
        _raise_db_error("No se pudo eliminar el miembro.", exc)


# --- Gestión de Áreas e Ítems ---

def create_area(area_id: str, nombre: str, orden: int) -> None:
    clean_id = area_id.strip().upper()
    clean_name = nombre.strip()
    if not clean_id or not clean_name:
        raise DatabaseError("El código/ID y el nombre del área son obligatorios.")

    client = get_supabase_client()
    try:
        existing = client.table("eval_areas").select("id").eq("id", clean_id).limit(1).execute()
        if existing.data:
            raise DatabaseError(f"Ya existe un área con el código '{clean_id}'.")
        client.table("eval_areas").insert(
            {"id": clean_id, "nombre": clean_name, "orden": int(orden)}
        ).execute()
    except DatabaseError:
        raise
    except Exception as exc:
        _raise_db_error("No se pudo crear el área.", exc)


def update_area(area_id: str, nombre: str, orden: int) -> None:
    clean_name = nombre.strip()
    if not clean_name:
        raise DatabaseError("El nombre del área no puede estar vacío.")
    client = get_supabase_client()
    try:
        client.table("eval_areas").update(
            {"nombre": clean_name, "orden": int(orden)}
        ).eq("id", area_id).execute()
    except Exception as exc:
        _raise_db_error("No se pudo actualizar el área.", exc)


def delete_area(area_id: str) -> None:
    """Elimina un área, sus preguntas, respuestas, KPIs, acuerdos y referencias en miembros."""
    client = get_supabase_client()
    try:
        client.table("eval_respuestas").delete().eq("area_id", area_id).execute()
        client.table("eval_resumen_area").delete().eq("area_id", area_id).execute()
        client.table("eval_kpis").delete().eq("area_id", area_id).execute()
        client.table("eval_plan_accion").delete().eq("area_id", area_id).execute()
        client.table("eval_items").delete().eq("area_id", area_id).execute()

        miembros_res = client.table("eval_miembros").select("nombre, areas_asignadas").execute()
        for m in miembros_res.data or []:
            areas = m.get("areas_asignadas") or []
            if isinstance(areas, list) and area_id in areas:
                new_areas = [a for a in areas if a != area_id]
                client.table("eval_miembros").update({"areas_asignadas": new_areas}).eq("nombre", m["nombre"]).execute()

        client.table("eval_areas").delete().eq("id", area_id).execute()
    except Exception as exc:
        _raise_db_error("No se pudo eliminar el área.", exc)


def create_item(
    item_id: str,
    area_id: str,
    texto: str,
    kpi_label: str | None,
    orden: int,
) -> None:
    clean_id = item_id.strip().upper()
    clean_text = texto.strip()
    if not clean_id or not clean_text:
        raise DatabaseError("El código y el texto de la pregunta son obligatorios.")
    clean_kpi = kpi_label.strip() if kpi_label and kpi_label.strip() else None

    client = get_supabase_client()
    try:
        existing = client.table("eval_items").select("id").eq("id", clean_id).limit(1).execute()
        if existing.data:
            raise DatabaseError(f"Ya existe una pregunta con el código '{clean_id}'.")
        client.table("eval_items").insert(
            {
                "id": clean_id,
                "area_id": area_id,
                "texto": clean_text,
                "kpi_label": clean_kpi,
                "orden": int(orden),
            }
        ).execute()
    except DatabaseError:
        raise
    except Exception as exc:
        _raise_db_error("No se pudo crear la pregunta.", exc)


def update_item(
    item_id: str,
    texto: str,
    kpi_label: str | None,
    orden: int,
) -> None:
    clean_text = texto.strip()
    if not clean_text:
        raise DatabaseError("El texto de la pregunta no puede estar vacío.")
    clean_kpi = kpi_label.strip() if kpi_label and kpi_label.strip() else None

    client = get_supabase_client()
    try:
        client.table("eval_items").update(
            {
                "texto": clean_text,
                "kpi_label": clean_kpi,
                "orden": int(orden),
            }
        ).eq("id", item_id).execute()
    except Exception as exc:
        _raise_db_error("No se pudo actualizar la pregunta.", exc)


def delete_item(item_id: str, area_id: str) -> None:
    client = get_supabase_client()
    try:
        client.table("eval_respuestas").delete().eq("area_id", area_id).eq("item_id", item_id).execute()
        client.table("eval_kpis").delete().eq("area_id", area_id).eq("item_id", item_id).execute()
        client.table("eval_items").delete().eq("id", item_id).execute()
    except Exception as exc:
        _raise_db_error("No se pudo eliminar la pregunta.", exc)


# --- Plan de Acción ---

def create_action_item(
    area_id: str,
    problema: str,
    accion: str,
    responsable: str,
    fecha_revision: str,
    estado: str = "Pendiente",
) -> None:
    if not problema.strip() or not accion.strip():
        raise DatabaseError("Los campos 'Problema / Área de mejora' y 'Acción acordada' son obligatorios.")

    client = get_supabase_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        client.table("eval_plan_accion").insert(
            {
                "area_id": area_id,
                "problema": problema.strip(),
                "accion": accion.strip(),
                "responsable": responsable.strip(),
                "fecha_revision": fecha_revision.strip(),
                "estado": estado.strip() or "Pendiente",
                "updated_at": now_iso,
            }
        ).execute()
    except Exception as exc:
        _raise_db_error("No se pudo registrar el acuerdo en el plan de acción.", exc)


def update_action_items(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    client = get_supabase_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        for row in rows:
            (
                client.table("eval_plan_accion")
                .update(
                    {
                        "area_id": str(row.get("area_id", "")).strip(),
                        "problema": str(row.get("problema", "")).strip(),
                        "accion": str(row.get("accion", "")).strip(),
                        "responsable": str(row.get("responsable", "")).strip(),
                        "fecha_revision": str(row.get("fecha_revision", "")).strip(),
                        "estado": str(row.get("estado", "Pendiente")).strip(),
                        "updated_at": now_iso,
                    }
                )
                .eq("id", row["id"])
                .execute()
            )
    except Exception as exc:
        _raise_db_error("No se pudieron guardar los cambios del plan de acción.", exc)


def delete_action_item(action_id: int) -> None:
    client = get_supabase_client()
    try:
        client.table("eval_plan_accion").delete().eq("id", action_id).execute()
    except Exception as exc:
        _raise_db_error("No se pudo eliminar el acuerdo del plan de acción.", exc)
