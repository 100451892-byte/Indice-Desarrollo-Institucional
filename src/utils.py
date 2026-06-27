"""
Funciones pequeñas y reutilizables para toda la herramienta.

Aquí no deben ir cálculos metodológicos de pilares ni llamadas
a APIs. Solo funciones genéricas: crear carpetas, guardar JSON,
leer JSON y generar nombres de archivos.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import (
    ACLED_RAW_DIR,
    ACLED_RAW_EVENTS_DIR,
    OUTPUT_DIR,
    PROCESSED_DATA_DIR,
    VDEM_RAW_DIR,
    WORLD_BANK_RAW_DIR,
    HERITAGE_RAW_DIR,
    CBI_RAW_DIR,
)


def ensure_directories() -> None:
    """
    Crea las carpetas necesarias si todavía no existen.

    Se puede ejecutar al inicio del programa sin riesgo:
    si una carpeta ya existe, no la modifica.
    """
    directories = [
        VDEM_RAW_DIR,
        ACLED_RAW_DIR,
        ACLED_RAW_EVENTS_DIR,
        WORLD_BANK_RAW_DIR,
        PROCESSED_DATA_DIR,
        OUTPUT_DIR,
        HERITAGE_RAW_DIR,
        CBI_RAW_DIR,
    ]

    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)


def read_json(path: Path) -> dict[str, Any]:
    """
    Lee un archivo JSON y devuelve su contenido como diccionario.
    """
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data: dict[str, Any], path: Path) -> None:
    """
    Guarda un diccionario en un archivo JSON.

    Crea la carpeta de destino si no existe.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
            default=str,
        )


def slugify(text: str) -> str:
    """
    Convierte texto en un nombre seguro para archivos.

    Ejemplo:
    'Centralización del Poder' -> 'centralizacion_del_poder'
    """
    text = text.lower().strip()
    text = text.replace("á", "a")
    text = text.replace("é", "e")
    text = text.replace("í", "i")
    text = text.replace("ó", "o")
    text = text.replace("ú", "u")
    text = text.replace("ü", "u")
    text = text.replace("ñ", "n")

    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text)

    return text.strip("_")


def create_output_path(country: str, year: int, pillar: str) -> Path:
    """
    Genera una ruta única para guardar el resultado de un pilar.

    Ejemplo:
    outputs/colombia_2025_centralizacion_poder_20260619_153000.json
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    filename = (
        f"{slugify(country)}_"
        f"{year}_"
        f"{slugify(pillar)}_"
        f"{timestamp}.json"
    )

    return OUTPUT_DIR / filename
