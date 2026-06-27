"""Pilar 6: Control sobre el poder del líder y de las élites.

Cada variable se convierte a 0-100 antes de utilizarse en las fórmulas.

C_E = .30 I_L + .30 R_L + .30 O_E + .05 B_E + .05 T_E
I_J = .55 I_H + .45 I_O
C_J = .30 C_H + .25 C_O + .25 C_X + .20 A
J_E = I_J^.425 * C_J^.425 * Q_J^.15
E   = .30 Q_L + .25 D + .25 P + .20 G_E
B   = .25 G_B + .25 M_B + .10 O_B + .40 F_B
A   = .30 C_E + .35 J_E + .20 E + .15 B
G   = C_E^.30 * J_E^.35 * E^.20 * B^.15
CPLE = .65 A + .35 G
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Mapping

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import ANALYSIS_YEARS, OUTPUT_DIR, TARGET_COUNTRIES
from src.data.control_poder_elites_datos import (
    load_central_bank_independence,
)
from src.data.vdem import load_processed_vdem
from src.utils import ensure_directories


console = Console()

YEAR_WEIGHTS = {
    2021: 0.05,
    2022: 0.10,
    2023: 0.15,
    2024: 0.25,
    2025: 0.45,
}

EXECUTIVE_WEIGHTS = {
    "I_L_investigacion_legislativa_0_100": 0.30,
    "R_L_autonomia_recursos_legislativo_0_100": 0.30,
    "O_E_supervision_externa_ejecutivo_0_100": 0.30,
    "B_E_integridad_sobornos_ejecutivo_0_100": 0.05,
    "T_E_integridad_recursos_ejecutivo_0_100": 0.05,
}

JUDICIAL_INDEPENDENCE_WEIGHTS = {
    "I_H_independencia_alto_tribunal_0_100": 0.55,
    "I_O_independencia_tribunales_ordinarios_0_100": 0.45,
}

LAW_APPLICATION_WEIGHTS = {
    "C_H_cumplimiento_alto_tribunal_0_100": 0.30,
    "C_O_cumplimiento_otros_tribunales_0_100": 0.25,
    "C_X_respeto_constitucion_0_100": 0.25,
    "A_aplicacion_imparcial_ley_0_100": 0.20,
}

JUDICIAL_EFFECTIVENESS_WEIGHTS = {
    "I_J_independencia_judicial_0_100": 0.425,
    "C_J_cumplimiento_aplicacion_ley_0_100": 0.425,
    "Q_J_integridad_decision_judicial_0_100": 0.15,
}

ELITE_WEIGHTS = {
    "Q_L_integridad_legislativa_0_100": 0.30,
    "D_transparencia_donaciones_0_100": 0.25,
    "P_vinculos_partidistas_programaticos_0_100": 0.25,
    "G_E_gasto_bienes_publicos_0_100": 0.20,
}

CENTRAL_BANK_WEIGHTS = {
    "G_B_independencia_personal_banco_central_0_100": 0.25,
    "M_B_autonomia_politica_monetaria_0_100": 0.25,
    "O_B_autonomia_objetivos_banco_central_0_100": 0.10,
    "F_B_limites_financiacion_gobierno_0_100": 0.40,
}

FINAL_WEIGHTS = {
    "C_E_control_ejecutivo_0_100": 0.30,
    "J_E_control_judicial_efectivo_0_100": 0.35,
    "E_restriccion_elites_0_100": 0.20,
    "B_independencia_banco_central_0_100": 0.15,
}

FINAL_LINEAR_WEIGHT = 0.65
FINAL_GEOMETRIC_WEIGHT = 0.35


# Todas son favorables: valor alto = mayor control o menor captura.
VDEM_SCORES = {
    "I_L_investigacion_legislativa_0_100": (
        "v2lginvstp_osp",
        4.0,
    ),
    "R_L_autonomia_recursos_legislativo_0_100": (
        "v2lgfunds_osp",
        1.0,
    ),
    "O_E_supervision_externa_ejecutivo_0_100": (
        "v2lgotovst_osp",
        4.0,
    ),
    "B_E_integridad_sobornos_ejecutivo_0_100": (
        "v2exbribe_osp",
        4.0,
    ),
    "T_E_integridad_recursos_ejecutivo_0_100": (
        "v2exembez_osp",
        4.0,
    ),
    "I_H_independencia_alto_tribunal_0_100": (
        "v2juhcind_osp",
        4.0,
    ),
    "I_O_independencia_tribunales_ordinarios_0_100": (
        "v2juncind_osp",
        4.0,
    ),
    "C_H_cumplimiento_alto_tribunal_0_100": (
        "v2juhccomp_osp",
        4.0,
    ),
    "C_O_cumplimiento_otros_tribunales_0_100": (
        "v2jucomp_osp",
        4.0,
    ),
    "C_X_respeto_constitucion_0_100": (
        "v2exrescon_osp",
        4.0,
    ),
    "A_aplicacion_imparcial_ley_0_100": (
        "v2clrspct_osp",
        4.0,
    ),
    "Q_J_integridad_decision_judicial_0_100": (
        "v2jucorrdc_osp",
        4.0,
    ),
    "Q_L_integridad_legislativa_0_100": (
        "v2lgcrrpt_osp",
        4.0,
    ),
    "D_transparencia_donaciones_0_100": (
        "v2eldonate_osp",
        4.0,
    ),
    "P_vinculos_partidistas_programaticos_0_100": (
        "v2psprlnks_osp",
        4.0,
    ),
    "G_E_gasto_bienes_publicos_0_100": (
        "v2dlencmps_osp",
        4.0,
    ),
}

CBI_SCORES = {
    "G_B_independencia_personal_banco_central_0_100": "cuk_ceo",
    "M_B_autonomia_politica_monetaria_0_100": "cuk_pol",
    "O_B_autonomia_objetivos_banco_central_0_100": "cuk_obj",
    "F_B_limites_financiacion_gobierno_0_100": "cuk_limlen",
}

# Myanmar: tras el golpe de febrero de 2021 no existe un legislativo
# operativo ni controles legislativos/externos independientes evaluables.
# V-Dem deja estas variables como no aplicables. En este pilar, la ausencia
# institucional se puntúa explícitamente como 0; no es una imputación.
STRUCTURAL_ZERO_RULES = (
    {
        "country_code": "MMR",
        "years": (2022, 2023, 2024, 2025),
        "columns": (
            "v2lgfunds_osp",
            "v2lgcrrpt_osp",
        ),
        "reason": (
            "Myanmar: ausencia de un legislativo operativo tras el golpe "
            "de 2021."
        ),
    },
    {
        "country_code": "MMR",
        "years": (2023, 2024, 2025),
        "columns": (
            "v2lginvstp_osp",
            "v2lgotovst_osp",
        ),
        "reason": (
            "Myanmar: ausencia de control legislativo y de supervisión "
            "externa independiente del ejecutivo tras el golpe de 2021."
        ),
    },
)

def numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def normalise_0_100(
    values: pd.Series,
    maximum: float,
) -> pd.Series:
    if maximum <= 0:
        raise ValueError("El máximo de la escala debe ser positivo.")

    return (100.0 * numeric(values) / maximum).clip(
        0.0,
        100.0,
    )


def weighted_sum(
    dataframe: pd.DataFrame,
    weights: Mapping[str, float],
) -> pd.Series:
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ValueError(f"Los pesos no suman 1: {dict(weights)}")

    return sum(
        weight * numeric(dataframe[column]).clip(0.0, 100.0)
        for column, weight in weights.items()
    ).clip(0.0, 100.0)


def weighted_geometric_mean(
    dataframe: pd.DataFrame,
    weights: Mapping[str, float],
) -> pd.Series:
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ValueError(
            f"Los pesos geométricos no suman 1: {dict(weights)}"
        )

    result = pd.Series(1.0, index=dataframe.index, dtype=float)

    for column, weight in weights.items():
        result *= numeric(dataframe[column]).clip(
            0.0,
            100.0,
        ).pow(weight)

    return result.clip(0.0, 100.0)


def validate_weights() -> None:
    groups = {
        "C_E": EXECUTIVE_WEIGHTS,
        "I_J": JUDICIAL_INDEPENDENCE_WEIGHTS,
        "C_J": LAW_APPLICATION_WEIGHTS,
        "J_E": JUDICIAL_EFFECTIVENESS_WEIGHTS,
        "E": ELITE_WEIGHTS,
        "B": CENTRAL_BANK_WEIGHTS,
        "combinación final": FINAL_WEIGHTS,
        "pesos temporales": YEAR_WEIGHTS,
}

    invalid = {
        name: sum(weights.values())
        for name, weights in groups.items()
        if abs(sum(weights.values()) - 1.0) > 1e-9
    }

    if invalid:
        raise ValueError(f"Estos grupos no suman 1: {invalid}")

    if set(YEAR_WEIGHTS) != set(ANALYSIS_YEARS):
        raise ValueError(
            "YEAR_WEIGHTS y ANALYSIS_YEARS no contienen los mismos años."
        )

    if abs(FINAL_LINEAR_WEIGHT + FINAL_GEOMETRIC_WEIGHT - 1.0) > 1e-9:
        raise ValueError("Los pesos lineal y geométrico no suman 1.")


def country_maps() -> tuple[dict[str, str], dict[str, str]]:
    by_code = {
        country["vdem_code"].strip().upper(): country["display_name"]
        for country in TARGET_COUNTRIES
    }

    ids = {
        country["vdem_code"].strip().upper(): country["id"]
        for country in TARGET_COUNTRIES
    }

    return by_code, ids


def apply_structural_zero_rules(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Aplica reglas explícitas cuando una institución no existe.

    Estas reglas no rellenan datos desconocidos: asignan 0 únicamente cuando
    la propia ausencia de la institución representa ausencia de control.
    """
    result = dataframe.copy()
    result["vdem_structural_zero_applied"] = False
    result["vdem_structural_zero_variables"] = ""
    result["vdem_structural_zero_reason"] = ""

    for rule in STRUCTURAL_ZERO_RULES:
        country_mask = result["country_text_id"].eq(rule["country_code"])
        year_mask = result["year"].isin(rule["years"])

        for column in rule["columns"]:
            missing_mask = numeric(result[column]).isna()
            mask = country_mask & year_mask & missing_mask

            if not mask.any():
                continue

            result.loc[mask, column] = 0.0
            result.loc[mask, "vdem_structural_zero_applied"] = True

            previous = result.loc[
                mask,
                "vdem_structural_zero_variables",
            ]
            separator = previous.ne("").map({True: "; ", False: ""})

            result.loc[mask, "vdem_structural_zero_variables"] = (
                previous + separator + column
            )

            previous_reason = result.loc[
                mask,
                "vdem_structural_zero_reason",
            ]
            reason_separator = previous_reason.ne("").map(
                {True: " | ", False: ""}
            )

            result.loc[mask, "vdem_structural_zero_reason"] = (
                previous_reason + reason_separator + rule["reason"]
            )

    return result


