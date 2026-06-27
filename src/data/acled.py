"""
Módulo para descargar, guardar y resumir eventos ACLED.

Regla principal:
- Este módulo se encarga de hablar con la API de ACLED.
- Los pilares NO deben llamar directamente a requests ni a la API.
- Los pilares deben usar los archivos procesados o funciones de lectura.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import requests
from rich.console import Console
from rich.table import Table

from src.config import (
    ACLED_COUNTRY_PERIOD_FILE,
    ACLED_COUNTRY_YEAR_FILE,
    ACLED_EVENTS_URL,
    ACLED_FIELDS,
    ACLED_PASSWORD,
    ACLED_PROCESSED_EVENTS_FILE,
    ACLED_RAW_EVENTS_DIR,
    ACLED_TOKEN_URL,
    ACLED_USERNAME,
    ANALYSIS_END_YEAR,
    ANALYSIS_START_YEAR,
    ANALYSIS_YEARS,
    REQUEST_TIMEOUT_SECONDS,
    TARGET_COUNTRIES,
)
from src.utils import ensure_directories, save_json, slugify


console = Console()


VIOLENT_EVENT_TYPES = [
    "Battles",
    "Explosions/Remote violence",
    "Violence against civilians",
]


def _require_credentials() -> None:
    """Comprueba que las credenciales de ACLED existen en .env."""
    if not ACLED_USERNAME or not ACLED_PASSWORD:
        raise RuntimeError(
            "Faltan credenciales de ACLED. Revisa tu archivo .env:\n"
            "ACLED_USERNAME=tu_email\n"
            "ACLED_PASSWORD=tu_password"
        )


def get_access_token() -> str:
    """
    Pide un token OAuth temporal a ACLED.

    No guarda el token en disco. Se pide cuando se ejecuta el script.
    """
    _require_credentials()

    response = requests.post(
        ACLED_TOKEN_URL,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "username": ACLED_USERNAME,
            "password": ACLED_PASSWORD,
            "grant_type": "password",
            "client_id": "acled",
            "scope": "authenticated",
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )

    if response.status_code != 200:
        raise RuntimeError(
            "No se pudo obtener token de ACLED.\n"
            f"Status code: {response.status_code}\n"
            f"Respuesta: {response.text[:500]}"
        )

    payload = response.json()

    access_token = payload.get("access_token")

    if not access_token:
        raise RuntimeError(
            "ACLED respondió correctamente, pero no devolvió access_token.\n"
            f"Respuesta: {payload}"
        )

    return access_token


def _extract_rows(payload: Any) -> list[dict[str, Any]]:
    """
    Extrae filas de una respuesta JSON de ACLED.

    ACLED suele devolver un objeto con clave 'data', pero esta función
    es defensiva por si la estructura cambiara ligeramente.
    """
    if isinstance(payload, list):
        return payload

    if isinstance(payload, dict):
        for key in ["data", "results", "items"]:
            value = payload.get(key)

            if isinstance(value, list):
                return value

        if all(isinstance(value, (str, int, float, bool, type(None))) for value in payload.values()):
            return [payload]

    raise RuntimeError(
        "No se pudieron encontrar filas en la respuesta de ACLED. "
        f"Claves recibidas: {list(payload.keys()) if isinstance(payload, dict) else type(payload)}"
    )


def request_acled_page(
    country: str,
    year: int,
    page: int = 1,
    limit: int = 5000,
    fields: Optional[list[str]] = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Descarga una página de eventos ACLED para país-año.

    Devuelve:
    - lista de eventos
    - respuesta JSON completa, útil para metadatos
    """
    token = get_access_token()

    selected_fields = fields or ACLED_FIELDS

    params = {
        "country": country,
        "year": str(year),
        "limit": str(limit),
        "page": str(page),
        "with_total": "true",
        "fields": "|".join(selected_fields),
    }

    response = requests.get(
        ACLED_EVENTS_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )

    if response.status_code != 200:
        raise RuntimeError(
            "Error al descargar datos de ACLED.\n"
            f"Status code: {response.status_code}\n"
            f"URL: {response.url}\n"
            f"Respuesta: {response.text[:500]}"
        )

    payload = response.json()
    rows = _extract_rows(payload)

    return rows, payload


