from __future__ import annotations

import logging
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from fiscal_mvp.engine import FiscalEngine
from models.schemas import (
    AllCompaniesDownloadRequest,
    AllCompaniesDownloadResponse,
    ArquivosResponse,
    CompanySelectionRequest,
    CompanySelectionResponse,
    DownloadNfceRequest,
    DownloadResponse,
    DownloadTaskRequest,
    DownloadTaskResponse,
    DownloadXmlsRequest,
    FiscalConsultRequest,
    FiscalConsultResponse,
    HealthResponse,
    ImportarSessaoRequest,
    ImportarSessaoResponse,
    InspectionResponse,
    LoginRequest,
    LoginResponse,
    ProgressResponse,
)
from sefaz.auth import (
    CaptchaRequiredError,
    CompanySelectionError,
    InvalidSessionError,
    SefazPortalClient,
    SefazPortalError,
    build_requests_session,
)
from sefaz.scraper import download_nfce_xmls, download_xmls, download_xmls_for_all_companies
from utils.session_store import StoredSession, session_store


logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

app = FastAPI(
    title="Sefaz Online Acre XML API",
    version="1.0.0",
    description="API REST em FastAPI para autenticar no portal Sefaz Online do Acre e automatizar a busca de XMLs de NF-e e NFC-e.",
)

fiscal_engine = FiscalEngine()


def get_stored_session(token_sessao: str) -> StoredSession:
    stored_session = session_store.get(token_sessao)
    if stored_session is None:
        raise HTTPException(status_code=401, detail="Sessao expirada ou token_sessao invalido.")
    return stored_session


