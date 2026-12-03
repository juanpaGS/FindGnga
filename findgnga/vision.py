"""Reconocer el escritorio desde una foto (v1.0) con Claude (visión).

Necesita una clave de Anthropic guardada en ⚙️ Ajustes (o ANTHROPIC_API_KEY). La foto sólo se envía a la API
de Anthropic cuando el usuario la sube; no se guarda. El resultado son SUGERENCIAS: el usuario confirma qué
objetos añadir y cada uno pasa por `devices.identify` para tener su ficha (puertos, medidas…).
"""
from __future__ import annotations

import base64
import json
from typing import Any

from . import devices
from . import settings as settings_mod
from .desk import ITEM_TYPES, TYPE_NAME

MODEL = "claude-opus-5-5"
MAX_BYTES = 5 * 1024 * 1024
MEDIA = {"image/jpeg", "image/png", "image/webp", "image/gif"}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["items", "notes"],
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["type", "model", "confidence", "evidence"],
            "properties": {
                "type": {"type": "string", "enum": list(ITEM_TYPES)},
                "model": {"type": "string"},
                "confidence": {"type": "integer"},
                "evidence": {"type": "string"},
            }}},
        "notes": {"type": "string"},
    },
}

PROMPT = (
    "Esta es la foto de un escritorio. Enumera los objetos de tecnología que se ven, uno por objeto físico, "
    "sólo de estos tipos: " + ", ".join(f"{t} ({TYPE_NAME.get(t, t)})" for t in ITEM_TYPES) + ". "
    "En «model» escribe marca y modelo lo más concretos que permita la foto (p. ej. «MacBook Air 13 M3», "
    "«Logitech MX Master 3S», «LG 27GP850»); si no se distingue, describe el objeto («monitor de 27 pulgadas negro»). "
    "No inventes modelos que no se puedan deducir. «confidence» de 0 a 100 y en «evidence» por qué lo crees "
    "(logotipo, forma, puertos…). En «notes», en español, cualquier aviso breve. Responde en español."
)


class VisionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def has_key() -> bool:
    return bool(settings_mod.get().get("anthropic_key"))


def _ask(image: bytes, media_type: str) -> dict[str, Any]:
    try:
        import anthropic
    except ImportError as e:  # pragma: no cover - depende de la instalación
        raise VisionError("Falta el paquete «anthropic»: ejecuta ./run.sh para instalar dependencias.", 500) from e
    client = anthropic.Anthropic(api_key=settings_mod.get()["anthropic_key"], timeout=120.0)
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                             "data": base64.standard_b64encode(image).decode()}},
                {"type": "text", "text": PROMPT},
            ]}],
        )
    except anthropic.AuthenticationError as e:
        raise VisionError("La clave de Anthropic no es válida. Revísala en ⚙️ Ajustes.", 401) from e
    except anthropic.PermissionDeniedError as e:
        raise VisionError("La clave de Anthropic no tiene permiso para este modelo.", 403) from e
    except anthropic.RateLimitError as e:
        raise VisionError("Demasiadas peticiones a Anthropic; prueba en un minuto.", 429) from e
    except anthropic.BadRequestError as e:
        raise VisionError(f"Anthropic rechazó la foto: {e.message}", 400) from e
    except anthropic.APIStatusError as e:
        raise VisionError(f"Error de Anthropic ({e.status_code}); prueba más tarde.", 502) from e
    except anthropic.APIConnectionError as e:
        raise VisionError("No hay conexión con Anthropic.", 502) from e
    if resp.stop_reason == "refusal":
        raise VisionError("El modelo no ha querido analizar esta foto.", 422)
    text = "".join(b.text for b in resp.content if b.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise VisionError("La respuesta no se pudo leer; prueba con otra foto.", 502) from e


def to_suggestions(raw: dict[str, Any]) -> dict[str, Any]:
    """Respuesta del modelo → sugerencias con ficha del catálogo (si se reconoce)."""
    out = []
    for it in raw.get("items", [])[:20]:
        t = it.get("type")
        if t not in ITEM_TYPES:
            continue
        model = str(it.get("model", ""))[:120]
        card = devices.identify(t, model)
        out.append({"type": t, "type_label": TYPE_NAME.get(t, t), "model": model,
                    "confidence": max(0, min(100, int(it.get("confidence") or 0))),
                    "evidence": str(it.get("evidence", ""))[:200],
                    "name": card.get("name") or model, "catalog_id": card.get("catalog_id"),
                    "source": card.get("source")})
    out.sort(key=lambda s: -s["confidence"])
    return {"items": out, "notes": str(raw.get("notes", ""))[:400], "model": MODEL}


def analyze(image: bytes, media_type: str) -> dict[str, Any]:
    if not has_key():
        raise VisionError("Añade tu clave de Anthropic en ⚙️ Ajustes para reconocer fotos.", 412)
    if media_type not in MEDIA:
        raise VisionError("Formato no admitido: usa JPG, PNG, WebP o GIF.", 415)
    if not image or len(image) > MAX_BYTES:
        raise VisionError("La foto debe pesar menos de 5 MB.", 413)
    return to_suggestions(_ask(image, media_type))
