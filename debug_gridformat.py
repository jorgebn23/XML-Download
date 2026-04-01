#!/usr/bin/env python3
"""Debug script to see GridContainerDataV format for NFC-e."""

import json
import logging
import requests
import re
from sefaz.auth import SefazPortalClient
from sefaz.parser import extract_hidden_inputs
from utils.session_store import StoredSession

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

req_session = requests.Session()
req_session.cookies.set("JSESSIONID", "L-C5Ds1_UHy8tb9MCutyZRUmHSEodc2MLpHIO_1M.sefazonlinewildfly")

stored_session = StoredSession(
    internal_token="debug",
    requests_session=req_session,
    active_company={"cnpj": "26575590000174", "razao_social": "MARCELO FERRO LTDA"},
    empresas=[],
)

client = SefazPortalClient(stored_session)
client.open_page("app.wmconsultardownloadnfce")

logger.info("Fazendo DOSEARCH...")
response = client.post_form_event(
    route_or_url="app.wmconsultardownloadnfce",
    event_name="'DOSEARCH'",
    extra_fields={
        "vTIPOPESQUISA": "P",
        "vCHAVEACESSO": "",
        "vPERINI": "01/02/2026",
        "vPERFIN": "16/02/2026",
        "vCNPJBUSCA": "",
        "vNFCESTATUS": "1",
        "vLOADGRIDDATA": "false",
        "GRID_Rows": "999",
    },
)

hidden = extract_hidden_inputs(response.text)
raw_grid = hidden.get("GridContainerDataV", "")

if raw_grid:
    rows = json.loads(raw_grid)
    logger.info(f"Total de rows: {len(rows)}")
    logger.info("\nPrimeiras 3 linhas:")
    for i, row in enumerate(rows[:3]):
        logger.info(f"Row {i}: {row}")
        logger.info(f"  Len: {len(row)}")
        for j, cell in enumerate(row):
            if isinstance(cell, str) and len(cell) > 30:
                logger.info(f"    [{j}] (str, len={len(cell)}): {cell[:60]}...")
            else:
                logger.info(f"    [{j}]: {cell}")

    # Search for 44-digit chaves
    logger.info("\nBuscando chaves (44 dígitos):")
    all_chaves = set()
    for row in rows:
        row_str = str(row)
        matches = re.findall(r'\d{44}', row_str)
        for m in matches:
            all_chaves.add(m)

    logger.info(f"Total de chaves únicas encontradas: {len(all_chaves)}")
    logger.info("Primeiras 5:")
    for chave in list(all_chaves)[:5]:
        logger.info(f"  {chave}")
