"""
Descarga y prepara las fuentes externas del pilar Competencia de mercados.

Fuentes:
- Heritage Foundation, Index of Economic Freedom: Business Freedom anual.
- Banco Mundial, Enterprise Surveys: empresas totalmente restringidas
  en el acceso al crédito (IC.FRM.CRDC.FL.ZS).

Las variables V-Dem del pilar se preparan mediante src.data.vdem.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from rich.console import Console
from rich.table import Table

from src.config import (
    ANALYSIS_END_YEAR,
    ANALYSIS_YEARS,
    HERITAGE_BUSINESS_FREEDOM_FILE,
    HERITAGE_BUSINESS_FREEDOM_METADATA_FILE,
    HERITAGE_RAW_DIR,
    REQUEST_TIMEOUT_SECONDS,
    TARGET_COUNTRIES,
    WORLD_BANK_API_BASE_URL,
    WORLD_BANK_CREDIT_CONSTRAINTS_FILE,
    WORLD_BANK_CREDIT_CONSTRAINTS_INDICATOR,
    WORLD_BANK_CREDIT_CONSTRAINTS_METADATA_FILE,
    WORLD_BANK_RAW_DIR,
)
from src.utils import ensure_directories, save_json


console = Console()

CREDIT_CONSTRAINT_PENALTY_MULTIPLIER = 1.5

HERITAGE_DOWNLOAD_SOURCES = {
    2021: {
        "url": (
            "https://indexdotnet.azurewebsites.net/index/excel/"
            "2021/index2021_data.xls"
        ),
        "extension": ".xls",
    },
    2022: {
        "url": (
            "https://indexdotnet.azurewebsites.net/index/excel/"
            "2022/index2022_data.xls"
        ),
        "extension": ".xls",
    },
    2023: {
        "url": (
            "https://indexdotnet.azurewebsites.net/index/excel/"
            "2023/index2023_data.xlsx"
        ),
        "extension": ".xlsx",
    },
    2024: {
        "url": (
            "https://static.heritage.org/index/data/"
            "2024/2024_indexofeconomicfreedom_data.xlsx"
        ),
        "extension": ".xlsx",
    },
    2025: {
        "url": (
            "https://static.heritage.org/index/data/"
            "2025/2025_indexofeconomicfreedom_data.xlsx"
        ),
        "extension": ".xlsx",
    },
}

HERITAGE_COUNTRY_NAMES = {
    "vietnam": "Vietnam",
    "myanmar": "Burma",
    "indonesia": "Indonesia",
    "china": "China",
    "malaysia": "Malaysia",
    "united_states": "United States",
    "spain": "Spain",
    "colombia": "Colombia",
    "argentina": "Argentina",
    "nigeria": "Nigeria",
    "south_africa": "South Africa",
}


def to_numeric(values: pd.Series) -> pd.Series:
    """Convierte una serie a numérica conservando ausentes como NaN."""
    return pd.to_numeric(values, errors="coerce")


def normalize_text(value: object) -> str:
    """Normaliza encabezados y nombres para comparaciones robustas."""
    return " ".join(str(value).strip().casefold().split())


def _target_country_rows() -> pd.DataFrame:
    """Devuelve la tabla maestra de países objetivo."""
    rows = []

    for country in TARGET_COUNTRIES:
        country_id = country["id"]

        if country_id not in HERITAGE_COUNTRY_NAMES:
            raise KeyError(
                "Falta el nombre de Heritage para el país "
                f"'{country_id}' en HERITAGE_COUNTRY_NAMES."
            )

        rows.append(
            {
                "country_id": country_id,
                "country": country["display_name"],
                "world_bank_code": country["world_bank_code"],
                "heritage_country": HERITAGE_COUNTRY_NAMES[country_id],
            }
        )

    return pd.DataFrame(rows)

def _heritage_raw_file(year: int) -> Path:
    source = HERITAGE_DOWNLOAD_SOURCES.get(year)

    if source is None:
        raise ValueError(
            f"No existe una fuente Heritage configurada para {year}."
        )

    return HERITAGE_RAW_DIR / (
        f"heritage_index_{year}{source['extension']}"
    )


def _download_file(url: str, destination: Path) -> None:
    """Descarga un archivo binario y lo guarda de forma atómica."""
    response = requests.get(
        url,
        timeout=REQUEST_TIMEOUT_SECONDS,
        headers={"User-Agent": "indice-crecimiento-sostenido/1.0"},
    )
    response.raise_for_status()

    if not response.content:
        raise RuntimeError(f"La descarga está vacía: {url}")

    temporary_path = destination.with_suffix(
        destination.suffix + ".tmp"
    )

    temporary_path.write_bytes(response.content)
    temporary_path.replace(destination)


def _find_header_row(raw: pd.DataFrame) -> int:
    """Localiza la fila que contiene país y Business Freedom."""
    for row_index in range(min(len(raw), 20)):
        headers = {
            normalize_text(value)
            for value in raw.iloc[row_index].tolist()
            if pd.notna(value)
        }

        has_country_column = (
            "country" in headers
            or "country name" in headers
        )

        if has_country_column and "business freedom" in headers:
            return row_index

    raise ValueError(
        "No se ha encontrado una fila de encabezados con una columna "
        "de país y la columna 'Business Freedom' en Heritage."
    )


def _read_heritage_business_freedom(
    file_path: Path,
    year: int,
    source_url: str,
) -> pd.DataFrame:
    """Extrae país y Business Freedom de un Excel anual de Heritage."""
    raw = pd.read_excel(file_path, header=None)
    header_row = _find_header_row(raw)

    dataframe = raw.iloc[header_row + 1 :].copy()
    dataframe.columns = raw.iloc[header_row].tolist()

    column_lookup = {
        normalize_text(column): column
        for column in dataframe.columns
        if pd.notna(column)
    }

    country_column = (
        column_lookup.get("country name")
        or column_lookup.get("country")
    )

    business_freedom_column = column_lookup.get(
        "business freedom"
    )

    if country_column is None:
        raise ValueError(
            f"El archivo Heritage {file_path.name} no contiene "
            "una columna de país reconocible."
        )

    if business_freedom_column is None:
        raise ValueError(
            f"El archivo Heritage {file_path.name} no contiene "
            "la columna 'Business Freedom'."
        )

    result = dataframe[
        [
            country_column,
            business_freedom_column,
        ]
    ].copy()

    result.columns = [
        "heritage_country",
        "business_freedom_0_100",
    ]

    result["heritage_country"] = (
        result["heritage_country"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    result["business_freedom_0_100"] = to_numeric(
        result["business_freedom_0_100"]
    )

    result = result.loc[
        result["heritage_country"].ne("")
    ].copy()

    result["year"] = year
    result["source_url"] = source_url

    return result.reset_index(drop=True)

def download_heritage_business_freedom() -> pd.DataFrame:
    """Descarga y prepara Business Freedom para todos los años analizados."""
    ensure_directories()
    HERITAGE_RAW_DIR.mkdir(parents=True, exist_ok=True)

    target_countries = _target_country_rows()
    tables = []
    raw_files = []

    for year in ANALYSIS_YEARS:
        source = HERITAGE_DOWNLOAD_SOURCES.get(year)

        if source is None:
            raise ValueError(
                f"No existe una URL Heritage configurada para {year}."
            )

        source_url = source["url"]
        raw_file = _heritage_raw_file(year)

        _download_file(source_url, raw_file)

        annual = _read_heritage_business_freedom(
            raw_file,
            year,
            source_url,
        )

        annual = target_countries.merge(
            annual,
            on="heritage_country",
            how="left",
            validate="one_to_one",
        )

        missing_countries = annual.loc[
            annual["business_freedom_0_100"].isna(),
            "country",
        ].tolist()

        if missing_countries:
            raise ValueError(
                f"Faltan puntuaciones Business Freedom de Heritage "
                f"para {year}: {missing_countries}."
            )

        annual["business_freedom_0_100"] = (
            annual["business_freedom_0_100"]
            .clip(lower=0.0, upper=100.0)
        )

        tables.append(
            annual[
                [
                    "country_id",
                    "country",
                    "heritage_country",
                    "year",
                    "business_freedom_0_100",
                    "source_url",
                ]
            ]
        )

        raw_files.append(str(raw_file))

    result = pd.concat(tables, ignore_index=True)

    expected_pairs = {
        (country["id"], year)
        for country in TARGET_COUNTRIES
        for year in ANALYSIS_YEARS
    }

    observed_pairs = {
        (str(row.country_id), int(row.year))
        for row in result[
            ["country_id", "year"]
        ].itertuples(index=False)
    }

    missing_pairs = sorted(expected_pairs - observed_pairs)

    if missing_pairs:
        raise ValueError(
            "Faltan observaciones de Heritage para los siguientes país-año: "
            f"{missing_pairs}."
        )

    result = result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)

    result.to_parquet(
        HERITAGE_BUSINESS_FREEDOM_FILE,
        index=False,
    )

    save_json(
        {
            "source": "Heritage Foundation - Index of Economic Freedom",
            "indicator": "Business Freedom",
            "indicator_description": (
                "Puntuación 0-100 sobre el entorno regulatorio e "
                "infraestructural para iniciar, operar y cerrar empresas."
            ),
            "years": ANALYSIS_YEARS,
            "downloaded_at": datetime.now().astimezone().isoformat(),
            "download_sources": {
                str(download_year): download_source["url"]
                for download_year, download_source
                in HERITAGE_DOWNLOAD_SOURCES.items()
            },
            "raw_files": raw_files,
            "processed_file": str(HERITAGE_BUSINESS_FREEDOM_FILE),
            "rows": len(result),
        },
        HERITAGE_BUSINESS_FREEDOM_METADATA_FILE,
    )

    return result


def _request_world_bank_credit_data(
    country_code: str,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Descarga todas las observaciones de crédito restringido de un país."""
    url = (
        f"{WORLD_BANK_API_BASE_URL}/country/{country_code}/indicator/"
        f"{WORLD_BANK_CREDIT_CONSTRAINTS_INDICATOR}"
    )

    params = {
        "format": "json",
        "per_page": 1000,
    }

    response = requests.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
        headers={"User-Agent": "indice-crecimiento-sostenido/1.0"},
    )
    response.raise_for_status()

    payload = response.json()

    if not isinstance(payload, list) or len(payload) < 2:
        raise RuntimeError(
            "Respuesta inesperada de la API del Banco Mundial para "
            f"{country_code}: {payload}"
        )

    rows = payload[1] if isinstance(payload[1], list) else []

    return url, params, rows


