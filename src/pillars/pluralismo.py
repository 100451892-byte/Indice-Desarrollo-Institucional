"""
Pilar 2: Pluralismo político.

Fórmula A acordada:

    Pluralismo = 0.80 * E + 0.20 * I

    E = 0.60 * N + 0.25 * T + 0.15 * O

    I = 100 * (0.20 * J + 0.80 * D)
    D = 0.40 * S + 0.45 * SE + 0.15 * G
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd
from rich.console import Console
from rich.table import Table

from src.config import (
    ANALYSIS_END_YEAR,
    ANALYSIS_YEARS,
    OUTPUT_DIR,
    TARGET_COUNTRIES,
)
from src.data.vdem import load_processed_vdem
from src.utils import ensure_directories


console = Console()


# -------------------------------------------------------------------
# PESOS FINALES DEL PILAR
# -------------------------------------------------------------------

STRUCTURE_WEIGHT = 0.80
INCLUSIVITY_WEIGHT = 0.20

NATIONAL_WEIGHT = 0.60
TERRITORIAL_WEIGHT = 0.25
SOCIAL_WEIGHT = 0.15

LEGAL_INCLUSION_WEIGHT = 0.20
EFFECTIVE_DISTRIBUTION_WEIGHT = 0.80

SOCIAL_GROUPS_WEIGHT = 0.40
SOCIOECONOMIC_WEIGHT = 0.45
GENDER_WEIGHT = 0.15


# -------------------------------------------------------------------
# ARQUITECTURA NACIONAL
# -------------------------------------------------------------------

# Ruta multipartidista:
# cámara elegida + calidad electoral + capacidad legislativa.
MULTIPARTY_ROUTE_ELECTED_WEIGHT = 0.30
MULTIPARTY_ROUTE_ELECTION_QUALITY_WEIGHT = 0.25
MULTIPARTY_ROUTE_LEGISLATIVE_WEIGHT = 0.45

# Ruta colectiva no competitiva:
# no utiliza calidad electoral nacional, porque no es necesariamente
# el mecanismo que construye la representación del sistema.
COLLECTIVE_ROUTE_ELECTED_WEIGHT = 0.40
COLLECTIVE_ROUTE_LEGISLATIVE_WEIGHT = 0.60

LEGISLATES_WEIGHT = 0.60
INTRODUCES_BILLS_WEIGHT = 0.25
COMMITTEES_WEIGHT = 0.15

COLLECTIVE_ROUTE_WEIGHT = 0.75
COLLECTIVE_DECISION_WEIGHT = 0.25

# En v2elmulpar_ord, 2 significa que al menos una oposición real
# puede competir, aunque sea bajo restricciones fuertes.
MULTIPARTY_THRESHOLD = 3.0

NATIONAL_ARCHITECTURE_OVERRIDES = {
    "CHN": "colectiva_no_competitiva",
    "MMR": "colectiva_no_competitiva",
}

# -------------------------------------------------------------------
# REPRESENTACIÓN TERRITORIAL
# -------------------------------------------------------------------

TERRITORIAL_ELECTED_WEIGHT = 0.70
TERRITORIAL_ELECTION_QUALITY_WEIGHT = 0.30

# Challenger solo descendente.
TERRITORIAL_CHALLENGER_MAX_PENALTY = 0.45
TERRITORIAL_CHALLENGER_PENALTY_UNTIL = 3.0


# -------------------------------------------------------------------
# REPRESENTACIÓN SOCIAL Y CONSULTIVA
# -------------------------------------------------------------------

CSO_AUTONOMY_WEIGHT = 0.40
CSO_CONSULTATION_WEIGHT = 0.45
CSO_PARTICIPATION_WEIGHT = 0.15


# -------------------------------------------------------------------
# COLUMNAS V-DEM
# -------------------------------------------------------------------

# La categoría multipartidista es anual: nunca se arrastra.
# Solo se conserva temporalmente la calidad de la última elección.
ELECTION_QUALITY_COLUMNS = [
    "v2elfrfair_osp",
    "v2elffelr_osp",
]

# Evita usar una elección histórica como evidencia actual.
MAX_ELECTORAL_CARRY_FORWARD_YEARS = 6

COLLECTIVE_CONTROL_COLUMNS = {
    "v2exctlhs_2": "HOS_partido_gobernante",
    "v2exctlhs_3": "HOS_consejo_real",
    "v2exctlhs_4": "HOS_militares",
    "v2exctlhs_5": "HOS_organo_religioso",
    "v2exctlhs_6": "HOS_consejo_tribal_etnico",
    "v2exctlhg_2": "HOG_partido_gobernante",
    "v2exctlhg_3": "HOG_consejo_real",
    "v2exctlhg_4": "HOG_militares",
    "v2exctlhg_6": "HOG_organo_religioso",
    "v2exctlhg_7": "HOG_consejo_tribal_etnico",
}

REQUIRED_COLUMNS = [
    "country_name",
    "country_text_id",
    "year",

    "v2elmulpar_ord",
    "v2psbars_osp",
    "v2psparban_osp",
    "v2psoppaut_osp",

    "v2lgello",
    "v2lginello",
    "v2elfrfair_osp",
    "v2lglegplo_osp",
    "v2lgintblo",
    "v2lgcomslo_osp",

    *COLLECTIVE_CONTROL_COLUMNS.keys(),

    "v2elreggov",
    "v2elsrgel",
    "v2elrgpwr_osp",
    "v2ellocgov",
    "v2ellocelc",
    "v2ellocpwr_osp",
    "v2elffelr_osp",

    "v2cseeorgs_osp",
    "v2csreprss_osp",
    "v2cscnsult_osp",
    "v2csprtcpt_osp",

    "v2elrstrct",
    "v2elrsthog",
    "v2elrsthos",
    "v2pepwrsoc_osp",
    "v2pepwrses_osp",
    "v2pepwrgen_osp",
]


# -------------------------------------------------------------------
# FUNCIONES AUXILIARES
# -------------------------------------------------------------------

def to_numeric(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def normalize_original_scale(
    values: pd.Series,
    maximum: float,
) -> pd.Series:
    if maximum <= 0:
        raise ValueError("El máximo de la escala debe ser mayor que cero.")

    return (to_numeric(values) / maximum).clip(0.0, 1.0)


def normalize_binary(values: pd.Series) -> pd.Series:
    return to_numeric(values).clip(0.0, 1.0)


def weighted_geometric_mean(
    dataframe: pd.DataFrame,
    weights: Mapping[str, float],
) -> pd.Series:
    """
    Media geométrica ponderada de columnas normalizadas entre 0 y 1.

    Una ausencia se trata como 0: no puede compensarse una condición
    necesaria ausente con otra condición muy alta.
    """
    if not weights:
        raise ValueError(
            "La media geométrica requiere al menos una columna."
        )

    total_weight = sum(weights.values())

    if total_weight <= 0:
        raise ValueError(
            "La suma de pesos debe ser positiva."
        )

    selected = pd.DataFrame(index=dataframe.index)

    for column in weights:
        selected[column] = (
            to_numeric(dataframe[column])
            .fillna(0.0)
            .clip(0.0, 1.0)
        )

    has_zero = selected.le(0.0).any(axis=1)
    log_sum = pd.Series(0.0, index=dataframe.index)

    for column, weight in weights.items():
        safe_values = selected[column].clip(lower=1e-12)
        log_sum += weight * np.log(safe_values)

    result = np.exp(log_sum / total_weight)

    return result.where(~has_zero, 0.0)


def elected_structure_score(values: pd.Series) -> pd.Series:
    """
    Convierte v2elsrgel/v2ellocelc:

    0 = sin cargos electos
    0.5 = solo ejecutivo elegido
    1 = asamblea elegida, con o sin ejecutivo
    """
    numeric = to_numeric(values)

    return pd.Series(
        np.select(
            [
                numeric.isin([1, 3]),
                numeric.isin([2, 4, 5]),
            ],
            [
                0.5,
                1.0,
            ],
            default=0.0,
        ),
        index=values.index,
        dtype=float,
    )


def territorial_challenger(
    relative_power: pd.Series,
) -> pd.Series:
    """
    P >= 3: sin penalización
    P = 2: -15%
    P = 1: -30%
    P = 0: -45%
    """
    power = (
        to_numeric(relative_power)
        .fillna(0.0)
        .clip(0.0, 4.0)
    )

    dependence = (
        (
            TERRITORIAL_CHALLENGER_PENALTY_UNTIL
            - power
        )
        / TERRITORIAL_CHALLENGER_PENALTY_UNTIL
    ).clip(lower=0.0, upper=1.0)

    return (
        1.0
        - TERRITORIAL_CHALLENGER_MAX_PENALTY
        * dependence
    )

def last_observation_carried_forward(
    dataframe: pd.DataFrame,
    columns: Iterable[str],
    max_age_years: int,
) -> pd.DataFrame:
    """
    Conserva hacia delante el último dato electoral disponible, pero solo
    durante un número limitado de años.

    Si el último dato tiene más años que max_age_years, se vuelve NA.
    Después, las fórmulas lo tratarán como 0, evitando casos como
    China 1949 -> 2025.

    También guarda:
    - *_source_year: año real del dato utilizado.
    - *_age_years: antigüedad del dato utilizado.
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
            - carried_source_year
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


