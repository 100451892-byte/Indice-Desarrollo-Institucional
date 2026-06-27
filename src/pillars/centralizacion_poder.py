"""
Pilar 1: Centralización del Poder.

Estructura:
- 50% control territorial estatal: V-Dem.
- 50% desafío armado no estatal: ACLED.

El desafío armado no estatal se construye mediante:
1. Volumen ponderado de eventos por 100.000 habitantes.
2. Fatalidades ponderadas por 100.000 habitantes.
3. Multiplicador de recurrencia de actores identificados.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import (
    ACLED_PROCESSED_EVENTS_FILE,
    ANALYSIS_YEARS,
    OUTPUT_DIR,
    TARGET_COUNTRIES,
)
from src.data.vdem import get_vdem_series
from src.data.world_bank import get_population
from src.utils import ensure_directories


console = Console()


# -------------------------------------------------------------------
# PESOS DE TIPO DE EVENTO
# -------------------------------------------------------------------

EVENT_TYPE_WEIGHTS = {
    "battles": 1.00,
    "explosions/remote violence": 0.90,
    "violence against civilians": 0.60,
}


# -------------------------------------------------------------------
# PESOS DE TIPO DE ACTOR
# -------------------------------------------------------------------

ACTOR_TYPE_WEIGHTS = {
    "rebel group": 1.25,
    "political militia": 0.80,
    "identity militia": 0.70,
    "external/other forces": 0.05,
}


# -------------------------------------------------------------------
# PESOS TEMPORALES
# -------------------------------------------------------------------

YEAR_WEIGHTS = {
    2021: 0.05,
    2022: 0.10,
    2023: 0.15,
    2024: 0.25,
    2025: 0.45,
}


# -------------------------------------------------------------------
# RECURRENCIA DE ACTORES
# -------------------------------------------------------------------

RECURRENT_MIN_ACTIVE_YEARS = 2
RECURRENT_MIN_EVENTS_BASE = 5
RECURRENCE_RATE_PER_100K = 0.0025
RECURRENCE_MULTIPLIER_FLOOR = 0.25


# -------------------------------------------------------------------
# REFERENCIAS ABSOLUTAS
# -------------------------------------------------------------------

EVENT_RATE_REFERENCE_PER_100K = 2.5
FATALITY_RATE_REFERENCE_PER_100K = 2.5


# -------------------------------------------------------------------
# PESOS INTERNOS DEL DESAFÍO ARMADO
# -------------------------------------------------------------------

EVENT_VOLUME_WEIGHT = 0.50
FATALITY_INTENSITY_WEIGHT = 0.50

EXCLUDED_FROM_RECURRENCE_PATTERN = (
    r"^(?:unidentified armed group|sole perpetrator)(?:\s*\(|$)"
)


# -------------------------------------------------------------------
# CHALLENGE ACLED Y AJUSTE SOBRE V-DEM
# -------------------------------------------------------------------

CHALLENGE_SCORE_TOP = 105.0
CHALLENGE_SCORE_ZERO_AT = 100.0
CHALLENGE_CURVE_EXPONENT = 1.25
ACLED_VDEM_CONVERGENCE_WEIGHT = 0.50
MAX_VDEM_ADJUSTMENT_SHARE = 0.40


# -------------------------------------------------------------------
# FUNCIONES AUXILIARES
# -------------------------------------------------------------------

def normalize_text(series: pd.Series) -> pd.Series:
    """Normaliza texto para comparaciones consistentes."""
    return series.fillna("").astype(str).str.strip().str.casefold()


def score_against_reference(
    values: pd.Series,
    reference: float,
) -> pd.Series:
    """Convierte una tasa bruta en una puntuación sin límite superior."""
    if reference <= 0:
        raise ValueError("La referencia debe ser mayor que cero.")

    clean_values = pd.to_numeric(
        values,
        errors="coerce",
    ).fillna(0)

    return 100 * clean_values / reference


def get_territorial_control_series(
    country: str,
    vdem_code: str,
) -> pd.DataFrame:
    """
    Recupera v2svstterr para todos los años del periodo de análisis.

    El control territorial se agrega con los mismos pesos temporales
    que el resto de componentes de la herramienta.
    """
    series = get_vdem_series(
        vdem_code,
        "state_authority_territory",
        start_year=min(ANALYSIS_YEARS),
        end_year=max(ANALYSIS_YEARS),
    ).copy()

    series["year"] = pd.to_numeric(
        series["year"],
        errors="coerce",
    ).astype("Int64")

    series["v2svstterr"] = pd.to_numeric(
        series["v2svstterr"],
        errors="coerce",
    )

    series = series.loc[
        series["year"].isin(ANALYSIS_YEARS),
        ["year", "v2svstterr"],
    ].copy()

    territorial_by_year = series.set_index(
        "year"
    )["v2svstterr"]

    missing_years = [
        year
        for year in ANALYSIS_YEARS
        if year not in territorial_by_year.index
        or pd.isna(territorial_by_year.loc[year])
    ]

    if missing_years:
        raise ValueError(
            f"Faltan valores de v2svstterr para {country} en: "
            f"{missing_years}"
        )

    return series.sort_values("year").reset_index(
        drop=True
    )


def selected_actor_records(
    events: pd.DataFrame,
) -> pd.DataFrame:
    """
    Crea una fila por actor seleccionado y evento.

    Los actores genéricos o no organizados se mantienen para E y F,
    pero se excluyen del análisis de recurrencia y estructura.
    """
    records = []

    for slot in (1, 2):
        actor_column = f"actor{slot}"
        type_column = f"inter{slot}"

        if (
            actor_column not in events.columns
            or type_column not in events.columns
        ):
            continue

        temporary = events[
            [
                "event_id_cnty",
                "year",
                actor_column,
                type_column,
            ]
        ].copy()

        temporary["actor"] = (
            temporary[actor_column]
            .fillna("")
            .astype(str)
            .str.strip()
        )

        temporary["actor_type"] = normalize_text(
            temporary[type_column]
        )

        temporary = temporary.loc[
            temporary["actor_type"].isin(
                ACTOR_TYPE_WEIGHTS
            )
            & temporary["actor"].ne("")
        ].copy()

        temporary["actor_weight"] = temporary[
            "actor_type"
        ].map(ACTOR_TYPE_WEIGHTS)

        temporary["actor_eligible_for_recurrence"] = (
            ~normalize_text(
                temporary["actor"]
            ).str.contains(
                EXCLUDED_FROM_RECURRENCE_PATTERN,
                regex=True,
                na=False,
            )
        )

        records.append(
            temporary[
                [
                    "event_id_cnty",
                    "year",
                    "actor",
                    "actor_type",
                    "actor_weight",
                    "actor_eligible_for_recurrence",
                ]
            ]
        )

    if not records:
        return pd.DataFrame(
            columns=[
                "event_id_cnty",
                "year",
                "actor",
                "actor_type",
                "actor_weight",
                "actor_eligible_for_recurrence",
            ]
        )

    return pd.concat(
        records,
        ignore_index=True,
    ).drop_duplicates(
        subset=["event_id_cnty", "actor"]
    )


def prepare_selected_events(
    events: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Selecciona eventos de violencia política con al menos un actor
    armado incluido en la definición del pilar.
    """
    working = events.copy()

    working["year"] = pd.to_numeric(
        working["year"],
        errors="coerce",
    ).astype("Int64")

    working["fatalities"] = pd.to_numeric(
        working["fatalities"],
        errors="coerce",
    ).fillna(0)

    working["disorder_type_clean"] = normalize_text(
        working["disorder_type"]
    )

    working["event_type_clean"] = normalize_text(
        working["event_type"]
    )

    working = working.loc[
        working["year"].isin(ANALYSIS_YEARS)
        & working["disorder_type_clean"].eq(
            "political violence"
        )
        & working["event_type_clean"].isin(
            EVENT_TYPE_WEIGHTS
        )
    ].copy()

    actors = selected_actor_records(working)

    selected_event_ids = actors[
        "event_id_cnty"
    ].unique()

    selected_events = working.loc[
        working["event_id_cnty"].isin(
            selected_event_ids
        )
    ].drop_duplicates(
        subset=["event_id_cnty"]
    ).copy()

    selected_events["event_weight"] = selected_events[
        "event_type_clean"
    ].map(EVENT_TYPE_WEIGHTS)

    max_actor_weight = (
        actors.groupby("event_id_cnty")[
            "actor_weight"
        ]
        .max()
        .rename("actor_weight")
    )

    selected_events = selected_events.merge(
        max_actor_weight,
        on="event_id_cnty",
        how="left",
    )

    selected_events["weighted_event_value"] = (
        selected_events["event_weight"]
        * selected_events["actor_weight"]
    )

    selected_events["weighted_fatality_value"] = (
        selected_events["fatalities"]
        * selected_events["event_weight"]
        * selected_events["actor_weight"]
    )

    return selected_events, actors


