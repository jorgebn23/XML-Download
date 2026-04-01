from __future__ import annotations

import html
import json
import re
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup


LOGIN_HASH_PATTERN = re.compile(r"app\.sistemabase\.login\?([a-f0-9]+)", re.IGNORECASE)


def normalize_digits(value: Any) -> str:
    return re.sub(r"\D+", "", str(value or ""))


def normalize_text(value: Any) -> str:
    return str(value or "").strip()


def normalize_key(key: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(key or "").lower())


def extract_login_hash(html_text: str) -> str | None:
    match = LOGIN_HASH_PATTERN.search(html_text or "")
    return match.group(1) if match else None


def parse_html(html_text: str) -> BeautifulSoup:
    return BeautifulSoup(html_text or "", "lxml")


def extract_hidden_inputs(html_text: str) -> dict[str, str]:
    soup = parse_html(html_text)
    hidden_fields: dict[str, str] = {}

    for element in soup.select("input[name]"):
        name = normalize_text(element.get("name"))
        if not name:
            continue
        hidden_fields[name] = normalize_text(html.unescape(element.get("value", "")))

    return hidden_fields


def extract_form_action(html_text: str) -> str | None:
    soup = parse_html(html_text)
    form = soup.find("form", {"id": "MAINFORM"}) or soup.find("form")
    if not form:
        return None
    action = normalize_text(form.get("action"))
    return action or None


def extract_gxstate(html_text: str) -> dict[str, Any]:
    hidden_fields = extract_hidden_inputs(html_text)
    raw_value = hidden_fields.get("GXState")
    if not raw_value:
        return {}

    try:
        decoded = html.unescape(raw_value)
        parsed = json.loads(decoded)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def extract_server_class_from_url(url: str | None) -> str | None:
    if not url:
        return None

    parsed = urlparse(url)
    path = parsed.path.rsplit("/", 1)[-1]
    if not path.startswith("app."):
        return None
    return path.split("app.", 1)[1]


def extract_auth_token(gxstate: dict[str, Any], server_class: str | None = None) -> str | None:
    if server_class:
        normalized_server_class = server_class.upper()
        for key, value in gxstate.items():
            if not key.startswith("GX_AUTH_"):
                continue
            suffix = key.split("GX_AUTH_", 1)[1].upper()
            if suffix == normalized_server_class or normalized_server_class in suffix:
                return normalize_text(value)

    for key, value in gxstate.items():
        if key.startswith("GX_AUTH_"):
            return normalize_text(value)

    return None


def looks_like_login_page(html_text: str) -> bool:
    text = html_text or ""
    return "vUSUARIOLOGIN" in text and "gpxreCAPTCHA" in text


def is_close_window_page(html_text: str) -> bool:
    return "closeWindowServerScript" in (html_text or "")


def build_hsh_from_gxstate(gxstate: dict[str, Any], field_names: Iterable[str]) -> list[dict[str, str]]:
    hsh_list: list[dict[str, str]] = []
    for field_name in field_names:
        hash_value = gxstate.get(f"gxhash_{field_name}")
        if hash_value:
            hsh_list.append({"fld": field_name, "hsh": normalize_text(hash_value)})
    return hsh_list


def maybe_parse_json_string(value: Any) -> Any:
    if not isinstance(value, str):
        return value

    stripped = value.strip()
    if not stripped:
        return value

    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return value

    return value


def iter_nodes(data: Any) -> Iterable[Any]:
    yield data

    if isinstance(data, dict):
        for value in data.values():
            yield from iter_nodes(value)
    elif isinstance(data, list):
        for value in data:
            yield from iter_nodes(value)


