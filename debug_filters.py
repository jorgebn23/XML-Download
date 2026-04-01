#!/usr/bin/env python3
"""Debug the filters being sent to the portal."""

import requests
from sefaz.auth import SefazPortalClient
from utils.session_store import StoredSession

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

print("=== ESTADO ANTES DO DOSEARCH ===")
print(f"current_hidden_fields keys: {list(stored_session.current_hidden_fields.keys())}")
print(f"current_gxstate keys (primeiras 10): {list(stored_session.current_gxstate.keys())[:10]}")

# Montar os filtros como no código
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

print("\n=== FILTROS SENDO ENVIADOS ===")
for k, v in extra_fields.items():
    print(f"  {k}: '{v}'")

# Fazer a requisição
print("\n=== ENVIANDO DOSEARCH ===")
response = client.post_form_event(
    route_or_url="app.wmconsultardownloadnfce",
    event_name="'DOSEARCH'",
    extra_fields=extra_fields,
)

print(f"Status: {response.status_code}")

# Verificar os campos de filtro na resposta
from sefaz.parser import extract_hidden_inputs
hidden = extract_hidden_inputs(response.text)

print("\n=== VALORES DOS FILTROS NA RESPOSTA ===")
for key in ["vTIPOPESQUISA", "vPERINI", "vPERFIN", "vCNPJBUSCA", "vNFCESTATUS", "GRID_Rows"]:
    value = hidden.get(key, "N/A")
    if len(str(value)) > 60:
        print(f"  {key}: {str(value)[:60]}...")
    else:
        print(f"  {key}: {value}")

# Mostrar quantas notas foram encontradas
grid = hidden.get("GridContainerDataV", "")
import json
if grid and grid != "[]":
    try:
        rows = json.loads(grid)
        print(f"\n=== RESULTADO ===")
        print(f"Total de rows no GridContainerDataV: {len(rows)}")
    except:
        pass
