"""Directorio de Empresas SEPREC extractor and normalizer (migrated from notebooks)."""

from __future__ import annotations

import ast
import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from seprec_data.http_client import PoliteSeprecClient
from seprec_data.transform import (
    normalize_whitespace,
    parse_non_negative_total,
    preserve_code_str,
    upsert_records_by_id,
)

BUSCAR_EMPRESAS_URL = "https://servicios.seprec.gob.bo/api/empresas/buscarEmpresas"
DETALLE_EMPRESA_URL = (
    "https://servicios.seprec.gob.bo/api/empresas/"
    "informacionBasicaEmpresa/{empresa_id}/establecimiento/{establecimiento_id}"
)

# ONLY locally verified internal SEPREC department IDs (never guess unobserved IDs).
VERIFIED_DEPT_ID_TO_INE: dict[str, str] = {
    "420": "02",  # LA PAZ (notebook/analisis_seprec.ipynb:225)
    "421": "03",  # COCHABAMBA (example/result_426118_439571.json:34-36)
}

DEPT_NAME_TO_INE: dict[str, str] = {
    "CHUQUISACA": "01",
    "LA PAZ": "02",
    "COCHABAMBA": "03",
    "ORURO": "04",
    "POTOSI": "05",
    "TARIJA": "06",
    "SANTA CRUZ": "07",
    "BENI": "08",
    "PANDO": "09",
}

VALID_INE_CODES = frozenset(DEPT_NAME_TO_INE.values())
_NUMERIC_ID_RE = re.compile(r"^[0-9]+\Z")

# Strict PII rule: NO raw phone numbers, emails, or contactos arrays in summary table.
EMPRESAS_RESUMEN_COLUMNS: tuple[str, ...] = (
    "id",
    "id_establecimiento",
    "estado",
    "nit",
    "matricula",
    "matricula_anterior",
    "razon_social",
    "id_estado_actualizacion",
    "codigo_estado_actualizacion",
    "nombre_estado_actualizacion",
    "id_tipo_unidad_economica",
    "codigo_tipo_unidad_economica",
    "nombre_tipo_unidad_economica",
    "mes_cierre_gestion",
    "ultimo_anio_actualizacion",
    "objeto_social",
    "id_direccion",
    "id_direccion_departamento",
    "codigo_direccion_departamento",
    "nombre_direccion_departamento",
    "ine_dpa_codigo",
    "provincia_nombre",
    "municipio_nombre",
    "latitud",
    "longitud",
    "es_persona_natural_pii",
    "tiene_telefono",
    "tiene_correo",
    "fuente_captura",
)


def _strip_accents_upper(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).upper().strip()


def map_departamento_ine(
    *,
    dept_id: Any = None,
    dept_code: Any = None,
    dept_name: Any = None,
) -> str | None:
    """Map SEPREC department attributes to canonical INE DPA ('01'..'09') without guessing IDs."""
    code_str = preserve_code_str(dept_code)
    if code_str is not None:
        padded = code_str.zfill(2) if code_str.isdigit() else code_str
        if padded in VALID_INE_CODES:
            return padded

    id_str = preserve_code_str(dept_id)
    if id_str is not None and id_str in VERIFIED_DEPT_ID_TO_INE:
        return VERIFIED_DEPT_ID_TO_INE[id_str]

    if dept_name is not None:
        norm_name = _strip_accents_upper(str(dept_name))
        if norm_name in DEPT_NAME_TO_INE:
            return DEPT_NAME_TO_INE[norm_name]

    return None


def _is_sole_proprietorship(tipo_ue_name: str | None) -> str:
    if tipo_ue_name and _strip_accents_upper(tipo_ue_name) == "EMPRESA UNIPERSONAL":
        return "true"
    return "false"


