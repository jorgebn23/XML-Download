"""Generate Excel reports from downloaded XML files.

Reads all XMLs from the downloads folder, extracts CRT (Código de Regime
Tributário) from the emitter, groups companies by tax regime, and produces
a professional .xlsx workbook with three tabs:
  1. Simples Nacional  (CRT=1 or CRT=2)
  2. Lucro Presumido   (CRT=3, except FT SILVA)
  3. Lucro Real         (FT SILVA LTDA and subsidiaries only)
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)

NS = "{http://www.portalfiscal.inf.br/nfe}"

# FT SILVA LTDA and subsidiaries → Lucro Real (user rule)
_FT_SILVA_RE = re.compile(r"F\.?\s*T\.?\s*SILVA", re.IGNORECASE)

DOWNLOAD_DIR = "downloads"


def _is_ft_silva(nome: str) -> bool:
    """Check if company name matches FT SILVA LTDA or variants."""
    return bool(_FT_SILVA_RE.search(nome or ""))


def _regime_label(crt: str, nome: str) -> str:
    """Map CRT + company name to regime label."""
    if _is_ft_silva(nome):
        return "Lucro Real"
    if crt in ("1", "2"):
        return "Simples Nacional"
    # CRT=3, CRT=4 or unknown → Lucro Presumido
    return "Lucro Presumido"


def _extract_emit_info(xml_path: Path) -> dict[str, str] | None:
    """Extract emitter CNPJ, name, and CRT from an XML file."""
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        emit = root.find(f".//{NS}emit")
        if emit is None:
            return None
        cnpj = emit.findtext(f"{NS}CNPJ", "")
        nome = emit.findtext(f"{NS}xNome", "")
        crt = emit.findtext(f"{NS}CRT", "")
        return {"cnpj": cnpj, "nome": nome, "crt": crt}
    except Exception:
        return None


def _format_cnpj(c: str) -> str:
    c = re.sub(r"\D", "", c)
    if len(c) == 14:
        return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"
    return c


def scan_downloads(download_dir: str | None = None) -> dict[str, dict[str, Any]]:
    """Scan all XMLs and build a per-company summary.

    Returns dict keyed by owner CNPJ (folder-level) with:
      - cnpj, razao_social, crt, regime
      - nfe_emitidas, nfe_recebidas, nfce counts
    """
    base = Path(download_dir or DOWNLOAD_DIR)
    if not base.exists():
        return {}

    companies: dict[str, dict[str, Any]] = {}

    for company_dir in sorted(base.iterdir()):
        if not company_dir.is_dir():
            continue

        folder_name = company_dir.name
        # Extract CNPJ from folder (may be "26575590000174 - MARCELO FERRO LTDA")
        cnpj = re.sub(r"\D.*", "", folder_name).strip()
        if not cnpj:
            continue

        razao_from_folder = ""
        if " - " in folder_name:
            razao_from_folder = folder_name.split(" - ", 1)[1].strip()

        nfe_emitidas = 0
        nfe_recebidas = 0
        nfce = 0
        crt_found = ""
        nome_found = ""

        # Count NF-e emitidas
        emitidas_dir = company_dir / "nfe" / "emitidas"
        if emitidas_dir.exists():
            emitidas_files = list(emitidas_dir.rglob("*.xml"))
            nfe_emitidas = len(emitidas_files)
            # Try to get CRT from an emitida (company is the emitter)
            if not crt_found:
                for f in emitidas_files[:5]:
                    info = _extract_emit_info(f)
                    if info and info["cnpj"] == cnpj and info["crt"]:
                        crt_found = info["crt"]
                        nome_found = info["nome"]
                        break

        # Count NF-e recebidas
        recebidas_dir = company_dir / "nfe" / "recebidas"
        if recebidas_dir.exists():
            nfe_recebidas = len(list(recebidas_dir.rglob("*.xml")))

        # Count NFC-e (company is always the emitter)
        nfce_dir = company_dir / "nfce"
        if nfce_dir.exists():
            nfce_files = list(nfce_dir.rglob("*.xml"))
            nfce = len(nfce_files)
            # Try to get CRT from NFC-e
            if not crt_found:
                for f in nfce_files[:5]:
                    info = _extract_emit_info(f)
                    if info and info["crt"]:
                        crt_found = info["crt"]
                        nome_found = info["nome"]
                        break

        # If still no CRT, check if there are only recebidas
        # Try to find dest info for this CNPJ from recebidas
        if not crt_found and recebidas_dir.exists():
            for f in list(recebidas_dir.rglob("*.xml"))[:5]:
                try:
                    tree = ET.parse(f)
                    root = tree.getroot()
                    dest = root.find(f".//{NS}dest")
                    if dest is not None:
                        dcnpj = dest.findtext(f"{NS}CNPJ", "")
                        if dcnpj == cnpj:
                            dnome = dest.findtext(f"{NS}xNome", "")
                            if dnome:
                                nome_found = dnome
                            break
                except Exception:
                    pass

        # Legacy structure: nfe/YYYY/MM/*.xml (no emitidas/recebidas subfolders)
        nfe_root = company_dir / "nfe"
        if nfe_root.exists():
            for year_dir in nfe_root.iterdir():
                if year_dir.is_dir() and year_dir.name.isdigit():
                    count = len(list(year_dir.rglob("*.xml")))
                    if count > 0:
                        nfe_emitidas += count
                        # Try CRT from legacy files
                        if not crt_found:
                            for f in list(year_dir.rglob("*.xml"))[:5]:
                                info = _extract_emit_info(f)
                                if info and info["cnpj"] == cnpj and info["crt"]:
                                    crt_found = info["crt"]
                                    nome_found = info["nome"]
                                    break

        razao = nome_found or razao_from_folder or ""
        regime = _regime_label(crt_found, razao)

        companies[cnpj] = {
            "cnpj": cnpj,
            "razao_social": razao,
            "crt": crt_found,
            "regime": regime,
            "nfe_emitidas": nfe_emitidas,
            "nfe_recebidas": nfe_recebidas,
            "nfce": nfce,
            "total": nfe_emitidas + nfe_recebidas + nfce,
        }

    return companies


# ---------------------------------------------------------------------------
# Excel generation
# ---------------------------------------------------------------------------

# Style constants
_HEADER_FONT = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
_HEADER_FILL_SIMPLES = PatternFill(start_color="2E7D32", end_color="2E7D32", fill_type="solid")
_HEADER_FILL_PRESUMIDO = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
_HEADER_FILL_REAL = PatternFill(start_color="C62828", end_color="C62828", fill_type="solid")
_TITLE_FONT = Font(name="Segoe UI", size=14, bold=True)
_SUBTITLE_FONT = Font(name="Segoe UI", size=10, color="666666")
_TOTAL_FONT = Font(name="Segoe UI", size=11, bold=True)
_TOTAL_FILL = PatternFill(start_color="F5F5F5", end_color="F5F5F5", fill_type="solid")
_THIN_BORDER = Border(
    left=Side(style="thin", color="CCCCCC"),
    right=Side(style="thin", color="CCCCCC"),
    top=Side(style="thin", color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)
_DATA_FONT = Font(name="Segoe UI", size=10)
_CNPJ_FONT = Font(name="Consolas", size=10)


def _write_sheet(
    ws,
    title: str,
    companies: list[dict[str, Any]],
    header_fill: PatternFill,
) -> None:
    """Write a formatted sheet for one tax regime."""
    row = 1

    # Title
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = _TITLE_FONT
    row += 1

    # Subtitle
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    cell = ws.cell(row=row, column=1, value=f"Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    cell.font = _SUBTITLE_FONT
    row += 2

    # Headers
    headers = ["#", "CNPJ", "Razao Social", "NF-e Emitidas", "NF-e Recebidas", "NFC-e", "Total"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.font = _HEADER_FONT
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _THIN_BORDER
    row += 1

    # Data
    total_emit = 0
    total_receb = 0
    total_nfce = 0
    total_geral = 0

    for idx, c in enumerate(companies, 1):
        ws.cell(row=row, column=1, value=idx).font = _DATA_FONT
        ws.cell(row=row, column=1).alignment = Alignment(horizontal="center")

        cnpj_cell = ws.cell(row=row, column=2, value=_format_cnpj(c["cnpj"]))
        cnpj_cell.font = _CNPJ_FONT

        ws.cell(row=row, column=3, value=c["razao_social"]).font = _DATA_FONT
        ws.cell(row=row, column=4, value=c["nfe_emitidas"]).font = _DATA_FONT
        ws.cell(row=row, column=4).alignment = Alignment(horizontal="center")
        ws.cell(row=row, column=5, value=c["nfe_recebidas"]).font = _DATA_FONT
        ws.cell(row=row, column=5).alignment = Alignment(horizontal="center")
        ws.cell(row=row, column=6, value=c["nfce"]).font = _DATA_FONT
        ws.cell(row=row, column=6).alignment = Alignment(horizontal="center")
        ws.cell(row=row, column=7, value=c["total"]).font = _DATA_FONT
        ws.cell(row=row, column=7).alignment = Alignment(horizontal="center")

        for col in range(1, 8):
            ws.cell(row=row, column=col).border = _THIN_BORDER

        total_emit += c["nfe_emitidas"]
        total_receb += c["nfe_recebidas"]
        total_nfce += c["nfce"]
        total_geral += c["total"]
        row += 1

    # Totals row
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
    total_label = ws.cell(row=row, column=1, value="TOTAL GERAL")
    total_label.font = _TOTAL_FONT
    total_label.fill = _TOTAL_FILL
    total_label.alignment = Alignment(horizontal="right")

    for col, val in [(4, total_emit), (5, total_receb), (6, total_nfce), (7, total_geral)]:
        cell = ws.cell(row=row, column=col, value=val)
        cell.font = _TOTAL_FONT
        cell.fill = _TOTAL_FILL
        cell.alignment = Alignment(horizontal="center")
        cell.border = _THIN_BORDER

    for col in range(1, 4):
        ws.cell(row=row, column=col).border = _THIN_BORDER

    # Column widths
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 48
    ws.column_dimensions["D"].width = 16
    ws.column_dimensions["E"].width = 18
    ws.column_dimensions["F"].width = 12
    ws.column_dimensions["G"].width = 12


def generate_report(download_dir: str | None = None, output_path: str | None = None) -> str:
    """Generate the Excel report and return the file path."""
    import os

    base_dir = download_dir or os.getenv("SEFAZ_DOWNLOAD_DIR", DOWNLOAD_DIR)
    companies = scan_downloads(base_dir)

    if not companies:
        raise ValueError("Nenhum XML encontrado na pasta de downloads.")

    # Group by regime
    simples = [c for c in companies.values() if c["regime"] == "Simples Nacional"]
    presumido = [c for c in companies.values() if c["regime"] == "Lucro Presumido"]
    real = [c for c in companies.values() if c["regime"] == "Lucro Real"]

    # Sort by razao_social
    simples.sort(key=lambda c: c["razao_social"])
    presumido.sort(key=lambda c: c["razao_social"])
    real.sort(key=lambda c: c["razao_social"])

    wb = Workbook()

    # Sheet 1: Simples Nacional
    ws1 = wb.active
    ws1.title = "Simples Nacional"
    _write_sheet(ws1, "Simples Nacional", simples, _HEADER_FILL_SIMPLES)

    # Sheet 2: Lucro Presumido
    ws2 = wb.create_sheet("Lucro Presumido")
    _write_sheet(ws2, "Lucro Presumido", presumido, _HEADER_FILL_PRESUMIDO)

    # Sheet 3: Lucro Real
    ws3 = wb.create_sheet("Lucro Real")
    _write_sheet(ws3, "Lucro Real", real, _HEADER_FILL_REAL)

    # Save
    if not output_path:
        reports_dir = Path(base_dir) / "_relatorios"
        reports_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = str(reports_dir / f"relatorio_regimes_{timestamp}.xlsx")

    wb.save(output_path)
    logger.info("report_generated path=%s companies=%d", output_path, len(companies))
    return output_path
