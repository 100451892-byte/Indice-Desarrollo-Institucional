"""
Pilar 4: Incentivos económicos.

Fórmula A:
    P = sqrt(Pm * Pw)
    F = sqrt(Fm * Fw)
    M = sqrt(Mm * Mw)
    L = 0.75 * F + 0.25 * M
    I = sqrt(P * L)

Todas las variables y componentes se expresan en escala 0-100.

Conversión de las variables V-Dem:
    Pm = 20 * v2clprptym_osp
    Pw = 20 * v2clprptyw_osp
    Fm = 25 * v2clslavem_osp
    Fw = 25 * v2clslavef_osp
    Mm = 25 * v2cldmovem_osp
    Mw = 25 * v2cldmovew_osp

Puntuación final del periodo:
    I_2021_2025 = 0.05*I_2021 + 0.10*I_2022 + 0.15*I_2023
                + 0.25*I_2024 + 0.45*I_2025
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import ANALYSIS_YEARS, OUTPUT_DIR, TARGET_COUNTRIES
from src.data.vdem import load_processed_vdem
from src.utils import ensure_directories


console = Console()

FORCED_LABOR_WEIGHT = 0.75
DOMESTIC_MOVEMENT_WEIGHT = 0.25

YEAR_WEIGHTS = {
    2021: 0.05,
    2022: 0.10,
    2023: 0.15,
    2024: 0.25,
    2025: 0.45,
}

RAW_VARIABLES = {
    "Pm_propiedad_hombres_0_100": {
        "column": "v2clprptym_osp",
        "maximum": 5.0,
    },
    "Pw_propiedad_mujeres_0_100": {
        "column": "v2clprptyw_osp",
        "maximum": 5.0,
    },
    "Fm_libertad_trabajo_forzoso_hombres_0_100": {
        "column": "v2clslavem_osp",
        "maximum": 4.0,
    },
    "Fw_libertad_trabajo_forzoso_mujeres_0_100": {
        "column": "v2clslavef_osp",
        "maximum": 4.0,
    },
    "Mm_movilidad_interna_hombres_0_100": {
        "column": "v2cldmovem_osp",
        "maximum": 4.0,
    },
    "Mw_movilidad_interna_mujeres_0_100": {
        "column": "v2cldmovew_osp",
        "maximum": 4.0,
    },
}

REQUIRED_COLUMNS = [
    "country_name",
    "country_text_id",
    "year",
    *(item["column"] for item in RAW_VARIABLES.values()),
]


def to_numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def convert_scale_to_100(
    values: pd.Series,
    maximum: float,
) -> pd.Series:
    if maximum <= 0:
        raise ValueError("El máximo de la escala debe ser mayor que cero.")

    return (100.0 * to_numeric(values) / maximum).clip(0.0, 100.0)


def geometric_mean_two(
    left: pd.Series,
    right: pd.Series,
) -> pd.Series:
    left_numeric = to_numeric(left).clip(0.0, 100.0)
    right_numeric = to_numeric(right).clip(0.0, 100.0)

    return (left_numeric * right_numeric).clip(lower=0.0).pow(0.5)


def validate_year_weights() -> None:
    years = set(ANALYSIS_YEARS)
    weight_years = set(YEAR_WEIGHTS)

    if weight_years != years:
        raise ValueError(
            "Los años de YEAR_WEIGHTS deben coincidir con ANALYSIS_YEARS. "
            f"ANALYSIS_YEARS={ANALYSIS_YEARS}; "
            f"YEAR_WEIGHTS={sorted(YEAR_WEIGHTS)}"
        )

    total_weight = sum(YEAR_WEIGHTS.values())

    if abs(total_weight - 1.0) > 1e-9:
        raise ValueError(
            "La suma de YEAR_WEIGHTS debe ser 1.0. "
            f"Valor actual: {total_weight}."
        )


def validate_processed_vdem(dataframe: pd.DataFrame) -> None:
    missing = [
        column
        for column in REQUIRED_COLUMNS
        if column not in dataframe.columns
    ]

    if missing:
        raise ValueError(
            "Faltan variables V-Dem necesarias para el pilar de "
            f"incentivos económicos: {missing}.\n"
            "Actualiza src/data/vdem_variables.py y ejecuta:\n"
            "python -m src.data.vdem prepare"
        )


def select_target_countries(dataframe: pd.DataFrame) -> pd.DataFrame:
    country_names = {
        config["vdem_code"].strip().upper(): config["display_name"]
        for config in TARGET_COUNTRIES
    }

    result = dataframe.copy()

    result["country_text_id"] = (
        result["country_text_id"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    result["year"] = to_numeric(result["year"]).astype("Int64")

    result = result.loc[
        result["country_text_id"].isin(country_names)
        & result["year"].isin(ANALYSIS_YEARS),
        REQUIRED_COLUMNS,
    ].copy()

    result["country"] = result["country_text_id"].map(country_names)

    duplicate_mask = result.duplicated(
        subset=["country_text_id", "year"],
        keep=False,
    )

    if duplicate_mask.any():
        duplicates = result.loc[
            duplicate_mask,
            ["country_text_id", "year"],
        ].to_dict("records")

        raise ValueError(
            "Hay observaciones V-Dem duplicadas para país y año: "
            f"{duplicates}."
        )

    expected_pairs = {
        (config["vdem_code"].strip().upper(), year)
        for config in TARGET_COUNTRIES
        for year in ANALYSIS_YEARS
    }

    observed_pairs = {
        (str(row.country_text_id), int(row.year))
        for row in result[
            ["country_text_id", "year"]
        ].itertuples(index=False)
    }

    missing_pairs = sorted(expected_pairs - observed_pairs)

    if missing_pairs:
        raise ValueError(
            "Faltan observaciones V-Dem para los siguientes país-año: "
            f"{missing_pairs}."
        )

    missing_values = []

    for column in REQUIRED_COLUMNS[3:]:
        missing_rows = result.loc[
            to_numeric(result[column]).isna(),
            ["country", "year"],
        ]

        if not missing_rows.empty:
            details = [
                f"{row.country} ({int(row.year)})"
                for row in missing_rows.itertuples(index=False)
            ]
            missing_values.append(f"{column}: {', '.join(details)}")

    if missing_values:
        raise ValueError(
            "Faltan valores V-Dem necesarios para incentivos económicos:\n- "
            + "\n- ".join(missing_values)
        )

    return result.sort_values(["country", "year"]).reset_index(drop=True)


def calculate_economic_incentives(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    for score_column, variable in RAW_VARIABLES.items():
        result[score_column] = convert_scale_to_100(
            result[variable["column"]],
            variable["maximum"],
        )

    result["P_propiedad_privada_0_100"] = geometric_mean_two(
        result["Pm_propiedad_hombres_0_100"],
        result["Pw_propiedad_mujeres_0_100"],
    )

    result["F_libertad_trabajo_forzoso_0_100"] = geometric_mean_two(
        result["Fm_libertad_trabajo_forzoso_hombres_0_100"],
        result["Fw_libertad_trabajo_forzoso_mujeres_0_100"],
    )

    result["M_movilidad_interna_0_100"] = geometric_mean_two(
        result["Mm_movilidad_interna_hombres_0_100"],
        result["Mw_movilidad_interna_mujeres_0_100"],
    )

    result["L_autonomia_laboral_0_100"] = (
        FORCED_LABOR_WEIGHT
        * result["F_libertad_trabajo_forzoso_0_100"]
        + DOMESTIC_MOVEMENT_WEIGHT
        * result["M_movilidad_interna_0_100"]
    ).clip(lower=0.0, upper=100.0)

    result["incentivos_economicos_anual_0_100"] = geometric_mean_two(
        result["P_propiedad_privada_0_100"],
        result["L_autonomia_laboral_0_100"],
    )

    result["peso_temporal"] = result["year"].map(YEAR_WEIGHTS)

    return result


def build_formula_a_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    validate_year_weights()

    raw = load_processed_vdem()
    validate_processed_vdem(raw)

    annual = select_target_countries(raw)
    annual = calculate_economic_incentives(annual)

    component_columns = [
        "Pm_propiedad_hombres_0_100",
        "Pw_propiedad_mujeres_0_100",
        "P_propiedad_privada_0_100",
        "Fm_libertad_trabajo_forzoso_hombres_0_100",
        "Fw_libertad_trabajo_forzoso_mujeres_0_100",
        "F_libertad_trabajo_forzoso_0_100",
        "Mm_movilidad_interna_hombres_0_100",
        "Mw_movilidad_interna_mujeres_0_100",
        "M_movilidad_interna_0_100",
        "L_autonomia_laboral_0_100",
        "incentivos_economicos_anual_0_100",
    ]

    weighted = annual[
        [
            "country",
            "country_text_id",
            "peso_temporal",
            *component_columns,
        ]
    ].copy()

    summary_column_names = {}

    for column in component_columns:
        summary_column = column.replace(
            "_0_100",
            "_promedio_ponderado_2021_2025",
        )

        if column == "incentivos_economicos_anual_0_100":
            summary_column = "incentivos_economicos_formula_a"

        weighted[summary_column] = (
            weighted[column] * weighted["peso_temporal"]
        )

        summary_column_names[column] = summary_column

    summary = (
        weighted.groupby(
            ["country", "country_text_id"],
            as_index=False,
        )[
            list(summary_column_names.values())
        ]
        .sum()
    )

    summary = summary.sort_values(
        "incentivos_economicos_formula_a",
        ascending=False,
    ).reset_index(drop=True)

    annual = annual.sort_values(["country", "year"]).reset_index(drop=True)

    return summary, annual


def save_formula_a_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
) -> tuple[Path, Path]:
    ensure_directories()

    summary_path = (
        OUTPUT_DIR / "incentivos_economicos_formula_a_resumen.csv"
    )
    annual_path = (
        OUTPUT_DIR / "incentivos_economicos_formula_a_anual.csv"
    )

    summary.to_csv(
        summary_path,
        index=False,
        encoding="utf-8-sig",
    )
    annual.to_csv(
        annual_path,
        index=False,
        encoding="utf-8-sig",
    )

    return summary_path, annual_path


def safe_score(value: object, decimals: int = 2) -> str:
    if pd.isna(value):
        return "NA"

    return f"{float(value):.{decimals}f}"


def print_summary_table(summary: pd.DataFrame) -> None:
    table = Table(title="Incentivos económicos — Fórmula A")

    table.add_column("País", style="bold")
    table.add_column("P", justify="right")
    table.add_column("F", justify="right")
    table.add_column("M", justify="right")
    table.add_column("L", justify="right")
    table.add_column(
        "Incentivos económicos",
        justify="right",
        style="bold green",
    )

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            safe_score(
                row[
                    "P_propiedad_privada_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "F_libertad_trabajo_forzoso_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "M_movilidad_interna_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "L_autonomia_laboral_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(row["incentivos_economicos_formula_a"]),
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cálculos del pilar Incentivos económicos.",
    )

    parser.add_argument(
        "command",
        choices=["formula-a"],
        help="Ejecuta la Fórmula A del pilar.",
    )

    args = parser.parse_args()

    if args.command == "formula-a":
        summary, annual = build_formula_a_table()

        summary_path, annual_path = save_formula_a_outputs(
            summary,
            annual,
        )

        print_summary_table(summary)

        console.print("\n[green]Archivos generados:[/green]")
        console.print(f" - {summary_path}")
        console.print(f" - {annual_path}")


if __name__ == "__main__":
    main()