def download_world_bank_credit_constraints() -> pd.DataFrame:
    """
    Descarga la última ola Enterprise Surveys disponible hasta 2025.

    El indicador es IC.FRM.CRDC.FL.ZS: porcentaje de empresas totalmente
    restringidas en el acceso a crédito. La puntuación del pilar se invierte:

        acceso_credito = max(
            0,
            100 - 1.5 * empresas_totalmente_restringidas,
        )
    """
    ensure_directories()
    WORLD_BANK_RAW_DIR.mkdir(parents=True, exist_ok=True)

    target_countries = _target_country_rows()
    all_raw_payloads: dict[str, Any] = {}
    selected_rows = []

    for country in target_countries.to_dict("records"):
        country_code = country["world_bank_code"]

        url, params, rows = _request_world_bank_credit_data(
            country_code
        )

        all_raw_payloads[country_code] = {
            "request_url": url,
            "request_params": params,
            "response_data": rows,
        }

        observations = []

        for row in rows:
            try:
                year = int(row.get("date"))
            except (TypeError, ValueError):
                continue

            value = row.get("value")

            if value is None or year > ANALYSIS_END_YEAR:
                continue

            try:
                constrained_pct = float(value)
            except (TypeError, ValueError):
                continue

            observations.append(
                {
                    "survey_year": year,
                    "fully_credit_constrained_pct": constrained_pct,
                    "source_url": url,
                }
            )

        if not observations:
            raise ValueError(
                "No hay una observación válida de "
                f"{WORLD_BANK_CREDIT_CONSTRAINTS_INDICATOR} para "
                f"{country['country']} hasta {ANALYSIS_END_YEAR}."
            )

        latest = max(
            observations,
            key=lambda item: item["survey_year"],
        )

        selected_rows.append(
            {
                "country_id": country["country_id"],
                "country": country["country"],
                "world_bank_code": country_code,
                "credit_survey_year": latest["survey_year"],
                "fully_credit_constrained_pct": latest[
                    "fully_credit_constrained_pct"
                ],
                "credit_access_0_100": max(
                    0.0,
                    100.0
                    - (
                        CREDIT_CONSTRAINT_PENALTY_MULTIPLIER
                        * latest["fully_credit_constrained_pct"]
                    ),
                ),
                "years_from_survey_to_2025": (
                    ANALYSIS_END_YEAR
                    - latest["survey_year"]
                ),
                "source_url": latest["source_url"],
            }
        )

    raw_path = (
        WORLD_BANK_RAW_DIR
        / "enterprise_surveys_fully_credit_constrained.json"
    )

    save_json(all_raw_payloads, raw_path)

    result = pd.DataFrame(selected_rows)

    result["fully_credit_constrained_pct"] = (
        to_numeric(result["fully_credit_constrained_pct"])
        .clip(lower=0.0, upper=100.0)
    )

    result["credit_access_0_100"] = (
        to_numeric(result["credit_access_0_100"])
        .clip(lower=0.0, upper=100.0)
    )

    if result["credit_access_0_100"].isna().any():
        missing = result.loc[
            result["credit_access_0_100"].isna(),
            "country",
        ].tolist()

        raise ValueError(
            "No se ha podido calcular acceso al crédito para: "
            f"{missing}."
        )

    result = result.sort_values("country").reset_index(drop=True)

    result.to_parquet(
        WORLD_BANK_CREDIT_CONSTRAINTS_FILE,
        index=False,
    )

    save_json(
        {
            "source": "World Bank - Enterprise Surveys",
            "indicator": WORLD_BANK_CREDIT_CONSTRAINTS_INDICATOR,
            "indicator_name": (
                "Firms that are fully credit constrained (% of firms)"
            ),
            "credit_constraint_penalty_multiplier": (
                CREDIT_CONSTRAINT_PENALTY_MULTIPLIER
            ),
            "score_transformation": (
                "credit_access_0_100 = max(0, 100 - "
                f"{CREDIT_CONSTRAINT_PENALTY_MULTIPLIER} * "
                "fully_credit_constrained_pct)"
            ),
            "selection_rule": (
                "Última observación no nula disponible por país, con año "
                f"menor o igual a {ANALYSIS_END_YEAR}."
            ),
            "downloaded_at": datetime.now().astimezone().isoformat(),
            "raw_file": str(raw_path),
            "processed_file": str(WORLD_BANK_CREDIT_CONSTRAINTS_FILE),
            "country_coverage": result[
                [
                    "country",
                    "credit_survey_year",
                    "fully_credit_constrained_pct",
                    "credit_access_0_100",
                ]
            ].to_dict(orient="records"),
        },
        WORLD_BANK_CREDIT_CONSTRAINTS_METADATA_FILE,
    )

    return result


