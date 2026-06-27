"""Datos de independencia del banco central para el pilar 6."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from rich.console import Console
from rich.table import Table

from src.config import (
    ANALYSIS_YEARS,
    CBI_METADATA_FILE,
    CBI_PROCESSED_FILE,
    CBI_RAW_DIR,
    REQUEST_TIMEOUT_SECONDS,
    TARGET_COUNTRIES,
)
from src.utils import ensure_directories, save_json


console = Console()

CBI_SOURCE_NAME = "Garriga (2025) - Central Bank Independence Dataset"
CBI_SOURCE_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1dAx-SRMLWLIlpOpitk6H5pZW3J9_ysmh/export?format=xlsx"
)
CBI_RAW_FILE = CBI_RAW_DIR / "CBI_web_last_version.xlsx"
CBI_LAST_OBSERVED_YEAR = 2023
CBI_DIMENSIONS = ("cuk_ceo", "cuk_obj", "cuk_pol", "cuk_limlen")

# La fuente usa ccodewb (código numérico del Banco Mundial).
CBI_WORLD_BANK_NUMERIC_CODES = {
    "vietnam": 704,
    "myanmar": 104,
    "indonesia": 360,
    "china": 156,
    "malaysia": 458,
    "united_states": 840,
    "spain": 724,
    "colombia": 170,
    "argentina": 32,
    "nigeria": 566,
    "south_africa": 710,
}

REQUIRED_SOURCE_COLUMNS = ["year", "cname", "ccodewb", *CBI_DIMENSIONS]

REQUIRED_PROCESSED_COLUMNS = [
    "country_id",
    "country",
    "year",
    "cbi_source_year",
    "cbi_data_age_years",
    "cbi_carried_forward",
    *CBI_DIMENSIONS,
]


def numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def target_table() -> pd.DataFrame:
    rows = []

    for country in TARGET_COUNTRIES:
        country_id = country["id"]
        code = CBI_WORLD_BANK_NUMERIC_CODES.get(country_id)

        if code is None:
            raise KeyError(
                "Falta el código CBI para "
                f"'{country_id}' en CBI_WORLD_BANK_NUMERIC_CODES."
            )

        rows.append(
            {
                "country_id": country_id,
                "country": country["display_name"],
                "cbi_world_bank_code": code,
            }
        )

    return pd.DataFrame(rows)


def download_file() -> None:
    response = requests.get(
        CBI_SOURCE_URL,
        timeout=REQUEST_TIMEOUT_SECONDS,
        headers={"User-Agent": "indice-crecimiento-sostenido/1.0"},
    )
    response.raise_for_status()

    if not response.content:
        raise RuntimeError("La descarga de CBI está vacía.")

    temporary = CBI_RAW_FILE.with_suffix(".xlsx.tmp")
    temporary.write_bytes(response.content)
    temporary.replace(CBI_RAW_FILE)


def read_source() -> pd.DataFrame:
    dataframe = pd.read_excel(CBI_RAW_FILE)

    missing = [
        column
        for column in REQUIRED_SOURCE_COLUMNS
        if column not in dataframe.columns
    ]

    if missing:
        raise ValueError(
            "El Excel de CBI no contiene estas columnas: "
            f"{missing}."
        )

    result = dataframe[REQUIRED_SOURCE_COLUMNS].copy()

    result["year"] = numeric(result["year"]).astype("Int64")
    result["ccodewb"] = numeric(result["ccodewb"]).astype("Int64")
    result["cname"] = result["cname"].fillna("").astype(str).str.strip()

    for column in CBI_DIMENSIONS:
        result[column] = numeric(result[column])

    result = result.dropna(subset=["year", "ccodewb"])

    duplicates = result.duplicated(["ccodewb", "year"], keep=False)

    if duplicates.any():
        raise ValueError(
            "Hay observaciones CBI duplicadas: "
            f"{result.loc[duplicates, ['ccodewb', 'year', 'cname']].to_dict('records')}"
        )

    return result.sort_values(["ccodewb", "year"]).reset_index(drop=True)


def validate_observed_rows(dataframe: pd.DataFrame) -> None:
    expected = {
        (country["id"], year)
        for country in TARGET_COUNTRIES
        for year in ANALYSIS_YEARS
        if year <= CBI_LAST_OBSERVED_YEAR
    }

    actual = {
        (row.country_id, int(row.year))
        for row in dataframe[
            ["country_id", "year"]
        ].itertuples(index=False)
    }

    missing = sorted(expected - actual)

    if missing:
        raise ValueError(
            "Faltan observaciones CBI para los siguientes país-año: "
            f"{missing}."
        )

    for column in CBI_DIMENSIONS:
        missing_values = dataframe.loc[
            dataframe[column].isna(),
            ["country", "year"],
        ]

        if not missing_values.empty:
            raise ValueError(
                f"Faltan valores en {column}: "
                f"{missing_values.to_dict('records')}"
            )

        outside_range = dataframe.loc[
            ~dataframe[column].between(0.0, 1.0, inclusive="both"),
            ["country", "year", column],
        ]

        if not outside_range.empty:
            raise ValueError(
                f"{column} contiene valores fuera del intervalo 0-1: "
                f"{outside_range.to_dict('records')}"
            )


def build_period_table(source: pd.DataFrame) -> pd.DataFrame:
    targets = target_table()

    observed = targets.merge(
        source,
        left_on="cbi_world_bank_code",
        right_on="ccodewb",
        how="left",
        validate="one_to_many",
    )

    observed = observed.loc[
        observed["year"].isin(ANALYSIS_YEARS)
        & observed["year"].le(CBI_LAST_OBSERVED_YEAR)
    ].copy()

    validate_observed_rows(observed)

    rows = []

    for target in targets.to_dict("records"):
        country_rows = observed.loc[
            observed["country_id"].eq(target["country_id"])
        ]

        for year in ANALYSIS_YEARS:
            source_year = min(year, CBI_LAST_OBSERVED_YEAR)

            observation = country_rows.loc[
                country_rows["year"].eq(source_year)
            ]

            if len(observation) != 1:
                raise ValueError(
                    "No se ha encontrado una observación CBI única para "
                    f"{target['country']} en {source_year}."
                )

            row = observation.iloc[0]

            rows.append(
                {
                    "country_id": target["country_id"],
                    "country": target["country"],
                    "year": year,
                    "cbi_source_year": source_year,
                    "cbi_data_age_years": year - source_year,
                    "cbi_carried_forward": year > CBI_LAST_OBSERVED_YEAR,
                    **{
                        column: float(row[column])
                        for column in CBI_DIMENSIONS
                    },
                }
            )

    result = pd.DataFrame(rows).sort_values(["country", "year"])

    expected_rows = len(TARGET_COUNTRIES) * len(ANALYSIS_YEARS)

    if len(result) != expected_rows:
        raise ValueError(
            "La tabla CBI procesada está incompleta: "
            f"{len(result)} filas, esperadas {expected_rows}."
        )

    return result.reset_index(drop=True)


def download_central_bank_independence() -> pd.DataFrame:
    ensure_directories()
    CBI_RAW_DIR.mkdir(parents=True, exist_ok=True)

    download_file()

    result = build_period_table(read_source())
    result.to_parquet(CBI_PROCESSED_FILE, index=False)

    save_json(
        {
            "source": CBI_SOURCE_NAME,
            "source_url": CBI_SOURCE_URL,
            "raw_file": str(CBI_RAW_FILE),
            "processed_file": str(CBI_PROCESSED_FILE),
            "dimensions": {
                "cuk_ceo": "Independencia personal de la dirección.",
                "cuk_obj": "Autonomía en los objetivos.",
                "cuk_pol": "Autonomía para formular política monetaria.",
                "cuk_limlen": (
                    "Límites al crédito o financiación del gobierno."
                ),
            },
            "source_coverage": "1970-2023",
            "period_rule": (
                "2021-2023 proceden directamente de Garriga; 2024 y "
                "2025 replican el valor legal observado en 2023."
            ),
            "last_observed_year": CBI_LAST_OBSERVED_YEAR,
            "downloaded_at": datetime.now().astimezone().isoformat(),
            "rows": len(result),
        },
        CBI_METADATA_FILE,
    )

    return result


def load_central_bank_independence() -> pd.DataFrame:
    if not CBI_PROCESSED_FILE.exists():
        raise FileNotFoundError(
            "No existe la tabla CBI. Ejecuta primero:\n"
            "python -m src.data.control_poder_elites_datos download"
        )

    return pd.read_parquet(CBI_PROCESSED_FILE)


def print_audit(dataframe: pd.DataFrame) -> None:
    table = Table(
        title="Independencia del banco central — auditoría"
    )

    for name, justify in [
        ("País", "left"),
        ("Año", "right"),
        ("Año fuente", "right"),
        ("Arrastre", "center"),
        ("CEO", "right"),
        ("Objetivos", "right"),
        ("Política", "right"),
        ("Crédito gob.", "right"),
    ]:
        table.add_column(name, justify=justify)

    for _, row in dataframe.sort_values(
        ["country", "year"]
    ).iterrows():
        table.add_row(
            str(row["country"]),
            str(int(row["year"])),
            str(int(row["cbi_source_year"])),
            "Sí" if bool(row["cbi_carried_forward"]) else "No",
            f"{row['cuk_ceo']:.3f}",
            f"{row['cuk_obj']:.3f}",
            f"{row['cuk_pol']:.3f}",
            f"{row['cuk_limlen']:.3f}",
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Prepara los datos CBI del pilar Control sobre el poder."
        )
    )

    parser.add_argument(
        "command",
        choices=["download", "show"],
    )

    command = parser.parse_args().command

    if command == "download":
        dataframe = download_central_bank_independence()
        console.print(
            f"[green]CBI procesado:[/green] {CBI_PROCESSED_FILE}"
        )
    else:
        dataframe = load_central_bank_independence()

    print_audit(dataframe)


if __name__ == "__main__":
    main()