"""
Módulo para descargar y consultar indicadores del Banco Mundial.

Primera variable implementada:
- SP.POP.TOTL: población total anual.

La estructura está preparada para añadir otros indicadores del
Banco Mundial en futuros pilares.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import Any

import pandas as pd
import requests
from rich.console import Console
from rich.table import Table

from src.config import (
    ANALYSIS_END_YEAR,
    ANALYSIS_START_YEAR,
    REQUEST_TIMEOUT_SECONDS,
    TARGET_COUNTRIES,
    WORLD_BANK_API_BASE_URL,
    WORLD_BANK_POPULATION_FILE,
    WORLD_BANK_POPULATION_INDICATOR,
    WORLD_BANK_POPULATION_METADATA_FILE,
    WORLD_BANK_RAW_DIR,
)
from src.utils import ensure_directories, save_json


console = Console()


def _get_world_bank_country_codes() -> list[str]:
    """Devuelve los códigos Banco Mundial de los países del proyecto."""
    return [
        country["world_bank_code"]
        for country in TARGET_COUNTRIES
    ]


def _get_country_mapping() -> dict[str, dict[str, str]]:
    """Crea un diccionario para identificar cada país por su código."""
    return {
        country["world_bank_code"]: country
        for country in TARGET_COUNTRIES
    }


def _request_population_data() -> tuple[
    str,
    dict[str, str],
    dict[str, Any],
    list[dict[str, Any]],
]:
    """
    Descarga población total para todos los países y años configurados.
    """
    country_codes = _get_world_bank_country_codes()

    url = (
        f"{WORLD_BANK_API_BASE_URL}/country/"
        f"{';'.join(country_codes)}/indicator/"
        f"{WORLD_BANK_POPULATION_INDICATOR}"
    )

    params = {
        "format": "json",
        "date": f"{ANALYSIS_START_YEAR}:{ANALYSIS_END_YEAR}",
        "per_page": "1000",
    }

    response = requests.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )

    if response.status_code != 200:
        raise RuntimeError(
            "Error al descargar población del Banco Mundial.\n"
            f"Status code: {response.status_code}\n"
            f"URL: {response.url}\n"
            f"Respuesta: {response.text[:500]}"
        )

    payload = response.json()

    if not isinstance(payload, list) or len(payload) < 2:
        raise RuntimeError(
            "Respuesta inesperada de la API del Banco Mundial.\n"
            f"Respuesta: {payload}"
        )

    api_metadata = payload[0] if isinstance(payload[0], dict) else {}
    rows = payload[1] if isinstance(payload[1], list) else []

    return url, params, api_metadata, rows

def add_population_trend_estimates(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """
    Estima la población de 2025 cuando el Banco Mundial no la publica.

    Método:
    - Usa los cuatro años previos disponibles: 2021, 2022, 2023 y 2024.
    - Ajusta una tendencia lineal por país.
    - Extrapola el valor para 2025.

    No modifica population_total: conserva el dato oficial original.
    """
    result = dataframe.copy()

    result["population_observed"] = result["population_total"]

    result["population_estimated"] = pd.Series(
        pd.NA,
        index=result.index,
        dtype="Int64",
    )

    result["population_used"] = result["population_total"].astype("Int64")

    result["population_status"] = result["population_available"].map(
        {
            True: "observed",
            False: "missing",
        }
    ).astype("string")

    result["estimation_method"] = pd.Series(
        pd.NA,
        index=result.index,
        dtype="string",
    )

    for country_code, country_rows in result.groupby(
        "world_bank_code",
        sort=False,
    ):
        target_mask = (
            (result["world_bank_code"] == country_code)
            & (result["year"] == ANALYSIS_END_YEAR)
            & result["population_total"].isna()
        )

        # Si 2025 ya estuviera disponible oficialmente, no hacemos estimación.
        if not target_mask.any():
            continue

        history = country_rows[
            (country_rows["year"] >= ANALYSIS_START_YEAR)
            & (country_rows["year"] < ANALYSIS_END_YEAR)
            & country_rows["population_total"].notna()
        ].sort_values("year")

        # Necesitamos al menos dos años para calcular una tendencia.
        if len(history) < 2:
            continue

        years = [float(value) for value in history["year"].tolist()]
        populations = [
            float(value)
            for value in history["population_total"].tolist()
        ]

        mean_year = sum(years) / len(years)
        mean_population = sum(populations) / len(populations)

        denominator = sum(
            (year - mean_year) ** 2
            for year in years
        )

        if denominator == 0:
            continue

        slope = sum(
            (year - mean_year) * (population - mean_population)
            for year, population in zip(years, populations)
        ) / denominator

        intercept = mean_population - (slope * mean_year)

        estimated_population = int(
            round(intercept + (slope * ANALYSIS_END_YEAR))
        )

        # Protección básica ante una estimación imposible.
        if estimated_population <= 0:
            continue

        result.loc[
            target_mask,
            "population_estimated",
        ] = estimated_population

        result.loc[
            target_mask,
            "population_used",
        ] = estimated_population

        result.loc[
            target_mask,
            "population_status",
        ] = "estimated"

        result.loc[
            target_mask,
            "estimation_method",
        ] = (
            f"linear_trend_{ANALYSIS_START_YEAR}_"
            f"{ANALYSIS_END_YEAR - 1}"
        )

    return result


def download_population() -> pd.DataFrame:
    """
    Descarga población, guarda la respuesta raw y crea la tabla procesada.

    La tabla procesada tendrá una fila por país-año.
    Si un año no está disponible, quedará marcado como población faltante.
    """
    ensure_directories()

    url, params, api_metadata, rows = _request_population_data()

    raw_path = (
        WORLD_BANK_RAW_DIR
        / f"population_{ANALYSIS_START_YEAR}_{ANALYSIS_END_YEAR}.json"
    )

    save_json(
        {
            "request_url": url,
            "request_params": params,
            "response_metadata": api_metadata,
            "response_data": rows,
        },
        raw_path,
    )

    country_mapping = _get_country_mapping()

    expected_rows = []

    for country in TARGET_COUNTRIES:
        for year in range(ANALYSIS_START_YEAR, ANALYSIS_END_YEAR + 1):
            expected_rows.append(
                {
                    "country_id": country["id"],
                    "country": country["display_name"],
                    "world_bank_code": country["world_bank_code"],
                    "year": year,
                }
            )

    expected_df = pd.DataFrame(expected_rows)

    downloaded_rows = []

    for row in rows:
        country_code = str(row.get("countryiso3code", "")).strip()

        if country_code not in country_mapping:
            continue

        try:
            year = int(row.get("date"))
        except (TypeError, ValueError):
            continue

        downloaded_rows.append(
            {
                "world_bank_code": country_code,
                "year": year,
                "population_total": row.get("value"),
            }
        )

    downloaded_df = pd.DataFrame(downloaded_rows)

    result = expected_df.merge(
        downloaded_df,
        on=["world_bank_code", "year"],
        how="left",
    )

    result["population_total"] = pd.to_numeric(
        result["population_total"],
        errors="coerce",
    ).round().astype("Int64")

    result["population_available"] = result[
        "population_total"
    ].notna()

    result = add_population_trend_estimates(result)

    result["indicator"] = WORLD_BANK_POPULATION_INDICATOR
    result["source"] = "World Bank - World Development Indicators"

    result = result.sort_values(
        by=["country", "year"]
    ).reset_index(drop=True)

    result.to_parquet(
        WORLD_BANK_POPULATION_FILE,
        index=False,
        )
    
    estimated = result[
        result["population_status"] == "estimated"
    ][
        [
            "country",
            "world_bank_code",
            "year",
            "population_estimated",
            "estimation_method",
        ]
    ].to_dict(orient="records")

    unresolved = result[
        result["population_status"] == "missing"
    ][
        [
            "country",
            "world_bank_code",
            "year",
        ]
    ].to_dict(orient="records")

    metadata = {
        "source": "World Bank - World Development Indicators",
        "indicator": WORLD_BANK_POPULATION_INDICATOR,
        "indicator_name": "Population, total",
        "start_year": ANALYSIS_START_YEAR,
        "end_year": ANALYSIS_END_YEAR,
        "downloaded_at": datetime.now().astimezone().isoformat(),
        "raw_file": str(raw_path),
        "processed_file": str(WORLD_BANK_POPULATION_FILE),
        "expected_rows": len(result),
        "observed_rows": int(
            (result["population_status"] == "observed").sum()
        ),
        "estimated_rows": int(
            (result["population_status"] == "estimated").sum()
        ),
        "missing_rows_without_estimate": int(
            (result["population_status"] == "missing").sum()
        ),
        "estimation_method": (
            f"Linear extrapolation using annual population data from "
            f"{ANALYSIS_START_YEAR} to {ANALYSIS_END_YEAR - 1}"
        ),
        "estimated_country_years": estimated,
        "missing_country_years_without_estimate": unresolved,
    }

    save_json(metadata, WORLD_BANK_POPULATION_METADATA_FILE)

    console.print(
        f"[green]Datos de población guardados en:[/green] "
        f"{WORLD_BANK_POPULATION_FILE}"
    )

    console.print(
        f"[green]Metadatos guardados en:[/green] "
        f"{WORLD_BANK_POPULATION_METADATA_FILE}"
    )

    if estimated:
        console.print(
            "\n[yellow]Poblaciones estimadas mediante tendencia lineal:[/yellow]"
        )

        for item in estimated:
            console.print(
                f" - {item['country']} ({item['year']}): "
                f"{item['population_estimated']:,}"
            )

    if unresolved:
        console.print(
            "\n[red]Años sin población observada ni estimada:[/red]"
        )

        for item in unresolved:
            console.print(
                f" - {item['country']} ({item['year']})"
            )

    return result

def load_population_data() -> pd.DataFrame:
    """Carga la tabla procesada de población."""
    if not WORLD_BANK_POPULATION_FILE.exists():
        raise FileNotFoundError(
            "No existe la tabla de población procesada. Ejecuta primero:\n"
            "python -m src.data.world_bank download"
        )

    return pd.read_parquet(WORLD_BANK_POPULATION_FILE)


def _filter_country(
    dataframe: pd.DataFrame,
    country: str,
) -> pd.DataFrame:
    """Permite buscar por nombre visible, id interno o código Banco Mundial."""
    value = country.strip().casefold()

    return dataframe[
        (
            dataframe["country"].astype(str).str.casefold() == value
        )
        | (
            dataframe["country_id"].astype(str).str.casefold() == value
        )
        | (
            dataframe["world_bank_code"].astype(str).str.casefold() == value
        )
    ].copy()


def get_population(
    country: str,
    year: int,
) -> int | None:
    """
    Devuelve la población de un país en un año.

    Ejemplos:
    get_population("Colombia", 2024)
    get_population("COL", 2024)
    get_population("colombia", 2024)
    """
    dataframe = load_population_data()

    row = _filter_country(
        dataframe,
        country,
    )

    row = row[row["year"] == year]

    if row.empty:
        return None

    column = (
        "population_used"
        if "population_used" in row.columns
        else "population_total"
    )

    value = row.iloc[0][column]

    if pd.isna(value):
        return None

    return int(value)


def get_population_series(
    country: str,
) -> pd.DataFrame:
    """Devuelve la población anual disponible para un país."""
    dataframe = load_population_data()

    result = _filter_country(
        dataframe,
        country,
    )

    columns = [
        "country",
        "world_bank_code",
        "year",
        "population_observed",
        "population_estimated",
        "population_used",
        "population_status",
        "estimation_method",
    ]

    available_columns = [
        column
        for column in columns
        if column in result.columns
    ]

    return result[
        available_columns
    ].sort_values("year").reset_index(drop=True)

def show_coverage() -> None:
    """Muestra qué años de población están disponibles por país."""
    dataframe = load_population_data()

    summary = (
        dataframe.groupby("country")
        .agg(
            years_expected=("year", "count"),
            years_available=("population_available", "sum"),
            population_min=("population_total", "min"),
            population_max=("population_total", "max"),
        )
        .reset_index()
        .sort_values("country")
    )

    table = Table(title="Cobertura de población")

    table.add_column("País", style="bold")
    table.add_column("Años esperados", justify="right")
    table.add_column("Años disponibles", justify="right")
    table.add_column("Población mínima", justify="right")
    table.add_column("Población máxima", justify="right")

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            str(row["years_expected"]),
            str(row["years_available"]),
            f"{int(row['population_min']):,}"
            if pd.notna(row["population_min"])
            else "-",
            f"{int(row['population_max']):,}"
            if pd.notna(row["population_max"])
            else "-",
        )

    console.print(table)


def show_country_population(country: str) -> None:
    """Muestra la serie de población para un país."""
    series = get_population_series(country)

    if series.empty:
        raise ValueError(
            f"No se ha encontrado el país '{country}'."
        )

    console.print(series.to_string(index=False))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Herramientas de población del Banco Mundial."
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    subparsers.add_parser(
        "download",
        help="Descarga y procesa población para todos los países.",
    )

    subparsers.add_parser(
        "coverage",
        help="Muestra los años disponibles por país.",
    )

    show_parser = subparsers.add_parser(
        "show",
        help="Muestra la serie de población de un país.",
    )

    show_parser.add_argument(
        "--country",
        required=True,
    )

    args = parser.parse_args()

    if args.command == "download":
        download_population()

    elif args.command == "coverage":
        show_coverage()

    elif args.command == "show":
        show_country_population(args.country)


if __name__ == "__main__":
    main()