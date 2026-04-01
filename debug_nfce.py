#!/usr/bin/env python3
"""Debug script for NFC-e download issue."""

import logging
import sys
import requests
from sefaz.scraper import download_nfce_xmls, split_period
from utils.session_store import StoredSession

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)-8s %(name)-20s %(message)s",
)

logger = logging.getLogger(__name__)

# Create a requests session
req_session = requests.Session()

# Create a mock stored_session with cookies
stored_session = StoredSession(
    internal_token="debug-token",
    requests_session=req_session,
    current_url="https://sefazonline.ac.gov.br/",
    current_html="",
    current_gxstate={},
    current_hidden_fields={},
    active_company={"cnpj": "26575590000174", "razao_social": "MARCELO FERRO LTDA"},
    empresas=[],
)

# Add cookies to the requests session
stored_session.requests_session.cookies.set(
    "JSESSIONID", "L-C5Ds1_UHy8tb9MCutyZRUmHSEodc2MLpHIO_1M.sefazonlinewildfly"
)
stored_session.requests_session.cookies.set(
    "app.wmcontacorrente_Grid_sefazonline.ac.gov.br_sefazonline",
    "[  -1,  38,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1,  -1]"
)

logger.info("=== TESTE DE DOWNLOAD NFC-e ===")
logger.info(f"Período: 01/02/2026 a 28/02/2026")

intervals = split_period("01/02/2026", "28/02/2026")
logger.info(f"Intervals criados: {len(intervals)}")
for i, (start, end) in enumerate(intervals, 1):
    logger.info(f"  Intervalo {i}: {start} a {end}")

try:
    logger.info("Iniciando download_nfce_xmls...")
    result = download_nfce_xmls(
        stored_session=stored_session,
        data_inicio="01/02/2026",
        data_fim="28/02/2026",
    )

    logger.info(f"===== RESULTADO FINAL =====")
    logger.info(f"Total de notas: {len(result)}")
    logger.info(f"Chaves únicas: {len(set(n['chave_acesso'] for n in result))}")

    # Check for duplicates
    chaves = [n["chave_acesso"] for n in result]
    duplicates = [c for c in set(chaves) if chaves.count(c) > 1]
    if duplicates:
        logger.error(f"DUPLICATAS ENCONTRADAS: {len(duplicates)} chaves duplicadas")
        for chave in duplicates[:5]:
            count = chaves.count(chave)
            logger.error(f"  {chave}: aparece {count}x")
    else:
        logger.info("Nenhuma duplicata encontrada")

except Exception as e:
    logger.exception(f"Erro durante o download: {e}")
    sys.exit(1)