def select_target_countries(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    country_codes = {
        country["vdem_code"]
        for country in TARGET_COUNTRIES
    }

    result = dataframe[
        dataframe["country_text_id"].isin(country_codes)
        & dataframe["year"].isin(ANALYSIS_YEARS)
    ].copy()

    display_names = {
        country["vdem_code"]: country["display_name"]
        for country in TARGET_COUNTRIES
    }

    result["country"] = result["country_text_id"].map(
        display_names
    )

    return (
        result
        .sort_values(["country", "year"])
        .reset_index(drop=True)
    )


def safe_score(value: object) -> str:
    if pd.isna(value):
        return "N/D"

    return f"{float(value):.2f}"


# -------------------------------------------------------------------
# ARQUITECTURA NACIONAL
# -------------------------------------------------------------------

def calculate_legislative_route(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    result["route_elected_E"] = (
        (
            to_numeric(result["v2lgello"]).fillna(0.0)
            + to_numeric(result["v2lginello"]).fillna(0.0)
        )
        / 100.0
    ).clip(0.0, 1.0)

    result["route_election_quality_F"] = (
        normalize_original_scale(
            result["v2elfrfair_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["route_legislates_A"] = (
        normalize_original_scale(
            result["v2lglegplo_osp"],
            maximum=2.0,
        )
        .fillna(0.0)
    )

    result["route_introduces_bills_I"] = (
        normalize_binary(result["v2lgintblo"])
        .fillna(0.0)
    )

    result["route_committees_K"] = (
        normalize_original_scale(
            result["v2lgcomslo_osp"],
            maximum=3.0,
        )
        .fillna(0.0)
    )

    result["route_legislative_L"] = (
        LEGISLATES_WEIGHT
        * result["route_legislates_A"]
        + INTRODUCES_BILLS_WEIGHT
        * result["route_introduces_bills_I"]
        + COMMITTEES_WEIGHT
        * result["route_committees_K"]
    )

    # Ruta para sistemas multipartidistas:
    # la calidad de la elección nacional forma parte esencial del mecanismo.
    result["route_multipartidista_RM"] = weighted_geometric_mean(
        result,
        {
            "route_elected_E": MULTIPARTY_ROUTE_ELECTED_WEIGHT,
            "route_election_quality_F": (
                MULTIPARTY_ROUTE_ELECTION_QUALITY_WEIGHT
            ),
            "route_legislative_L": (
                MULTIPARTY_ROUTE_LEGISLATIVE_WEIGHT
            ),
        },
    )

    # Ruta para sistemas colectivos no competitivos:
    # no se usa la calidad electoral nacional, porque el canal de
    # representación no depende necesariamente de competencia electoral.
    result["route_colectiva_RC"] = weighted_geometric_mean(
        result,
        {
            "route_elected_E": COLLECTIVE_ROUTE_ELECTED_WEIGHT,
            "route_legislative_L": COLLECTIVE_ROUTE_LEGISLATIVE_WEIGHT,
        },
    )

    return result


def calculate_national_architecture(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = calculate_legislative_route(dataframe)

    result["party_barriers_B"] = (
        normalize_original_scale(
            result["v2psbars_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["party_ban_absence_Ap"] = (
        normalize_original_scale(
            result["v2psparban_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["party_opposition_autonomy_U"] = (
        normalize_original_scale(
            result["v2psoppaut_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["party_openness_P"] = weighted_geometric_mean(
        result,
        {
            "party_barriers_B": 1.0,
            "party_ban_absence_Ap": 1.0,
            "party_opposition_autonomy_U": 1.0,
        },
    )

    result["national_multipartidista_NM"] = (
        100.0
        * np.sqrt(
            result["party_openness_P"]
            * result["route_multipartidista_RM"]
        )
    )

    control_columns = list(
        COLLECTIVE_CONTROL_COLUMNS.keys()
    )

    control_values = result[control_columns].apply(
        to_numeric
    )

    result["collective_control_C"] = (
        control_values
        .max(axis=1, skipna=True)
        .clip(0.0, 1.0)
    )

    source_column = (
        control_values
        .fillna(-1.0)
        .idxmax(axis=1)
    )

    result["collective_control_source"] = source_column.map(
        COLLECTIVE_CONTROL_COLUMNS
    )

    result.loc[
        result["collective_control_C"]
        .fillna(0.0)
        .le(0.0),
        "collective_control_source",
    ] = "ninguno"

    result["national_colectiva_NC"] = 100.0 * (
        COLLECTIVE_ROUTE_WEIGHT
        * result["route_colectiva_RC"]
        + COLLECTIVE_DECISION_WEIGHT
        * result["collective_control_C"].fillna(0.0)
    )

    multiparty_category = to_numeric(
        result["v2elmulpar_ord"]
    )

    classification_from_vdem = pd.Series(
        np.select(
            [
                multiparty_category.ge(
                    MULTIPARTY_THRESHOLD
                ),
                multiparty_category.notna(),
            ],
            [
                "multipartidista",
                "colectiva_no_competitiva",
            ],
            default="sin_clasificar",
        ),
        index=result.index,
    )

    classification_override = result["country_text_id"].map(
        NATIONAL_ARCHITECTURE_OVERRIDES
    )

    result["national_architecture_type"] = (
        classification_override
        .fillna(classification_from_vdem)
    )

    result["national_architecture_classification_source"] = np.where(
        classification_override.notna(),
        "ajuste_analitico",
        "v2elmulpar_ord",
    )

    result["national_architecture_N"] = np.select(
        [
            result["national_architecture_type"].eq(
                "multipartidista"
            ),
            result["national_architecture_type"].eq(
                "colectiva_no_competitiva"
            ),
        ],
        [
            result["national_multipartidista_NM"],
            result["national_colectiva_NC"],
        ],
        default=np.nan,
    )

    return result


# -------------------------------------------------------------------
# REPRESENTACIÓN TERRITORIAL
# -------------------------------------------------------------------

def calculate_territorial_representation(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    result["subnational_election_quality_Fs"] = (
        normalize_original_scale(
            result["v2elffelr_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["regional_elected_Er"] = elected_structure_score(
        result["v2elsrgel"]
    )

    result["regional_base_Tr"] = weighted_geometric_mean(
        result,
        {
            "regional_elected_Er": (
                TERRITORIAL_ELECTED_WEIGHT
            ),
            "subnational_election_quality_Fs": (
                TERRITORIAL_ELECTION_QUALITY_WEIGHT
            ),
        },
    )

    result["regional_relative_power_Pr"] = (
        to_numeric(result["v2elrgpwr_osp"])
        .fillna(0.0)
        .clip(0.0, 4.0)
    )

    result["regional_challenger"] = territorial_challenger(
        result["regional_relative_power_Pr"]
    )

    result["regional_score_Tr"] = 100.0 * (
        result["regional_base_Tr"]
        * result["regional_challenger"]
    )

    result["local_elected_El"] = elected_structure_score(
        result["v2ellocelc"]
    )

    result["local_base_Tl"] = weighted_geometric_mean(
        result,
        {
            "local_elected_El": (
                TERRITORIAL_ELECTED_WEIGHT
            ),
            "subnational_election_quality_Fs": (
                TERRITORIAL_ELECTION_QUALITY_WEIGHT
            ),
        },
    )

    result["local_relative_power_Pl"] = (
        to_numeric(result["v2ellocpwr_osp"])
        .fillna(0.0)
        .clip(0.0, 4.0)
    )

    result["local_challenger"] = territorial_challenger(
        result["local_relative_power_Pl"]
    )

    result["local_score_Tl"] = 100.0 * (
        result["local_base_Tl"]
        * result["local_challenger"]
    )

    regional_exists = (
        to_numeric(result["v2elreggov"])
        .fillna(0.0)
        .gt(0.0)
    )

    local_exists = (
        to_numeric(result["v2ellocgov"])
        .fillna(0.0)
        .gt(0.0)
    )

    level_count = (
        regional_exists.astype(float)
        + local_exists.astype(float)
    )

    score_sum = (
        regional_exists.astype(float)
        * result["regional_score_Tr"]
        + local_exists.astype(float)
        * result["local_score_Tl"]
    )

    result["territorial_representation_T"] = np.where(
        level_count.gt(0.0),
        score_sum / level_count,
        0.0,
    )

    return result


# -------------------------------------------------------------------
# REPRESENTACIÓN SOCIAL Y CONSULTIVA
# -------------------------------------------------------------------

def calculate_social_consultative_representation(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    result["cso_entry_exit_Eo"] = (
        normalize_original_scale(
            result["v2cseeorgs_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["cso_repression_absence_Ro"] = (
        normalize_original_scale(
            result["v2csreprss_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["cso_autonomy_A"] = weighted_geometric_mean(
        result,
        {
            "cso_entry_exit_Eo": 1.0,
            "cso_repression_absence_Ro": 1.0,
        },
    )

    result["cso_consultation_Q"] = (
        normalize_original_scale(
            result["v2cscnsult_osp"],
            maximum=2.0,
        )
        .fillna(0.0)
    )

    result["cso_participation_B"] = (
        normalize_original_scale(
            result["v2csprtcpt_osp"],
            maximum=3.0,
        )
        .fillna(0.0)
    )

    result["social_consultative_O"] = (
        100.0
        * weighted_geometric_mean(
            result,
            {
                "cso_autonomy_A": CSO_AUTONOMY_WEIGHT,
                "cso_consultation_Q": (
                    CSO_CONSULTATION_WEIGHT
                ),
                "cso_participation_B": (
                    CSO_PARTICIPATION_WEIGHT
                ),
            },
        )
    )

    return result


# -------------------------------------------------------------------
# INCLUSIVIDAD DE LA REPRESENTACIÓN
# -------------------------------------------------------------------

def calculate_representation_inclusivity(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = dataframe.copy()

    result["legal_legislative_Jl"] = (
        normalize_binary(result["v2elrstrct"])
        .fillna(0.0)
    )

    result["legal_hog_Jh"] = (
        normalize_binary(result["v2elrsthog"])
        .fillna(0.0)
    )

    result["legal_hos_Js"] = (
        normalize_binary(result["v2elrsthos"])
        .fillna(0.0)
    )

    result["legal_inclusion_J"] = (
        0.70 * result["legal_legislative_Jl"]
        + 0.15 * result["legal_hog_Jh"]
        + 0.15 * result["legal_hos_Js"]
    )

    result["distribution_social_groups_S"] = (
        normalize_original_scale(
            result["v2pepwrsoc_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["distribution_socioeconomic_SE"] = (
        normalize_original_scale(
            result["v2pepwrses_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["distribution_gender_G"] = (
        normalize_original_scale(
            result["v2pepwrgen_osp"],
            maximum=4.0,
        )
        .fillna(0.0)
    )

    result["effective_distribution_D"] = (
        SOCIAL_GROUPS_WEIGHT
        * result["distribution_social_groups_S"]
        + SOCIOECONOMIC_WEIGHT
        * result["distribution_socioeconomic_SE"]
        + GENDER_WEIGHT
        * result["distribution_gender_G"]
    )

    result["representation_inclusivity_I"] = 100.0 * (
        LEGAL_INCLUSION_WEIGHT
        * result["legal_inclusion_J"]
        + EFFECTIVE_DISTRIBUTION_WEIGHT
        * result["effective_distribution_D"]
    )

    return result


# -------------------------------------------------------------------
# CÁLCULO COMPLETO
# -------------------------------------------------------------------

def calculate_pluralism(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    result = calculate_national_architecture(dataframe)
    result = calculate_territorial_representation(result)
    result = calculate_social_consultative_representation(
        result
    )
    result = calculate_representation_inclusivity(result)

    result["representation_structure_E"] = (
        NATIONAL_WEIGHT
        * result["national_architecture_N"]
        + TERRITORIAL_WEIGHT
        * result["territorial_representation_T"]
        + SOCIAL_WEIGHT
        * result["social_consultative_O"]
    )

    result["pluralismo_formula_a"] = (
        STRUCTURE_WEIGHT
        * result["representation_structure_E"]
        + INCLUSIVITY_WEIGHT
        * result["representation_inclusivity_I"]
    ).clip(lower=0.0, upper=100.0)

    return result


# -------------------------------------------------------------------
# SALIDAS
# -------------------------------------------------------------------

def validate_processed_vdem(
    dataframe: pd.DataFrame,
) -> None:
    missing = [
        column
        for column in REQUIRED_COLUMNS
        if column not in dataframe.columns
    ]

    if missing:
        raise ValueError(
            "Faltan variables V-Dem necesarias para el pilar "
            f"de pluralismo: {missing}.\n"
            "Actualiza src/data/vdem_variables.py y ejecuta:\n"
            "python -m src.data.vdem prepare"
        )


def build_formula_a_table() -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    raw = load_processed_vdem()

    validate_processed_vdem(raw)

    working = raw[REQUIRED_COLUMNS].copy()

    working["year"] = to_numeric(
        working["year"]
    ).astype("Int64")

    for column in REQUIRED_COLUMNS:
        if column not in {
            "country_name",
            "country_text_id",
            "year",
        }:
            working[column] = to_numeric(
                working[column]
            )

    # La clasificación multipartidista es anual: se utiliza tal cual aparece
    # en V-Dem y no se arrastra desde un año previo.
    working["v2elmulpar_ord_source_year"] = working["year"].where(
        working["v2elmulpar_ord"].notna()
    )

    # La calidad electoral sí puede mantenerse entre elecciones, pero solo
    # durante seis años como máximo.
    working = last_observation_carried_forward(
        working,
        ELECTION_QUALITY_COLUMNS,
        max_age_years=MAX_ELECTORAL_CARRY_FORWARD_YEARS,
    )

    annual = select_target_countries(working)

    annual = calculate_pluralism(annual)

    annual = (
        annual
        .sort_values(["country", "year"])
        .reset_index(drop=True)
    )

    summary_columns = [
        "country",
        "country_text_id",
        "year",
        "national_architecture_type",
        "national_architecture_classification_source",
        "national_architecture_N",
        "territorial_representation_T",
        "social_consultative_O",
        "representation_structure_E",
        "legal_inclusion_J",
        "effective_distribution_D",
        "representation_inclusivity_I",
        "pluralismo_formula_a",
    ]

    summary = annual.loc[
        annual["year"].eq(ANALYSIS_END_YEAR),
        summary_columns,
    ].copy()

    summary = (
        summary
        .sort_values(
            "pluralismo_formula_a",
            ascending=False,
            na_position="last",
        )
        .reset_index(drop=True)
    )

    collective_columns = [
        "country",
        "country_text_id",
        "year",
        "national_architecture_type",
        "v2elmulpar_ord",
        "v2elmulpar_ord_source_year",

        # Componentes de la ruta colectiva.
        "route_elected_E",
        "route_legislative_L",
        "route_colectiva_RC",

        # Componente no legislativo.
        "collective_control_C",
        "collective_control_source",

        # Resultado que utiliza la fórmula colectiva.
        "national_colectiva_NC",

        *COLLECTIVE_CONTROL_COLUMNS.keys(),
    ]

    collective_detail = annual[
        collective_columns
    ].copy()

    collective_detail = (
        collective_detail
        .sort_values(["country", "year"])
        .reset_index(drop=True)
    )

    return summary, annual, collective_detail


def save_formula_a_outputs(
    summary: pd.DataFrame,
    annual: pd.DataFrame,
    collective_detail: pd.DataFrame,
) -> tuple[Path, Path, Path]:
    ensure_directories()

    summary_path = (
        OUTPUT_DIR
        / "pluralismo_formula_a_resumen.csv"
    )

    annual_path = (
        OUTPUT_DIR
        / "pluralismo_formula_a_anual.csv"
    )

    collective_path = (
        OUTPUT_DIR
        / "pluralismo_formula_a_control_colectivo.csv"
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

    collective_detail.to_csv(
        collective_path,
        index=False,
        encoding="utf-8-sig",
    )

    return summary_path, annual_path, collective_path


def print_summary_table(
    summary: pd.DataFrame,
) -> None:
    table = Table(
        title="Pluralismo político — Fórmula A"
    )

    table.add_column("País", style="bold")
    table.add_column("Canal nacional", style="cyan")
    table.add_column("N", justify="right")
    table.add_column("T", justify="right")
    table.add_column("O", justify="right")
    table.add_column("E", justify="right")
    table.add_column("I", justify="right")
    table.add_column(
        "Pluralismo",
        justify="right",
        style="bold green",
    )

    for _, row in summary.iterrows():
        table.add_row(
            str(row["country"]),
            str(row["national_architecture_type"]),
            safe_score(row["national_architecture_N"]),
            safe_score(row["territorial_representation_T"]),
            safe_score(row["social_consultative_O"]),
            safe_score(row["representation_structure_E"]),
            safe_score(row["representation_inclusivity_I"]),
            safe_score(row["pluralismo_formula_a"]),
        )

    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cálculos del pilar Pluralismo político.",
    )

    parser.add_argument(
        "command",
        choices=["formula-a"],
        help="Ejecuta la primera fórmula acordada del pilar.",
    )

    args = parser.parse_args()

    if args.command == "formula-a":
        summary, annual, collective_detail = (
            build_formula_a_table()
        )

        summary_path, annual_path, collective_path = (
            save_formula_a_outputs(
                summary,
                annual,
                collective_detail,
            )
        )

        print_summary_table(summary)

        console.print(
            "\n[green]Archivos generados:[/green]"
        )
        console.print(f" - {summary_path}")
        console.print(f" - {annual_path}")
        console.print(f" - {collective_path}")


if __name__ == "__main__":
    main()