def calculate_recurrence_threshold(
    mean_population: float | None,
) -> int:
    """Calcula el mínimo de eventos exigido a un actor recurrente."""
    if mean_population is None or pd.isna(
        mean_population
    ):
        return RECURRENT_MIN_EVENTS_BASE

    population_based_threshold = math.ceil(
        RECURRENCE_RATE_PER_100K
        * (mean_population / 100_000)
    )

    return max(
        RECURRENT_MIN_EVENTS_BASE,
        population_based_threshold,
    )


def calculate_actor_structure(
    actors: pd.DataFrame,
    selected_events: pd.DataFrame,
    recurrence_threshold: int,
) -> tuple[pd.DataFrame, dict]:
    """Calcula C y el multiplicador de recurrencia."""
    total_selected_events = int(
        selected_events["event_id_cnty"].nunique()
    )

    empty_actor_table = pd.DataFrame(
        columns=[
            "actor",
            "actor_type",
            "event_count",
            "years_active",
            "recurrent",
        ]
    )

    if total_selected_events == 0:
        return empty_actor_table, {
            "unique_selected_actors": 0,
            "recurrent_actors": 0,
            "non_recurrent_actors": 0,
            "events_with_eligible_actor": 0,
            "events_without_eligible_actor": 0,
            "eligible_actor_coverage": 0.0,
            "recurrent_event_threshold": recurrence_threshold,
            "C_recurrent_event_coverage": 0.0,
            "recurrence_multiplier": (
                RECURRENCE_MULTIPLIER_FLOOR
            ),
        }

    eligible_actors = actors.loc[
        actors["actor_eligible_for_recurrence"]
    ].copy()

    eligible_event_ids = set(
        eligible_actors["event_id_cnty"]
    )

    eligible_event_count = len(eligible_event_ids)

    eligible_actor_coverage = (
        eligible_event_count / total_selected_events
    )

    if eligible_actors.empty:
        return empty_actor_table, {
            "unique_selected_actors": 0,
            "recurrent_actors": 0,
            "non_recurrent_actors": 0,
            "events_with_eligible_actor": 0,
            "events_without_eligible_actor": (
                total_selected_events
            ),
            "eligible_actor_coverage": 0.0,
            "recurrent_event_threshold": recurrence_threshold,
            "C_recurrent_event_coverage": 0.0,
            "recurrence_multiplier": (
                RECURRENCE_MULTIPLIER_FLOOR
            ),
        }

    actor_summary = (
        eligible_actors.groupby("actor")
        .agg(
            actor_type=(
                "actor_type",
                lambda values: values.value_counts().index[0],
            ),
            event_count=("event_id_cnty", "nunique"),
            years_active=("year", "nunique"),
        )
        .reset_index()
    )

    actor_summary["recurrent"] = (
        actor_summary["event_count"].ge(
            recurrence_threshold
        )
        & actor_summary["years_active"].ge(
            RECURRENT_MIN_ACTIVE_YEARS
        )
    )

    recurrent_actor_names = set(
        actor_summary.loc[
            actor_summary["recurrent"],
            "actor",
        ]
    )

    recurrent_event_ids = set(
        eligible_actors.loc[
            eligible_actors["actor"].isin(
                recurrent_actor_names
            ),
            "event_id_cnty",
        ]
    )

    c_value = (
        len(recurrent_event_ids) / total_selected_events
    )

    recurrence_multiplier = (
        RECURRENCE_MULTIPLIER_FLOOR
        + (1 - RECURRENCE_MULTIPLIER_FLOOR)
        * c_value
    )

    structure = {
        "unique_selected_actors": int(
            len(actor_summary)
        ),
        "recurrent_actors": int(
            actor_summary["recurrent"].sum()
        ),
        "non_recurrent_actors": int(
            (~actor_summary["recurrent"]).sum()
        ),
        "events_with_eligible_actor": eligible_event_count,
        "events_without_eligible_actor": (
            total_selected_events - eligible_event_count
        ),
        "eligible_actor_coverage": eligible_actor_coverage,
        "recurrent_event_threshold": recurrence_threshold,
        "C_recurrent_event_coverage": c_value,
        "recurrence_multiplier": recurrence_multiplier,
    }

    return actor_summary, structure