def deduplicate_strings(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = normalize_text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def extract_messages(payload: dict[str, Any] | None) -> list[str]:
    if not payload:
        return []

    messages: list[str] = []
    gx_messages = payload.get("gxMessages", {})
    if not isinstance(gx_messages, dict):
        return messages

    for items in gx_messages.values():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            text = normalize_text(item.get("text") or item.get("message") or "")
            if not text:
                continue

            parsed = maybe_parse_json_string(text)
            if isinstance(parsed, dict):
                extracted = normalize_text(parsed.get("text") or parsed.get("title") or "")
                if extracted:
                    messages.append(extracted)
                    continue

            match = re.search(r'"text":"([^"]+)"', text)
            if match:
                messages.append(html.unescape(match.group(1)))
                continue

            messages.append(text)

    return deduplicate_strings(messages)


def find_redirect_url(payload: dict[str, Any] | None) -> str | None:
    if not payload:
        return None

    for node in iter_nodes(payload.get("gxCommands", [])):
        if isinstance(node, dict):
            redirect = node.get("redirect")
            if isinstance(redirect, dict):
                url = normalize_text(redirect.get("url"))
                if url:
                    return url
            url = normalize_text(node.get("url"))
            if url and "app." in url:
                return url

    return None


def collect_strings(data: Any) -> list[str]:
    strings: list[str] = []
    for node in iter_nodes(data):
        if isinstance(node, str):
            strings.append(node)
    return strings


def normalize_route(base_url: str, route_or_url: str) -> str:
    if route_or_url.startswith("http://") or route_or_url.startswith("https://"):
        return route_or_url
    return urljoin(base_url, route_or_url.lstrip("/"))


def deduplicate_companies(empresas: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []

    for empresa in empresas:
        cnpj = normalize_digits(empresa.get("cnpj"))
        if len(cnpj) != 14 or cnpj in seen:
            continue
        seen.add(cnpj)
        result.append(
            {
                "cnpj": cnpj,
                "razao_social": normalize_text(empresa.get("razao_social")),
            }
        )

    return result


def extract_company_candidates(data: Any) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []

    for node in iter_nodes(data):
        if not isinstance(node, dict):
            continue

        normalized = {normalize_key(key): value for key, value in node.items()}
        cnpj_value = (
            normalized.get("cnpj")
            or normalized.get("coninscnpj")
            or normalized.get("documento")
            or normalized.get("doc")
        )
        cnpj = normalize_digits(cnpj_value)
        if len(cnpj) != 14:
            continue

        razao_social = normalize_text(
            normalized.get("razaosocial")
            or normalized.get("nomeempresa")
            or normalized.get("empresa")
            or normalized.get("nome")
            or normalized.get("conrazsoc")
        )

        candidates.append({"cnpj": cnpj, "razao_social": razao_social})

    return deduplicate_companies(candidates)


def extract_active_company(
    gxstate: dict[str, Any] | None = None,
    hidden_fields: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    gxstate = gxstate or {}
    hidden_fields = hidden_fields or {}

    cnpj_candidates = [
        gxstate.get("vCNPJ"),
        gxstate.get("vCONINSCNPJ"),
        hidden_fields.get("vCNPJ"),
        hidden_fields.get("vCONINSCNPJ"),
    ]
    razao_candidates = [
        gxstate.get("vCONRAZSOC"),
        hidden_fields.get("vCONRAZSOC"),
    ]

    for key, value in hidden_fields.items():
        normalized_key = normalize_key(key)
        if "coninscnpj" in normalized_key or normalized_key.endswith("cnpj"):
            cnpj_candidates.append(value)
        if "conrazsoc" in normalized_key or "razaosocial" in normalized_key:
            razao_candidates.append(value)

    if payload:
        empresas = extract_company_candidates(payload)
        if empresas:
            cnpj_candidates.append(empresas[0]["cnpj"])
            razao_candidates.append(empresas[0]["razao_social"])

    cnpj = next((normalize_digits(value) for value in cnpj_candidates if len(normalize_digits(value)) == 14), "")
    razao_social = next((normalize_text(value) for value in razao_candidates if normalize_text(value)), "")

    if not cnpj and not razao_social:
        return None

    return {
        "cnpj": cnpj,
        "razao_social": razao_social,
    }


def normalize_note_candidate(node: dict[str, Any]) -> dict[str, Any] | None:
    normalized = {normalize_key(key): value for key, value in node.items()}
    chave = normalize_digits(
        normalized.get("chaveacesso")
        or normalized.get("totchacesso")
        or normalized.get("idechaveacesso")
    )
    if len(chave) != 44:
        return None

    numero = normalize_text(
        normalized.get("idennf")
        or normalized.get("nnf")
        or normalized.get("numero")
        or normalized.get("numeronota")
    )
    data_emissao = normalize_text(
        normalized.get("idedtaemissao")
        or normalized.get("dataemissao")
        or normalized.get("dtaemissao")
    )
    valor_total = normalize_text(
        normalized.get("totvlrnfe")
        or normalized.get("vlrnfe")
        or normalized.get("valortotal")
        or normalized.get("total")
    )

    return {
        "chave_acesso": chave,
        "numero": numero,
        "data_emissao": data_emissao,
        "valor_total": valor_total,
        "raw": node,
    }


def extract_notes(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not payload:
        return []

    notes_by_key: dict[str, dict[str, Any]] = {}

    for node in iter_nodes(payload):
        if not isinstance(node, dict):
            continue
        note = normalize_note_candidate(node)
        if not note:
            continue
        notes_by_key.setdefault(note["chave_acesso"], note)

    return list(notes_by_key.values())


def extract_total_count(payload: dict[str, Any] | None) -> int | None:
    if not payload:
        return None

    for node in iter_nodes(payload):
        if not isinstance(node, dict):
            continue

        for key, value in node.items():
            normalized_key = normalize_key(key)
            if normalized_key in {"vtotalnfe", "totalnfe", "recordcount"}:
                try:
                    return int(str(value).strip())
                except ValueError:
                    continue

    return None


def extract_scalar_by_key_fragments(data: Any, fragments: Iterable[str]) -> str | None:
    normalized_fragments = [normalize_key(fragment) for fragment in fragments]

    for node in iter_nodes(data):
        if not isinstance(node, dict):
            continue
        for key, value in node.items():
            normalized_key = normalize_key(key)
            if any(fragment in normalized_key for fragment in normalized_fragments):
                text = normalize_text(value)
                if text:
                    return text

    return None


def extract_route_candidates(html_text: str | None, payload: dict[str, Any] | None) -> list[str]:
    candidates: list[str] = []

    if html_text:
        soup = parse_html(html_text)
        for element in soup.find_all(["a", "form", "script", "link"]):
            for attr_name in ("href", "src", "action"):
                value = normalize_text(element.get(attr_name))
                if value:
                    candidates.append(value)

        page_text = soup.get_text(" ", strip=True)
        if page_text:
            candidates.extend(re.findall(r"app\.[a-zA-Z0-9_.]+", page_text))

    if payload:
        candidates.extend(collect_strings(payload))

    filtered: list[str] = []
    for candidate in candidates:
        text = normalize_text(candidate)
        lowered = text.lower()
        if "app." not in lowered:
            continue
        if any(fragment in lowered for fragment in ("static/", ".js", ".css", ".png", ".jpg")):
            continue
        filtered.append(text)

    return deduplicate_strings(filtered)


def extract_company_selection_candidates(html_text: str | None, payload: dict[str, Any] | None) -> list[str]:
    routes = extract_route_candidates(html_text, payload)
    preferred = [
        route
        for route in routes
        if any(token in route.lower() for token in ("empresa", "contrib", "procur", "selecion", "troca"))
    ]
    return preferred or routes


def extract_grid_action_options(html_text: str | None) -> list[int]:
    if not html_text:
        return []

    soup = parse_html(html_text)
    options: list[int] = []

    for select in soup.select("select"):
        identity = f"{select.get('name', '')} {select.get('id', '')}".upper()
        if "GRIDACTIONS" not in identity:
            continue

        for option in select.find_all("option"):
            value = normalize_text(option.get("value"))
            label = normalize_text(option.text)
            if not value:
                continue
            try:
                option_value = int(value)
            except ValueError:
                continue

            if label:
                options.append(option_value)

    deduped: list[int] = []
    seen: set[int] = set()
    for option in options:
        if option in seen:
            continue
        seen.add(option)
        deduped.append(option)

    return deduped


def extract_file_url(payload: dict[str, Any] | None) -> str | None:
    if not payload:
        return None

    likely_fragments = ("xml", "download", "arquivo", "path", "url", "temp", "file")

    for node in iter_nodes(payload):
        if isinstance(node, dict):
            for key, value in node.items():
                text = normalize_text(value)
                if not text:
                    continue
                normalized_key = normalize_key(key)
                if any(fragment in normalized_key for fragment in likely_fragments):
                    lowered = text.lower()
                    if any(fragment in lowered for fragment in (".xml", "/sefazonline/", "app.", "/temp/", "download")):
                        return text

    return None


_CHAVE_RE = re.compile(r"(?<!\d)(\d{44})(?!\d)")
_DATE_RE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_VALOR_RE = re.compile(r"\b(\d{1,3}(?:\.\d{3})*,\d{2})\b")


def _parse_grid_container_data(hidden_fields: dict[str, str]) -> list[dict[str, Any]]:
    """Parse the GridContainerDataV hidden input.

    GeneXus WorkWithPlus grids send row data as a JSON array of arrays in
    a hidden input named ``GridContainerDataV``.  Each inner array contains
    the column values for one row.  The column order matches the grid
    definition (DDO_GRID_Columnids).

    Typical NF-e row (12 columns):
      ["0","4448","1","02/02/2026","26575590000174","18108127000194",
       "1","1","1","1226022657559000017455001000004448...",  "100","1"]

    Typical NFC-e row (8 columns):
      ["0","1285","1","04/02/2026","","12260226575590000174650010000012851678503980",
       "26575590000174","1"]

    Index mapping:
      NF-e:
        [0]  selection flag
        [1]  numero (IDENNF)
        [2]  serie
        [3]  data_emissao (DD/MM/YYYY)
        [4]  CNPJ emitente
        [5]  CNPJ/CPF destinatario
        [6..8] flags (tpNF, status, etc.)
        [9]  chave_acesso (44 digits)
        [10+] extra columns

      NFC-e:
        [0]  selection flag
        [1]  numero (NFCENNF)
        [2]  serie
        [3]  data_emissao (DD/MM/YYYY)
        [4]  (vazio)
        [5]  chave_acesso (44 digits)
        [6]  CNPJ emitente
        [7]  flag
    """
    raw = hidden_fields.get("GridContainerDataV", "")
    if not raw or raw == "[]":
        return []

    try:
        rows = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []

    if not isinstance(rows, list):
        return []

    notes: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, list):
            continue

        # Find the 44-digit chave in the row
        chave = ""
        chave_index = -1
        for i, cell in enumerate(row):
            cell_str = str(cell)
            m = _CHAVE_RE.search(cell_str)
            if m:
                chave = m.group(1)
                chave_index = i
                break

        if not chave or chave in notes:
            continue

        # Detect grid type based on row length and chave position
        is_nfce = chave_index == 5 and len(row) <= 8  # NFC-e: chave at [5], 8 columns
        is_nfe = chave_index == 9 and len(row) >= 10  # NF-e: chave at [9], 12+ columns

        numero = ""
        data_emissao = ""
        valor_total = ""

        # Extract based on detected type
        if is_nfce or is_nfe:
            # Both have numero at [1] and data at [3]
            if len(row) >= 4:
                numero = str(row[1]).strip()
                data_emissao_raw = str(row[3]).strip()
                dm = _DATE_RE.search(data_emissao_raw)
                if dm:
                    data_emissao = dm.group(1)
        else:
            # Fallback: generic heuristic
            for cell in row:
                cell_str = str(cell)
                if not numero and cell_str and 1 <= len(cell_str) <= 9 and cell_str.isdigit() and cell_str != "0":
                    numero = cell_str
                if not data_emissao:
                    dm = _DATE_RE.search(cell_str)
                    if dm:
                        data_emissao = dm.group(1)

        # Search for valor_total across all columns
        for cell in row:
            cell_str = str(cell)
            if not valor_total:
                vm = _VALOR_RE.search(cell_str)
                if vm:
                    valor_total = vm.group(1)

        notes[chave] = {
            "chave_acesso": chave,
            "numero": numero,
            "data_emissao": data_emissao,
            "valor_total": valor_total,
        }

    return list(notes.values())


def extract_notes_from_html(html_text: str) -> list[dict[str, Any]]:
    """Extract NF-e / NFC-e notes from a GeneXus WorkWithPlus grid page.

    Primary source: ``GridContainerDataV`` hidden input (JSON array).
    Fallback: scan ``<tr>`` elements for 44-digit access keys.
    """
    if not html_text:
        return []

    soup = parse_html(html_text)
    hidden_fields = {}
    for element in soup.select("input[name]"):
        name = normalize_text(element.get("name"))
        if name:
            hidden_fields[name] = normalize_text(html.unescape(element.get("value", "")))

    # Primary: parse GridContainerDataV
    notes_list = _parse_grid_container_data(hidden_fields)
    if notes_list:
        import logging
        logger = logging.getLogger(__name__)
        logger.debug(f"[PARSER] GridContainerDataV: {len(notes_list)} notas extraidas (PRIMARY PATH)")
        return notes_list

    # Fallback: scan <tr> rows and hidden inputs
    import logging
    logger = logging.getLogger(__name__)
    notes: dict[str, dict[str, Any]] = {}

    tr_count = 0
    for row in soup.find_all("tr"):
        row_html = str(row)
        chave_match = _CHAVE_RE.search(row_html)
        if not chave_match:
            continue

        tr_count += 1
        chave = chave_match.group(1)
        if chave in notes:
            continue

        cells = [normalize_text(td.get_text(" ")) for td in row.find_all(["td", "th"])]

        data_emissao = ""
        for cell in cells:
            m = _DATE_RE.search(cell)
            if m:
                data_emissao = m.group(1)
                break

        valor_total = ""
        for cell in cells:
            m = _VALOR_RE.search(cell)
            if m:
                valor_total = m.group(1)
                break

        numero = ""
        for cell in cells:
            digits = re.sub(r"\D+", "", cell)
            if digits and 1 <= len(digits) <= 9 and digits != chave:
                numero = digits
                break

        notes[chave] = {
            "chave_acesso": chave,
            "numero": numero,
            "data_emissao": data_emissao,
            "valor_total": valor_total,
        }

    logger.debug(f"[PARSER] <tr> fallback: encontradas {tr_count} linhas com chaves, {len(notes)} unicas apos dedup")
    before_input_count = len(notes)

    # Also pick up chaves from hidden inputs
    input_chaves_found = 0
    for element in soup.find_all(["input", "a"]):
        for attr in ("value", "href"):
            raw = normalize_text(element.get(attr, ""))
            digits_only = re.sub(r"\D+", "", raw)
            m = _CHAVE_RE.search(digits_only)
            if m:
                chave = m.group(1)
                if chave not in notes:
                    input_chaves_found += 1
                    notes[chave] = {
                        "chave_acesso": chave,
                        "numero": "",
                        "data_emissao": "",
                        "valor_total": "",
                    }

    logger.debug(f"[PARSER] input/href fallback: +{input_chaves_found} novas chaves, total final: {len(notes)}")
    logger.debug(f"[PARSER] FALLBACK PATH: {len(notes)} notas extraidas")
    return list(notes.values())


def extract_xml_string(payload: dict[str, Any] | None) -> str | None:
    if not payload:
        return None

    for text in collect_strings(payload):
        stripped = text.strip()
        if stripped.startswith("<") and ("<nfeproc" in stripped.lower() or "<nfe" in stripped.lower()):
            return stripped
    return None
