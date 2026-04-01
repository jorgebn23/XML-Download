from __future__ import annotations

import base64
import logging
from datetime import datetime, timedelta
from typing import Any, Literal

from sefaz.auth import SefazPortalClient, SefazPortalError, XML_ROUTE, log_event
from sefaz.parser import (
    build_hsh_from_gxstate,
    extract_file_url,
    extract_grid_action_options,
    extract_notes_from_html,
    extract_scalar_by_key_fragments,
    extract_xml_string,
    normalize_digits,
    normalize_text,
)

from utils.file_storage import save_notes_to_disk
from utils.session_store import StoredSession


logger = logging.getLogger(__name__)

TipoConsulta = Literal["emitidas", "recebidas", "ambas"]

NFCE_ROUTE = "app.wmconsultardownloadnfce"

MAX_INTERVAL_DAYS = 15

# NF-e: vCONTRIBTIPO E=Emitido(saida), R=Recebido(entrada)
# NF-e: vIDETPNF 0=Entrada, 1=Saida, ""=Todas
# vIDESTATUS / vNFCESTATUS: 0=Todas, 1=Autorizada, 2=Cancelada, 3=Denegada
NFE_VARIANTS: dict[str, list[dict[str, str]]] = {
    "emitidas": [{"tipo_pesquisa": "P", "contrib_tipo": "E", "idetpnf": "1"}],
    "recebidas": [{"tipo_pesquisa": "P", "contrib_tipo": "R", "idetpnf": ""}],
    "ambas": [
        {"tipo_pesquisa": "P", "contrib_tipo": "E", "idetpnf": "1"},
        {"tipo_pesquisa": "P", "contrib_tipo": "R", "idetpnf": ""},
    ],
}

# HSH fields needed per page (extracted from EvtParms in JS)
NFE_HSH_FIELDS = [
    "vCNPJ", "vPGMNAME", "vDIASFILTRO", "vCONTEXTO",
    "vSEPARADOR", "vTODAY", "vCONRAZSOC", "vCONINSCNPJ",
    "vIDESITUACAONFE",
]

NFCE_HSH_FIELDS = [
    "vCNPJ", "vPGMNAME", "vDIASFILTRO", "vCONTEXTO",
    "vSEPARADOR", "vTODAY", "vCONRAZSOC", "vCONINSCNPJ",
]

XML_CLICK_HSH_FIELDS = ["vCONTEXTO", "vSEPARADOR", "vTODAY"]


def _coerce_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "t", "yes", "y"}


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _field(stored_session: StoredSession, name: str, default: Any = "") -> Any:
    if name in stored_session.current_hidden_fields:
        return stored_session.current_hidden_fields[name]
    if name in stored_session.current_gxstate:
        return stored_session.current_gxstate[name]
    return default


# ---------------------------------------------------------------------------
# Period splitting (portal accepts max 15 days per search)
# ---------------------------------------------------------------------------

def _parse_date(date_str: str) -> datetime:
    """Parse DD/MM/YYYY to datetime."""
    return datetime.strptime(date_str, "%d/%m/%Y")


def _format_date(dt: datetime) -> str:
    """Format datetime to DD/MM/YYYY."""
    return dt.strftime("%d/%m/%Y")


def split_period(data_inicio: str, data_fim: str) -> list[tuple[str, str]]:
    """Split a date range into chunks of at most MAX_INTERVAL_DAYS days.

    The portal treats the end date as **exclusive** (up to 00:00 of that day),
    so consecutive intervals must OVERLAP by 1 day at each boundary.  Without
    overlap, notes emitted on a boundary day fall through the gap between two
    intervals.  Deduplication by ``chave_acesso`` in the caller ensures no
    duplicates.
    """
    start = _parse_date(data_inicio)
    end = _parse_date(data_fim)

    if start > end:
        return []

    intervals: list[tuple[str, str]] = []
    current_start = start

    while current_start < end:
        current_end = min(current_start + timedelta(days=MAX_INTERVAL_DAYS), end)
        intervals.append((_format_date(current_start), _format_date(current_end)))
        current_start = current_end  # overlap: next interval starts at current_end

    # Edge case: start == end (single-day range)
    if not intervals:
        intervals.append((_format_date(start), _format_date(end)))

    return intervals