def download_acled_events(
    country: str,
    year: int,
    limit: int = 5000,
) -> pd.DataFrame:
    """
    Descarga todos los eventos ACLED disponibles para país-año usando paginación.

    Guarda:
    - un Parquet raw por país-año en data/raw/acled/events/
    - un JSON de metadatos junto al Parquet
    """
    ensure_directories()

    all_rows: list[dict[str, Any]] = []
    page = 1
    first_payload: dict[str, Any] | None = None

    while True:
        console.print(
            f"[cyan]Descargando ACLED:[/cyan] country={country}, year={year}, page={page}"
        )

        rows, payload = request_acled_page(
            country=country,
            year=year,
            page=page,
            limit=limit,
        )

        if first_payload is None and isinstance(payload, dict):
            first_payload = payload

        all_rows.extend(rows)

        console.print(f"  Filas recibidas en página {page}: {len(rows)}")

        if len(rows) < limit:
            break

        page += 1

    dataframe = pd.DataFrame(all_rows)

    output_base = f"acled_{slugify(country)}_{year}"
    raw_path = ACLED_RAW_EVENTS_DIR / f"{output_base}.parquet"
    metadata_path = ACLED_RAW_EVENTS_DIR / f"{output_base}_metadata.json"

    dataframe.to_parquet(raw_path, index=False)

    metadata = {
        "source": "ACLED",
        "country": country,
        "year": year,
        "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        "rows": len(dataframe),
        "pages_downloaded": page,
        "limit_per_page": limit,
        "fields": ACLED_FIELDS,
        "raw_file": str(raw_path),
        "api_endpoint": ACLED_EVENTS_URL,
        "first_response_keys": list(first_payload.keys()) if isinstance(first_payload, dict) else None,
        "first_response_count": first_payload.get("count") if isinstance(first_payload, dict) else None,
        "first_response_total_count": first_payload.get("total_count") if isinstance(first_payload, dict) else None,
    }

    save_json(metadata, metadata_path)

    console.print(f"[green]Eventos ACLED guardados en:[/green] {raw_path}")
    console.print(f"[green]Metadatos guardados en:[/green] {metadata_path}")

    return dataframe


def load_raw_acled_events(country: str, year: int) -> pd.DataFrame:
    """Carga eventos ACLED raw ya descargados para país-año."""
    raw_path = ACLED_RAW_EVENTS_DIR / f"acled_{slugify(country)}_{year}.parquet"

    if not raw_path.exists():
        raise FileNotFoundError(
            f"No existe el archivo raw de ACLED: {raw_path}\n"
            "Ejecuta primero:\n"
            f"python -m src.data.acled download --country \"{country}\" --year {year}"
        )

    return pd.read_parquet(raw_path)


def prepare_acled_events(country: str, year: int) -> pd.DataFrame:
    """
    Limpia los eventos raw de ACLED y actualiza el archivo procesado global.

    El archivo procesado global puede contener varios países y años.
    """
    dataframe = load_raw_acled_events(country, year).copy()

    if dataframe.empty:
        console.print("[yellow]No hay eventos para procesar.[/yellow]")
        return dataframe

    if "event_date" in dataframe.columns:
        dataframe["event_date"] = pd.to_datetime(
            dataframe["event_date"],
            errors="coerce",
        )

    if "year" in dataframe.columns:
        dataframe["year"] = pd.to_numeric(
            dataframe["year"],
            errors="coerce",
        ).astype("Int64")

    if "fatalities" in dataframe.columns:
        dataframe["fatalities"] = pd.to_numeric(
            dataframe["fatalities"],
            errors="coerce",
        ).fillna(0)

    dataframe["download_country"] = country
    dataframe["download_year"] = year

    if ACLED_PROCESSED_EVENTS_FILE.exists():
        existing = pd.read_parquet(ACLED_PROCESSED_EVENTS_FILE)

        existing = existing[
            ~(
                (existing["download_country"].str.casefold() == country.casefold())
                & (existing["download_year"] == year)
            )
        ]

        dataframe = pd.concat([existing, dataframe], ignore_index=True)

    dataframe.to_parquet(ACLED_PROCESSED_EVENTS_FILE, index=False)

    console.print(
        f"[green]Eventos ACLED procesados guardados en:[/green] "
        f"{ACLED_PROCESSED_EVENTS_FILE}"
    )

    return dataframe

