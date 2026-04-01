#!/usr/bin/env python3
"""Debug script to analyze GridContainerDataV."""

import json
import logging
import requests
from sefaz.auth import SefazPortalClient
from sefaz.parser import extract_hidden_inputs
from utils.session_store import StoredSession

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Create a requests session
req_session = requests.Session()
req_session.cookies.set("JSESSIONID", "L-C5Ds1_UHy8tb9MCutyZRUmHSEodc2MLpHIO_1M.sefazonlinewildfly")

# Create a mock stored_session
stored_session = StoredSession(
    internal_token="debug",
    requests_session=req_session,
    active_company={"cnpj": "26575590000174", "razao_social": "MARCELO FERRO LTDA"},
    empresas=[],
)

# Connect to NFC-e page
logger.info("Conectando ao portal...")
client = SefazPortalClient(stored_session)
client.open_page("app.wmconsultardownloadnfce")

# Do a search
logger.info("Fazendo DOSEARCH...")
extra_fields = {
    "vTIPOPESQUISA": "P",
    "vCHAVEACESSO": "",
    "vPERINI": "01/02/2026",
    "vPERFIN": "16/02/2026",
    "vCNPJBUSCA": "",
    "vNFCESTATUS": "1",
    "vLOADGRIDDATA": "false",
    "GRID_Rows": "999",
}

response = client.post_form_event(
    route_or_url="app.wmconsultardownloadnfce",
    event_name="'DOSEARCH'",
    extra_fields=extra_fields,
)

# Extract and analyze GridContainerDataV
logger.info("Analisando GridContainerDataV...")
hidden = extract_hidden_inputs(response.text)
raw_grid = hidden.get("GridContainerDataV", "")

if not raw_grid or raw_grid == "[]":
    logger.error("GridContainerDataV vazio!")
else:
    try:
        rows = json.loads(raw_grid)
        logger.info(f"Total de LINHAS no GridContainerDataV: {len(rows)}")

        # Extract chaves
        chaves = []
        for row in rows:
            if isinstance(row, list) and len(row) > 9:
                chave_cell = str(row[9])
                import re
                m = re.search(r'\d{44}', chave_cell)
                if m:
                    chaves.append(m.group(0))

        logger.info(f"Total de CHAVES encontradas: {len(chaves)}")
        logger.info(f"Total de CHAVES ÚNICAS: {len(set(chaves))}")

        # Show duplicates
        from collections import Counter
        counts = Counter(chaves)
        duplicates = {k: v for k, v in counts.items() if v > 1}
        if duplicates:
            logger.error(f"CHAVES DUPLICADAS: {len(duplicates)}")
            for chave, count in list(duplicates.items())[:5]:
                logger.error(f"  {chave}: {count}x")
        else:
            logger.info("Nenhuma chave duplicada")

        # Show first 5 chaves
        logger.info("Primeiras 5 chaves:")
        for chave in chaves[:5]:
            logger.info(f"  {chave}")

    except json.JSONDecodeError as e:
        logger.error(f"Erro ao parsear GridContainerDataV: {e}")
        logger.info(f"Raw content (first 500 chars): {raw_grid[:500]}")