# ---------------------------------------------------------------------------
# DOSEARCH via form POST (non-AJAX — isAjax=false in the portal JS)
# ---------------------------------------------------------------------------

def _dosearch_nfe(
    client: SefazPortalClient,
    *,
    variant: dict[str, str],
    data_inicio: str,
    data_fim: str,
) -> list[dict[str, Any]]:
    """Submit DOSEARCH form POST for NF-e and return notes found in the HTML response."""
    extra_fields: dict[str, str] = {
        "vTIPOPESQUISA": variant["tipo_pesquisa"],
        "vCHAVEACESSO": "",
        "vPERINI": data_inicio,
        "vPERFIN": data_fim,
        "vCONTRIBTIPO": variant["contrib_tipo"],
        "vIDETPNF": variant["idetpnf"],
        "vIDESTATUS": "1",  # Autorizada
        "vCNPJBUSCA": "",
        "vLOADGRIDDATA": "false",
        "GRID_Rows": "999",
    }

    response = client.post_form_event(
        route_or_url=XML_ROUTE,
        event_name="'DOSEARCH'",
        extra_fields=extra_fields,
    )

    notes = extract_notes_from_html(response.text)
    subtipo_label = "emitidas" if variant["contrib_tipo"] == "E" else "recebidas"
    log_event(
        logging.INFO,
        "dosearch_nfe",
        tipo=subtipo_label,
        periodo=f"{data_inicio} a {data_fim}",
        idetpnf=variant["idetpnf"],
        notas_encontradas=len(notes),
    )
    return notes


def _dosearch_nfce(
    client: SefazPortalClient,
    *,
    data_inicio: str,
    data_fim: str,
) -> list[dict[str, Any]]:
    """Submit DOSEARCH form POST for NFC-e and return notes found in the HTML response."""
    extra_fields: dict[str, str] = {
        "vTIPOPESQUISA": "P",
        "vCHAVEACESSO": "",
        "vPERINI": data_inicio,
        "vPERFIN": data_fim,
        "vDATAFIM": data_fim,  # NFC-e needs vDATAFIM in addition to vPERFIN
        "vCNPJBUSCA": "",
        "vNFCESTATUS": "1",  # Autorizada
        "vLOADGRIDDATA": "false",
        "GRID_Rows": "999",
    }

    response = client.post_form_event(
        route_or_url=NFCE_ROUTE,
        event_name="'DOSEARCH'",
        extra_fields=extra_fields,
    )

    notes = extract_notes_from_html(response.text)

    # Extract hidden fields to check for total
    from sefaz.parser import extract_hidden_inputs
    hidden = extract_hidden_inputs(response.text)
    total_expected = hidden.get("vTOTALNFCE", hidden.get("vTOTAL", "?"))

    log_event(
        logging.INFO,
        "dosearch_nfce",
        periodo=f"{data_inicio} a {data_fim}",
        notas_encontradas=len(notes),
        total_esperado_portal=total_expected,
    )

    logger.debug(f"[NFCE] Período {data_inicio} a {data_fim}: encontradas {len(notes)} notas (portal: {total_expected})")
    return notes


# ---------------------------------------------------------------------------
# XML download helpers (shared by NF-e and NFC-e)
# ---------------------------------------------------------------------------

def _fetch_binary_route(client: SefazPortalClient, route_or_url: str) -> str | None:
    response = client._request("GET", route_or_url, referer=client.stored_session.current_url)
    content_type = normalize_text(response.headers.get("Content-Type"))

    if "xml" in content_type.lower():
        return base64.b64encode(response.content).decode("utf-8")

    try:
        text = response.text.strip()
    except Exception:
        text = ""

    if text.startswith("<") and ("<nfeproc" in text.lower() or "<nfe" in text.lower() or "<nfce" in text.lower()):
        return base64.b64encode(response.content).decode("utf-8")

    return None