NON_STATE_ARMED_INTER_CODES = {2, 3, 4}
STATE_INTER_CODES = {1}


def _as_numeric_series(dataframe: pd.DataFrame, column: str) -> pd.Series:
    if column not in dataframe.columns:
        return pd.Series([pd.NA] * len(dataframe), index=dataframe.index)

    return pd.to_numeric(dataframe[column], errors="coerce")


def _as_text_series(dataframe: pd.DataFrame, column: str) -> pd.Series:
    if column not in dataframe.columns:
        return pd.Series([""] * len(dataframe), index=dataframe.index)

    return dataframe[column].fillna("").astype(str)


def _count_unique_non_state_armed_actors(dataframe: pd.DataFrame) -> int:
    actors = set()

    if dataframe.empty:
        return 0

    inter1 = _as_numeric_series(dataframe, "inter1")
    inter2 = _as_numeric_series(dataframe, "inter2")

    actor1 = _as_text_series(dataframe, "actor1")
    actor2 = _as_text_series(dataframe, "actor2")

    for value in actor1[inter1.isin(NON_STATE_ARMED_INTER_CODES)]:
        if value.strip():
            actors.add(value.strip())

    for value in actor2[inter2.isin(NON_STATE_ARMED_INTER_CODES)]:
        if value.strip():
            actors.add(value.strip())

    return len(actors)


def _count_recurrent_non_state_armed_actors(
    dataframe: pd.DataFrame,
    min_events: int = 3,
) -> int:
    if dataframe.empty:
        return 0

    rows = []

    inter1 = _as_numeric_series(dataframe, "inter1")
    inter2 = _as_numeric_series(dataframe, "inter2")

    actor1 = _as_text_series(dataframe, "actor1")
    actor2 = _as_text_series(dataframe, "actor2")

    rows.extend(actor1[inter1.isin(NON_STATE_ARMED_INTER_CODES)].tolist())
    rows.extend(actor2[inter2.isin(NON_STATE_ARMED_INTER_CODES)].tolist())

    actors = pd.Series([actor.strip() for actor in rows if actor.strip()])

    if actors.empty:
        return 0

    return int((actors.value_counts() >= min_events).sum())


