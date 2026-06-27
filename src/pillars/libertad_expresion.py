"""
Pilar 3: Libertad de expresión.

Fórmula B acordada:

    V = 0.50 * D + 0.50 * A
    C = 0.50 * K + 0.50 * P
    R = (M + I + H + S) / 4
    F = 0.40 * V + 0.40 * C + 0.20 * R

Todas las variables y los tres componentes V, C y R están en escala 0-100.

Variables convertidas a 0-100:
    D = 100 * v2xcl_disc
    A = 25 * v2clacfree_osp
    K = (100 / 3) * v2mecrit_osp
    P = (100 / 3) * v2merange_osp
    M = 25 * v2mecenefm_osp
    I = (100 / 3) * v2mecenefi_osp
    H = 25 * v2meharjrn_osp
    S = (100 / 3) * v2meslfcen_osp

La puntuación final del periodo 2021-2025 es la suma ponderada de F:

    F_2021-2025 = 0.05*F_2021 + 0.10*F_2022 + 0.15*F_2023
                 + 0.25*F_2024 + 0.45*F_2025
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


VOICE_DISCUSSION_WEIGHT = 0.50
VOICE_ACADEMIC_CULTURAL_WEIGHT = 0.50

CHANNELS_CRITICISM_WEIGHT = 0.50
CHANNELS_RANGE_WEIGHT = 0.50

FINAL_VOICE_WEIGHT = 0.40
FINAL_CHANNELS_WEIGHT = 0.40
FINAL_PROTECTION_WEIGHT = 0.20

YEAR_WEIGHTS = {
    2021: 0.05,
    2022: 0.10,
    2023: 0.15,
    2024: 0.25,
    2025: 0.45,
}


RAW_VARIABLES = {
    "D_discusion_politica_0_100": {
        "column": "v2xcl_disc",
        "maximum": 1.0,
    },
    "A_libertad_academica_cultural_0_100": {
        "column": "v2clacfree_osp",
        "maximum": 4.0,
    },
    "K_critica_gobierno_medios_0_100": {
        "column": "v2mecrit_osp",
        "maximum": 3.0,
    },
    "P_diversidad_politica_medios_0_100": {
        "column": "v2merange_osp",
        "maximum": 3.0,
    },
    "M_ausencia_censura_medios_0_100": {
        "column": "v2mecenefm_osp",
        "maximum": 4.0,
    },
    "I_ausencia_censura_internet_0_100": {
        "column": "v2mecenefi_osp",
        "maximum": 3.0,
    },
    "H_ausencia_acoso_periodistas_0_100": {
        "column": "v2meharjrn_osp",
        "maximum": 4.0,
    },
    "S_ausencia_autocensura_0_100": {
        "column": "v2meslfcen_osp",
        "maximum": 3.0,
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
            "Faltan variables V-Dem necesarias para el pilar de libertad "
            f"de expresión: {missing}.\n"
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

    result["country_text_id"] = result["country_text_id"].str.upper()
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
            "Faltan valores V-Dem necesarios para libertad de expresión:\n- "
            + "\n- ".join(missing_values)
        )

    return result.sort_values(["country", "year"]).reset_index(drop=True)


def calculate_expression_freedom(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    for score_column, variable in RAW_VARIABLES.items():
        result[score_column] = convert_scale_to_100(
            result[variable["column"]],
            variable["maximum"],
        )

    result["V_voz_critica_0_100"] = (
        VOICE_DISCUSSION_WEIGHT
        * result["D_discusion_politica_0_100"]
        + VOICE_ACADEMIC_CULTURAL_WEIGHT
        * result["A_libertad_academica_cultural_0_100"]
    )

    result["C_canales_independientes_0_100"] = (
        CHANNELS_CRITICISM_WEIGHT
        * result["K_critica_gobierno_medios_0_100"]
        + CHANNELS_RANGE_WEIGHT
        * result["P_diversidad_politica_medios_0_100"]
    )

    result["R_proteccion_0_100"] = (
        result["M_ausencia_censura_medios_0_100"]
        + result["I_ausencia_censura_internet_0_100"]
        + result["H_ausencia_acoso_periodistas_0_100"]
        + result["S_ausencia_autocensura_0_100"]
    ) / 4.0

    result["libertad_expresion_anual_0_100"] = (
        FINAL_VOICE_WEIGHT * result["V_voz_critica_0_100"]
        + FINAL_CHANNELS_WEIGHT
        * result["C_canales_independientes_0_100"]
        + FINAL_PROTECTION_WEIGHT
        * result["R_proteccion_0_100"]
    ).clip(lower=0.0, upper=100.0)

    result["peso_temporal"] = result["year"].map(YEAR_WEIGHTS)

    return result


def build_formula_b_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    validate_year_weights()

    raw = load_processed_vdem()
    validate_processed_vdem(raw)

    annual = select_target_countries(raw)
    annual = calculate_expression_freedom(annual)

    component_columns = [
        "D_discusion_politica_0_100",
        "A_libertad_academica_cultural_0_100",
        "V_voz_critica_0_100",
        "K_critica_gobierno_medios_0_100",
        "P_diversidad_politica_medios_0_100",
        "C_canales_independientes_0_100",
        "M_ausencia_censura_medios_0_100",
        "I_ausencia_censura_internet_0_100",
        "H_ausencia_acoso_periodistas_0_100",
        "S_ausencia_autocensura_0_100",
        "R_proteccion_0_100",
        "libertad_expresion_anual_0_100",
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

        if column == "libertad_expresion_anual_0_100":
            summary_column = "libertad_expresion_formula_b"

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
        "libertad_expresion_formula_b",
        ascending=False,
    ).reset_index(drop=True)

    annual = annual.sort_values(["country", "year"]).reset_index(drop=True)

    return summary, annual


def save_formula_b_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
) -> tuple[Path, Path]:
    ensure_directories()

    summary_path = (
        OUTPUT_DIR / "libertad_expresion_formula_b_resumen.csv"
    )

    annual_path = (
        OUTPUT_DIR / "libertad_expresion_formula_b_anual.csv"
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
    table = Table(
        title="Libertad de expresión — Fórmula B",
    )

    table.add_column("País", style="bold")
    table.add_column("V", justify="right")
    table.add_column("C", justify="right")
    table.add_column("R", justify="right")
    table.add_column(
        "Libertad expresión",
        justify="right",
        style="bold green",
    )

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            safe_score(
                row[
                    "V_voz_critica_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "C_canales_independientes_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "R_proteccion_promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(row["libertad_expresion_formula_b"]),
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cálculos del pilar Libertad de expresión.",
    )

    parser.add_argument(
        "command",
        choices=["formula-b"],
        help="Ejecuta la Fórmula B del pilar.",
    )

    args = parser.parse_args()

    if args.command == "formula-b":
        summary, annual = build_formula_b_table()

        summary_path, annual_path = save_formula_b_outputs(
            summary,
            annual,
        )

        print_summary_table(summary)

        console.print("\n[green]Archivos generados:[/green]")
        console.print(f" - {summary_path}")
        console.print(f" - {annual_path}")


if __name__ == "__main__":
    main()