def _download_note_xml(
    client: SefazPortalClient,
    note: dict[str, Any],
    *,
    route: str,
    obj_class: str,
    click_event: str,
) -> str:
    """Download XML for a single note (NF-e or NFC-e)."""
    stored_session = client.stored_session
    chave = normalize_digits(note.get("chave_acesso"))
    if len(chave) != 44:
        return ""

    hsh = build_hsh_from_gxstate(stored_session.current_gxstate, XML_CLICK_HSH_FIELDS)

    # Try direct click on the note number
    direct_payload = client.post_event(
        route_or_url=route,
        obj_class=obj_class,
        event_name=click_event,
        parms=[
            chave,
            _field(stored_session, "vCONTEXTO", ""),
            _field(stored_session, "vSEPARADOR", ""),
            _field(stored_session, "vTODAY", ""),
        ],
        hsh=hsh,
        referer=stored_session.current_url,
        follow_redirect=False,
    )

    xml_string = extract_xml_string(direct_payload)
    if xml_string:
        return base64.b64encode(xml_string.encode("utf-8")).decode("utf-8")

    file_url = extract_file_url(direct_payload)
    if file_url:
        xml_base64 = _fetch_binary_route(client, file_url)
        if xml_base64:
            return xml_base64

    # Try grid action options
    action_options = extract_grid_action_options(stored_session.current_html)
    if not action_options:
        action_options = [1, 2, 3]

    for option in action_options:
        action_payload = client.post_event(
            route_or_url=route,
            obj_class=obj_class,
            event_name="VGRIDACTIONS.CLICK",
            parms=[
                option,
                option,
                chave,
                _field(stored_session, "vCONTEXTO", ""),
                _field(stored_session, "vSEPARADOR", ""),
                _field(stored_session, "vTODAY", ""),
            ],
            hsh=hsh,
            referer=stored_session.current_url,
            follow_redirect=False,
        )

        xml_string = extract_xml_string(action_payload)
        if xml_string:
            return base64.b64encode(xml_string.encode("utf-8")).decode("utf-8")

        file_url = extract_file_url(action_payload)
        if file_url:
            xml_base64 = _fetch_binary_route(client, file_url)
            if xml_base64:
                return xml_base64

        hidden_path = extract_scalar_by_key_fragments(action_payload, ["vpath", "path", "arquivo"])
        if hidden_path:
            xml_base64 = _fetch_binary_route(client, hidden_path)
            if xml_base64:
                return xml_base64

    return ""


# ---------------------------------------------------------------------------
# Download XMLs for a list of notes (shared by NF-e and NFC-e)
# ---------------------------------------------------------------------------

def _download_notes(
    client: SefazPortalClient,
    notes_found: list[dict[str, Any]],
    *,
    route: str,
    obj_class: str,
    click_event: str,
    all_notes: dict[str, dict[str, str]],
    cnpj: str = "",
    doc_type: str = "",
    subtipo: str = "",
    progress: dict[str, Any] | None = None,
) -> None:
    """Download XML for each note and store in all_notes (deduped by chave_acesso).

    When *cnpj* and *doc_type* are provided, notes whose XML already exists
    on disk are skipped (no HTTP request), dramatically speeding up
    re-downloads.
    """
    from utils.file_storage import xml_exists_on_disk

    for note in notes_found:
        key = note["chave_acesso"]
        if key in all_notes:
            continue

        # Check disk cache — skip download if XML already saved
        if cnpj and doc_type:
            disk_path = xml_exists_on_disk(
                cnpj=cnpj,
                chave_acesso=key,
                data_emissao=normalize_text(note.get("data_emissao")),
                doc_type=doc_type,
                subtipo=subtipo,
            )
            if disk_path:
                all_notes[key] = {
                    "chave_acesso": note["chave_acesso"],
                    "numero": normalize_text(note.get("numero")),
                    "data_emissao": normalize_text(note.get("data_emissao")),
                    "valor_total": normalize_text(note.get("valor_total")),
                    "xml_base64": "",
                    "arquivo_salvo": disk_path,
                    "ja_existia": True,
                }
                if progress is not None:
                    progress["baixadas"] += 1
                log_event(logging.DEBUG, "xml_skip_cached", chave_acesso=key)
                continue

        xml_base64 = ""
        try:
            xml_base64 = _download_note_xml(
                client, note,
                route=route,
                obj_class=obj_class,
                click_event=click_event,
            )
        except SefazPortalError as exc:
            log_event(logging.ERROR, "xml_download_failed", chave_acesso=key, error=str(exc))

        all_notes[key] = {
            "chave_acesso": note["chave_acesso"],
            "numero": normalize_text(note.get("numero")),
            "data_emissao": normalize_text(note.get("data_emissao")),
            "valor_total": normalize_text(note.get("valor_total")),
            "xml_base64": xml_base64,
        }
        if progress is not None:
            progress["baixadas"] += 1