def build_country_year_summary(country: str, year: int) -> dict[str, Any]:
    """
    Crea un resumen país-año de ACLED.

    Importante:
    - El archivo raw/procesado puede contener todos los tipos de eventos.
    - Para Centralización del Poder, la variable clave será Political violence.
    """
    if not ACLED_PROCESSED_EVENTS_FILE.exists():
        raise FileNotFoundError(
            "No existe el archivo de eventos procesados de ACLED. "
            "Ejecuta primero prepare."
        )

    dataframe = pd.read_parquet(ACLED_PROCESSED_EVENTS_FILE)

    subset = dataframe[
        (dataframe["download_country"].str.casefold() == country.casefold())
        & (dataframe["download_year"] == year)
    ].copy()

    if subset.empty:
        summary = {
            "country": country,
            "year": year,
            "total_events": 0,
            "political_violence_events": 0,
            "battles_events": 0,
            "explosions_remote_violence_events": 0,
            "violence_against_civilians_events": 0,
            "fatalities_total": 0,
            "fatalities_political_violence": 0,
            "civilian_targeting_events": 0,
            "state_vs_non_state_events": 0,
            "unique_non_state_armed_actors": 0,
            "recurrent_non_state_armed_actors": 0,
            "admin1_affected_political_violence_count": 0,
            "locations_affected_political_violence_count": 0,
        }
    else:
        disorder_type = _as_text_series(subset, "disorder_type")
        event_type = _as_text_series(subset, "event_type")
        civilian_targeting = _as_text_series(subset, "civilian_targeting")

        fatalities = _as_numeric_series(subset, "fatalities").fillna(0)
        inter1 = _as_numeric_series(subset, "inter1")
        inter2 = _as_numeric_series(subset, "inter2")

        political_violence_mask = disorder_type.str.casefold() == "political violence"

        battles_mask = event_type == "Battles"
        explosions_mask = event_type == "Explosions/Remote violence"
        violence_civilians_mask = event_type == "Violence against civilians"

        civilian_targeting_mask = civilian_targeting.str.contains(
            "civilian",
            case=False,
            na=False,
        )

        state_vs_non_state_mask = (
            (
                inter1.isin(STATE_INTER_CODES)
                & inter2.isin(NON_STATE_ARMED_INTER_CODES)
            )
            |
            (
                inter2.isin(STATE_INTER_CODES)
                & inter1.isin(NON_STATE_ARMED_INTER_CODES)
            )
        )

        political_violence = subset[political_violence_mask].copy()

        summary = {
            "country": country,
            "year": year,
            "total_events": int(len(subset)),
            "political_violence_events": int(political_violence_mask.sum()),
            "battles_events": int((political_violence_mask & battles_mask).sum()),
            "explosions_remote_violence_events": int(
                (political_violence_mask & explosions_mask).sum()
            ),
            "violence_against_civilians_events": int(
                (political_violence_mask & violence_civilians_mask).sum()
            ),
            "fatalities_total": int(fatalities.sum()),
            "fatalities_political_violence": int(
                fatalities[political_violence_mask].sum()
            ),
            "civilian_targeting_events": int(
                (political_violence_mask & civilian_targeting_mask).sum()
            ),
            "state_vs_non_state_events": int(
                (political_violence_mask & state_vs_non_state_mask).sum()
            ),
            "unique_non_state_armed_actors": _count_unique_non_state_armed_actors(
                political_violence
            ),
            "recurrent_non_state_armed_actors": _count_recurrent_non_state_armed_actors(
                political_violence,
                min_events=3,
            ),
            "admin1_affected_political_violence_count": int(
                political_violence["admin1"].dropna().nunique()
            ) if "admin1" in political_violence.columns else 0,
            "locations_affected_political_violence_count": int(
                political_violence["location"].dropna().nunique()
            ) if "location" in political_violence.columns else 0,
        }

    summary_df = pd.DataFrame([summary])

    if ACLED_COUNTRY_YEAR_FILE.exists():
        existing = pd.read_parquet(ACLED_COUNTRY_YEAR_FILE)

        existing = existing[
            ~(
                (existing["country"].str.casefold() == country.casefold())
                & (existing["year"] == year)
            )
        ]

        summary_df = pd.concat([existing, summary_df], ignore_index=True)

    summary_df.to_parquet(ACLED_COUNTRY_YEAR_FILE, index=False)

    console.print(
        f"[green]Resumen país-año ACLED guardado en:[/green] "
        f"{ACLED_COUNTRY_YEAR_FILE}"
    )

    return summary

