"""
Configuración central del proyecto.

Este archivo contiene rutas comunes, constantes generales
y credenciales leídas desde .env.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# -------------------------------------------------------------------
# RUTAS DEL PROYECTO
# -------------------------------------------------------------------

# config.py está dentro de src/.
# parents[1] sube dos niveles: src/config.py -> herramienta_indices/
PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"

VDEM_RAW_DIR = RAW_DATA_DIR / "vdem"
ACLED_RAW_DIR = RAW_DATA_DIR / "acled"
CBI_RAW_DIR = RAW_DATA_DIR / "central_bank_independence"

OUTPUT_DIR = PROJECT_ROOT / "outputs"

VDEM_PROCESSED_FILE = PROCESSED_DATA_DIR / "vdem_country_year.parquet"
VDEM_METADATA_FILE = PROCESSED_DATA_DIR / "vdem_country_year_metadata.json"
CBI_PROCESSED_FILE = (
    PROCESSED_DATA_DIR / "central_bank_independence_country_year.parquet"
)

CBI_METADATA_FILE = (
    PROCESSED_DATA_DIR / "central_bank_independence_metadata.json"
)

ACLED_RAW_EVENTS_DIR = ACLED_RAW_DIR / "events"
ACLED_PROCESSED_EVENTS_FILE = PROCESSED_DATA_DIR / "acled_events.parquet"
ACLED_COUNTRY_YEAR_FILE = PROCESSED_DATA_DIR / "acled_country_year.parquet"


# -------------------------------------------------------------------
# VARIABLES PRIVADAS DEL ARCHIVO .env
# -------------------------------------------------------------------

load_dotenv(PROJECT_ROOT / ".env")

ACLED_USERNAME = os.getenv("ACLED_USERNAME")
ACLED_PASSWORD = os.getenv("ACLED_PASSWORD")


# -------------------------------------------------------------------
# CONFIGURACIÓN GENERAL DE ACLED
# -------------------------------------------------------------------

ACLED_TOKEN_URL = "https://acleddata.com/oauth/token"
ACLED_EVENTS_URL = "https://acleddata.com/api/acled/read"

REQUEST_TIMEOUT_SECONDS = 60

# -------------------------------------------------------------------
# PAÍSES Y PERIODO GLOBAL DEL PROYECTO
# -------------------------------------------------------------------

ANALYSIS_END_YEAR = 2025
ANALYSIS_START_YEAR = ANALYSIS_END_YEAR - 4

ANALYSIS_YEARS = list(range(ANALYSIS_START_YEAR, ANALYSIS_END_YEAR + 1))

TARGET_COUNTRIES = [
    {
        "id": "vietnam",
        "display_name": "Vietnam",
        "vdem_code": "VNM",
        "vdem_name": "Vietnam",
        "acled_country": "Vietnam",
        "world_bank_code": "VNM",
    },
    {
    "id": "myanmar",
    "display_name": "Myanmar",
    "vdem_code": "MMR",
    "vdem_name": "Myanmar",
    "acled_country": "Myanmar",
    "world_bank_code": "MMR",
    },
    {
        "id": "indonesia",
        "display_name": "Indonesia",
        "vdem_code": "IDN",
        "vdem_name": "Indonesia",
        "acled_country": "Indonesia",
        "world_bank_code": "IDN",
    },
    {
        "id": "china",
        "display_name": "China",
        "vdem_code": "CHN",
        "vdem_name": "China",
        "acled_country": "China",
        "world_bank_code": "CHN",
    },
    {
        "id": "malaysia",
        "display_name": "Malaysia",
        "vdem_code": "MYS",
        "vdem_name": "Malaysia",
        "acled_country": "Malaysia",
        "world_bank_code": "MYS",
    },
    {
        "id": "united_states",
        "display_name": "United States",
        "vdem_code": "USA",
        "vdem_name": "United States of America",
        "acled_country": "United States",
        "world_bank_code": "USA",
    },
    {
        "id": "spain",
        "display_name": "Spain",
        "vdem_code": "ESP",
        "vdem_name": "Spain",
        "acled_country": "Spain",
        "world_bank_code": "ESP",
    },
    {
        "id": "colombia",
        "display_name": "Colombia",
        "vdem_code": "COL",
        "vdem_name": "Colombia",
        "acled_country": "Colombia",
        "world_bank_code": "COL",
    },
    {
        "id": "argentina",
        "display_name": "Argentina",
        "vdem_code": "ARG",
        "vdem_name": "Argentina",
        "acled_country": "Argentina",
        "world_bank_code": "ARG",
    },
    {
        "id": "nigeria",
        "display_name": "Nigeria",
        "vdem_code": "NGA",
        "vdem_name": "Nigeria",
        "acled_country": "Nigeria",
        "world_bank_code": "NGA",
    },
    {
        "id": "south_africa",
        "display_name": "South Africa",
        "vdem_code": "ZAF",
        "vdem_name": "South Africa",
        "acled_country": "South Africa",
        "world_bank_code": "ZAF",
    },
]
# -------------------------------------------------------------------
# ARCHIVOS PROCESADOS DE ACLED
# -------------------------------------------------------------------

ACLED_RAW_EVENTS_DIR = ACLED_RAW_DIR / "events"

ACLED_PROCESSED_EVENTS_FILE = PROCESSED_DATA_DIR / "acled_events.parquet"
ACLED_COUNTRY_YEAR_FILE = PROCESSED_DATA_DIR / "acled_country_year.parquet"
ACLED_COUNTRY_PERIOD_FILE = PROCESSED_DATA_DIR / "acled_country_period.parquet"


# -------------------------------------------------------------------
# COLUMNAS ACLED QUE VAMOS A DESCARGAR
# -------------------------------------------------------------------
# Descargamos prácticamente todas las columnas útiles, excluyendo
# source y source_scale porque has decidido no trabajar con fuentes.

ACLED_FIELDS = [
    "event_id_cnty",
    "event_date",
    "year",
    "time_precision",
    "disorder_type",
    "event_type",
    "sub_event_type",
    "actor1",
    "assoc_actor_1",
    "inter1",
    "actor2",
    "assoc_actor_2",
    "inter2",
    "interaction",
    "civilian_targeting",
    "iso",
    "region",
    "country",
    "admin1",
    "admin2",
    "admin3",
    "location",
    "latitude",
    "longitude",
    "geo_precision",
    "notes",
    "fatalities",
    "tags",
    "timestamp",
]


# -------------------------------------------------------------------
# BANCO MUNDIAL: POBLACIÓN
# -------------------------------------------------------------------

WORLD_BANK_API_BASE_URL = "https://api.worldbank.org/v2"

WORLD_BANK_RAW_DIR = RAW_DATA_DIR / "world_bank"

WORLD_BANK_POPULATION_FILE = (
    PROCESSED_DATA_DIR / "world_bank_population.parquet"
)

WORLD_BANK_POPULATION_METADATA_FILE = (
    PROCESSED_DATA_DIR / "world_bank_population_metadata.json"
)

WORLD_BANK_POPULATION_INDICATOR = "SP.POP.TOTL"

POPULATION_RATE_SCALE = 100_000

# -------------------------------------------------------------------
# COMPETENCIA DE MERCADOS: HERITAGE Y BANCO MUNDIAL
# -------------------------------------------------------------------

HERITAGE_RAW_DIR = RAW_DATA_DIR / "heritage"

HERITAGE_BUSINESS_FREEDOM_FILE = (
    PROCESSED_DATA_DIR / "heritage_business_freedom_country_year.parquet"
)

HERITAGE_BUSINESS_FREEDOM_METADATA_FILE = (
    PROCESSED_DATA_DIR / "heritage_business_freedom_metadata.json"
)

WORLD_BANK_CREDIT_CONSTRAINTS_FILE = (
    PROCESSED_DATA_DIR
    / "world_bank_fully_credit_constrained_latest.parquet"
)

WORLD_BANK_CREDIT_CONSTRAINTS_METADATA_FILE = (
    PROCESSED_DATA_DIR
    / "world_bank_fully_credit_constrained_latest_metadata.json"
)

WORLD_BANK_CREDIT_CONSTRAINTS_INDICATOR = "IC.FRM.CRDC.FL.ZS"