# ---------------------------------------------------------------------------
# Public API: NF-e
# ---------------------------------------------------------------------------

def download_xmls(
    *,
    stored_session: StoredSession,
    tipo: TipoConsulta,
    data_inicio: str,
    data_fim: str,
    progress: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    client = SefazPortalClient(stored_session)
    client.open_xml_page()

    empresa = stored_session.active_company or {}
    cnpj = normalize_digits(empresa.get("cnpj", ""))
    razao_social = empresa.get("razao_social", "")
    all_notes: dict[str, dict[str, str]] = {}

    # Portal treats end date as exclusive (up to 00:00), so extend by +1 day
    end_date = _parse_date(data_fim) + timedelta(days=1)
    data_fim_inclusive = _format_date(end_date)
    intervals = split_period(data_inicio, data_fim_inclusive)

    log_event(
        logging.INFO,
        "download_nfe_start",
        tipo=tipo,
        periodo=f"{data_inicio} a {data_fim}",
        intervalos=len(intervals),
        cnpj=cnpj,
    )

    for variant in NFE_VARIANTS[tipo]:
        subtipo = "emitidas" if variant["contrib_tipo"] == "E" else "recebidas"
        before_keys = set(all_notes.keys())

        for interval_start, interval_end in intervals:
            client.open_xml_page()  # reload page state before each search
            notes_found = _dosearch_nfe(
                client,
                variant=variant,
                data_inicio=interval_start,
                data_fim=interval_end,
            )
            if progress is not None:
                new_count = sum(1 for n in notes_found if n["chave_acesso"] not in all_notes)
                progress["total_estimado"] += new_count
            _download_notes(
                client,
                notes_found,
                route=XML_ROUTE,
                obj_class="wmconsultardownloadnfe",
                click_event="IDENNF.CLICK",
                all_notes=all_notes,
                cnpj=cnpj,
                doc_type="nfe",
                subtipo=subtipo,
                progress=progress,
            )

        new_keys = set(all_notes.keys()) - before_keys
        log_event(
            logging.INFO,
            "download_nfe_subtipo_done",
            subtipo=subtipo,
            notas_novas=len(new_keys),
            total_acumulado=len(all_notes),
            intervalos_percorridos=len(intervals),
        )

        if cnpj:
            new_notes = [all_notes[k] for k in all_notes if k not in before_keys]
            save_notes_to_disk(new_notes, cnpj=cnpj, doc_type="nfe", subtipo=subtipo, razao_social=razao_social)

    log_event(
        logging.INFO,
        "download_nfe_completed",
        total=len(all_notes),
        tipo=tipo,
        empresa_ativa=stored_session.active_company,
    )

    return list(all_notes.values())


# ---------------------------------------------------------------------------
# Public API: NFC-e
# ---------------------------------------------------------------------------

def download_nfce_xmls(
    *,
    stored_session: StoredSession,
    data_inicio: str,
    data_fim: str,
    progress: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    client = SefazPortalClient(stored_session)
    empresa = stored_session.active_company or {}
    cnpj = normalize_digits(empresa.get("cnpj", ""))
    razao_social = empresa.get("razao_social", "")

    all_notes: dict[str, dict[str, str]] = {}

    # Portal filters by hour (00:00), so extend final date by +1 day to include all notes
    # emitted on the final day up to 23:59:59
    end_date = _parse_date(data_fim) + timedelta(days=1)
    data_fim_inclusive = _format_date(end_date)

    intervals = split_period(data_inicio, data_fim_inclusive)

    log_event(
        logging.INFO,
        "download_nfce_start",
        periodo=f"{data_inicio} a {data_fim}",
        intervalos=len(intervals),
        cnpj=cnpj,
    )

    for idx, (interval_start, interval_end) in enumerate(intervals, 1):
        before_count = len(all_notes)
        logger.debug(f"[NFCE] Intervalo {idx}/{len(intervals)}: {interval_start} a {interval_end}")

        client.open_page(NFCE_ROUTE)  # reload page state before each search
        notes_found = _dosearch_nfce(
            client,
            data_inicio=interval_start,
            data_fim=interval_end,
        )

        logger.debug(f"[NFCE] ANTES: {len(all_notes)} notas acumuladas, ENCONTRADAS: {len(notes_found)}")

        if progress is not None:
            new_count = sum(1 for n in notes_found if n["chave_acesso"] not in all_notes)
            progress["total_estimado"] += new_count
        _download_notes(
            client,
            notes_found,
            route=NFCE_ROUTE,
            obj_class="wmconsultardownloadnfce",
            click_event="NFCENNF.CLICK",
            all_notes=all_notes,
            cnpj=cnpj,
            doc_type="nfce",
            progress=progress,
        )

        after_count = len(all_notes)
        logger.debug(f"[NFCE] DEPOIS: {after_count} notas acumuladas (+{after_count - before_count} novas)")

    result = list(all_notes.values())

    # Validation check
    unique_chaves = len(set(n["chave_acesso"] for n in result))
    if unique_chaves != len(result):
        logger.error(f"[NFCE] DUPLICATAS DETECTADAS! Total: {len(result)}, Unicas: {unique_chaves}")

    if cnpj:
        save_notes_to_disk(result, cnpj=cnpj, doc_type="nfce", razao_social=razao_social)

    log_event(
        logging.INFO,
        "download_nfce_completed",
        total=len(all_notes),
        intervalos_percorridos=len(intervals),
        empresa_ativa=stored_session.active_company,
    )

    logger.info(f"[NFCE] TOTAL FINAL: {len(result)} notas (chaves unicas: {unique_chaves})")
    return result


# ---------------------------------------------------------------------------
# Public API: download for all companies
# ---------------------------------------------------------------------------

def download_xmls_for_all_companies(
    *,
    stored_session: StoredSession,
    tipo: TipoConsulta,
    data_inicio: str,
    data_fim: str,
    incluir_nfce: bool = True,
) -> dict[str, dict[str, Any]]:
    client = SefazPortalClient(stored_session)
    client.open_xml_page()

    empresas = stored_session.empresas
    if not empresas:
        if stored_session.active_company:
            empresas = [stored_session.active_company]
        else:
            raise SefazPortalError("Nenhuma empresa foi encontrada na sessao autenticada.")

    resultados: dict[str, dict[str, Any]] = {}

    for empresa in empresas:
        cnpj = normalize_digits(empresa.get("cnpj"))
        empresa_info = {
            "cnpj": cnpj,
            "razao_social": normalize_text(empresa.get("razao_social")),
        }

        # --- NF-e ---
        nfe_emitidas: list[dict[str, str]] = []
        nfe_recebidas: list[dict[str, str]] = []
        nfce_notas: list[dict[str, str]] = []
        erro: str | None = None

        try:
            client.select_company(cnpj)

            # Download NF-e (emitidas/recebidas/ambas conforme 'tipo')
            all_nfe = download_xmls(
                stored_session=stored_session,
                tipo=tipo,
                data_inicio=data_inicio,
                data_fim=data_fim,
            )

            # Separate emitidas vs recebidas by checking chave_acesso prefix
            # The 7th-20th digits of the chave are the CNPJ of the emitter
            for nota in all_nfe:
                chave = normalize_digits(nota.get("chave_acesso", ""))
                emitter_cnpj = chave[6:20] if len(chave) == 44 else ""
                if emitter_cnpj == cnpj:
                    nfe_emitidas.append(nota)
                else:
                    nfe_recebidas.append(nota)

            # --- NFC-e ---
            if incluir_nfce:
                nfce_notas = download_nfce_xmls(
                    stored_session=stored_session,
                    data_inicio=data_inicio,
                    data_fim=data_fim,
                )

        except Exception as exc:
            erro = str(exc)

        resultados[cnpj] = {
            "empresa": empresa_info,
            "nfe": {
                "emitidas": {
                    "total": len(nfe_emitidas),
                    "notas": nfe_emitidas,
                },
                "recebidas": {
                    "total": len(nfe_recebidas),
                    "notas": nfe_recebidas,
                },
            },
            "nfce": {
                "total": len(nfce_notas),
                "notas": nfce_notas,
            },
            "erro": erro,
        }

    return resultados