def build_country_period_summary(
    country: str,
    start_year: int = ANALYSIS_START_YEAR,
    end_year: int = ANALYSIS_END_YEAR,
) -> dict[str, Any]:
    """
    Crea un resumen agregado para el periodo completo de análisis.

    Para nuestro proyecto inicial:
    - start_year = 2021
    - end_year = 2025
    """
    if not ACLED_COUNTRY_YEAR_FILE.exists():
        raise FileNotFoundError(
            "No existe el resumen país-año. Ejecuta primero summary."
        )

    dataframe = pd.read_parquet(ACLED_COUNTRY_YEAR_FILE)

    subset = dataframe[
        (dataframe["country"].str.casefold() == country.casefold())
        & (dataframe["year"] >= start_year)
        & (dataframe["year"] <= end_year)
    ].copy()

    if subset.empty:
        summary = {
            "country": country,
            "start_year": start_year,
            "end_year": end_year,
            "years_available": 0,
            "political_violence_events_5y": 0,
            "fatalities_political_violence_5y": 0,
            "battles_events_5y": 0,
            "explosions_remote_violence_events_5y": 0,
            "violence_against_civilians_events_5y": 0,
            "civilian_targeting_events_5y": 0,
            "state_vs_non_state_events_5y": 0,
            "avg_unique_non_state_armed_actors": 0,
            "max_admin1_affected_political_violence_count": 0,
            "max_locations_affected_political_violence_count": 0,
            "recent_year": end_year,
            "recent_year_political_violence_events": 0,
            "previous_years_avg_political_violence_events": 0,
            "trend_recent_vs_previous_avg": 0,
        }
    else:
        recent = subset[subset["year"] == end_year]
        previous = subset[subset["year"] < end_year]

        recent_events = (
            int(recent["political_violence_events"].sum())
            if not recent.empty
            else 0
        )

        previous_avg = (
            float(previous["political_violence_events"].mean())
            if not previous.empty
            else 0.0
        )

        if previous_avg > 0:
            trend = (recent_events - previous_avg) / previous_avg
        elif recent_events > 0:
            trend = 1.0
        else:
            trend = 0.0

        summary = {
            "country": country,
            "start_year": start_year,
            "end_year": end_year,
            "years_available": int(subset["year"].nunique()),
            "political_violence_events_5y": int(
                subset["political_violence_events"].sum()
            ),
            "fatalities_political_violence_5y": int(
                subset["fatalities_political_violence"].sum()
            ),
            "battles_events_5y": int(subset["battles_events"].sum()),
            "explosions_remote_violence_events_5y": int(
                subset["explosions_remote_violence_events"].sum()
            ),
            "violence_against_civilians_events_5y": int(
                subset["violence_against_civilians_events"].sum()
            ),
            "civilian_targeting_events_5y": int(
                subset["civilian_targeting_events"].sum()
            ),
            "state_vs_non_state_events_5y": int(
                subset["state_vs_non_state_events"].sum()
            ),
            "avg_unique_non_state_armed_actors": float(
                subset["unique_non_state_armed_actors"].mean()
            ),
            "max_admin1_affected_political_violence_count": int(
                subset["admin1_affected_political_violence_count"].max()
            ),
            "max_locations_affected_political_violence_count": int(
                subset["locations_affected_political_violence_count"].max()
            ),
            "recent_year": end_year,
            "recent_year_political_violence_events": recent_events,
            "previous_years_avg_political_violence_events": previous_avg,
            "trend_recent_vs_previous_avg": float(trend),
        }

    summary_df = pd.DataFrame([summary])

    if ACLED_COUNTRY_PERIOD_FILE.exists():
        existing = pd.read_parquet(ACLED_COUNTRY_PERIOD_FILE)

        existing = existing[
            ~(
                (existing["country"].str.casefold() == country.casefold())
                & (existing["start_year"] == start_year)
                & (existing["end_year"] == end_year)
            )
        ]

        summary_df = pd.concat([existing, summary_df], ignore_index=True)

    summary_df.to_parquet(ACLED_COUNTRY_PERIOD_FILE, index=False)

    console.print(
        f"[green]Resumen periodo ACLED guardado en:[/green] "
        f"{ACLED_COUNTRY_PERIOD_FILE}"
    )

    return summary


def download_configured_acled(limit: int = 5000) -> None:
    """
    Descarga ACLED para todos los países y años definidos en config.py.
    """
    for country_config in TARGET_COUNTRIES:
        country = country_config["acled_country"]

        for year in ANALYSIS_YEARS:
            download_acled_events(
                country=country,
                year=year,
                limit=limit,
            )


def prepare_configured_acled() -> None:
    """
    Prepara ACLED para todos los países y años definidos en config.py.
    """
    for country_config in TARGET_COUNTRIES:
        country = country_config["acled_country"]

        for year in ANALYSIS_YEARS:
            prepare_acled_events(
                country=country,
                year=year,
            )


def summarize_configured_acled() -> None:
    """
    Crea resúmenes país-año y país-periodo para todos los países.
    """
    for country_config in TARGET_COUNTRIES:
        country = country_config["acled_country"]

        for year in ANALYSIS_YEARS:
            build_country_year_summary(
                country=country,
                year=year,
            )

        build_country_period_summary(
            country=country,
            start_year=ANALYSIS_START_YEAR,
            end_year=ANALYSIS_END_YEAR,
        )


def get_acled_country_year_summary(country: str, year: int) -> dict[str, Any]:
    """Lee el resumen país-año de ACLED."""
    if not ACLED_COUNTRY_YEAR_FILE.exists():
        raise FileNotFoundError(
            "No existe el resumen país-año de ACLED. "
            "Ejecuta primero summary."
        )

    dataframe = pd.read_parquet(ACLED_COUNTRY_YEAR_FILE)

    row = dataframe[
        (dataframe["country"].str.casefold() == country.casefold())
        & (dataframe["year"] == year)
    ]

    if row.empty:
        raise ValueError(
            f"No hay resumen ACLED para {country} {year}. "
            "Ejecuta primero summary."
        )

    return row.iloc[0].to_dict()