def raise_http_error(exc: Exception) -> None:
    if isinstance(exc, CaptchaRequiredError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if isinstance(exc, InvalidSessionError):
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if isinstance(exc, CompanySelectionError):
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    if isinstance(exc, SefazPortalError):
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    raise exc


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post("/consulta-tributaria", response_model=FiscalConsultResponse)
def consulta_tributaria(request: FiscalConsultRequest) -> FiscalConsultResponse:
    try:
        return fiscal_engine.consult(
            ncm=request.ncm,
            regime=request.regime,
            tipo_saida=request.tipo_saida,
            data_operacao=request.data_operacao,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erro interno no motor fiscal: {exc}") from exc


@app.post("/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    requests_session = build_requests_session()
    stored_session = session_store.create(requests_session)
    client = SefazPortalClient(stored_session)

    try:
        login_result = client.login(
            cpf=request.cpf,
            senha=request.senha,
            captcha_token=request.captcha_token,
        )
        return LoginResponse(
            token_sessao=stored_session.internal_token,
            empresas=login_result["empresas"],
        )
    except Exception as exc:
        session_store.delete(stored_session.internal_token)
        raise_http_error(exc)
        raise


@app.post("/importar-sessao", response_model=ImportarSessaoResponse)
def importar_sessao(request: ImportarSessaoRequest) -> ImportarSessaoResponse:
    if not request.cookies:
        raise HTTPException(status_code=400, detail="O campo 'cookies' nao pode estar vazio.")

    requests_session = build_requests_session()
    for name, value in request.cookies.items():
        requests_session.cookies.set(name, value, domain="sefazonline.ac.gov.br")

    stored_session = session_store.create(requests_session)
    stored_session.importada_via_cookies = True
    client = SefazPortalClient(stored_session)

    try:
        client.open_xml_page()
    except Exception as exc:
        session_store.delete(stored_session.internal_token)
        raise HTTPException(
            status_code=401,
            detail=f"Os cookies fornecidos nao resultaram em sessao autenticada: {exc}",
        ) from exc

    stored_session.portal_token = (
        stored_session.current_gxstate.get("vCONTEXTO")
        or stored_session.current_gxstate.get("vCONTEXTOACESSO")
        or None
    )

    from sefaz.parser import extract_company_candidates, extract_company_selection_candidates

    empresas = extract_company_candidates(stored_session.current_gxstate)
    if stored_session.active_company:
        empresas.append(stored_session.active_company)
    stored_session.empresas = list({e["cnpj"]: e for e in empresas}.values()) if empresas else []

    company_candidates = extract_company_selection_candidates(
        stored_session.current_html,
        stored_session.last_json_response,
    )
    stored_session.discovery["company_selection_candidates"] = company_candidates

    return ImportarSessaoResponse(
        token_sessao=stored_session.internal_token,
        empresas=stored_session.empresas,
        importada_via_cookies=True,
    )


@app.post("/selecionar-empresa", response_model=CompanySelectionResponse)
def selecionar_empresa(request: CompanySelectionRequest) -> CompanySelectionResponse:
    stored_session = get_stored_session(request.token_sessao)
    client = SefazPortalClient(stored_session)

    try:
        empresa = client.select_company(request.cnpj)
        return CompanySelectionResponse(ok=True, empresa=empresa.get("razao_social") or empresa.get("cnpj") or "")
    except Exception as exc:
        raise_http_error(exc)
        raise


@app.post("/baixar-xmls", response_model=DownloadResponse)
def baixar_xmls(request: DownloadXmlsRequest) -> DownloadResponse:
    stored_session = get_stored_session(request.token_sessao)

    try:
        notas = download_xmls(
            stored_session=stored_session,
            tipo=request.tipo,
            data_inicio=request.data_inicio,
            data_fim=request.data_fim,
        )
        return DownloadResponse(total=len(notas), notas=notas)
    except Exception as exc:
        raise_http_error(exc)
        raise


@app.post("/baixar-nfce", response_model=DownloadResponse)
def baixar_nfce(request: DownloadNfceRequest) -> DownloadResponse:
    stored_session = get_stored_session(request.token_sessao)

    try:
        notas = download_nfce_xmls(
            stored_session=stored_session,
            data_inicio=request.data_inicio,
            data_fim=request.data_fim,
        )
        return DownloadResponse(total=len(notas), notas=notas)
    except Exception as exc:
        raise_http_error(exc)
        raise


@app.post("/baixar-xmls-todas-empresas", response_model=AllCompaniesDownloadResponse)
def baixar_xmls_todas_empresas(request: AllCompaniesDownloadRequest) -> AllCompaniesDownloadResponse:
    stored_session = get_stored_session(request.token_sessao)

    try:
        resultados = download_xmls_for_all_companies(
            stored_session=stored_session,
            tipo=request.tipo,
            data_inicio=request.data_inicio,
            data_fim=request.data_fim,
            incluir_nfce=request.incluir_nfce,
        )
        return AllCompaniesDownloadResponse(resultados=resultados)
    except Exception as exc:
        raise_http_error(exc)
        raise


# ---------------------------------------------------------------------------
# Background download tasks with real progress
# ---------------------------------------------------------------------------
_tasks: dict[str, dict[str, Any]] = {}


def _run_download_task(task_id: str, stored_session: StoredSession, request: DownloadTaskRequest) -> None:
    progress = _tasks[task_id]
    results: dict[str, Any] = {"nfe": None, "nfce": None}

    try:
        if request.tipo_download in ("nfe", "ambos"):
            progress["fase"] = "Baixando NF-e..."
            notas = download_xmls(
                stored_session=stored_session,
                tipo=request.nfe_tipo,
                data_inicio=request.data_inicio,
                data_fim=request.data_fim,
                progress=progress,
            )
            results["nfe"] = {"total": len(notas), "notas": [n if isinstance(n, dict) else n.dict() for n in notas]}

        if request.tipo_download in ("nfce", "ambos"):
            progress["fase"] = "Baixando NFC-e..."
            notas = download_nfce_xmls(
                stored_session=stored_session,
                data_inicio=request.data_inicio,
                data_fim=request.data_fim,
                progress=progress,
            )
            results["nfce"] = {"total": len(notas), "notas": [n if isinstance(n, dict) else n.dict() for n in notas]}

        progress["status"] = "done"
        progress["fase"] = "Concluido"
        progress["resultados"] = results
    except Exception as exc:
        logging.getLogger(__name__).exception("download_task_failed task_id=%s", task_id)
        progress["status"] = "error"
        progress["erro"] = str(exc)
        progress["fase"] = "Erro"


@app.post("/tasks/download", response_model=DownloadTaskResponse)
def start_download_task(request: DownloadTaskRequest) -> DownloadTaskResponse:
    stored_session = get_stored_session(request.token_sessao)
    task_id = uuid.uuid4().hex[:12]
    _tasks[task_id] = {
        "status": "running",
        "fase": "Iniciando...",
        "baixadas": 0,
        "total_estimado": 0,
        "resultados": None,
        "erro": None,
    }
    thread = threading.Thread(
        target=_run_download_task,
        args=(task_id, stored_session, request),
        daemon=True,
    )
    thread.start()
    return DownloadTaskResponse(task_id=task_id)


@app.get("/progresso/{task_id}", response_model=ProgressResponse)
def get_progress(task_id: str) -> ProgressResponse:
    task = _tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task nao encontrada.")
    return ProgressResponse(**task)


@app.get("/inspecionar/{token_sessao}", response_model=InspectionResponse)
def inspecionar(token_sessao: str) -> InspectionResponse:
    stored_session = get_stored_session(token_sessao)

    return InspectionResponse(
        token_sessao=stored_session.internal_token,
        importada_via_cookies=stored_session.importada_via_cookies,
        rota_atual=stored_session.current_url,
        obj_class_atual=stored_session.current_obj_class,
        hash_login_legado=stored_session.discovery.get("legacy_login_hash"),
        token_portal=stored_session.portal_token,
        empresa_ativa=stored_session.active_company,
        empresas=stored_session.empresas,
        links_candidatos_troca_empresa=stored_session.discovery.get("company_selection_candidates", []),
        gxstate_chaves=sorted(stored_session.current_gxstate.keys()),
        hidden_fields=stored_session.current_hidden_fields,
        ultimo_json=stored_session.last_json_response,
        ultimo_texto=stored_session.last_raw_response,
    )


@app.get("/arquivos/{token_sessao}", response_model=ArquivosResponse)
def listar_arquivos(token_sessao: str) -> ArquivosResponse:
    stored_session = get_stored_session(token_sessao)
    empresa = stored_session.active_company or {}

    from sefaz.parser import normalize_digits
    from utils.file_storage import list_saved_files

    cnpj = normalize_digits(empresa.get("cnpj", ""))
    if not cnpj:
        return ArquivosResponse(cnpj="", total_arquivos=0, arquivos=[])

    files = list_saved_files(cnpj)
    return ArquivosResponse(
        cnpj=cnpj,
        razao_social=empresa.get("razao_social", ""),
        total_arquivos=len(files),
        arquivos=files,
    )


@app.get("/relatorio/dados")
def relatorio_dados():
    """Return report data (company summary by regime) as JSON."""
    from utils.report_generator import scan_downloads

    companies = scan_downloads()
    if not companies:
        raise HTTPException(status_code=404, detail="Nenhum XML encontrado na pasta de downloads.")

    simples = [c for c in companies.values() if c["regime"] == "Simples Nacional"]
    presumido = [c for c in companies.values() if c["regime"] == "Lucro Presumido"]
    real = [c for c in companies.values() if c["regime"] == "Lucro Real"]

    return {
        "simples_nacional": sorted(simples, key=lambda x: x["razao_social"]),
        "lucro_presumido": sorted(presumido, key=lambda x: x["razao_social"]),
        "lucro_real": sorted(real, key=lambda x: x["razao_social"]),
        "total_empresas": len(companies),
        "total_xmls": sum(c["total"] for c in companies.values()),
    }


@app.get("/relatorio/excel")
def relatorio_excel():
    """Generate and download Excel report."""
    from utils.report_generator import generate_report

    try:
        output_path = generate_report()
        return FileResponse(
            output_path,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=Path(output_path).name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logging.getLogger(__name__).exception("report_generation_failed")
        raise HTTPException(status_code=500, detail=f"Erro ao gerar relatorio: {exc}") from exc


# ---------------------------------------------------------------------------
# Background download task for ALL companies (multi-select)
# ---------------------------------------------------------------------------

def _run_all_companies_task(
    task_id: str,
    stored_session: StoredSession,
    cnpjs: list[str],
    tipo: str,
    nfe_tipo: str,
    data_inicio: str,
    data_fim: str,
    incluir_nfce: bool,
) -> None:
    """Download XMLs for multiple selected companies sequentially."""
    progress = _tasks[task_id]
    results: dict[str, Any] = {}

    try:
        from sefaz.auth import SefazPortalClient
        from sefaz.parser import normalize_digits, normalize_text

        client = SefazPortalClient(stored_session)
        client.open_xml_page()

        empresas = stored_session.empresas or []
        if stored_session.active_company:
            empresas = list({e.get("cnpj", ""): e for e in empresas + [stored_session.active_company]}.values())

        selected = [e for e in empresas if normalize_digits(e.get("cnpj", "")) in cnpjs]
        progress["total_empresas"] = len(selected)
        progress["empresa_atual_idx"] = 0

        for idx, empresa in enumerate(selected):
            cnpj = normalize_digits(empresa.get("cnpj", ""))
            nome = normalize_text(empresa.get("razao_social", ""))
            progress["empresa_atual_idx"] = idx + 1
            progress["empresa_atual"] = nome or cnpj
            progress["fase"] = f"Empresa {idx+1}/{len(selected)}: {nome or cnpj}"
            progress["baixadas"] = 0
            progress["total_estimado"] = 0

            empresa_result: dict[str, Any] = {"empresa": {"cnpj": cnpj, "razao_social": nome}, "nfe": None, "nfce": None, "erro": None}

            try:
                client.select_company(cnpj)

                if tipo in ("nfe", "ambos"):
                    progress["fase"] = f"[{nome or cnpj}] Baixando NF-e..."
                    notas = download_xmls(
                        stored_session=stored_session,
                        tipo=nfe_tipo,
                        data_inicio=data_inicio,
                        data_fim=data_fim,
                        progress=progress,
                    )
                    empresa_result["nfe"] = {"total": len(notas), "notas": notas}

                if incluir_nfce and tipo in ("nfce", "ambos"):
                    progress["fase"] = f"[{nome or cnpj}] Baixando NFC-e..."
                    notas = download_nfce_xmls(
                        stored_session=stored_session,
                        data_inicio=data_inicio,
                        data_fim=data_fim,
                        progress=progress,
                    )
                    empresa_result["nfce"] = {"total": len(notas), "notas": notas}

            except Exception as exc:
                empresa_result["erro"] = str(exc)
                logging.getLogger(__name__).exception("multi_company_download_failed cnpj=%s", cnpj)

            results[cnpj] = empresa_result

        progress["status"] = "done"
        progress["fase"] = "Concluido"
        progress["resultados"] = results
    except Exception as exc:
        logging.getLogger(__name__).exception("all_companies_task_failed task_id=%s", task_id)
        progress["status"] = "error"
        progress["erro"] = str(exc)
        progress["fase"] = "Erro"


@app.post("/tasks/download-multi")
def start_multi_download_task(request: dict):
    """Start background download for multiple selected companies."""
    token_sessao = request.get("token_sessao", "")
    stored_session = get_stored_session(token_sessao)
    task_id = uuid.uuid4().hex[:12]

    cnpjs = request.get("cnpjs", [])
    tipo = request.get("tipo_download", "ambos")
    nfe_tipo = request.get("nfe_tipo", "ambas")
    data_inicio = request.get("data_inicio", "")
    data_fim = request.get("data_fim", "")
    incluir_nfce = tipo in ("nfce", "ambos")

    _tasks[task_id] = {
        "status": "running",
        "fase": "Iniciando...",
        "baixadas": 0,
        "total_estimado": 0,
        "total_empresas": len(cnpjs),
        "empresa_atual_idx": 0,
        "empresa_atual": "",
        "resultados": None,
        "erro": None,
    }

    thread = threading.Thread(
        target=_run_all_companies_task,
        args=(task_id, stored_session, cnpjs, tipo, nfe_tipo, data_inicio, data_fim, incluir_nfce),
        daemon=True,
    )
    thread.start()
    return {"task_id": task_id}


STATIC_DIR = Path(__file__).parent / "static"


@app.get("/")
def root():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "message": "Sefaz Online Acre XML API",
        "docs": "/docs",
        "health": "/health",
    }


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