def download_all_competition_market_data() -> tuple[
    pd.DataFrame,
    pd.DataFrame,
]:
    """Actualiza todas las fuentes externas del pilar."""
    heritage = download_heritage_business_freedom()
    credit = download_world_bank_credit_constraints()

    return heritage, credit


def load_heritage_business_freedom() -> pd.DataFrame:
    """Carga Business Freedom ya procesado."""
    if not HERITAGE_BUSINESS_FREEDOM_FILE.exists():
        raise FileNotFoundError(
            "No existe Business Freedom procesado. Ejecuta primero:\n"
            "python -m src.data.competencia_mercados_datos download"
        )

    return pd.read_parquet(HERITAGE_BUSINESS_FREEDOM_FILE)


def load_world_bank_credit_constraints() -> pd.DataFrame:
    """Carga la última observación Enterprise Surveys por país."""
    if not WORLD_BANK_CREDIT_CONSTRAINTS_FILE.exists():
        raise FileNotFoundError(
            "No existe la tabla de crédito procesada. Ejecuta primero:\n"
            "python -m src.data.competencia_mercados_datos download"
        )

    return pd.read_parquet(WORLD_BANK_CREDIT_CONSTRAINTS_FILE)


def print_credit_summary(credit: pd.DataFrame) -> None:
    """Muestra una auditoría compacta de la variable de crédito."""
    table = Table(
        title="Banco Mundial — acceso empresarial al crédito",
    )

    table.add_column("País", style="bold")
    table.add_column("Año encuesta", justify="right")
    table.add_column("Restricción total", justify="right")
    table.add_column(
        "Acceso a crédito",
        justify="right",
        style="green",
    )

    for _, row in credit.iterrows():
        table.add_row(
            str(row["country"]),
            str(int(row["credit_survey_year"])),
            f"{float(row['fully_credit_constrained_pct']):.2f}",
            f"{float(row['credit_access_0_100']):.2f}",
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Descarga y prepara las fuentes externas del pilar "
            "Competencia de mercados."
        ),
    )

    parser.add_argument(
        "command",
        choices=["download", "show-credit"],
        help=(
            "download actualiza Heritage y Banco Mundial; "
            "show-credit muestra la auditoría de acceso a crédito."
        ),
    )

    args = parser.parse_args()

    if args.command == "download":
        heritage, credit = download_all_competition_market_data()

        console.print(
            "[green]Business Freedom procesado:[/green] "
            f"{HERITAGE_BUSINESS_FREEDOM_FILE}"
        )

        console.print(
            "[green]Acceso a crédito procesado:[/green] "
            f"{WORLD_BANK_CREDIT_CONSTRAINTS_FILE}"
        )

        console.print(
            f"[cyan]Filas Heritage:[/cyan] {len(heritage)}"
        )

        print_credit_summary(credit)

    elif args.command == "show-credit":
        print_credit_summary(
            load_world_bank_credit_constraints()
        )


if __name__ == "__main__":
    main()