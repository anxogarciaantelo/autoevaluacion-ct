"""Carga e indexación dinámica del cuestionario y estado de áreas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_PREGUNTAS_PATH = Path(__file__).parent / "preguntas.json"

ESCALA: dict[int, str] = {
    1: "Deficiente",
    2: "Mejorable",
    3: "Correcto",
    4: "Excelente",
}

ESCALA_CORTA: dict[int, str] = {
    1: "Def.",
    2: "Mej.",
    3: "Corr.",
    4: "Exc.",
}


def load_preguntas_json(path: Path | str = DEFAULT_PREGUNTAS_PATH) -> dict[str, Any]:
    """Carga preguntas.json para la migración inicial (seed) hacia Supabase."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def build_cuestionario_from_rows(
    areas_rows: list[dict[str, Any]],
    items_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Construye la estructura indexada del cuestionario a partir de filas de Supabase."""
    sorted_areas = sorted(
        areas_rows,
        key=lambda a: (int(a.get("orden") or 0), str(a.get("id", ""))),
    )
    items_by_area: dict[str, list[dict[str, Any]]] = {}
    for row in sorted(
        items_rows,
        key=lambda it: (int(it.get("orden") or 0), str(it.get("id", ""))),
    ):
        area_id = str(row.get("area_id", "")).strip()
        raw_kpi = row.get("kpi_label")
        kpi_clean = str(raw_kpi).strip() if raw_kpi is not None and str(raw_kpi).strip() else None
        item_obj = {
            "id": str(row.get("id", "")).strip(),
            "area_id": area_id,
            "texto": str(row.get("texto", "")).strip(),
            "kpi_label": kpi_clean,
            "orden": int(row.get("orden") or 0),
        }
        items_by_area.setdefault(area_id, []).append(item_obj)

    areas: list[dict[str, Any]] = []
    areas_by_id: dict[str, dict[str, Any]] = {}
    items_by_id: dict[str, dict[str, Any]] = {}
    kpi_areas: list[dict[str, Any]] = []

    for area in sorted_areas:
        area_id = str(area.get("id", "")).strip()
        area_nombre = str(area.get("nombre", "")).strip()
        area_orden = int(area.get("orden") or 0)
        area_items = items_by_area.get(area_id, [])

        for it in area_items:
            items_by_id[it["id"]] = it

        area_obj = {
            "id": area_id,
            "nombre": area_nombre,
            "orden": area_orden,
            "items": area_items,
        }
        areas.append(area_obj)
        areas_by_id[area_id] = area_obj

        kpi_items = [it for it in area_items if it["kpi_label"] is not None]
        if kpi_items:
            kpi_areas.append(
                {
                    "id": area_id,
                    "nombre": area_nombre,
                    "orden": area_orden,
                    "items": kpi_items,
                }
            )

    return {
        "escala": dict(ESCALA),
        "escala_corta": dict(ESCALA_CORTA),
        "areas": areas,
        "areas_by_id": areas_by_id,
        "items_by_id": items_by_id,
        "kpi_areas": kpi_areas,
    }


def load_cuestionario(path: Path | str = DEFAULT_PREGUNTAS_PATH) -> dict[str, Any]:
    """Carga preguntas.json directamente con la misma estructura indexada (útil en tests)."""
    raw = load_preguntas_json(path)
    areas_rows = []
    items_rows = []
    for a_idx, area in enumerate(raw.get("areas", []), start=1):
        area_id = str(area["id"])
        areas_rows.append({"id": area_id, "nombre": str(area["nombre"]), "orden": a_idx})
        for i_idx, item in enumerate(area.get("items", []), start=1):
            items_rows.append(
                {
                    "id": str(item["id"]),
                    "area_id": area_id,
                    "texto": str(item["texto"]),
                    "kpi_label": item.get("kpi_label"),
                    "orden": i_idx,
                }
            )
    return build_cuestionario_from_rows(areas_rows, items_rows)


def normalize_areas_asignadas(raw_areas: Any, valid_area_ids: list[str]) -> list[str]:
    """Normaliza areas_asignadas (list, JSON str o None) al orden canónico de áreas."""
    if raw_areas is None:
        return []

    parsed: Any = raw_areas
    if isinstance(raw_areas, str):
        stripped = raw_areas.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = [part.strip() for part in stripped.split(",") if part.strip()]

    if not isinstance(parsed, (list, tuple, set)):
        return []

    assigned_set = {str(a).strip() for a in parsed if a is not None}
    return [area_id for area_id in valid_area_ids if area_id in assigned_set]


def is_area_completed(
    area: dict[str, Any],
    respuestas_map: dict[str, dict[str, Any]],
    resumen: dict[str, Any] | None,
) -> bool:
    """Comprueba si un área tiene todos sus ítems, motivos (<4) y resumen final completos."""
    items = area.get("items", [])
    if not items:
        return False

    for item in items:
        resp = respuestas_map.get(item["id"])
        if not resp:
            return False

        nota = resp.get("nota")
        if not isinstance(nota, int) or isinstance(nota, bool) or nota not in (1, 2, 3, 4):
            return False

        if nota < 4 and not (resp.get("motivo") or "").strip():
            return False

    if not resumen:
        return False

    debilidades = (resumen.get("debilidades") or "").strip()
    fortalezas = (resumen.get("fortalezas") or "").strip()
    return bool(debilidades and fortalezas)


def get_area_status(
    area: dict[str, Any],
    respuestas_map: dict[str, dict[str, Any]],
    resumen: dict[str, Any] | None,
) -> str:
    """Devuelve 'completada', 'borrador' o 'pendiente' según eval_resumen_area y respuestas."""
    if resumen is not None and resumen.get("completada") is True:
        return "completada"

    if resumen is not None and resumen.get("completada") is None and is_area_completed(area, respuestas_map, resumen):
        return "completada"

    has_any_resp = any(
        resp.get("nota") in (1, 2, 3, 4) or bool((resp.get("motivo") or "").strip())
        for resp in respuestas_map.values()
    )
    has_resumen_text = bool(
        resumen
        and (
            (resumen.get("debilidades") or "").strip()
            or (resumen.get("fortalezas") or "").strip()
            or resumen.get("completada") is False
        )
    )
    if has_any_resp or has_resumen_text:
        return "borrador"

    return "pendiente"