def validate_and_select_vdem(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    source_columns = [
        column
        for column, _ in VDEM_SCORES.values()
    ]

    required = [
        "country_name",
        "country_text_id",
        "year",
        *source_columns,
    ]

    missing_columns = [
        column
        for column in required
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(
            "Faltan variables V-Dem para este pilar: "
            f"{missing_columns}. Ejecuta:\n"
            "python -m src.data.vdem prepare"
        )

    names, ids = country_maps()

    result = dataframe.copy()

    result["country_text_id"] = (
        result["country_text_id"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    result["year"] = numeric(result["year"]).astype("Int64")

    result = result.loc[
        result["country_text_id"].isin(names)
        & result["year"].isin(ANALYSIS_YEARS),
        required,
    ].copy()

    result["country"] = result["country_text_id"].map(names)
    result["country_id"] = result["country_text_id"].map(ids)

    result = apply_structural_zero_rules(result)

    duplicates = result.duplicated(["country_text_id", "year"], keep=False)

    if duplicates.any():
        raise ValueError(
            "Hay observaciones V-Dem duplicadas: "
            f"{result.loc[duplicates, ['country_text_id', 'year']].to_dict('records')}"
        )

    expected = {
        (country["vdem_code"].strip().upper(), year)
        for country in TARGET_COUNTRIES
        for year in ANALYSIS_YEARS
    }

    actual = {
        (row.country_text_id, int(row.year))
        for row in result[
            ["country_text_id", "year"]
        ].itertuples(index=False)
    }

    missing_pairs = sorted(expected - actual)

    if missing_pairs:
        raise ValueError(
            f"Faltan observaciones V-Dem: {missing_pairs}"
        )

    missing_values = []

    for column in source_columns:
        rows = result.loc[
            result[column].isna(),
            ["country", "year"],
        ]

        if not rows.empty:
            missing_values.append(
                f"{column}: {rows.to_dict('records')}"
            )

    if missing_values:
        raise ValueError(
            "No se imputan silenciosamente valores V-Dem. Faltan:\n- "
            + "\n- ".join(missing_values)
        )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def validate_cbi(dataframe: pd.DataFrame) -> pd.DataFrame:
    required = [
        "country_id",
        "country",
        "year",
        "cbi_source_year",
        "cbi_data_age_years",
        "cbi_carried_forward",
        *CBI_SCORES.values(),
    ]

    missing_columns = [
        column
        for column in required
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(f"Faltan columnas CBI: {missing_columns}")

    result = dataframe.loc[
        dataframe["country_id"].isin(
            {country["id"] for country in TARGET_COUNTRIES}
        )
        & numeric(dataframe["year"]).isin(ANALYSIS_YEARS),
        required,
    ].copy()

    result["year"] = numeric(result["year"]).astype("Int64")
    result["cbi_source_year"] = numeric(
        result["cbi_source_year"]
    ).astype("Int64")
    result["cbi_data_age_years"] = numeric(
        result["cbi_data_age_years"]
    ).astype("Int64")

    for column in CBI_SCORES.values():
        result[column] = numeric(result[column])

        invalid = result.loc[
            ~result[column].between(0.0, 1.0, inclusive="both"),
            ["country", "year", column],
        ]

        if not invalid.empty:
            raise ValueError(
                f"Valores CBI fuera de 0-1 en {column}: "
                f"{invalid.to_dict('records')}"
            )

    duplicates = result.duplicated(
        ["country_id", "year"],
        keep=False,
    )

    if duplicates.any():
        raise ValueError(
            "Hay observaciones CBI duplicadas por país y año."
        )

    expected = {
        (country["id"], year)
        for country in TARGET_COUNTRIES
        for year in ANALYSIS_YEARS
    }

    actual = {
        (row.country_id, int(row.year))
        for row in result[
            ["country_id", "year"]
        ].itertuples(index=False)
    }

    missing_pairs = sorted(expected - actual)

    if missing_pairs:
        raise ValueError(f"Faltan observaciones CBI: {missing_pairs}")

    if result[required].isna().any(axis=None):
        missing = result.loc[
            result[required].isna().any(axis=1),
            ["country", "year"],
        ]

        raise ValueError(
            f"Hay valores CBI faltantes: {missing.to_dict('records')}"
        )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def build_input_table() -> pd.DataFrame:
    vdem = validate_and_select_vdem(load_processed_vdem())
    cbi = validate_cbi(load_central_bank_independence())

    result = vdem.merge(
        cbi.drop(columns=["country"]),
        on=["country_id", "year"],
        how="left",
        validate="one_to_one",
    )

    return result.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def calculate_control_poder_elites(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    for score, (source, maximum) in VDEM_SCORES.items():
        result[score] = normalise_0_100(
            result[source],
            maximum,
        )

    for score, source in CBI_SCORES.items():
        result[score] = (
            100.0 * numeric(result[source])
        ).clip(0.0, 100.0)

    result["C_E_control_ejecutivo_0_100"] = weighted_sum(
        result,
        EXECUTIVE_WEIGHTS,
    )

    result["I_J_independencia_judicial_0_100"] = weighted_sum(
        result,
        JUDICIAL_INDEPENDENCE_WEIGHTS,
    )

    result["C_J_cumplimiento_aplicacion_ley_0_100"] = weighted_sum(
        result,
        LAW_APPLICATION_WEIGHTS,
    )

    result["J_E_control_judicial_efectivo_0_100"] = (
        weighted_geometric_mean(
            result,
            JUDICIAL_EFFECTIVENESS_WEIGHTS,
        )  
)

    result["E_restriccion_elites_0_100"] = weighted_sum(
        result,
        ELITE_WEIGHTS,
    )

    result["B_independencia_banco_central_0_100"] = weighted_sum(
        result,
        CENTRAL_BANK_WEIGHTS,
    )

    result["A_combinacion_lineal_0_100"] = weighted_sum(
        result,
        FINAL_WEIGHTS,
    )

    result["G_media_geometrica_0_100"] = weighted_geometric_mean(
        result,
        FINAL_WEIGHTS,
    )

    result["control_poder_elites_anual_0_100"] = (
        FINAL_LINEAR_WEIGHT
        * result["A_combinacion_lineal_0_100"]
        + FINAL_GEOMETRIC_WEIGHT
        * result["G_media_geometrica_0_100"]
    ).clip(0.0, 100.0)

    result["peso_temporal"] = result["year"].map(YEAR_WEIGHTS)

    return result


def build_formula_a_table() -> tuple[pd.DataFrame, pd.DataFrame]:
    validate_weights()

    annual = calculate_control_poder_elites(build_input_table())

    score_columns = [
        *VDEM_SCORES.keys(),
        *CBI_SCORES.keys(),
        "C_E_control_ejecutivo_0_100",
        "I_J_independencia_judicial_0_100",
        "C_J_cumplimiento_aplicacion_ley_0_100",
        "J_E_control_judicial_efectivo_0_100",
        "E_restriccion_elites_0_100",
        "B_independencia_banco_central_0_100",
        "A_combinacion_lineal_0_100",
        "G_media_geometrica_0_100",
        "control_poder_elites_anual_0_100",
    ]

    weighted = annual[
        [
            "country",
            "country_id",
            "peso_temporal",
            *score_columns,
        ]
    ].copy()

    summary_columns = []

    for column in score_columns:
        summary_column = (
            "control_poder_elites_formula_a"
            if column == "control_poder_elites_anual_0_100"
            else column.replace(
                "_0_100",
                "_promedio_ponderado_2021_2025",
            )
        )

        weighted[summary_column] = (
            weighted[column] * weighted["peso_temporal"]
        )

        summary_columns.append(summary_column)

    summary = (
        weighted.groupby(
            ["country", "country_id"],
            as_index=False,
        )[summary_columns]
        .sum()
        .sort_values(
            "control_poder_elites_formula_a",
            ascending=False,
        )
        .reset_index(drop=True)
    )

    audit_2025 = annual.loc[
        annual["year"].eq(max(ANALYSIS_YEARS)),
        [
            "country_id",
            "cbi_source_year",
            "cbi_data_age_years",
            "cbi_carried_forward",
        ],
    ].rename(
        columns={
            "cbi_source_year": "cbi_source_year_2025",
            "cbi_data_age_years": "cbi_data_age_years_2025",
            "cbi_carried_forward": "cbi_carried_forward_2025",
        }
    )

    summary = summary.merge(
        audit_2025,
        on="country_id",
        validate="one_to_one",
    )

    return summary, annual.sort_values(
        ["country", "year"]
    ).reset_index(drop=True)


def save_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
) -> tuple[Path, Path]:
    ensure_directories()

    summary_path = (
        OUTPUT_DIR / "control_poder_elites_formula_a_resumen.csv"
    )

    annual_path = (
        OUTPUT_DIR / "control_poder_elites_formula_a_anual.csv"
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


def score(value: object) -> str:
    return "NA" if pd.isna(value) else f"{float(value):.2f}"


def print_summary(summary: pd.DataFrame) -> None:
    table = Table(
        title=(
            "Control del poder del líder y de las élites — Fórmula A"
        )
    )

    for name in ("País", "C_E", "J_E", "E", "B", "A", "G", "CPLE"):
        table.add_column(
            name,
            justify="left" if name == "País" else "right",
        )

    columns = {
        "C_E": (
            "C_E_control_ejecutivo_"
            "promedio_ponderado_2021_2025"
        ),
        "J_E": (
            "J_E_control_judicial_efectivo_"
            "promedio_ponderado_2021_2025"
        ),
        "E": (
            "E_restriccion_elites_"
            "promedio_ponderado_2021_2025"
        ),
        "B": (
            "B_independencia_banco_central_"
            "promedio_ponderado_2021_2025"
        ),
        "A": (
            "A_combinacion_lineal_"
            "promedio_ponderado_2021_2025"
        ),
        "G": (
            "G_media_geometrica_"
            "promedio_ponderado_2021_2025"
        ),
        "CPLE": "control_poder_elites_formula_a",
    }

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            *(
                score(row[columns[name]])
                for name in ("C_E", "J_E", "E", "B", "A", "G", "CPLE")
            ),
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Calcula el pilar Control sobre el poder del líder y "
            "de las élites."
        )
    )

    parser.add_argument(
        "command",
        choices=["formula-a"],
    )

    if parser.parse_args().command == "formula-a":
        summary, annual = build_formula_a_table()

        summary_path, annual_path = save_outputs(summary, annual)

        print_summary(summary)

        console.print("\n[green]Archivos generados:[/green]")
        console.print(f" - {summary_path}")
        console.print(f" - {annual_path}")


if __name__ == "__main__":
    main()