"""
Exporta las tablas necesarias para redactar los seis pilares del índice.

Las puntuaciones se obtienen llamando directamente a las funciones de cada
pilar. El archivo no replica ni recalcula fórmulas de forma independiente.
Todas las etiquetas del libro se localizan al español únicamente al exportar,
sin modificar los datos procesados ni la lógica interna de la herramienta.

Uso:
    python -m src.exportar_tablas_memoria

Salida por defecto:
    outputs/tablas_memoria_pilares.xlsx
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable, Mapping

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from src.config import ANALYSIS_END_YEAR, OUTPUT_DIR
from src import indice_final
from src.pillars import centralizacion_poder as centralizacion
from src.pillars import competencia_mercados as competencia
from src.pillars import control_poder_elites as control
from src.pillars import incentivos_economicos as incentivos
from src.pillars import libertad_expresion as expresion
from src.pillars import pluralismo
from src.utils import ensure_directories


PERIODO = "2021--2025"

COUNTRY_NAMES_ES = {
    "Argentina": "Argentina",
    "China": "China",
    "Colombia": "Colombia",
    "Indonesia": "Indonesia",
    "Malaysia": "Malasia",
    "Myanmar": "Myanmar",
    "Nigeria": "Nigeria",
    "South Africa": "Sudáfrica",
    "Spain": "España",
    "United States": "Estados Unidos",
    "Vietnam": "Vietnam",
}

# Traducciones de categorías internas que pueden aparecer en las tablas.
# Se aplican solo al libro Excel final.
# Campos internos que los módulos calculan en escala 0--1.
# Solo se reescalan para su presentación en las tablas de la memoria;
# los cálculos originales de los pilares permanecen intactos.
UNIT_INTERVAL_SCORE_COLUMNS = {
    # Centralización del poder
    "C_recurrent_event_coverage",

    # Pluralismo: arquitectura nacional
    "party_barriers_B",
    "party_ban_absence_Ap",
    "party_opposition_autonomy_U",
    "party_openness_P",
    "route_elected_E",
    "route_election_quality_F",
    "route_legislates_A",
    "route_introduces_bills_I",
    "route_committees_K",
    "route_legislative_L",
    "route_multipartidista_RM",
    "route_colectiva_RC",
    "collective_control_C",

    # Pluralismo: representación territorial
    "regional_elected_Er",
    "subnational_election_quality_Fs",
    "regional_base_Tr",
    "regional_challenger",
    "local_elected_El",
    "local_base_Tl",
    "local_challenger",

    # Pluralismo: representación social y consultiva
    "cso_entry_exit_Eo",
    "cso_repression_absence_Ro",
    "cso_autonomy_A",
    "cso_consultation_Q",
    "cso_participation_B",

    # Pluralismo: inclusividad de la representación
    "legal_legislative_Jl",
    "legal_hog_Jh",
    "legal_hos_Js",
    "legal_inclusion_J",
    "distribution_social_groups_S",
    "distribution_socioeconomic_SE",
    "distribution_gender_G",
    "effective_distribution_D",
}

# Variables ordinales V-Dem que intervienen en la fórmula de pluralismo y
# cuya escala máxima original es 4. Su presentación se homogeneiza a 0--100.
ORDINAL_FOUR_POINT_SCORE_COLUMNS = {
    "regional_relative_power_Pr",
    "local_relative_power_Pl",
}

VALUE_TRANSLATIONS = {
    "multipartidista": "Multipartidista",
    "colectiva_no_competitiva": "Colectiva no competitiva",
    "sin_clasificar": "Sin clasificar",
    "ajuste_analitico": "Ajuste analítico",
    "v2elmulpar_ord": "Clasificación V-Dem",
    "ninguno": "Ninguna institución decisoria identificada",
    "HOS_partido_gobernante": "Partido gobernante, jefatura de Estado",
    "HOS_consejo_real": "Consejo real, jefatura de Estado",
    "HOS_militares": "Fuerzas armadas, jefatura de Estado",
    "HOS_organo_religioso": "Órgano religioso, jefatura de Estado",
    "HOS_consejo_tribal_etnico": "Consejo tribal o étnico, jefatura de Estado",
    "HOG_partido_gobernante": "Partido gobernante, jefatura de gobierno",
    "HOG_consejo_real": "Consejo real, jefatura de gobierno",
    "HOG_militares": "Fuerzas armadas, jefatura de gobierno",
    "HOG_organo_religioso": "Órgano religioso, jefatura de gobierno",
    "HOG_consejo_tribal_etnico": "Consejo tribal o étnico, jefatura de gobierno",
    "rebel group": "Grupo rebelde",
    "political militia": "Milicia política",
    "identity militia": "Milicia identitaria",
    "external/other forces": "Fuerzas externas u otras",
    "upward": "Al alza",
    "downward": "A la baja",
    "neutral": "Sin ajuste",
    True: "Sí",
    False: "No",
}

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(color="FFFFFF", bold=True)
TABLE_STYLE = TableStyleInfo(
    name="TableStyleMedium2",
    showFirstColumn=False,
    showLastColumn=False,
    showRowStripes=True,
    showColumnStripes=False,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Exporta a Excel las tablas de resultados de los pilares."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_DIR / "tablas_memoria_pilares.xlsx",
        help="Ruta del libro Excel de salida.",
    )
    return parser.parse_args()


def require_columns(
    dataframe: pd.DataFrame,
    columns: Iterable[str],
    context: str,
) -> None:
    missing = [column for column in columns if column not in dataframe.columns]
    if missing:
        raise KeyError(
            f"Faltan columnas para exportar '{context}': {missing}. "
            "Revisa que los módulos de los pilares estén actualizados."
        )


def scale_visible_scores_to_100(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Convierte a 0--100 los componentes internos calculados en 0--1.

    Las tasas, recuentos, años y multiplicadores técnicos se conservan en
    su unidad original. Esta función afecta únicamente a las variables que
    forman parte de las fórmulas de puntuación y que se muestran en tablas.
    """
    result = dataframe.copy()

    for column in UNIT_INTERVAL_SCORE_COLUMNS:
        if column not in result.columns:
            continue

        values = pd.to_numeric(result[column], errors="coerce")
        invalid = values.dropna().loc[~values.dropna().between(0.0, 1.0)]
        if not invalid.empty:
            raise ValueError(
                f"La columna '{column}' debía estar en escala 0--1 antes "
                "de exportarla en escala 0--100."
            )

        result[column] = 100.0 * values

    for column in ORDINAL_FOUR_POINT_SCORE_COLUMNS:
        if column not in result.columns:
            continue

        values = pd.to_numeric(result[column], errors="coerce")
        invalid = values.dropna().loc[~values.dropna().between(0.0, 4.0)]
        if not invalid.empty:
            raise ValueError(
                f"La columna '{column}' debía estar en escala 0--4 antes "
                "de exportarla en escala 0--100."
            )

        result[column] = 25.0 * values

    return result


