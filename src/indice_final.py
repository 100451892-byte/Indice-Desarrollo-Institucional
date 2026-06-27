"""
Calcula el índice final de posicionamiento institucional frente al crecimiento
sostenido a partir de los seis pilares de la herramienta.

La centralización del poder no se agrega como un pilar equivalente. Actúa como
factor de capacidad efectiva sobre la inclusividad institucional previamente
calculada.

Uso:
    python -m src.indice_final calcular

Salida:
    outputs/indice_final_resumen.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Final

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import OUTPUT_DIR
from src.pillars import centralizacion_poder as centralizacion
from src.pillars import competencia_mercados as competencia
from src.pillars import control_poder_elites as control
from src.pillars import incentivos_economicos as incentivos
from src.pillars import libertad_expresion as expresion
from src.pillars import pluralismo
from src.utils import ensure_directories


# -------------------------------------------------------------------
# PESOS DEL ÍNDICE FINAL
# -------------------------------------------------------------------

PLURALISMO_WEIGHT: Final[float] = 0.40
LIBERTAD_EXPRESION_WEIGHT: Final[float] = 0.15
CONTROL_PODER_WEIGHT: Final[float] = 0.45

POLITICAL_BLOCK_WEIGHT: Final[float] = 2.0 / 3.0
ECONOMIC_BLOCK_WEIGHT: Final[float] = 1.0 / 3.0

# El peso de IE cae linealmente de 1,00 a 0,50.
# El peso de CM sube linealmente de 0,00 a 0,50 conforme aumenta IE.
COMPETENCIA_MAX_WEIGHT: Final[float] = 0.50

FINAL_SCORE_COLUMN: Final[str] = "indice_final_0_100"

console = Console()


# -------------------------------------------------------------------
# VALIDACIÓN Y PREPARACIÓN DE RESULTADOS
# -------------------------------------------------------------------


def _validate_weight_configuration() -> None:
    """Comprueba que los pesos respetan la estructura acordada."""
    political_weights = (
        PLURALISMO_WEIGHT
        + LIBERTAD_EXPRESION_WEIGHT
        + CONTROL_PODER_WEIGHT
    )

    institutional_weights = (
        POLITICAL_BLOCK_WEIGHT
        + ECONOMIC_BLOCK_WEIGHT
    )

    if abs(political_weights - 1.0) > 1e-12:
        raise ValueError(
            "Los pesos de pluralismo, libertad de expresión y control "
            "sobre el poder deben sumar 1."
        )

    if abs(institutional_weights - 1.0) > 1e-12:
        raise ValueError(
            "Los pesos de los bloques político y económico deben sumar 1."
        )

    if not 0.0 <= COMPETENCIA_MAX_WEIGHT <= 1.0:
        raise ValueError(
            "COMPETENCIA_MAX_WEIGHT debe estar entre 0 y 1."
        )


def _extract_score_table(
    summary: pd.DataFrame,
    score_column: str,
    output_column: str,
    pillar_name: str,
) -> pd.DataFrame:
    """Extrae y valida la puntuación final de un pilar."""
    required_columns = {"country", score_column}
    missing_columns = required_columns.difference(summary.columns)

    if missing_columns:
        raise KeyError(
            f"El pilar '{pillar_name}' no contiene las columnas necesarias: "
            f"{sorted(missing_columns)}."
        )

    result = summary.loc[:, ["country", score_column]].copy()
    result = result.rename(columns={score_column: output_column})
    result[output_column] = pd.to_numeric(
        result[output_column],
        errors="coerce",
    )

    if result["country"].isna().any() or result["country"].duplicated().any():
        raise ValueError(
            f"El pilar '{pillar_name}' debe contener exactamente una fila "
            "válida por país."
        )

    if result[output_column].isna().any():
        countries = result.loc[
            result[output_column].isna(),
            "country",
        ].tolist()

        raise ValueError(
            f"El pilar '{pillar_name}' contiene puntuaciones no numéricas "
            f"o ausentes para: {countries}."
        )

    outside_range = ~result[output_column].between(0.0, 100.0)

    if outside_range.any():
        invalid = result.loc[
            outside_range,
            ["country", output_column],
        ]

        raise ValueError(
            f"El pilar '{pillar_name}' contiene puntuaciones fuera de 0--100:\n"
            f"{invalid.to_string(index=False)}"
        )

    return result


def _merge_score_tables(score_tables: list[pd.DataFrame]) -> pd.DataFrame:
    """Une los seis pilares y verifica que cubran los mismos países."""
    if not score_tables:
        raise ValueError(
            "No se recibió ninguna tabla de puntuaciones."
        )

    result = score_tables[0]

    for table in score_tables[1:]:
        result = result.merge(
            table,
            on="country",
            how="outer",
            validate="one_to_one",
            indicator=True,
        )

        unmatched = result.loc[
            result["_merge"].ne("both"),
            "country",
        ].tolist()

        if unmatched:
            raise ValueError(
                "Los pilares no cubren el mismo conjunto de países. "
                f"Revisa las puntuaciones de: {unmatched}."
            )

        result = result.drop(columns="_merge")

    return result


# -------------------------------------------------------------------
# CÁLCULO DEL ÍNDICE
# -------------------------------------------------------------------


def calculate_final_index(
    pillar_scores: pd.DataFrame,
) -> pd.DataFrame:
    """
    Calcula los bloques y el índice final a partir de seis puntuaciones.

    Las columnas de entrada deben estar en escala 0--100:
    centralizacion_poder_0_100,
    pluralismo_politico_0_100,
    libertad_expresion_0_100,
    control_poder_elites_0_100,
    incentivos_economicos_0_100,
    competencia_mercados_0_100.
    """
    _validate_weight_configuration()

    required_columns = {
        "country",
        "centralizacion_poder_0_100",
        "pluralismo_politico_0_100",
        "libertad_expresion_0_100",
        "control_poder_elites_0_100",
        "incentivos_economicos_0_100",
        "competencia_mercados_0_100",
    }

    missing_columns = required_columns.difference(
        pillar_scores.columns
    )

    if missing_columns:
        raise KeyError(
            "Faltan columnas para calcular el índice final: "
            f"{sorted(missing_columns)}."
        )

    result = pillar_scores.copy()

    score_columns = sorted(
        required_columns.difference({"country"})
    )

    for column in score_columns:
        result[column] = pd.to_numeric(
            result[column],
            errors="coerce",
        )

        outside_range = ~result[column].between(0.0, 100.0)

        if result[column].isna().any() or outside_range.any():
            invalid = result.loc[
                result[column].isna() | outside_range,
                ["country", column],
            ]

            raise ValueError(
                f"La columna '{column}' debe contener puntuaciones válidas "
                f"entre 0 y 100:\n{invalid.to_string(index=False)}"
            )

    # PI = 0,40PL + 0,15LE + 0,45CPE
    result["inclusividad_politica_0_100"] = (
        PLURALISMO_WEIGHT
        * result["pluralismo_politico_0_100"]
        + LIBERTAD_EXPRESION_WEIGHT
        * result["libertad_expresion_0_100"]
        + CONTROL_PODER_WEIGHT
        * result["control_poder_elites_0_100"]
    )

    # w_IE = 1 - 0,50(IE/100)
    # w_CM = 0,50(IE/100)
    result["peso_incentivos_economicos"] = (
        1.0
        - COMPETENCIA_MAX_WEIGHT
        * result["incentivos_economicos_0_100"]
        / 100.0
    )

    result["peso_competencia_mercados"] = (
        COMPETENCIA_MAX_WEIGHT
        * result["incentivos_economicos_0_100"]
        / 100.0
    )

    # EI = w_IE·IE + w_CM·CM
    result["inclusividad_economica_0_100"] = (
        result["peso_incentivos_economicos"]
        * result["incentivos_economicos_0_100"]
        + result["peso_competencia_mercados"]
        * result["competencia_mercados_0_100"]
    )

    # I = (2/3)PI + (1/3)EI
    result["inclusividad_institucional_0_100"] = (
        POLITICAL_BLOCK_WEIGHT
        * result["inclusividad_politica_0_100"]
        + ECONOMIC_BLOCK_WEIGHT
        * result["inclusividad_economica_0_100"]
    )

    # IDI = (CEN / 100) · I
    result["factor_capacidad_efectiva"] = (
        result["centralizacion_poder_0_100"] / 100.0
    )

    result[FINAL_SCORE_COLUMN] = (
        result["inclusividad_institucional_0_100"]
        * result["factor_capacidad_efectiva"]
    )

    result["rango_indice_final"] = (
        result[FINAL_SCORE_COLUMN]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    return result.sort_values(
        [FINAL_SCORE_COLUMN, "country"],
        ascending=[False, True],
    ).reset_index(drop=True)


def build_final_index_table() -> pd.DataFrame:
    """Obtiene los seis pilares y construye la tabla final auditable."""
    central_summary, _, _ = centralizacion.build_formula_a_table()
    pluralismo_summary, _, _ = pluralismo.build_formula_a_table()
    expresion_summary, _ = expresion.build_formula_b_table()
    incentivos_summary, _ = incentivos.build_formula_a_table()
    competencia_summary, _ = competencia.build_formula_a_table()
    control_summary, _ = control.build_formula_a_table()

    score_tables = [
        _extract_score_table(
            central_summary,
            "centralizacion_poder_formula_a",
            "centralizacion_poder_0_100",
            "Centralización del poder",
        ),
        _extract_score_table(
            pluralismo_summary,
            "pluralismo_formula_a",
            "pluralismo_politico_0_100",
            "Pluralismo político",
        ),
        _extract_score_table(
            expresion_summary,
            "libertad_expresion_formula_b",
            "libertad_expresion_0_100",
            "Libertad de expresión",
        ),
        _extract_score_table(
            incentivos_summary,
            "incentivos_economicos_formula_a",
            "incentivos_economicos_0_100",
            "Incentivos económicos",
        ),
        _extract_score_table(
            competencia_summary,
            "competencia_mercados_formula_a",
            "competencia_mercados_0_100",
            "Competencia de mercados",
        ),
        _extract_score_table(
            control_summary,
            "control_poder_elites_formula_a",
            "control_poder_elites_0_100",
            "Control sobre el poder",
        ),
    ]

    scores = _merge_score_tables(score_tables)

    return calculate_final_index(scores)


# -------------------------------------------------------------------
# SALIDA Y EJECUCIÓN
# -------------------------------------------------------------------


def save_outputs(summary: pd.DataFrame) -> Path:
    """Guarda el resultado final en CSV."""
    ensure_directories()

    output_path = OUTPUT_DIR / "indice_final_resumen.csv"

    summary.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    return output_path


def _format_score(
    value: object,
    decimals: int = 2,
) -> str:
    if pd.isna(value):
        return "NA"

    return f"{float(value):.{decimals}f}"


def print_summary_table(summary: pd.DataFrame) -> None:
    """Muestra una síntesis de los bloques y del índice final."""
    table = Table(
        title="Índice final de posicionamiento institucional"
    )

    for name in (
        "Posición",
        "País",
        "PI",
        "EI",
        "I",
        "CEN",
        "Factor",
        "Índice final",
    ):
        table.add_column(
            name,
            justify="left" if name == "País" else "right",
            style="bold" if name in {"País", "Índice final"} else None,
        )

    for _, row in summary.iterrows():
        table.add_row(
            str(row["rango_indice_final"]),
            str(row["country"]),
            _format_score(row["inclusividad_politica_0_100"]),
            _format_score(row["inclusividad_economica_0_100"]),
            _format_score(
                row["inclusividad_institucional_0_100"]
            ),
            _format_score(row["centralizacion_poder_0_100"]),
            _format_score(
                row["factor_capacidad_efectiva"],
                decimals=3,
            ),
            _format_score(row[FINAL_SCORE_COLUMN]),
        )

    console.print(table)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calcula el índice final a partir de los seis pilares."
    )

    parser.add_argument(
        "command",
        choices=["calcular"],
        help="Construye la tabla-resumen y guarda el resultado final.",
    )

    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.command == "calcular":
        summary = build_final_index_table()
        output_path = save_outputs(summary)

        print_summary_table(summary)

        console.print("\n[green]Archivo generado:[/green]")
        console.print(f" - {output_path}")


if __name__ == "__main__":
    main()