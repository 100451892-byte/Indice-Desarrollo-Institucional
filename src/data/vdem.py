"""
Módulo para leer, preparar y consultar datos de V-Dem.

Flujo:
1. Lee el CSV original desde data/raw/vdem/.
2. Selecciona todas las variables registradas en vdem_variables.py.
3. Guarda una tabla reducida en data/processed/.
4. Permite que los pilares pidan valores por país, año y variable.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import (
    VDEM_METADATA_FILE,
    VDEM_PROCESSED_FILE,
    VDEM_RAW_DIR,
)
from src.data.vdem_variables import (
    VDEM_VARIABLES,
    get_registered_columns,
    get_variable_info,
    resolve_vdem_variable,
)
from src.utils import ensure_directories, save_json


console = Console()

IDENTIFIER_COLUMNS = [
    "country_name",
    "country_text_id",
    "year",
]


def find_vdem_csv() -> Path:
    """
    Busca el CSV original de V-Dem dentro de data/raw/vdem/.

    Si hay varios, selecciona el más grande para evitar archivos auxiliares.
    """
    csv_files = list(VDEM_RAW_DIR.rglob("*.csv"))
    csv_files.extend(VDEM_RAW_DIR.rglob("*.csv.gz"))

    if not csv_files:
        raise FileNotFoundError(
            "No se ha encontrado ningún CSV de V-Dem en "
            f"'{VDEM_RAW_DIR}'. Comprueba que el dataset está descomprimido."
        )

    return max(csv_files, key=lambda path: path.stat().st_size)


def get_vdem_columns(csv_path: Path) -> List[str]:
    """Lee únicamente la cabecera del CSV."""
    header = pd.read_csv(csv_path, nrows=0)
    return header.columns.tolist()


def list_registered_variables() -> None:
    """Muestra todas las variables V-Dem registradas actualmente."""
    table = Table(title="Variables V-Dem registradas")

    table.add_column("Clave interna", style="bold cyan")
    table.add_column("Columna V-Dem", style="bold")
    table.add_column("Descripción")
    table.add_column("Pilares")

    for key, info in VDEM_VARIABLES.items():
        table.add_row(
            key,
            info["column"],
            info["description"],
            ", ".join(info["used_by"]),
        )

    console.print(table)


def inspect_vdem() -> None:
    """
    Comprueba el CSV real y verifica que las variables registradas existen.
    """
    csv_path = find_vdem_csv()
    columns = get_vdem_columns(csv_path)

    console.print(f"\n[bold green]Archivo encontrado:[/bold green] {csv_path}")
    console.print(f"[bold]Número de columnas:[/bold] {len(columns)}\n")

    table = Table(title="Comprobación de columnas V-Dem")
    table.add_column("Clave interna", style="bold cyan")
    table.add_column("Columna V-Dem", style="bold")
    table.add_column("¿Existe?", justify="center")

    for column in IDENTIFIER_COLUMNS:
        exists = column in columns

        table.add_row(
            "Identificador",
            column,
            "[green]Sí[/green]" if exists else "[red]No[/red]",
        )

    for key, info in VDEM_VARIABLES.items():
        column = info["column"]
        exists = column in columns

        table.add_row(
            key,
            column,
            "[green]Sí[/green]" if exists else "[red]No[/red]",
        )

    console.print(table)


def prepare_vdem(variables: Optional[List[str]] = None) -> pd.DataFrame:
    """
    Crea o actualiza la tabla procesada de V-Dem.

    Si no se especifican variables, usa todas las registradas en
    src/data/vdem_variables.py.
    """
    ensure_directories()

    csv_path = find_vdem_csv()
    available_columns = get_vdem_columns(csv_path)

    if variables:
        selected_variables = list(
            dict.fromkeys(
                resolve_vdem_variable(variable)
                for variable in variables
            )
        )
    else:
        selected_variables = get_registered_columns()

    requested_columns = list(
        dict.fromkeys(IDENTIFIER_COLUMNS + selected_variables)
    )

    missing_columns = [
        column
        for column in requested_columns
        if column not in available_columns
    ]

    if missing_columns:
        raise ValueError(
            "Estas columnas no existen en el CSV original de V-Dem: "
            f"{missing_columns}"
        )

    console.print(
        "\n[bold cyan]Leyendo variables seleccionadas de V-Dem...[/bold cyan]"
    )

    dataframe = pd.read_csv(
        csv_path,
        usecols=requested_columns,
        low_memory=False,
    )

    dataframe["year"] = pd.to_numeric(
        dataframe["year"],
        errors="coerce",
    ).astype("Int64")

    for variable in selected_variables:
        dataframe[variable] = pd.to_numeric(
            dataframe[variable],
            errors="coerce",
        )

    dataframe = dataframe.dropna(
        subset=["country_name", "country_text_id", "year"]
    )

    dataframe = dataframe.sort_values(
        by=["country_name", "year"]
    ).reset_index(drop=True)

    dataframe.to_parquet(VDEM_PROCESSED_FILE, index=False)

    variables_metadata = []

    for variable in selected_variables:
        info = get_variable_info(variable)

        variables_metadata.append(
            {
                "key": info["key"],
                "column": info["column"],
                "description": info["description"],
                "used_by": info["used_by"],
            }
        )

    metadata = {
        "source": "V-Dem",
        "raw_file": str(csv_path),
        "processed_file": str(VDEM_PROCESSED_FILE),
        "variables_included": variables_metadata,
        "identifier_columns": IDENTIFIER_COLUMNS,
        "rows": len(dataframe),
        "years_min": int(dataframe["year"].min()),
        "years_max": int(dataframe["year"].max()),
    }

    save_json(metadata, VDEM_METADATA_FILE)

    console.print(
        f"[green]Archivo procesado guardado en:[/green] "
        f"{VDEM_PROCESSED_FILE}"
    )

    console.print(
        f"[green]Metadatos guardados en:[/green] "
        f"{VDEM_METADATA_FILE}"
    )

    return dataframe


def load_processed_vdem() -> pd.DataFrame:
    """Carga la tabla procesada de V-Dem."""
    if not VDEM_PROCESSED_FILE.exists():
        raise FileNotFoundError(
            "No existe el archivo procesado de V-Dem. Ejecuta primero:\n"
            "python -m src.data.vdem prepare"
        )

    return pd.read_parquet(VDEM_PROCESSED_FILE)


def _filter_country(dataframe: pd.DataFrame, country: str) -> pd.DataFrame:
    """Filtra por nombre de país o código de tres letras."""
    country_normalized = country.strip().casefold()

    country_name_match = (
        dataframe["country_name"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
        == country_normalized
    )

    country_code_match = (
        dataframe["country_text_id"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
        == country_normalized
    )

    return dataframe[country_name_match | country_code_match].copy()


def get_vdem_value(
    country: str,
    year: int,
    variable: str,
) -> Optional[float]:
    """
    Devuelve una variable V-Dem para un país y año.

    Acepta nombres claros:
        get_vdem_value("Colombia", 2025, "state_authority_territory")

    O códigos originales:
        get_vdem_value("COL", 2025, "v2svstterr")
    """
    dataframe = load_processed_vdem()
    column = resolve_vdem_variable(variable)

    if column not in dataframe.columns:
        raise ValueError(
            f"La variable '{column}' no está en el archivo procesado. "
            "Añádela al catálogo y ejecuta prepare otra vez."
        )

    country_rows = _filter_country(dataframe, country)
    row = country_rows[country_rows["year"] == year]

    if row.empty:
        return None

    value = row.iloc[0][column]

    if pd.isna(value):
        return None

    return float(value)


def get_vdem_series(
    country: str,
    variable: str,
    start_year: Optional[int] = None,
    end_year: Optional[int] = None,
) -> pd.DataFrame:
    """
    Devuelve la serie temporal de una variable para un país.

    Útil cuando un pilar necesite estudiar tendencias.
    """
    dataframe = load_processed_vdem()
    column = resolve_vdem_variable(variable)

    if column not in dataframe.columns:
        raise ValueError(
            f"La variable '{column}' no está en el archivo procesado."
        )

    result = _filter_country(dataframe, country)[
        ["country_name", "country_text_id", "year", column]
    ].copy()

    if start_year is not None:
        result = result[result["year"] >= start_year]

    if end_year is not None:
        result = result[result["year"] <= end_year]

    return result.sort_values("year").reset_index(drop=True)


def get_available_years(country: str) -> List[int]:
    """Devuelve los años disponibles para un país."""
    dataframe = load_processed_vdem()
    country_rows = _filter_country(dataframe, country)

    return sorted(
        country_rows["year"]
        .dropna()
        .astype(int)
        .unique()
        .tolist()
    )


def main() -> None:
    """Permite ejecutar funciones de V-Dem desde PowerShell."""
    parser = argparse.ArgumentParser(
        description="Herramientas para preparar datos de V-Dem."
    )

    parser.add_argument(
        "command",
        choices=["list", "inspect", "prepare"],
        help=(
            "list muestra variables registradas; "
            "inspect revisa el CSV; "
            "prepare crea el archivo procesado."
        ),
    )

    parser.add_argument(
        "--variables",
        nargs="+",
        help=(
            "Variables concretas que se quieren procesar. "
            "Acepta claves internas o códigos originales de V-Dem."
        ),
    )

    args = parser.parse_args()

    if args.command == "list":
        list_registered_variables()

    elif args.command == "inspect":
        inspect_vdem()

    elif args.command == "prepare":
        prepare_vdem(args.variables)


if __name__ == "__main__":
    main()