def localize_values(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Traduce países y categorías visibles sin alterar los datos de origen."""
    result = dataframe.copy()

    if "País" in result.columns:
        result["País"] = result["País"].replace(COUNTRY_NAMES_ES)

    return result.replace(VALUE_TRANSLATIONS)


def select_and_rename(
    dataframe: pd.DataFrame,
    columns: Mapping[str, str],
    context: str,
    sort_by: str | None = None,
    ascending: bool = False,
) -> pd.DataFrame:
    """Selecciona columnas, aplica etiquetas en español y ordena el resultado."""
    require_columns(dataframe, columns.keys(), context)

    scaled_dataframe = scale_visible_scores_to_100(dataframe)
    result = scaled_dataframe.loc[:, list(columns.keys())].copy()
    result = result.rename(columns=columns)
    result = localize_values(result)

    if sort_by is not None:
        if sort_by not in result.columns:
            raise KeyError(
                f"La columna de ordenación '{sort_by}' no existe en '{context}'."
            )
        result = result.sort_values(
            sort_by,
            ascending=ascending,
            na_position="last",
        )
    elif "País" in result.columns:
        result = result.sort_values("País")

    return result.reset_index(drop=True)


def compact_annual_table(
    annual: pd.DataFrame,
    columns: Mapping[str, str],
    context: str,
) -> pd.DataFrame:
    result = select_and_rename(
        annual,
        columns,
        context,
        sort_by="País",
        ascending=True,
    )

    if "Año" in result.columns:
        result = result.sort_values(["País", "Año"], na_position="last")

    return result.reset_index(drop=True)


def safe_sheet_name(name: str) -> str:
    return re.sub(r"[\\/*?:\[\]]", "_", name)[:31]


def excel_table_name(sheet_name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", sheet_name)
    return f"tbl_{clean}"[:250]


def set_column_widths(worksheet) -> None:
    for column_cells in worksheet.columns:
        letter = get_column_letter(column_cells[0].column)
        maximum = max(
            len("" if cell.value is None else str(cell.value))
            for cell in column_cells
        )
        worksheet.column_dimensions[letter].width = min(max(maximum + 2, 11), 42)


def format_worksheet(worksheet, table_name: str) -> None:
    if worksheet.max_row < 1 or worksheet.max_column < 1:
        return

    worksheet.freeze_panes = "A2"
    worksheet.sheet_view.showGridLines = False
    worksheet.auto_filter.ref = worksheet.dimensions

    headers = {}
    for cell in worksheet[1]:
        headers[cell.column] = str(cell.value or "")
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

    worksheet.row_dimensions[1].height = 34

    for row in worksheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            header = headers[cell.column]

            if isinstance(cell.value, float):
                if "Población" in header:
                    cell.number_format = "#,##0"
                elif header == "Año" or header.startswith("Año "):
                    cell.number_format = "0"
                else:
                    cell.number_format = "0.00"

    set_column_widths(worksheet)

    if worksheet.max_row >= 2:
        table = Table(
            displayName=excel_table_name(table_name),
            ref=worksheet.dimensions,
        )
        table.tableStyleInfo = TABLE_STYLE
        worksheet.add_table(table)


def write_sheet(
    writer: pd.ExcelWriter,
    sheet_name: str,
    dataframe: pd.DataFrame,
) -> None:
    safe_name = safe_sheet_name(sheet_name)
    dataframe.to_excel(writer, sheet_name=safe_name, index=False)
    format_worksheet(writer.sheets[safe_name], safe_name)


def formulas_sheet() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Pilar": "1. Centralización del poder",
                "Sección": "Control territorial y desafío armado",
                "Fórmula": (
                    "T = Σ λ_t·v2svstterr_t; "
                    "C se muestra en escala 0--100 y "
                    "M(C) = 0,25 + 0,75C/100; "
                    "D = M(C)(0,50E + 0,50F); "
                    "A(D) = 105[1 - (D/100)^1,25] si D < 100, "
                    "y 0 si D >= 100; "
                    "Centralización = T + "
                    "clip[0,50(A(D)-T), -0,40T, min(0,40T, 100-T)]."
                ),
            },
            {
                "Pilar": "2. Pluralismo político",
                "Sección": "Resultado final",
                "Fórmula": "Pluralismo = 0,80E + 0,20I.",
            },
            {
                "Pilar": "2. Pluralismo político",
                "Sección": "Estructura e inclusividad",
                "Fórmula": (
                    "E = 0,60N + 0,25T + 0,15O; I = 0,20J + 0,80D; "
                    "D = 0,40S + 0,45SE + 0,15G. Todas las variables "
                    "puntuables de esta sección se presentan en escala 0--100."
                ),
            },
            {
                "Pilar": "3. Libertad de expresión",
                "Sección": "Resultado final",
                "Fórmula": (
                    "V = 0,50D + 0,50A; C = 0,50K + 0,50P; "
                    "R = (M + I + H + S)/4; F = 0,40V + 0,40C + 0,20R."
                ),
            },
            {
                "Pilar": "4. Incentivos económicos",
                "Sección": "Resultado final",
                "Fórmula": (
                    "P = sqrt(Pm·Pw); F = sqrt(Fm·Fw); M = sqrt(Mm·Mw); "
                    "L = 0,75F + 0,25M; I = sqrt(P·L)."
                ),
            },
            {
                "Pilar": "5. Competencia de mercados",
                "Sección": "Resultado final",
                "Fórmula": "MC = R^0,25 · F^0,10 · N^0,40 · C^0,25.",
            },
            {
                "Pilar": "6. Control sobre el poder",
                "Sección": "Resultado final",
                "Fórmula": (
                    "A = 0,30CE + 0,35JE + 0,20E + 0,15B; "
                    "G = CE^0,30 · JE^0,35 · E^0,20 · B^0,15; "
                    "CPLE = 0,65A + 0,35G."
                ),
            },
            {
                "Pilar": "Índice final",
                "Sección": "Integración de los seis pilares",
                "Fórmula": (
                    "PI = 0,40PL + 0,15LE + 0,45CPE; "
                    "w_IE = 1 - 0,50(IE/100); w_CM = 0,50(IE/100); "
                    "EI = w_IE·IE + w_CM·CM; "
                    "I = (2/3)PI + (1/3)EI; "
                    "Índice final = (CEN/100)I."
                ),
            },
        ]
    )


def index_sheet() -> pd.DataFrame:
    rows = [
        ("Referencia", "00_Fórmulas", "Fórmulas y reglas generales."),
                (
            "Índice final",
            "00_ÍndiceFinal",
            "Integración, clasificación y resultado final.",
        ),
        (
            "Índice final",
            "00_Económico_Pesos",
            "Pesos variables del bloque económico.",
        ),
        ("Centralización del poder", "01_Central_Integración", "Resultado final y ajuste ACLED."),
        ("Centralización del poder", "01_Central_Desafío", "Componentes del desafío armado no estatal."),
        (
            "Centralización del poder",
            "01_Central_Anual",
            "Control territorial V-Dem y actividad anual ACLED con pesos temporales.",
        ),
        ("Centralización del poder", "01_Central_Actores", "Actores armados y recurrencia en el periodo."),
        ("Pluralismo político", "02_Plural_Final", "Resultado final en 2025."),
        ("Pluralismo político", "02_Plural_Arquitectura", "Arquitectura nacional de representación."),
        ("Pluralismo político", "02_Plural_Territorial", "Representación regional y local."),
        ("Pluralismo político", "02_Plural_Social", "Representación social y consultiva."),
        ("Pluralismo político", "02_Plural_Inclusividad", "Inclusividad legal y distribución efectiva del poder."),
        ("Pluralismo político", "02_Plural_Anual", "Auditoría anual y años fuente de elecciones."),
        ("Pluralismo político", "02_Plural_Colectivo", "Ruta colectiva no competitiva."),
        ("Libertad de expresión", "03_Expresión_Final", "Resultado final del periodo."),
        ("Libertad de expresión", "03_Expresión_Voz", "Voz crítica."),
        ("Libertad de expresión", "03_Expresión_Canales", "Canales independientes."),
        ("Libertad de expresión", "03_Expresión_Protección", "Protección frente a censura y represalias."),
        ("Libertad de expresión", "03_Expresión_Anual", "Detalle anual completo."),
        ("Incentivos económicos", "04_Incentivos_Final", "Resultado final del periodo."),
        ("Incentivos económicos", "04_Incentivos_Propiedad", "Propiedad privada por sexo."),
        ("Incentivos económicos", "04_Incentivos_Forzoso", "Ausencia de trabajo forzoso por sexo."),
        ("Incentivos económicos", "04_Incentivos_Movilidad", "Movilidad interna por sexo."),
        ("Incentivos económicos", "04_Incentivos_Autonomía", "Autonomía laboral."),
        ("Incentivos económicos", "04_Incentivos_Anual", "Detalle anual completo."),
        ("Competencia de mercados", "05_Competencia_Final", "Resultado final del periodo."),
        ("Competencia de mercados", "05_Competencia_Entrada", "Barreras regulatorias de entrada."),
        ("Competencia de mercados", "05_Competencia_Crédito", "Acceso al crédito."),
        ("Competencia de mercados", "05_Competencia_Neutralidad", "Neutralidad competitiva."),
        ("Competencia de mercados", "05_Competencia_Anticorrupción", "Anticorrupción administrativa."),
        ("Competencia de mercados", "05_Competencia_Anual", "Detalle anual completo."),
        ("Control sobre el poder", "06_Control_Final", "Resultado final del periodo."),
        ("Control sobre el poder", "06_Control_Ejecutivo", "Controles sobre el ejecutivo."),
        ("Control sobre el poder", "06_Control_Justicia", "Independencia, cumplimiento e integridad judicial."),
        ("Control sobre el poder", "06_Control_Élites", "Restricciones a la captura por élites."),
        ("Control sobre el poder", "06_Control_BancoCentral", "Independencia del banco central."),
        ("Control sobre el poder", "06_Control_Anual", "Detalle anual completo."),
    ]
    return pd.DataFrame(rows, columns=["Pilar", "Hoja", "Contenido"])


def centralizacion_tables() -> dict[str, pd.DataFrame]:
    summary, annual, actors = centralizacion.build_formula_a_table()

    integration = select_and_rename(
        summary,
        {
            "country": "País",
            "vdem_territorial_control_ponderado_2021_2025": (
                "T. Control territorial estatal V-Dem ponderado (2021--2025)"),
            "challenge_score_A": "A(D). Puntuación compatible con ACLED",
            "vdem_acled_difference": "Diferencia ACLED menos V-Dem",
            "midpoint_adjustment_raw": "Ajuste hacia el punto medio",
            "max_vdem_adjustment_points": "Límite máximo de ajuste",
            "applied_vdem_adjustment_points": "Ajuste aplicado",
            "adjustment_mode": "Sentido del ajuste",
            "centralizacion_poder_formula_a": "Puntuación final",
        },
        "Centralización: integración final",
        sort_by="Puntuación final",
    )

    challenge = select_and_rename(
        summary,
        {
            "country": "País",
            "selected_events_2021_2025": "Eventos seleccionados (2021--2025)",
            "weighted_event_rate_5y_per_100k": "Tasa ponderada de eventos por 100.000 habitantes",
            "weighted_fatality_rate_5y_per_100k": "Tasa ponderada de fatalidades por 100.000 habitantes",
            "E_event_volume_score": "E. Volumen de eventos",
            "F_fatality_intensity_score": "F. Intensidad de fatalidades",
            "weighted_violence_base": "V. Violencia ponderada",
            "C_recurrent_event_coverage": "C. Cobertura de eventos recurrentes (0--100)",
            "recurrence_multiplier": "M(C). Multiplicador de recurrencia",
            "desafio_armado_no_estatal": "D. Desafío armado no estatal",
            "challenge_score_A": "A(D). Puntuación compatible con ACLED",
        },
        "Centralización: desafío armado",
        sort_by="D. Desafío armado no estatal",
        ascending=True,
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "population": "Población",
            "recency_weight": "Peso temporal",
            "vdem_territorial_control": (
                "T. Control territorial estatal V-Dem"
            ),
            "vdem_territorial_control_contribution": (
                "Contribución temporal de T"
            ),
            "selected_events": "Eventos seleccionados",
            "weighted_events": "Eventos ponderados",
            "weighted_fatalities": "Fatalidades ponderadas",
            "weighted_events_per_100k": "Eventos ponderados por 100.000 habitantes",
            "weighted_fatalities_per_100k": "Fatalidades ponderadas por 100.000 habitantes",
            "weighted_events_per_100k_contribution": "Contribución temporal de eventos",
            "weighted_fatalities_per_100k_contribution": "Contribución temporal de fatalidades",
        },
        "Centralización: resultados anuales",
    )

    actors_table = select_and_rename(
        actors,
        {
            "country": "País",
            "actor": "Actor",
            "actor_type": "Tipo de actor",
            "event_count": "Eventos",
            "years_active": "Años activo",
            "recurrent": "Recurrente",
            "recurrent_event_threshold": "Umbral de recurrencia",
        },
        "Centralización: actores",
        sort_by="País",
        ascending=True,
    )

    return {
        "01_Central_Integración": integration,
        "01_Central_Desafío": challenge,
        "01_Central_Anual": annual_table,
        "01_Central_Actores": actors_table,
    }


def pluralismo_tables() -> dict[str, pd.DataFrame]:
    summary, annual, collective = pluralismo.build_formula_a_table()
    final_2025 = annual.loc[annual["year"].eq(ANALYSIS_END_YEAR)].copy()

    final = select_and_rename(
        summary,
        {
            "country": "País",
            "national_architecture_type": "Tipo de arquitectura nacional",
            "national_architecture_N": "N. Arquitectura nacional",
            "territorial_representation_T": "T. Representación territorial",
            "social_consultative_O": "O. Representación social y consultiva",
            "representation_structure_E": "E. Estructura de representación",
            "legal_inclusion_J": "J. Inclusividad legal (0--100)",
            "effective_distribution_D": "D. Distribución efectiva del poder (0--100)",
            "representation_inclusivity_I": "I. Inclusividad de la representación",
            "pluralismo_formula_a": "Puntuación final",
        },
        "Pluralismo: resultado final",
        sort_by="Puntuación final",
    )

    architecture = select_and_rename(
        final_2025,
        {
            "country": "País",
            "national_architecture_type": "Tipo de arquitectura",
            "national_architecture_classification_source": "Fuente de clasificación",
            "party_barriers_B": "Barreras de entrada de partidos (0--100)",
            "party_ban_absence_Ap": "Ausencia de prohibición de partidos (0--100)",
            "party_opposition_autonomy_U": "Autonomía de la oposición (0--100)",
            "party_openness_P": "P. Apertura partidista (0--100)",
            "route_elected_E": "E. Cámara elegida (0--100)",
            "route_election_quality_F": "F. Calidad electoral nacional (0--100)",
            "route_legislative_L": "L. Capacidad legislativa (0--100)",
            "route_multipartidista_RM": "RM. Ruta multipartidista (0--100)",
            "route_colectiva_RC": "RC. Ruta colectiva (0--100)",
            "collective_control_C": "C. Control colectivo decisorio (0--100)",
            "national_architecture_N": "N. Arquitectura nacional",
        },
        "Pluralismo: arquitectura nacional",
        sort_by="País",
        ascending=True,
    )

    territorial = select_and_rename(
        final_2025,
        {
            "country": "País",
            "regional_elected_Er": "E_r. Gobierno regional elegido (0--100)",
            "subnational_election_quality_Fs": "F_s. Calidad electoral subnacional (0--100)",
            "regional_base_Tr": "B_r. Base regional (0--100)",
            "regional_relative_power_Pr": "P_r. Poder relativo regional (0--100)",
            "regional_challenger": "A_r. Ajuste regional (0--100)",
            "regional_score_Tr": "T_r. Representación regional",
            "local_elected_El": "E_l. Gobierno local elegido (0--100)",
            "local_base_Tl": "B_l. Base local (0--100)",
            "local_relative_power_Pl": "P_l. Poder relativo local (0--100)",
            "local_challenger": "A_l. Ajuste local (0--100)",
            "local_score_Tl": "T_l. Representación local",
            "territorial_representation_T": "T. Representación territorial",
        },
        "Pluralismo: representación territorial",
        sort_by="País",
        ascending=True,
    )

    social = select_and_rename(
        final_2025,
        {
            "country": "País",
            "cso_entry_exit_Eo": "Eo. Libertad de entrada y salida de OSC (0--100)",
            "cso_repression_absence_Ro": "Ro. Ausencia de represión de OSC (0--100)",
            "cso_autonomy_A": "A. Autonomía de las OSC (0--100)",
            "cso_consultation_Q": "Q. Consulta a las OSC (0--100)",
            "cso_participation_B": "B. Participación de las OSC (0--100)",
            "social_consultative_O": "O. Representación social y consultiva",
        },
        "Pluralismo: representación social",
        sort_by="País",
        ascending=True,
    )

    inclusivity = select_and_rename(
        final_2025,
        {
            "country": "País",
            "legal_legislative_Jl": "Jl. Inclusividad legal legislativa (0--100)",
            "legal_hog_Jh": "Jh. Inclusividad legal del jefe de gobierno (0--100)",
            "legal_hos_Js": "Js. Inclusividad legal del jefe de Estado (0--100)",
            "legal_inclusion_J": "J. Inclusividad legal (0--100)",
            "distribution_social_groups_S": "S. Poder de grupos sociales (0--100)",
            "distribution_socioeconomic_SE": "SE. Poder socioeconómico (0--100)",
            "distribution_gender_G": "G. Poder por género (0--100)",
            "effective_distribution_D": "D. Distribución efectiva del poder (0--100)",
            "representation_inclusivity_I": "I. Inclusividad de la representación",
        },
        "Pluralismo: inclusividad",
        sort_by="País",
        ascending=True,
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "national_architecture_type": "Tipo de arquitectura",
            "national_architecture_N": "N. Arquitectura nacional",
            "territorial_representation_T": "T. Representación territorial",
            "social_consultative_O": "O. Representación social",
            "representation_structure_E": "E. Estructura",
            "representation_inclusivity_I": "I. Inclusividad",
            "pluralismo_formula_a": "Puntuación final",
            "v2elfrfair_osp_source_year": "Año fuente de elección nacional",
            "v2elffelr_osp_source_year": "Año fuente de elección subnacional",
        },
        "Pluralismo: detalle anual",
    )

    collective_table = compact_annual_table(
        collective,
        {
            "country": "País",
            "year": "Año",
            "national_architecture_type": "Tipo de arquitectura",
            "v2elmulpar_ord": "Categoría V-Dem de multipartidismo",
            "route_elected_E": "E. Cámara elegida (0--100)",
            "route_legislative_L": "L. Capacidad legislativa (0--100)",
            "route_colectiva_RC": "RC. Ruta colectiva (0--100)",
            "collective_control_C": "C. Control colectivo decisorio (0--100)",
            "collective_control_source": "Institución decisoria dominante",
            "national_colectiva_NC": "N. Arquitectura colectiva",
        },
        "Pluralismo: control colectivo",
    )

    return {
        "02_Plural_Final": final,
        "02_Plural_Arquitectura": architecture,
        "02_Plural_Territorial": territorial,
        "02_Plural_Social": social,
        "02_Plural_Inclusividad": inclusivity,
        "02_Plural_Anual": annual_table,
        "02_Plural_Colectivo": collective_table,
    }


def expresion_tables() -> dict[str, pd.DataFrame]:
    summary, annual = expresion.build_formula_b_table()

    final = select_and_rename(
        summary,
        {
            "country": "País",
            "V_voz_critica_promedio_ponderado_2021_2025": "V. Voz crítica",
            "C_canales_independientes_promedio_ponderado_2021_2025": "C. Canales independientes",
            "R_proteccion_promedio_ponderado_2021_2025": "R. Protección",
            "libertad_expresion_formula_b": "Puntuación final",
        },
        "Libertad de expresión: resultado final",
        sort_by="Puntuación final",
    )

    voice = select_and_rename(
        summary,
        {
            "country": "País",
            "D_discusion_politica_promedio_ponderado_2021_2025": "D. Discusión política",
            "A_libertad_academica_cultural_promedio_ponderado_2021_2025": "A. Libertad académica y cultural",
            "V_voz_critica_promedio_ponderado_2021_2025": "V. Voz crítica",
        },
        "Libertad de expresión: voz crítica",
        sort_by="V. Voz crítica",
    )

    channels = select_and_rename(
        summary,
        {
            "country": "País",
            "K_critica_gobierno_medios_promedio_ponderado_2021_2025": "K. Crítica al gobierno en medios",
            "P_diversidad_politica_medios_promedio_ponderado_2021_2025": "P. Diversidad política en medios",
            "C_canales_independientes_promedio_ponderado_2021_2025": "C. Canales independientes",
        },
        "Libertad de expresión: canales",
        sort_by="C. Canales independientes",
    )

    protection = select_and_rename(
        summary,
        {
            "country": "País",
            "M_ausencia_censura_medios_promedio_ponderado_2021_2025": "M. Ausencia de censura en medios",
            "I_ausencia_censura_internet_promedio_ponderado_2021_2025": "I. Ausencia de censura en internet",
            "H_ausencia_acoso_periodistas_promedio_ponderado_2021_2025": "H. Ausencia de acoso a periodistas",
            "S_ausencia_autocensura_promedio_ponderado_2021_2025": "S. Ausencia de autocensura",
            "R_proteccion_promedio_ponderado_2021_2025": "R. Protección",
        },
        "Libertad de expresión: protección",
        sort_by="R. Protección",
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "peso_temporal": "Peso temporal",
            "D_discusion_politica_0_100": "D. Discusión política",
            "A_libertad_academica_cultural_0_100": "A. Libertad académica y cultural",
            "V_voz_critica_0_100": "V. Voz crítica",
            "K_critica_gobierno_medios_0_100": "K. Crítica al gobierno en medios",
            "P_diversidad_politica_medios_0_100": "P. Diversidad política en medios",
            "C_canales_independientes_0_100": "C. Canales independientes",
            "M_ausencia_censura_medios_0_100": "M. Ausencia de censura en medios",
            "I_ausencia_censura_internet_0_100": "I. Ausencia de censura en internet",
            "H_ausencia_acoso_periodistas_0_100": "H. Ausencia de acoso a periodistas",
            "S_ausencia_autocensura_0_100": "S. Ausencia de autocensura",
            "R_proteccion_0_100": "R. Protección",
            "libertad_expresion_anual_0_100": "Puntuación final anual",
        },
        "Libertad de expresión: detalle anual",
    )

    return {
        "03_Expresión_Final": final,
        "03_Expresión_Voz": voice,
        "03_Expresión_Canales": channels,
        "03_Expresión_Protección": protection,
        "03_Expresión_Anual": annual_table,
    }


def incentivos_tables() -> dict[str, pd.DataFrame]:
    summary, annual = incentivos.build_formula_a_table()

    final = select_and_rename(
        summary,
        {
            "country": "País",
            "P_propiedad_privada_promedio_ponderado_2021_2025": "P. Propiedad privada",
            "F_libertad_trabajo_forzoso_promedio_ponderado_2021_2025": "F. Ausencia de trabajo forzoso",
            "M_movilidad_interna_promedio_ponderado_2021_2025": "M. Movilidad interna",
            "L_autonomia_laboral_promedio_ponderado_2021_2025": "L. Autonomía laboral",
            "incentivos_economicos_formula_a": "Puntuación final",
        },
        "Incentivos económicos: resultado final",
        sort_by="Puntuación final",
    )

    property_rights = select_and_rename(
        summary,
        {
            "country": "País",
            "Pm_propiedad_hombres_promedio_ponderado_2021_2025": "Pm. Propiedad de los hombres",
            "Pw_propiedad_mujeres_promedio_ponderado_2021_2025": "Pw. Propiedad de las mujeres",
            "P_propiedad_privada_promedio_ponderado_2021_2025": "P. Propiedad privada",
        },
        "Incentivos económicos: propiedad privada",
        sort_by="P. Propiedad privada",
    )

    forced_labor = select_and_rename(
        summary,
        {
            "country": "País",
            "Fm_libertad_trabajo_forzoso_hombres_promedio_ponderado_2021_2025": "Fm. Ausencia de trabajo forzoso de los hombres",
            "Fw_libertad_trabajo_forzoso_mujeres_promedio_ponderado_2021_2025": "Fw. Ausencia de trabajo forzoso de las mujeres",
            "F_libertad_trabajo_forzoso_promedio_ponderado_2021_2025": "F. Ausencia de trabajo forzoso",
        },
        "Incentivos económicos: trabajo forzoso",
        sort_by="F. Ausencia de trabajo forzoso",
    )

    mobility = select_and_rename(
        summary,
        {
            "country": "País",
            "Mm_movilidad_interna_hombres_promedio_ponderado_2021_2025": "Mm. Movilidad interna de los hombres",
            "Mw_movilidad_interna_mujeres_promedio_ponderado_2021_2025": "Mw. Movilidad interna de las mujeres",
            "M_movilidad_interna_promedio_ponderado_2021_2025": "M. Movilidad interna",
        },
        "Incentivos económicos: movilidad interna",
        sort_by="M. Movilidad interna",
    )

    autonomy = select_and_rename(
        summary,
        {
            "country": "País",
            "F_libertad_trabajo_forzoso_promedio_ponderado_2021_2025": "F. Ausencia de trabajo forzoso",
            "M_movilidad_interna_promedio_ponderado_2021_2025": "M. Movilidad interna",
            "L_autonomia_laboral_promedio_ponderado_2021_2025": "L. Autonomía laboral",
        },
        "Incentivos económicos: autonomía laboral",
        sort_by="L. Autonomía laboral",
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "peso_temporal": "Peso temporal",
            "Pm_propiedad_hombres_0_100": "Pm. Propiedad de los hombres",
            "Pw_propiedad_mujeres_0_100": "Pw. Propiedad de las mujeres",
            "P_propiedad_privada_0_100": "P. Propiedad privada",
            "Fm_libertad_trabajo_forzoso_hombres_0_100": "Fm. Ausencia de trabajo forzoso de los hombres",
            "Fw_libertad_trabajo_forzoso_mujeres_0_100": "Fw. Ausencia de trabajo forzoso de las mujeres",
            "F_libertad_trabajo_forzoso_0_100": "F. Ausencia de trabajo forzoso",
            "Mm_movilidad_interna_hombres_0_100": "Mm. Movilidad interna de los hombres",
            "Mw_movilidad_interna_mujeres_0_100": "Mw. Movilidad interna de las mujeres",
            "M_movilidad_interna_0_100": "M. Movilidad interna",
            "L_autonomia_laboral_0_100": "L. Autonomía laboral",
            "incentivos_economicos_anual_0_100": "Puntuación final anual",
        },
        "Incentivos económicos: detalle anual",
    )

    return {
        "04_Incentivos_Final": final,
        "04_Incentivos_Propiedad": property_rights,
        "04_Incentivos_Forzoso": forced_labor,
        "04_Incentivos_Movilidad": mobility,
        "04_Incentivos_Autonomía": autonomy,
        "04_Incentivos_Anual": annual_table,
    }


def competencia_tables() -> dict[str, pd.DataFrame]:
    summary, annual = competencia.build_formula_a_table()

    final = select_and_rename(
        summary,
        {
            "country": "País",
            "R_entrada_regulatoria_promedio_ponderado_2021_2025": "R. Entrada regulatoria",
            "F_acceso_credito_promedio_ponderado_2021_2025": "F. Acceso al crédito",
            "N_neutralidad_competitiva_promedio_ponderado_2021_2025": "N. Neutralidad competitiva",
            "C_anticorrupcion_administrativa_promedio_ponderado_2021_2025": "C. Anticorrupción administrativa",
            "competencia_mercados_formula_a": "Puntuación final",
        },
        "Competencia de mercados: resultado final",
        sort_by="Puntuación final",
    )

    entry = select_and_rename(
        summary,
        {
            "country": "País",
            "R_entrada_regulatoria_promedio_ponderado_2021_2025": "R. Entrada regulatoria",
        },
        "Competencia de mercados: entrada regulatoria",
        sort_by="R. Entrada regulatoria",
    )

    credit = select_and_rename(
        summary,
        {
            "country": "País",
            "credit_survey_year": "Año de encuesta de crédito",
            "fully_credit_constrained_pct": "Empresas totalmente restringidas de crédito (%)",
            "F_acceso_credito_promedio_ponderado_2021_2025": "F. Acceso al crédito",
        },
        "Competencia de mercados: acceso al crédito",
        sort_by="F. Acceso al crédito",
    )

    neutrality = select_and_rename(
        summary,
        {
            "country": "País",
            "Ne_neutralidad_socioeconomica_promedio_ponderado_2021_2025": "Ne. Neutralidad socioeconómica",
            "Np_neutralidad_politica_promedio_ponderado_2021_2025": "Np. Neutralidad política",
            "N_neutralidad_competitiva_promedio_ponderado_2021_2025": "N. Neutralidad competitiva",
        },
        "Competencia de mercados: neutralidad competitiva",
        sort_by="N. Neutralidad competitiva",
    )

    anticorruption = select_and_rename(
        summary,
        {
            "country": "País",
            "C_anticorrupcion_administrativa_promedio_ponderado_2021_2025": "C. Anticorrupción administrativa",
        },
        "Competencia de mercados: anticorrupción",
        sort_by="C. Anticorrupción administrativa",
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "peso_temporal": "Peso temporal",
            "business_freedom_0_100": "Índice de libertad empresarial original",
            "R_entrada_regulatoria_0_100": "R. Entrada regulatoria",
            "credit_survey_year": "Año de encuesta de crédito",
            "fully_credit_constrained_pct": "Empresas totalmente restringidas de crédito (%)",
            "F_acceso_credito_0_100": "F. Acceso al crédito",
            "Ne_neutralidad_socioeconomica_0_100": "Ne. Neutralidad socioeconómica",
            "Np_neutralidad_politica_0_100": "Np. Neutralidad política",
            "N_neutralidad_competitiva_0_100": "N. Neutralidad competitiva",
            "C_anticorrupcion_administrativa_0_100": "C. Anticorrupción administrativa",
            "competencia_mercados_anual_0_100": "Puntuación final anual",
        },
        "Competencia de mercados: detalle anual",
    )

    return {
        "05_Competencia_Final": final,
        "05_Competencia_Entrada": entry,
        "05_Competencia_Crédito": credit,
        "05_Competencia_Neutralidad": neutrality,
        "05_Competencia_Anticorrupción": anticorruption,
        "05_Competencia_Anual": annual_table,
    }


def control_tables() -> dict[str, pd.DataFrame]:
    summary, annual = control.build_formula_a_table()

    final = select_and_rename(
        summary,
        {
            "country": "País",
            "C_E_control_ejecutivo_promedio_ponderado_2021_2025": "CE. Control del ejecutivo",
            "J_E_control_judicial_efectivo_promedio_ponderado_2021_2025": "JE. Control judicial efectivo",
            "E_restriccion_elites_promedio_ponderado_2021_2025": "E. Restricción de élites",
            "B_independencia_banco_central_promedio_ponderado_2021_2025": "B. Independencia del banco central",
            "A_combinacion_lineal_promedio_ponderado_2021_2025": "A. Combinación lineal",
            "G_media_geometrica_promedio_ponderado_2021_2025": "G. Media geométrica",
            "control_poder_elites_formula_a": "Puntuación final",
        },
        "Control sobre el poder: resultado final",
        sort_by="Puntuación final",
    )

    executive = select_and_rename(
        summary,
        {
            "country": "País",
            "I_L_investigacion_legislativa_promedio_ponderado_2021_2025": "IL. Investigación legislativa",
            "R_L_autonomia_recursos_legislativo_promedio_ponderado_2021_2025": "RL. Autonomía de recursos legislativos",
            "O_E_supervision_externa_ejecutivo_promedio_ponderado_2021_2025": "OE. Supervisión externa del ejecutivo",
            "B_E_integridad_sobornos_ejecutivo_promedio_ponderado_2021_2025": "BE. Ausencia de sobornos del ejecutivo",
            "T_E_integridad_recursos_ejecutivo_promedio_ponderado_2021_2025": "TE. Ausencia de malversación del ejecutivo",
            "C_E_control_ejecutivo_promedio_ponderado_2021_2025": "CE. Control del ejecutivo",
        },
        "Control sobre el poder: ejecutivo",
        sort_by="CE. Control del ejecutivo",
    )

    justice = select_and_rename(
        summary,
        {
            "country": "País",
            "I_H_independencia_alto_tribunal_promedio_ponderado_2021_2025": "IH. Independencia del alto tribunal",
            "I_O_independencia_tribunales_ordinarios_promedio_ponderado_2021_2025": "IO. Independencia de tribunales ordinarios",
            "I_J_independencia_judicial_promedio_ponderado_2021_2025": "IJ. Independencia judicial",
            "C_H_cumplimiento_alto_tribunal_promedio_ponderado_2021_2025": "CH. Cumplimiento por el alto tribunal",
            "C_O_cumplimiento_otros_tribunales_promedio_ponderado_2021_2025": "CO. Cumplimiento por otros tribunales",
            "C_X_respeto_constitucion_promedio_ponderado_2021_2025": "CX. Respeto de la Constitución",
            "A_aplicacion_imparcial_ley_promedio_ponderado_2021_2025": "A. Aplicación imparcial de la ley",
            "C_J_cumplimiento_aplicacion_ley_promedio_ponderado_2021_2025": "CJ. Cumplimiento y aplicación de la ley",
            "Q_J_integridad_decision_judicial_promedio_ponderado_2021_2025": "QJ. Integridad de la decisión judicial",
            "J_E_control_judicial_efectivo_promedio_ponderado_2021_2025": "JE. Control judicial efectivo",
        },
        "Control sobre el poder: justicia",
        sort_by="JE. Control judicial efectivo",
    )

    elites = select_and_rename(
        summary,
        {
            "country": "País",
            "Q_L_integridad_legislativa_promedio_ponderado_2021_2025": "QL. Integridad legislativa",
            "D_transparencia_donaciones_promedio_ponderado_2021_2025": "D. Transparencia de donaciones",
            "P_vinculos_partidistas_programaticos_promedio_ponderado_2021_2025": "P. Vínculos partidistas programáticos",
            "G_E_gasto_bienes_publicos_promedio_ponderado_2021_2025": "GE. Gasto en bienes públicos",
            "E_restriccion_elites_promedio_ponderado_2021_2025": "E. Restricción de élites",
        },
        "Control sobre el poder: élites",
        sort_by="E. Restricción de élites",
    )

    central_bank = select_and_rename(
        summary,
        {
            "country": "País",
            "G_B_independencia_personal_banco_central_promedio_ponderado_2021_2025": "GB. Independencia personal",
            "M_B_autonomia_politica_monetaria_promedio_ponderado_2021_2025": "MB. Autonomía de política monetaria",
            "O_B_autonomia_objetivos_banco_central_promedio_ponderado_2021_2025": "OB. Autonomía de objetivos",
            "F_B_limites_financiacion_gobierno_promedio_ponderado_2021_2025": "FB. Límites a la financiación del gobierno",
            "B_independencia_banco_central_promedio_ponderado_2021_2025": "B. Independencia del banco central",
            "cbi_source_year_2025": "Año fuente de independencia del banco central",
            "cbi_data_age_years_2025": "Antigüedad del dato en 2025",
            "cbi_carried_forward_2025": "Dato arrastrado hasta 2025",
        },
        "Control sobre el poder: banco central",
        sort_by="B. Independencia del banco central",
    )

    annual_table = compact_annual_table(
        annual,
        {
            "country": "País",
            "year": "Año",
            "peso_temporal": "Peso temporal",
            "C_E_control_ejecutivo_0_100": "CE. Control del ejecutivo",
            "J_E_control_judicial_efectivo_0_100": "JE. Control judicial efectivo",
            "E_restriccion_elites_0_100": "E. Restricción de élites",
            "B_independencia_banco_central_0_100": "B. Independencia del banco central",
            "A_combinacion_lineal_0_100": "A. Combinación lineal",
            "G_media_geometrica_0_100": "G. Media geométrica",
            "control_poder_elites_anual_0_100": "Puntuación final anual",
            "cbi_source_year": "Año fuente de independencia del banco central",
            "cbi_data_age_years": "Antigüedad del dato",
            "cbi_carried_forward": "Dato arrastrado",
        },
        "Control sobre el poder: detalle anual",
    )

    return {
        "06_Control_Final": final,
        "06_Control_Ejecutivo": executive,
        "06_Control_Justicia": justice,
        "06_Control_Élites": elites,
        "06_Control_BancoCentral": central_bank,
        "06_Control_Anual": annual_table,
    }


def indice_final_tables() -> dict[str, pd.DataFrame]:
    """Construye las tablas de integración final de los seis pilares."""
    summary = indice_final.build_final_index_table()

    final = select_and_rename(
        summary,
        {
            "rango_indice_final": "Posición",
            "country": "País",
            "centralizacion_poder_0_100": "CEN. Centralización del poder",
            "pluralismo_politico_0_100": "PL. Pluralismo político",
            "libertad_expresion_0_100": "LE. Libertad de expresión",
            "control_poder_elites_0_100": "CPE. Control sobre el poder",
            "inclusividad_politica_0_100": "PI. Inclusividad política",
            "incentivos_economicos_0_100": "IE. Incentivos económicos",
            "competencia_mercados_0_100": "CM. Competencia de mercados",
            "inclusividad_economica_0_100": "EI. Inclusividad económica",
            "inclusividad_institucional_0_100": "I. Inclusividad institucional",
            "factor_capacidad_efectiva": "Factor de capacidad efectiva",
            "indice_final_0_100": "Índice final",
        },
        "Índice final: integración y clasificación",
        sort_by="Posición",
        ascending=True,
    )

    economic_weights = summary.assign(
        peso_incentivos_economicos_pct=(
            100.0 * summary["peso_incentivos_economicos"]
        ),
        peso_competencia_mercados_pct=(
            100.0 * summary["peso_competencia_mercados"]
        ),
    )

    economic = select_and_rename(
        economic_weights,
        {
            "country": "País",
            "incentivos_economicos_0_100": "IE. Incentivos económicos",
            "competencia_mercados_0_100": "CM. Competencia de mercados",
            "peso_incentivos_economicos_pct": "Peso de IE (%)",
            "peso_competencia_mercados_pct": "Peso de CM (%)",
            "inclusividad_economica_0_100": "EI. Inclusividad económica",
        },
        "Índice final: pesos variables del bloque económico",
        sort_by="EI. Inclusividad económica",
    )

    return {
        "00_ÍndiceFinal": final,
        "00_Económico_Pesos": economic,
    }



def export_workbook(output_path: Path) -> Path:
    ensure_directories()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    all_tables: dict[str, pd.DataFrame] = {
        "00_Índice": index_sheet(),
        "00_Fórmulas": formulas_sheet(),
        **indice_final_tables(),
        **centralizacion_tables(),
        **pluralismo_tables(),
        **expresion_tables(),
        **incentivos_tables(),
        **competencia_tables(),
        **control_tables(),
    }

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for sheet_name, dataframe in all_tables.items():
            write_sheet(writer, sheet_name, dataframe)

    return output_path


def main() -> None:
    args = parse_args()
    output_path = export_workbook(args.output)
    print(f"Libro generado correctamente: {output_path}")


if __name__ == "__main__":
    main()
