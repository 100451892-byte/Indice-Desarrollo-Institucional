"""
Pilar 5: Competencia de mercados.

Fórmula A:

    R = Business Freedom de Heritage
    F = 100 - empresas totalmente restringidas de crédito
    Ne = 25 * v2peasbecon_osp
    Np = 25 * v2peasbepol_osp
    N = sqrt(Ne * Np)
    C = 25 * v2excrptps_osp

    MC = R^0.25 * F^0.10 * N^0.40 * C^0.25

R, F, N y C se mantienen separados en toda la salida.
Las variables V-Dem emplean las versiones _osp en su escala original 0-4.

Puntuación final del periodo:

    MC_2021_2025 = 0.05*MC_2021 + 0.10*MC_2022 + 0.15*MC_2023
                 + 0.25*MC_2024 + 0.45*MC_2025

La variable F procede de la última Enterprise Survey disponible por país
hasta 2025. No es una serie anual; se replica de forma transparente en los
cinco años únicamente para integrarla en la fórmula temporal común.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import ANALYSIS_YEARS, OUTPUT_DIR, TARGET_COUNTRIES
from src.data.competencia_mercados_datos import (
    load_heritage_business_freedom,
    load_world_bank_credit_constraints,
)
from src.data.vdem import load_processed_vdem
from src.utils import ensure_directories


console = Console()



REGULATORY_ENTRY_WEIGHT = 0.25
CREDIT_ACCESS_WEIGHT = 0.10
COMPETITIVE_NEUTRALITY_WEIGHT = 0.40
ADMINISTRATIVE_CORRUPTION_WEIGHT = 0.25

YEAR_WEIGHTS = {
    2021: 0.05,
    2022: 0.10,
    2023: 0.15,
    2024: 0.25,
    2025: 0.45,
}

VDEM_VARIABLES = {
    "Ne_neutralidad_socioeconomica_0_100": {
        "column": "v2peasbecon_osp",
        "maximum": 4.0,
    },
    "Np_neutralidad_politica_0_100": {
        "column": "v2peasbepol_osp",
        "maximum": 4.0,
    },
    "C_anticorrupcion_administrativa_0_100": {
        "column": "v2excrptps_osp",
        "maximum": 4.0,
    },
}

VDEM_CARRY_FORWARD_COLUMNS = (
    "v2peasbecon_osp",
    "v2peasbepol_osp",
)

MAX_VDEM_CARRY_FORWARD_YEARS = 2

REQUIRED_VDEM_COLUMNS = [
    "country_name",
    "country_text_id",
    "year",
    *(item["column"] for item in VDEM_VARIABLES.values()),
]

REQUIRED_HERITAGE_COLUMNS = [
    "country_id",
    "country",
    "year",
    "business_freedom_0_100",
]

REQUIRED_CREDIT_COLUMNS = [
    "country_id",
    "country",
    "credit_survey_year",
    "fully_credit_constrained_pct",
    "credit_access_0_100",
]


def to_numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def convert_scale_to_100(
    values: pd.Series,
    maximum: float,
) -> pd.Series:
    if maximum <= 0:
        raise ValueError("El máximo de la escala debe ser mayor que cero.")

    return (100.0 * to_numeric(values) / maximum).clip(
        0.0,
        100.0,
    )


def geometric_mean_two(
    left: pd.Series,
    right: pd.Series,
) -> pd.Series:
    left_numeric = to_numeric(left).clip(0.0, 100.0)
    right_numeric = to_numeric(right).clip(0.0, 100.0)

    return (left_numeric * right_numeric).clip(
        lower=0.0
    ).pow(0.5)


def validate_weights() -> None:
    component_total = (
        REGULATORY_ENTRY_WEIGHT
        + CREDIT_ACCESS_WEIGHT
        + COMPETITIVE_NEUTRALITY_WEIGHT
        + ADMINISTRATIVE_CORRUPTION_WEIGHT
    )

    if abs(component_total - 1.0) > 1e-9:
        raise ValueError(
            "Los pesos de R, F, N y C deben sumar 1.0. "
            f"Valor actual: {component_total}."
        )

    expected_years = set(ANALYSIS_YEARS)
    actual_years = set(YEAR_WEIGHTS)

    if actual_years != expected_years:
        raise ValueError(
            "Los años de YEAR_WEIGHTS deben coincidir con ANALYSIS_YEARS. "
            f"ANALYSIS_YEARS={ANALYSIS_YEARS}; "
            f"YEAR_WEIGHTS={sorted(YEAR_WEIGHTS)}"
        )

    total_year_weight = sum(YEAR_WEIGHTS.values())

    if abs(total_year_weight - 1.0) > 1e-9:
        raise ValueError(
            "La suma de YEAR_WEIGHTS debe ser 1.0. "
            f"Valor actual: {total_year_weight}."
        )


def _target_country_mapping() -> tuple[
    dict[str, str],
    dict[str, str],
]:
    code_to_country = {
        country["vdem_code"].strip().upper(): country["display_name"]
        for country in TARGET_COUNTRIES
    }

    code_to_id = {
        country["vdem_code"].strip().upper(): country["id"]
        for country in TARGET_COUNTRIES
    }

    return code_to_country, code_to_id


def validate_processed_vdem(dataframe: pd.DataFrame) -> None:
    missing_columns = [
        column
        for column in REQUIRED_VDEM_COLUMNS
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(
            "Faltan variables V-Dem necesarias para competencia de mercados: "
            f"{missing_columns}.\n"
            "Actualiza src/data/vdem_variables.py y ejecuta:\n"
            "python -m src.data.vdem prepare"
        )

def carry_vdem_values_forward(
    dataframe: pd.DataFrame,
    columns: tuple[str, ...],
    max_age_years: int,
) -> pd.DataFrame:
    """
    Arrastra el último valor V-Dem disponible hacia años posteriores,
    durante un máximo de años definido.

    También conserva el año real del dato utilizado y su antigüedad para
    que el resultado anual sea completamente auditable.
    """
    if max_age_years < 0:
        raise ValueError(
            "max_age_years debe ser igual o mayor que cero."
        )

    result = dataframe.sort_values(
        ["country_text_id", "year"]
    ).copy()

    for column in columns:
        original_values = to_numeric(result[column])

        source_year = result["year"].where(
            original_values.notna()
        )

        carried_values = (
            original_values
            .groupby(result["country_text_id"])
            .ffill()
        )

        carried_source_year = (
            source_year
            .groupby(result["country_text_id"])
            .ffill()
        )

        age_years = (
            to_numeric(result["year"])
            - to_numeric(carried_source_year)
        )

        valid_data = (
            carried_source_year.notna()
            & age_years.ge(0)
            & age_years.le(max_age_years)
        )

        result[column] = carried_values.where(valid_data)

        result[f"{column}_source_year"] = (
            carried_source_year.where(valid_data)
        )

        result[f"{column}_age_years"] = (
            age_years.where(valid_data)
        )

    return result


def select_target_vdem(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Selecciona y valida las observaciones V-Dem del periodo."""
    code_to_country, code_to_id = _target_country_mapping()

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
        result["country_text_id"].isin(code_to_country)
        & result["year"].isin(ANALYSIS_YEARS),
        REQUIRED_VDEM_COLUMNS,
    ].copy()

    result["country"] = result["country_text_id"].map(
        code_to_country
    )

    result["country_id"] = result["country_text_id"].map(
        code_to_id
    )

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
    
    result = carry_vdem_values_forward(
        result,
        columns=VDEM_CARRY_FORWARD_COLUMNS,
        max_age_years=MAX_VDEM_CARRY_FORWARD_YEARS,
    )

    expected_pairs = {
        (country["vdem_code"].strip().upper(), year)
        for country in TARGET_COUNTRIES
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

    for column in REQUIRED_VDEM_COLUMNS[3:]:
        missing_rows = result.loc[
            to_numeric(result[column]).isna(),
            ["country", "year"],
        ]

        if not missing_rows.empty:
            details = [
                f"{row.country} ({int(row.year)})"
                for row in missing_rows.itertuples(index=False)
            ]

            missing_values.append(
                f"{column}: {', '.join(details)}"
            )

    if missing_values:
        raise ValueError(
            "Faltan valores V-Dem necesarios para competencia de mercados:\n- "
            + "\n- ".join(missing_values)
        )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)