def test_auth() -> None:
    """Prueba únicamente la autenticación con ACLED."""
    token = get_access_token()

    console.print("[green]Autenticación correcta.[/green]")
    console.print(f"Token recibido, primeros caracteres: {token[:12]}...")


def test_query(country: str, year: int) -> None:
    """
    Prueba una consulta pequeña sin guardar datos.

    Descarga solo 10 filas para comprobar que la API responde.
    """
    rows, payload = request_acled_page(
        country=country,
        year=year,
        page=1,
        limit=10,
    )

    console.print(f"[green]Consulta correcta.[/green] Filas recibidas: {len(rows)}")

    if isinstance(payload, dict):
        console.print(f"Claves de respuesta: {list(payload.keys())}")
        console.print(f"count: {payload.get('count')}")
        console.print(f"total_count: {payload.get('total_count')}")

    if rows:
        table = Table(title=f"Primeras filas ACLED: {country} {year}")
        table.add_column("Fecha")
        table.add_column("Tipo")
        table.add_column("Actor 1")
        table.add_column("Admin1")
        table.add_column("Muertes", justify="right")

        for row in rows[:5]:
            table.add_row(
                str(row.get("event_date", "")),
                str(row.get("event_type", "")),
                str(row.get("actor1", ""))[:40],
                str(row.get("admin1", ""))[:30],
                str(row.get("fatalities", "")),
            )

        console.print(table)

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Herramientas para descargar y preparar datos ACLED."
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "auth",
        help="Prueba la autenticación OAuth con ACLED.",
    )

    test_parser = subparsers.add_parser(
        "test",
        help="Hace una consulta pequeña de 10 eventos.",
    )
    test_parser.add_argument("--country", required=True)
    test_parser.add_argument("--year", required=True, type=int)

    download_parser = subparsers.add_parser(
        "download",
        help="Descarga eventos ACLED para país-año.",
    )
    download_parser.add_argument("--country", required=True)
    download_parser.add_argument("--year", required=True, type=int)
    download_parser.add_argument("--limit", default=5000, type=int)

    prepare_parser = subparsers.add_parser(
        "prepare",
        help="Limpia eventos raw descargados y actualiza archivo procesado.",
    )
    prepare_parser.add_argument("--country", required=True)
    prepare_parser.add_argument("--year", required=True, type=int)

    summary_parser = subparsers.add_parser(
        "summary",
        help="Crea resumen país-año ACLED.",
    )
    summary_parser.add_argument("--country", required=True)
    summary_parser.add_argument("--year", required=True, type=int)

    period_parser = subparsers.add_parser(
        "period-summary",
        help="Crea resumen ACLED para el periodo completo.",
    )
    period_parser.add_argument("--country", required=True)
    period_parser.add_argument("--start-year", default=ANALYSIS_START_YEAR, type=int)
    period_parser.add_argument("--end-year", default=ANALYSIS_END_YEAR, type=int)

    download_config_parser = subparsers.add_parser(
        "download-config",
        help="Descarga ACLED para todos los países y años configurados.",
    )
    download_config_parser.add_argument("--limit", default=5000, type=int)

    subparsers.add_parser(
        "prepare-config",
        help="Prepara ACLED para todos los países y años configurados.",
    )

    subparsers.add_parser(
        "summary-config",
        help="Crea resúmenes ACLED para todos los países y años configurados.",
    )

    args = parser.parse_args()

    if args.command == "auth":
        test_auth()

    elif args.command == "test":
        test_query(args.country, args.year)

    elif args.command == "download":
        download_acled_events(
            country=args.country,
            year=args.year,
            limit=args.limit,
        )

    elif args.command == "prepare":
        prepare_acled_events(
            country=args.country,
            year=args.year,
        )

    elif args.command == "summary":
        summary = build_country_year_summary(
            country=args.country,
            year=args.year,
        )
        console.print(summary)

    elif args.command == "period-summary":
        summary = build_country_period_summary(
            country=args.country,
            start_year=args.start_year,
            end_year=args.end_year,
        )
        console.print(summary)

    elif args.command == "download-config":
        download_configured_acled(limit=args.limit)

    elif args.command == "prepare-config":
        prepare_configured_acled()

    elif args.command == "summary-config":
        summarize_configured_acled()

if __name__ == "__main__":
    main()