def _contact_presence_flags(contactos: Any) -> tuple[str | None, str | None]:
    """Detect whether phones/emails exist WITHOUT ever returning raw PII values."""
    if not isinstance(contactos, list):
        return None, None
    has_phone = False
    has_email = False
    for item in contactos:
        if not isinstance(item, Mapping):
            continue
        tipo = _strip_accents_upper(str(item.get("tipoContacto") or ""))
        descripciones = item.get("descripcion")
        if not isinstance(descripciones, list):
            continue
        for desc in descripciones:
            if not isinstance(desc, Mapping):
                continue
            if tipo == "TELEFONO" and preserve_code_str(desc.get("numero")):
                has_phone = True
            elif tipo == "CORREO" and preserve_code_str(desc.get("correo")):
                has_email = True
    return ("true" if has_phone else "false"), ("true" if has_email else "false")


def _safe_dict(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _validate_numeric_id(value: str | int, label: str) -> str:
    text = str(value)
    if isinstance(value, bool) or not _NUMERIC_ID_RE.fullmatch(text):
        raise ValueError(f"Invalid {label} (expected digits only): {value!r}")
    return text


def extract_buscar_empresas_rows(
    payload: Mapping[str, Any],
    *,
    fuente_captura: str = "buscar_empresas",
) -> list[dict[str, Any]]:
    """Extract flat per-row dicts directly from buscarEmpresas JSON (no jsonpath misalignment)."""
    datos = _safe_dict(payload.get("datos"))
    filas = datos.get("filas")
    if not isinstance(filas, list):
        return []

    rows: list[dict[str, Any]] = []
    for raw in filas:
        if not isinstance(raw, Mapping):
            continue
        estado_act = _safe_dict(raw.get("codEstadoActualizacion"))
        tipo_ue = _safe_dict(raw.get("codTipoUnidadEconomica"))
        direccion = _safe_dict(raw.get("direccion"))
        dept = _safe_dict(direccion.get("codDepartamento"))
        prov = _safe_dict(direccion.get("codProvincia"))
        muni = _safe_dict(direccion.get("codMunicipio"))

        dept_id = preserve_code_str(dept.get("id"))
        dept_code = preserve_code_str(dept.get("codigo"))
        dept_name = normalize_whitespace(dept.get("nombre"))
        tipo_ue_name = normalize_whitespace(tipo_ue.get("nombre"))
        tiene_tel, tiene_correo = _contact_presence_flags(raw.get("contactos"))

        rows.append(
            {
                "id": preserve_code_str(raw.get("id")),
                "id_establecimiento": preserve_code_str(raw.get("idEstablecimiento")),
                "estado": normalize_whitespace(raw.get("estado")),
                "nit": preserve_code_str(raw.get("nit")),
                "matricula": preserve_code_str(raw.get("matricula")),
                "matricula_anterior": preserve_code_str(raw.get("matriculaAnterior")),
                "razon_social": normalize_whitespace(raw.get("razonSocial")),
                "id_estado_actualizacion": preserve_code_str(estado_act.get("id")),
                "codigo_estado_actualizacion": preserve_code_str(estado_act.get("codigo")),
                "nombre_estado_actualizacion": normalize_whitespace(estado_act.get("nombre")),
                "id_tipo_unidad_economica": preserve_code_str(tipo_ue.get("id")),
                "codigo_tipo_unidad_economica": preserve_code_str(tipo_ue.get("codigo")),
                "nombre_tipo_unidad_economica": tipo_ue_name,
                "mes_cierre_gestion": preserve_code_str(raw.get("mesCierreGestion")),
                "ultimo_anio_actualizacion": preserve_code_str(raw.get("ultimoAnioActualizacion")),
                "objeto_social": None,
                "id_direccion": preserve_code_str(direccion.get("id")),
                "id_direccion_departamento": dept_id,
                "codigo_direccion_departamento": dept_code,
                "nombre_direccion_departamento": dept_name,
                "ine_dpa_codigo": map_departamento_ine(
                    dept_id=dept_id, dept_code=dept_code, dept_name=dept_name
                ),
                "provincia_nombre": normalize_whitespace(prov.get("nombre")),
                "municipio_nombre": normalize_whitespace(muni.get("nombre")),
                "latitud": preserve_code_str(direccion.get("latitud")),
                "longitud": preserve_code_str(direccion.get("longitud")),
                "es_persona_natural_pii": _is_sole_proprietorship(tipo_ue_name),
                "tiene_telefono": tiene_tel,
                "tiene_correo": tiene_correo,
                "fuente_captura": fuente_captura,
            }
        )
    return rows


def extract_empresa_detail_row(
    payload: Mapping[str, Any],
    *,
    establecimiento_id: str | None = None,
    fuente_captura: str = "informacion_basica_empresa",
) -> dict[str, Any]:
    """Normalize an informacionBasicaEmpresa payload into EMPRESAS_RESUMEN_COLUMNS without PII."""
    datos = _safe_dict(payload.get("datos"))
    if not datos:
        raise ValueError("Empresa detail JSON missing 'datos' object")

    estado_act = _safe_dict(datos.get("codEstadoActualizacion"))
    tipo_ue = _safe_dict(datos.get("codTipoUnidadEconomica"))
    direccion = _safe_dict(datos.get("direccion"))
    dept = _safe_dict(direccion.get("codDepartamento"))
    prov = _safe_dict(direccion.get("codProvincia"))
    muni = _safe_dict(direccion.get("codMunicipio"))

    objetos_raw = datos.get("objetos_sociales")
    objetos: list[str] = []
    if isinstance(objetos_raw, list):
        for item in objetos_raw:
            if isinstance(item, Mapping):
                text = normalize_whitespace(item.get("objetoSocial"))
                if text:
                    objetos.append(text)
    objeto_social = " | ".join(objetos) if objetos else None

    dept_id = preserve_code_str(dept.get("id"))
    dept_code = preserve_code_str(dept.get("codigo"))
    dept_name = normalize_whitespace(dept.get("nombre"))
    ine_code = map_departamento_ine(dept_id=dept_id, dept_code=dept_code, dept_name=dept_name)
    tipo_ue_name = normalize_whitespace(tipo_ue.get("nombre"))
    tiene_tel, tiene_correo = _contact_presence_flags(datos.get("contactos"))

    return {
        "id": preserve_code_str(datos.get("id")),
        "id_establecimiento": preserve_code_str(establecimiento_id)
        or preserve_code_str(datos.get("idEstablecimiento")),
        "estado": normalize_whitespace(datos.get("estado")),
        "nit": preserve_code_str(datos.get("nit")),
        "matricula": preserve_code_str(datos.get("matricula")),
        "matricula_anterior": preserve_code_str(datos.get("matriculaAnterior")),
        "razon_social": normalize_whitespace(datos.get("razonSocial")),
        "id_estado_actualizacion": preserve_code_str(estado_act.get("id")),
        "codigo_estado_actualizacion": preserve_code_str(estado_act.get("codigo")),
        "nombre_estado_actualizacion": normalize_whitespace(estado_act.get("nombre")),
        "id_tipo_unidad_economica": preserve_code_str(tipo_ue.get("id")),
        "codigo_tipo_unidad_economica": preserve_code_str(tipo_ue.get("codigo")),
        "nombre_tipo_unidad_economica": tipo_ue_name,
        "mes_cierre_gestion": preserve_code_str(datos.get("mesCierreGestion")),
        "ultimo_anio_actualizacion": preserve_code_str(datos.get("ultimoAnioActualizacion")),
        "objeto_social": objeto_social,
        "id_direccion": preserve_code_str(direccion.get("id")),
        "id_direccion_departamento": dept_id,
        "codigo_direccion_departamento": dept_code,
        "nombre_direccion_departamento": dept_name,
        "ine_dpa_codigo": ine_code,
        "provincia_nombre": normalize_whitespace(prov.get("nombre")),
        "municipio_nombre": normalize_whitespace(muni.get("nombre")),
        "latitud": preserve_code_str(direccion.get("latitud")),
        "longitud": preserve_code_str(direccion.get("longitud")),
        "es_persona_natural_pii": _is_sole_proprietorship(tipo_ue_name),
        "tiene_telefono": tiene_tel,
        "tiene_correo": tiene_correo,
        "fuente_captura": fuente_captura,
    }


def _empresa_source_meta(target: Path) -> tuple[str | None, str]:
    est_id: str | None = None
    match = re.match(r"^result_(\d+)_(\d+)\.json$", target.name)
    if match:
        est_id = match.group(2)
    try:
        source_label = target.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        source_label = target.name
    return est_id, f"repo_file:{source_label}"


def load_empresa_detail_file(path: Path) -> dict[str, Any]:
    """Load an informacionBasicaEmpresa JSON file (infers establecimiento_id from filename)."""
    target = Path(path)
    payload = json.loads(target.read_text(encoding="utf-8"))
    est_id, fuente_captura = _empresa_source_meta(target)
    return extract_empresa_detail_row(
        payload,
        establecimiento_id=est_id,
        fuente_captura=fuente_captura,
    )


def load_empresa_sample_file(path: Path) -> list[dict[str, Any]]:
    """Load either a single informacionBasicaEmpresa JSON or a buscarEmpresas datos.filas JSON."""
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in empresa sample file {target.name}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("Empresa sample JSON root must be an object")  # noqa: TRY004
    if "finalizado" in payload:
        finalizado = payload["finalizado"]
        if not isinstance(finalizado, bool) or finalizado is False:
            raise ValueError(
                f"Empresa sample JSON indicates finalizado={finalizado!r}; refusing to load"
            )
    if "datos" not in payload:
        raise ValueError("Empresa sample JSON missing 'datos' object")
    datos = payload["datos"]
    if not isinstance(datos, Mapping):
        raise ValueError("Empresa sample JSON 'datos' must be an object")  # noqa: TRY004
    est_id, fuente_captura = _empresa_source_meta(target)
    if "filas" in datos:
        if not isinstance(datos["filas"], list):
            raise ValueError("Empresa sample JSON 'datos.filas' must be a list")
        return extract_buscar_empresas_rows(
            payload,
            fuente_captura=fuente_captura,
        )
    return [
        extract_empresa_detail_row(
            payload,
            establecimiento_id=est_id,
            fuente_captura=fuente_captura,
        )
    ]


GH_PAGES_GEO_SOURCE = "gh-pages:f281f5100f1782d8ecfd37763bf23bae65506099:data/empresas_geo.json"
GH_PAGES_SAMPLE_SOURCE = "gh-pages:f281f5100f1782d8ecfd37763bf23bae65506099:data/empresas_sample.json"
_ESTADO_MATRICULA_ID_MAP = {
    "MATRICULA RENOVADA": "16",
    "MATRICULA NO RENOVADA": "17",
}
_TIPO_UE_ID_MAP = {
    "EMPRESA UNIPERSONAL": "18",
}


def load_gh_pages_empresas_files(
    geo_path: Path | None = None,
    sample_path: Path | None = None,
    *,
    reserved_matriculas: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize real SEPREC company snapshots from the repo's gh-pages branch without guessing IDs."""
    geo_items: list[Mapping[str, Any]] = []
    if geo_path is not None and Path(geo_path).is_file():
        loaded = json.loads(Path(geo_path).read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            geo_items = [it for it in loaded if isinstance(it, Mapping)]

    sample_items: list[Mapping[str, Any]] = []
    if sample_path is not None and Path(sample_path).is_file():
        loaded = json.loads(Path(sample_path).read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            sample_items = [it for it in loaded if isinstance(it, Mapping)]

    # Build unambiguous 1:1 lookup (normalized nombre, department) -> matricula from empresas_sample.
    key_counts: dict[tuple[str, str], set[str]] = {}
    for item in sample_items:
        nombre = normalize_whitespace(item.get("nombre"))
        depto_raw = normalize_whitespace(item.get("departamento"))
        mat = preserve_code_str(item.get("matricula"))
        if not nombre or not depto_raw or not mat:
            continue
        key = (_strip_accents_upper(nombre), _strip_accents_upper(depto_raw))
        key_counts.setdefault(key, set()).add(mat)

    unique_mat_lookup: dict[tuple[str, str], str] = {
        k: next(iter(mats)) for k, mats in key_counts.items() if len(mats) == 1
    }

    rows: list[dict[str, Any]] = []
    assigned_mats: set[str] = set(reserved_matriculas or ())

    for item in geo_items:
        rec_id = preserve_code_str(item.get("id"))
        if rec_id is None:
            continue
        nombre = normalize_whitespace(item.get("nombre"))
        depto_raw = normalize_whitespace(item.get("departamento"))
        est_mat = normalize_whitespace(item.get("estado_matricula"))
        tipo_ue = normalize_whitespace(item.get("tipo_ue"))
        est_mat_key = _strip_accents_upper(est_mat) if est_mat else ""
        tipo_key = _strip_accents_upper(tipo_ue) if tipo_ue else ""

        matched_mat: str | None = None
        if nombre and depto_raw:
            matched_mat = unique_mat_lookup.get(
                (_strip_accents_upper(nombre), _strip_accents_upper(depto_raw))
            )
            if matched_mat is not None:
                assigned_mats.add(matched_mat)

        rows.append(
            {
                "id": rec_id,
                "id_establecimiento": rec_id,
                "estado": normalize_whitespace(item.get("estado")),
                "nit": None,
                "matricula": matched_mat,
                "matricula_anterior": None,
                "razon_social": nombre,
                "id_estado_actualizacion": _ESTADO_MATRICULA_ID_MAP.get(est_mat_key),
                "codigo_estado_actualizacion": None,
                "nombre_estado_actualizacion": est_mat,
                "id_tipo_unidad_economica": _TIPO_UE_ID_MAP.get(tipo_key),
                "codigo_tipo_unidad_economica": None,
                "nombre_tipo_unidad_economica": tipo_ue,
                "mes_cierre_gestion": None,
                "ultimo_anio_actualizacion": None,
                "objeto_social": None,
                "id_direccion": None,
                "id_direccion_departamento": None,
                "codigo_direccion_departamento": None,
                "nombre_direccion_departamento": depto_raw,
                "ine_dpa_codigo": map_departamento_ine(dept_name=depto_raw),
                "provincia_nombre": None,
                "municipio_nombre": normalize_whitespace(item.get("municipio")),
                "latitud": preserve_code_str(item.get("lat")),
                "longitud": preserve_code_str(item.get("lon")),
                "es_persona_natural_pii": _is_sole_proprietorship(tipo_ue),
                "tiene_telefono": None,
                "tiene_correo": None,
                "fuente_captura": GH_PAGES_GEO_SOURCE,
            }
        )

    for item in sample_items:
        mat = preserve_code_str(item.get("matricula"))
        if not mat or mat in assigned_mats:
            continue
        assigned_mats.add(mat)
        nombre = normalize_whitespace(item.get("nombre"))
        depto_raw = normalize_whitespace(item.get("departamento"))
        est_mat = normalize_whitespace(item.get("estado_matricula"))
        tipo_ue = normalize_whitespace(item.get("tipo_ue"))
        est_mat_key = _strip_accents_upper(est_mat) if est_mat else ""
        tipo_key = _strip_accents_upper(tipo_ue) if tipo_ue else ""

        rows.append(
            {
                "id": f"MAT-{mat}",
                "id_establecimiento": f"MAT-{mat}",
                "estado": normalize_whitespace(item.get("estado")),
                "nit": None,
                "matricula": mat,
                "matricula_anterior": None,
                "razon_social": nombre,
                "id_estado_actualizacion": _ESTADO_MATRICULA_ID_MAP.get(est_mat_key),
                "codigo_estado_actualizacion": None,
                "nombre_estado_actualizacion": est_mat,
                "id_tipo_unidad_economica": _TIPO_UE_ID_MAP.get(tipo_key),
                "codigo_tipo_unidad_economica": None,
                "nombre_tipo_unidad_economica": tipo_ue,
                "mes_cierre_gestion": None,
                "ultimo_anio_actualizacion": None,
                "objeto_social": None,
                "id_direccion": None,
                "id_direccion_departamento": None,
                "codigo_direccion_departamento": None,
                "nombre_direccion_departamento": depto_raw,
                "ine_dpa_codigo": map_departamento_ine(dept_name=depto_raw),
                "provincia_nombre": None,
                "municipio_nombre": None,
                "latitud": None,
                "longitud": None,
                "es_persona_natural_pii": _is_sole_proprietorship(tipo_ue),
                "tiene_telefono": None,
                "tiene_correo": None,
                "fuente_captura": GH_PAGES_SAMPLE_SOURCE,
            }
        )

    return rows


def extract_embedded_analisis_sample(notebook_path: Path) -> list[dict[str, Any]]:
    """Safely extract verified embedded sample dict(s) from notebook/analisis_seprec.ipynb outputs."""
    nb_path = Path(notebook_path)
    if not nb_path.exists():
        return []
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        for output in cell.get("outputs", []):
            text_parts = output.get("text", [])
            if isinstance(text_parts, str):
                text_parts = [text_parts]
            for line in text_parts:
                candidate = line.strip()
                if not (candidate.startswith("{") and candidate.endswith("}")):
                    continue
                try:
                    parsed = ast.literal_eval(candidate)
                except (SyntaxError, ValueError):
                    continue
                if not isinstance(parsed, dict) or "id" not in parsed:
                    continue
                dept_id = preserve_code_str(parsed.get("id_direccion_departamento"))
                dept_code = preserve_code_str(parsed.get("codigo_direccion_departamento"))
                dept_name = normalize_whitespace(parsed.get("nombre_direccion_departamento"))
                tipo_ue_name = normalize_whitespace(parsed.get("nombre_tipo_unidad_economica"))
                rows.append(
                    {
                        "id": preserve_code_str(parsed.get("id")),
                        "id_establecimiento": preserve_code_str(parsed.get("id_establecimiento")),
                        "estado": normalize_whitespace(parsed.get("estado")),
                        "nit": preserve_code_str(parsed.get("nit")),
                        "matricula": preserve_code_str(parsed.get("matricula")),
                        "matricula_anterior": preserve_code_str(parsed.get("matricula_anterior")),
                        "razon_social": normalize_whitespace(parsed.get("razon_social")),
                        "id_estado_actualizacion": preserve_code_str(
                            parsed.get("id_estado_actualizacion")
                        ),
                        "codigo_estado_actualizacion": preserve_code_str(
                            parsed.get("codigo_estado_actualizacion")
                        ),
                        "nombre_estado_actualizacion": normalize_whitespace(
                            parsed.get("nombre_estado_actualizacion")
                        ),
                        "id_tipo_unidad_economica": preserve_code_str(
                            parsed.get("id_tipo_unidad_economica")
                        ),
                        "codigo_tipo_unidad_economica": preserve_code_str(
                            parsed.get("codigo_tipo_unidad_economica")
                        ),
                        "nombre_tipo_unidad_economica": tipo_ue_name,
                        "mes_cierre_gestion": None,
                        "ultimo_anio_actualizacion": None,
                        "objeto_social": None,
                        "id_direccion": preserve_code_str(parsed.get("id_direccion")),
                        "id_direccion_departamento": dept_id,
                        "codigo_direccion_departamento": dept_code,
                        "nombre_direccion_departamento": dept_name,
                        "ine_dpa_codigo": map_departamento_ine(
                            dept_id=dept_id, dept_code=dept_code, dept_name=dept_name
                        ),
                        "provincia_nombre": None,
                        "municipio_nombre": None,
                        "latitud": None,
                        "longitud": None,
                        "es_persona_natural_pii": _is_sole_proprietorship(tipo_ue_name),
                        "tiene_telefono": None,
                        "tiene_correo": None,
                        "fuente_captura": "repo_notebook:notebook/analisis_seprec.ipynb",
                    }
                )
    return rows


def fetch_buscar_empresas(
    client: PoliteSeprecClient,
    *,
    filtros: Sequence[str] = ("a", "e", "i", "o", "u"),
    limite: int = 10,
    max_pages_per_filter: int | None = None,
    base_url: str = BUSCAR_EMPRESAS_URL,
    on_batch: Callable[[list[dict[str, Any]]], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch SEPREC company search pages fixing all 6 legacy notebook bugs."""
    if not (10 <= limite <= 100):
        raise ValueError(f"limite must be between 10 and 100 (got {limite})")
    if max_pages_per_filter is not None and (
        isinstance(max_pages_per_filter, bool) or max_pages_per_filter < 1
    ):
        raise ValueError(f"max_pages_per_filter must be >= 1 (got {max_pages_per_filter!r})")

    all_rows: list[dict[str, Any]] = []
    stats_by_filter: dict[str, dict[str, Any]] = {}

    for filtro in filtros:
        page = 1
        max_pages: int | None = None
        total_data: int | None = None
        pages_consulted = 0
        pages_failed = 0
        seen_ids: set[str] = set()
        filter_rows: list[dict[str, Any]] = []

        while max_pages is None or page <= max_pages:
            response = client.get(
                base_url,
                params={"filtro": filtro, "limite": limite, "pagina": page},
                checkpoint_context={"stage": "buscar_empresas", "filtro": filtro, "pagina": page},
            )
            # Bug 1 fix: never fall through to .json() on non-200 status.
            if response.status_code != 200:
                pages_failed += 1
                if page == 1:
                    break
                page += 1
                continue

            try:
                payload = response.json()
            except (ValueError, json.JSONDecodeError):
                pages_failed += 1
                if page == 1:
                    break
                page += 1
                continue

            if (
                not isinstance(payload, Mapping)
                or payload.get("finalizado") is False
                or not isinstance(payload.get("datos"), Mapping)
            ):
                pages_failed += 1
                if page == 1:
                    break
                page += 1
                continue

            datos = payload["datos"]
            if page == 1:
                raw_total = datos.get("total")
                if raw_total is not None:
                    try:
                        total_data = parse_non_negative_total(
                            raw_total,
                            context=f"buscarEmpresas filtro={filtro} pagina={page}",
                        )
                    except ValueError:
                        pages_failed += 1
                        break
                    # Bug 2 fix: exact ceil division (no off-by-one on exact multiples).
                    max_pages = math.ceil(total_data / limite) if total_data > 0 else 0
                else:
                    total_data = 0
                    max_pages = 1
                if max_pages_per_filter is not None:
                    max_pages = min(max_pages, max_pages_per_filter)

            pages_consulted += 1
            extracted = extract_buscar_empresas_rows(payload, fuente_captura="api_live")
            if not extracted:
                break

            for row in extracted:
                rid = row.get("id")
                if rid is not None:
                    seen_ids.add(rid)
            filter_rows.extend(extracted)
            if on_batch is not None:
                on_batch(extracted)
            page += 1

        all_rows = upsert_records_by_id(all_rows, filter_rows, sort_desc_numeric_id=True)
        # Bug 3 fix: keep record-level faltantes separate from page-level failures.
        total_records = total_data if total_data is not None else 0
        stats_by_filter[filtro] = {
            "total_api_records": total_records,
            "unique_records": len(seen_ids),
            "missing_records": max(0, total_records - len(seen_ids)),
            "pages_consulted": pages_consulted,
            "pages_failed": pages_failed,
            "max_pages_planned": max_pages if max_pages is not None else 0,
        }

    return all_rows, {
        "filters": stats_by_filter,
        "unique_records_total": len(all_rows),
    }


def fetch_empresa_detail(
    client: PoliteSeprecClient,
    empresa_id: str | int,
    establecimiento_id: str | int,
    *,
    url_template: str = DETALLE_EMPRESA_URL,
) -> dict[str, Any]:
    """Fetch and normalize informacionBasicaEmpresa for one company establishment."""
    safe_emp = _validate_numeric_id(empresa_id, "empresa_id")
    safe_est = _validate_numeric_id(establecimiento_id, "establecimiento_id")
    url = url_template.format(empresa_id=safe_emp, establecimiento_id=safe_est)
    response = client.get(
        url,
        checkpoint_context={
            "stage": "empresa_detail",
            "empresa_id": safe_emp,
            "establecimiento_id": safe_est,
        },
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"informacionBasicaEmpresa({safe_emp}, {safe_est}) failed with HTTP {response.status_code}"
        )
    payload = response.json()
    return extract_empresa_detail_row(payload, establecimiento_id=safe_est, fuente_captura="api_live")