def calculate_country_metrics(
    country_config: dict,
    selected_events: pd.DataFrame,
    actors: pd.DataFrame,
) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Calcula las métricas de un país."""
    country = country_config["display_name"]
    acled_country = country_config["acled_country"]
    world_bank_code = country_config["world_bank_code"]
    vdem_code = country_config["vdem_code"]

    country_events = selected_events.loc[
        selected_events["download_country"].eq(
            acled_country
        )
    ].copy()

    country_actors = actors.loc[
        actors["event_id_cnty"].isin(
            country_events["event_id_cnty"]
        )
    ].copy()

    territorial_series = get_territorial_control_series(
        country,
        vdem_code,
    )

    territorial_by_year = territorial_series.set_index(
        "year"
    )["v2svstterr"]

    annual_rows = []

    for year in ANALYSIS_YEARS:
        year_events = country_events.loc[
            country_events["year"] == year
        ].copy()

        population = get_population(
            world_bank_code,
            year,
        )

        territorial_control_year = float(
            territorial_by_year.loc[year]
        )

        weighted_events = float(
            year_events["weighted_event_value"].sum()
        )

        weighted_fatalities = float(
            year_events["weighted_fatality_value"].sum()
        )

        if population and population > 0:
            weighted_events_per_100k = (
                weighted_events / population * 100_000
            )

            weighted_fatalities_per_100k = (
                weighted_fatalities / population * 100_000
            )
        else:
            weighted_events_per_100k = 0.0
            weighted_fatalities_per_100k = 0.0

        annual_rows.append(
            {
                "country": country,
                "year": year,
                "population": population,
                "recency_weight": YEAR_WEIGHTS[year],
                "vdem_territorial_control": (
                    territorial_control_year
                ),
                "vdem_territorial_control_contribution": (
                    territorial_control_year
                    * YEAR_WEIGHTS[year]
                ),
                "selected_events": int(
                    year_events["event_id_cnty"].nunique()
                ),
                "weighted_events": weighted_events,
                "weighted_fatalities": weighted_fatalities,
                "weighted_events_per_100k": (
                    weighted_events_per_100k
                ),
                "weighted_fatalities_per_100k": (
                    weighted_fatalities_per_100k
                ),
                "weighted_events_per_100k_contribution": (
                    weighted_events_per_100k
                    * YEAR_WEIGHTS[year]
                ),
                "weighted_fatalities_per_100k_contribution": (
                    weighted_fatalities_per_100k
                    * YEAR_WEIGHTS[year]
                ),
            }
        )

    annual_table = pd.DataFrame(annual_rows)

    mean_population = annual_table["population"].mean()

    recurrence_threshold = calculate_recurrence_threshold(
        mean_population
    )

    actor_table, structure = calculate_actor_structure(
        country_actors,
        country_events,
        recurrence_threshold,
    )

    actor_table.insert(0, "country", country)

    if not actor_table.empty:
        actor_table["recurrent_event_threshold"] = (
            recurrence_threshold
        )

    result = {
        "country": country,
        "vdem_territorial_control_ponderado_2021_2025": (
            float(
                annual_table[
                    "vdem_territorial_control_contribution"
                ].sum()
            )
        ),
        "mean_population_2021_2025": mean_population,
        "selected_events_2021_2025": int(
            country_events["event_id_cnty"].nunique()
        ),
        "weighted_event_rate_5y_per_100k": float(
            annual_table[
                "weighted_events_per_100k_contribution"
            ].sum()
        ),
        "weighted_fatality_rate_5y_per_100k": float(
            annual_table[
                "weighted_fatalities_per_100k_contribution"
            ].sum()
        ),
        **structure,
    }

    return result, annual_table, actor_table


def calculate_challenge_score(
    armed_challenge: float,
) -> float:
    """Convierte D en una puntuación de challenge A(D)."""
    d_value = max(0.0, float(armed_challenge))

    if d_value >= CHALLENGE_SCORE_ZERO_AT:
        return 0.0

    return CHALLENGE_SCORE_TOP * (
        1
        - (
            d_value / CHALLENGE_SCORE_ZERO_AT
        ) ** CHALLENGE_CURVE_EXPONENT
    )


def calculate_territorial_challenge_adjustment(
    territorial_control: float,
    armed_challenge: float,
) -> dict[str, float | str]:
    """Ajusta el control territorial V-Dem mediante el challenge ACLED."""
    t_value = min(
        100.0,
        max(0.0, float(territorial_control)),
    )

    challenge_score = calculate_challenge_score(
        armed_challenge
    )

    raw_difference = challenge_score - t_value

    midpoint_adjustment = (
        ACLED_VDEM_CONVERGENCE_WEIGHT
        * raw_difference
    )

    max_downward_adjustment = (
        MAX_VDEM_ADJUSTMENT_SHARE * t_value
    )

    max_upward_adjustment = min(
        MAX_VDEM_ADJUSTMENT_SHARE * t_value,
        100.0 - t_value,
    )

    applied_adjustment = max(
        -max_downward_adjustment,
        min(
            midpoint_adjustment,
            max_upward_adjustment,
        ),
    )

    final_score = t_value + applied_adjustment

    if applied_adjustment > 0:
        adjustment_mode = "upward"
    elif applied_adjustment < 0:
        adjustment_mode = "downward"
    else:
        adjustment_mode = "neutral"

    return {
        "challenge_score_A": challenge_score,
        "vdem_acled_difference": raw_difference,
        "midpoint_adjustment_raw": midpoint_adjustment,
        "max_vdem_adjustment_points": (
            max_downward_adjustment
        ),
        "applied_vdem_adjustment_points": (
            applied_adjustment
        ),
        "adjustment_mode": adjustment_mode,
        "centralizacion_poder_formula_a": final_score,
    }


def build_formula_a_table() -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    """Construye las tablas de resultados del pilar."""
    if not ACLED_PROCESSED_EVENTS_FILE.exists():
        raise FileNotFoundError(
            "No existe acled_events.parquet. "
            "Ejecuta primero el procesamiento de ACLED."
        )

    events = pd.read_parquet(
        ACLED_PROCESSED_EVENTS_FILE
    )

    selected_events, actors = prepare_selected_events(
        events
    )

    country_results = []
    annual_tables = []
    actor_tables = []

    for country_config in TARGET_COUNTRIES:
        result, annual_table, actor_table = (
            calculate_country_metrics(
                country_config,
                selected_events,
                actors,
            )
        )

        country_results.append(result)
        annual_tables.append(annual_table)
        actor_tables.append(actor_table)

    summary = pd.DataFrame(country_results)

    summary["E_event_volume_score"] = (
        score_against_reference(
            summary["weighted_event_rate_5y_per_100k"],
            EVENT_RATE_REFERENCE_PER_100K,
        )
    )

    summary["F_fatality_intensity_score"] = (
        score_against_reference(
            summary["weighted_fatality_rate_5y_per_100k"],
            FATALITY_RATE_REFERENCE_PER_100K,
        )
    )

    summary["weighted_violence_base"] = (
        EVENT_VOLUME_WEIGHT
        * summary["E_event_volume_score"]
        + FATALITY_INTENSITY_WEIGHT
        * summary["F_fatality_intensity_score"]
    )

    summary["desafio_armado_no_estatal"] = (
        summary["recurrence_multiplier"]
        * summary["weighted_violence_base"]
    )

    adjustments = summary.apply(
        lambda row: calculate_territorial_challenge_adjustment(
            territorial_control=row[
                "vdem_territorial_control_ponderado_2021_2025"
            ],
            armed_challenge=row[
                "desafio_armado_no_estatal"
            ],
        ),
        axis=1,
        result_type="expand",
    )

    summary = pd.concat(
        [summary, adjustments],
        axis=1,
    )

    summary["centralizacion_poder_formula_a"] = (
        summary["centralizacion_poder_formula_a"].clip(
            lower=0,
            upper=100,
        )
    )

    summary = summary.sort_values(
        "centralizacion_poder_formula_a",
        ascending=False,
    ).reset_index(drop=True)

    annual = pd.concat(
        annual_tables,
        ignore_index=True,
    )

    actor_details = pd.concat(
        actor_tables,
        ignore_index=True,
    )

    actor_details = actor_details.sort_values(
        by=[
            "country",
            "recurrent",
            "event_count",
            "years_active",
        ],
        ascending=[
            True,
            False,
            False,
            False,
        ],
    ).reset_index(drop=True)

    return summary, annual, actor_details


def save_formula_a_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
    actor_details: pd.DataFrame,
) -> tuple[Path, Path, Path]:
    """Guarda los resultados en outputs/."""
    ensure_directories()

    summary_path = (
        OUTPUT_DIR
        / "centralizacion_formula_a_resumen.csv"
    )

    annual_path = (
        OUTPUT_DIR
        / "centralizacion_formula_a_anual.csv"
    )

    actors_path = (
        OUTPUT_DIR
        / "centralizacion_formula_a_actores.csv"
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

    actor_details.to_csv(
        actors_path,
        index=False,
        encoding="utf-8-sig",
    )

    return summary_path, annual_path, actors_path


def print_summary_table(
    summary: pd.DataFrame,
) -> None:
    """Muestra un resumen compacto del ajuste V-Dem + ACLED."""
    table = Table(
        title="Centralización del Poder — Challenge ACLED"
    )

    table.add_column("País", style="bold")
    table.add_column("T V-Dem pond.", justify="right")
    table.add_column("D", justify="right")
    table.add_column("A(D)", justify="right")
    table.add_column("A - T", justify="right")
    table.add_column("Ajuste", justify="right")
    table.add_column("Índice", justify="right")

    for _, row in summary.iterrows():
        table.add_row(
            row["country"],
            f"{row['vdem_territorial_control_ponderado_2021_2025']:.2f}",
            f"{row['desafio_armado_no_estatal']:.2f}",
            f"{row['challenge_score_A']:.2f}",
            f"{row['vdem_acled_difference']:.2f}",
            f"{row['applied_vdem_adjustment_points']:.2f}",
            f"{row['centralizacion_poder_formula_a']:.2f}",
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cálculos del pilar Centralización del Poder."
    )

    parser.add_argument(
        "command",
        choices=["formula-a"],
        help="Ejecuta la fórmula A revisada.",
    )

    args = parser.parse_args()

    if args.command == "formula-a":
        summary, annual, actor_details = (
            build_formula_a_table()
        )

        summary_path, annual_path, actors_path = (
            save_formula_a_outputs(
                summary,
                annual,
                actor_details,
            )
        )

        print_summary_table(summary)

        console.print("\n[green]Archivos generados:[/green]")
        console.print(f" - {summary_path}")
        console.print(f" - {annual_path}")
        console.print(f" - {actors_path}")


if __name__ == "__main__":
    main()