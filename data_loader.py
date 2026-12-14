"""Carga e indexación del cuestionario de autoevaluación desde preguntas.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_PREGUNTAS_PATH = Path(__file__).parent / "preguntas.json"


def load_cuestionario(path: Path | str = DEFAULT_PREGUNTAS_PATH) -> dict[str, Any]:
    """Carga preguntas.json y construye índices auxiliares por área, ítem y KPIs."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    escala_raw = raw.get("escala", {})
    escala: dict[int, str] = {int(k): str(v) for k, v in escala_raw.items()}

    areas: list[dict[str, Any]] = []
    areas_by_id: dict[str, dict[str, Any]] = {}
    items_by_id: dict[str, dict[str, Any]] = {}
    kpi_areas: list[dict[str, Any]] = []

    for area in raw.get("areas", []):
        area_id = str(area["id"])
        area_nombre = str(area["nombre"])
        items: list[dict[str, Any]] = []
        kpi_items: list[dict[str, Any]] = []

        for item in area.get("items", []):
            item_obj = {
                "id": str(item["id"]),
                "area_id": area_id,
                "texto": str(item["texto"]),
                "kpi_label": item.get("kpi_label"),
            }
            items.append(item_obj)
            items_by_id[item_obj["id"]] = item_obj
            if item_obj["kpi_label"] is not None:
                kpi_items.append(item_obj)

        area_obj = {
            "id": area_id,
            "nombre": area_nombre,
            "items": items,
        }
        areas.append(area_obj)
        areas_by_id[area_id] = area_obj

        if kpi_items:
            kpi_areas.append(
                {
                    "id": area_id,
                    "nombre": area_nombre,
                    "items": kpi_items,
                }
            )

    return {
        "escala": escala,
        "areas": areas,
        "areas_by_id": areas_by_id,
        "items_by_id": items_by_id,
        "kpi_areas": kpi_areas,
    }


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