def validate_heritage(dataframe: pd.DataFrame) -> pd.DataFrame:
    missing_columns = [
        column
        for column in REQUIRED_HERITAGE_COLUMNS
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(
            "La tabla Heritage no contiene las columnas necesarias: "
            f"{missing_columns}."
        )

    result = dataframe.copy()

    result["year"] = to_numeric(result["year"]).astype("Int64")

    result["business_freedom_0_100"] = to_numeric(
        result["business_freedom_0_100"]
    )

    target_ids = {
        country["id"]
        for country in TARGET_COUNTRIES
    }

    result = result.loc[
        result["country_id"].isin(target_ids)
        & result["year"].isin(ANALYSIS_YEARS),
        REQUIRED_HERITAGE_COLUMNS,
    ].copy()

    duplicate_mask = result.duplicated(
        subset=["country_id", "year"],
        keep=False,
    )

    if duplicate_mask.any():
        duplicates = result.loc[
            duplicate_mask,
            ["country_id", "year"],
        ].to_dict("records")

        raise ValueError(
            "Hay observaciones Heritage duplicadas para país y año: "
            f"{duplicates}."
        )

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
            "Faltan observaciones Heritage para los siguientes país-año: "
            f"{missing_pairs}. Ejecuta:\n"
            "python -m src.data.competencia_mercados_datos download"
        )

    if result["business_freedom_0_100"].isna().any():
        missing = result.loc[
            result["business_freedom_0_100"].isna(),
            ["country", "year"],
        ].to_dict("records")

        raise ValueError(
            "Hay valores faltantes de Business Freedom: "
            f"{missing}."
        )

    result["business_freedom_0_100"] = (
        result["business_freedom_0_100"]
        .clip(lower=0.0, upper=100.0)
    )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def validate_credit(dataframe: pd.DataFrame) -> pd.DataFrame:
    missing_columns = [
        column
        for column in REQUIRED_CREDIT_COLUMNS
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(
            "La tabla del Banco Mundial no contiene las columnas necesarias: "
            f"{missing_columns}."
        )

    result = dataframe.copy()

    target_ids = {
        country["id"]
        for country in TARGET_COUNTRIES
    }

    result = result.loc[
        result["country_id"].isin(target_ids),
        REQUIRED_CREDIT_COLUMNS,
    ].copy()

    duplicate_mask = result.duplicated(
        subset=["country_id"],
        keep=False,
    )

    if duplicate_mask.any():
        duplicates = result.loc[
            duplicate_mask,
            ["country_id"],
        ].to_dict("records")

        raise ValueError(
            "Hay más de una observación de crédito por país: "
            f"{duplicates}."
        )

    expected_ids = {
        country["id"]
        for country in TARGET_COUNTRIES
    }

    observed_ids = set(result["country_id"].astype(str))

    missing_ids = sorted(expected_ids - observed_ids)

    if missing_ids:
        raise ValueError(
            "Faltan observaciones de crédito para los países: "
            f"{missing_ids}. Ejecuta:\n"
            "python -m src.data.competencia_mercados_datos download"
        )

    for column in [
        "credit_survey_year",
        "fully_credit_constrained_pct",
        "credit_access_0_100",
    ]:
        result[column] = to_numeric(result[column])

    if result[
        ["credit_survey_year", "credit_access_0_100"]
    ].isna().any().any():
        missing = result.loc[
            result[
                ["credit_survey_year", "credit_access_0_100"]
            ].isna().any(axis=1),
            "country",
        ].tolist()

        raise ValueError(
            "Hay datos de crédito incompletos para: "
            f"{missing}."
        )

    result["fully_credit_constrained_pct"] = (
        result["fully_credit_constrained_pct"]
        .clip(lower=0.0, upper=100.0)
    )

    result["credit_access_0_100"] = (
        result["credit_access_0_100"]
        .clip(lower=0.0, upper=100.0)
    )

    return result.sort_values("country").reset_index(drop=True)


def build_input_table() -> pd.DataFrame:
    """Integra V-Dem, Heritage y Banco Mundial en una tabla país-año."""
    raw_vdem = load_processed_vdem()
    raw_heritage = load_heritage_business_freedom()
    raw_credit = load_world_bank_credit_constraints()

    validate_processed_vdem(raw_vdem)

    vdem = select_target_vdem(raw_vdem)
    heritage = validate_heritage(raw_heritage)
    credit = validate_credit(raw_credit)

    result = vdem.merge(
        heritage[
            [
                "country_id",
                "year",
                "business_freedom_0_100",
            ]
        ],
        on=["country_id", "year"],
        how="left",
        validate="one_to_one",
    )

    result = result.merge(
        credit[
            [
                "country_id",
                "credit_survey_year",
                "fully_credit_constrained_pct",
                "credit_access_0_100",
            ]
        ],
        on="country_id",
        how="left",
        validate="many_to_one",
    )

    required_values = [
        "business_freedom_0_100",
        "credit_survey_year",
        "fully_credit_constrained_pct",
        "credit_access_0_100",
    ]

    missing = result.loc[
        result[required_values].isna().any(axis=1),
        ["country", "year"],
    ]

    if not missing.empty:
        raise ValueError(
            "La integración de fuentes dejó valores faltantes: "
            f"{missing.to_dict('records')}."
        )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def calculate_market_competition(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Calcula R, F, N, C y la puntuación anual MC."""
    result = dataframe.copy()

    result["R_entrada_regulatoria_0_100"] = (
        to_numeric(result["business_freedom_0_100"])
        .clip(lower=0.0, upper=100.0)
    )

    result["F_acceso_credito_0_100"] = (
        to_numeric(result["credit_access_0_100"])
        .clip(lower=0.0, upper=100.0)
    )

    for score_column, variable in VDEM_VARIABLES.items():
        result[score_column] = convert_scale_to_100(
            result[variable["column"]],
            variable["maximum"],
        )

    result["N_neutralidad_competitiva_0_100"] = geometric_mean_two(
        result["Ne_neutralidad_socioeconomica_0_100"],
        result["Np_neutralidad_politica_0_100"],
    )

    result["competencia_mercados_anual_0_100"] = (
        result["R_entrada_regulatoria_0_100"].pow(
            REGULATORY_ENTRY_WEIGHT
        )
        * result["F_acceso_credito_0_100"].pow(
            CREDIT_ACCESS_WEIGHT
        )
        * result["N_neutralidad_competitiva_0_100"].pow(
            COMPETITIVE_NEUTRALITY_WEIGHT
        )
        * result["C_anticorrupcion_administrativa_0_100"].pow(
            ADMINISTRATIVE_CORRUPTION_WEIGHT
        )
    ).clip(
        lower=0.0,
        upper=100.0,
    )

    result["peso_temporal"] = result["year"].map(YEAR_WEIGHTS)

    return result


def build_formula_a_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Construye las tablas anual y resumen de la Fórmula A."""
    validate_weights()

    annual = build_input_table()
    annual = calculate_market_competition(annual)

    component_columns = [
        "R_entrada_regulatoria_0_100",
        "F_acceso_credito_0_100",
        "Ne_neutralidad_socioeconomica_0_100",
        "Np_neutralidad_politica_0_100",
        "N_neutralidad_competitiva_0_100",
        "C_anticorrupcion_administrativa_0_100",
        "competencia_mercados_anual_0_100",
    ]

    weighted = annual[
        [
            "country",
            "country_id",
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

        if column == "competencia_mercados_anual_0_100":
            summary_column = "competencia_mercados_formula_a"

        weighted[summary_column] = (
            weighted[column] * weighted["peso_temporal"]
        )

        summary_column_names[column] = summary_column

    summary = (
        weighted.groupby(
            ["country", "country_id"],
            as_index=False,
        )[
            list(summary_column_names.values())
        ]
        .sum()
    )

    credit_audit = annual[
        [
            "country_id",
            "credit_survey_year",
            "fully_credit_constrained_pct",
        ]
    ].drop_duplicates(subset=["country_id"])

    summary = summary.merge(
        credit_audit,
        on="country_id",
        how="left",
        validate="one_to_one",
    )

    summary = summary.sort_values(
        "competencia_mercados_formula_a",
        ascending=False,
    ).reset_index(drop=True)

    annual = annual.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)

    return summary, annual


def save_formula_a_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
) -> tuple[Path, Path]:
    """Guarda resultados anuales y resumen del pilar."""
    ensure_directories()

    summary_path = (
        OUTPUT_DIR / "competencia_mercados_formula_a_resumen.csv"
    )

    annual_path = (
        OUTPUT_DIR / "competencia_mercados_formula_a_anual.csv"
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
    """Muestra R, F, N, C y MC sin fusionar los cuatro componentes."""
    table = Table(
        title="Competencia de mercados — Fórmula A"
    )

    table.add_column("País", style="bold")
    table.add_column("R", justify="right")
    table.add_column("F", justify="right")
    table.add_column("N", justify="right")
    table.add_column("C", justify="right")
    table.add_column(
        "MC",
        justify="right",
        style="bold green",
    )

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            safe_score(
                row[
                    "R_entrada_regulatoria_"
                    "promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "F_acceso_credito_"
                    "promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "N_neutralidad_competitiva_"
                    "promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row[
                    "C_anticorrupcion_administrativa_"
                    "promedio_ponderado_2021_2025"
                ]
            ),
            safe_score(
                row["competencia_mercados_formula_a"]
            ),
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cálculos del pilar Competencia de mercados.",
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