from __future__ import annotations

import base64
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DOWNLOAD_DIR = os.getenv("SEFAZ_DOWNLOAD_DIR", "downloads")

_DATE_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def _extract_year_month(data_emissao: str, chave_acesso: str = "") -> tuple[str, str]:
    """Extract (year, month) from DD/MM/YYYY string.

    Falls back to extracting from chave_acesso (AAMMDD at positions 2-7).
    Only uses current date as last resort.
    """
    # Try data_emissao first
    m = _DATE_RE.search(data_emissao or "")
    if m:
        return m.group(3), m.group(2)

    # Try extracting from chave_acesso (44 digits: AAMMDD is at position 2-7)
    chave = (chave_acesso or "").replace(".", "").replace(" ", "").replace("-", "")
    if len(chave) >= 8 and chave[2:8].isdigit():
        # Format: AAMMDD -> convert to YYYY/MM
        aammdd = chave[2:8]
        aa = int(aammdd[0:2])
        mm = aammdd[2:4]

        # Convert 2-digit year to 4-digit (assume 2000-2099 for NFC-e)
        yyyy = f"20{aa}"
        return yyyy, mm

    # Last resort: use current date
    now = datetime.now()
    return str(now.year), f"{now.month:02d}"


def _sanitize_folder_name(name: str) -> str:
    """Remove characters that are invalid in Windows folder names."""
    return re.sub(r'[\\/:*?"<>|]', '', name).strip().rstrip('.')


def _build_cnpj_folder(cnpj: str, razao_social: str = "") -> str:
    """Build the top-level folder name: '26575590000174 - MARCELO FERRO LTDA' or just CNPJ."""
    if razao_social:
        safe_name = _sanitize_folder_name(razao_social)
        if safe_name:
            return f"{cnpj} - {safe_name}"
    return cnpj


def _find_cnpj_base(cnpj: str) -> Path:
    """Find existing base folder for a CNPJ (supports both old and new naming)."""
    base = Path(DOWNLOAD_DIR)
    # Check for folders starting with this CNPJ
    if base.exists():
        for d in base.iterdir():
            if d.is_dir() and d.name.startswith(cnpj):
                return d
    return base / cnpj


def xml_exists_on_disk(
    *,
    cnpj: str,
    chave_acesso: str,
    data_emissao: str,
    doc_type: str,
    subtipo: str = "",
) -> str | None:
    """Check if an XML file already exists on disk. Returns relative path or None."""
    year, month = _extract_year_month(data_emissao, chave_acesso)
    cnpj_base = _find_cnpj_base(cnpj)

    if doc_type == "nfe" and subtipo:
        rel_dir = cnpj_base / "nfe" / subtipo / year / month
    elif doc_type == "nfce":
        rel_dir = cnpj_base / "nfce" / year / month
    else:
        rel_dir = cnpj_base / doc_type / year / month

    filepath = rel_dir / f"{chave_acesso}.xml"
    if filepath.exists():
        return str(filepath).replace("\\", "/")
    return None


def save_xml_to_disk(
    *,
    cnpj: str,
    chave_acesso: str,
    xml_base64: str,
    data_emissao: str,
    doc_type: str,
    subtipo: str = "",
    razao_social: str = "",
) -> tuple[str | None, bool]:
    """Save a decoded XML to disk and return (relative_path, already_existed)."""
    if not xml_base64:
        return None, False

    year, month = _extract_year_month(data_emissao, chave_acesso)
    cnpj_folder = _build_cnpj_folder(cnpj, razao_social)

    if doc_type == "nfe" and subtipo:
        rel_dir = Path(DOWNLOAD_DIR) / cnpj_folder / "nfe" / subtipo / year / month
    elif doc_type == "nfce":
        rel_dir = Path(DOWNLOAD_DIR) / cnpj_folder / "nfce" / year / month
    else:
        rel_dir = Path(DOWNLOAD_DIR) / cnpj_folder / doc_type / year / month

    rel_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{chave_acesso}.xml"
    filepath = rel_dir / filename
    rel_path = str(filepath).replace("\\", "/")

    if filepath.exists():
        logger.info("xml_already_exists path=%s", rel_path)
        return rel_path, True

    try:
        xml_bytes = base64.b64decode(xml_base64)
        filepath.write_bytes(xml_bytes)
        logger.info("xml_saved path=%s size=%d", rel_path, len(xml_bytes))
    except Exception:
        logger.exception("xml_save_failed path=%s", rel_path)
        return None, False

    return rel_path, False


def save_notes_to_disk(
    notes: list[dict[str, Any]],
    *,
    cnpj: str,
    doc_type: str,
    subtipo: str = "",
    razao_social: str = "",
) -> list[dict[str, Any]]:
    """Save all notes with xml_base64 to disk and enrich with file info."""
    for note in notes:
        xml_b64 = note.get("xml_base64", "")
        path, existed = save_xml_to_disk(
            cnpj=cnpj,
            chave_acesso=note.get("chave_acesso", ""),
            xml_base64=xml_b64,
            data_emissao=note.get("data_emissao", ""),
            doc_type=doc_type,
            subtipo=subtipo,
            razao_social=razao_social,
        )
        if not note.get("arquivo_salvo"):
            note["arquivo_salvo"] = path
        if not note.get("ja_existia"):
            note["ja_existia"] = existed
    return notes


def list_saved_files(cnpj: str) -> list[dict[str, Any]]:
    """List all saved XML files for a given CNPJ (supports both old and new folder naming)."""
    base = _find_cnpj_base(cnpj)
    if not base.exists():
        return []

    files: list[dict[str, Any]] = []
    for xml_path in base.rglob("*.xml"):
        rel = str(xml_path).replace("\\", "/")
        parts = xml_path.relative_to(base).parts

        tipo = parts[0] if len(parts) > 1 else ""
        subtipo = ""
        if tipo == "nfe" and len(parts) > 2 and parts[1] in ("emitidas", "recebidas"):
            subtipo = parts[1]

        chave = xml_path.stem
        stat = xml_path.stat()

        files.append({
            "tipo": tipo,
            "subtipo": subtipo,
            "chave_acesso": chave,
            "caminho": rel,
            "tamanho_bytes": stat.st_size,
            "data_modificacao": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        })

    return files
