from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


DATE_PATTERN = re.compile(r"^\d{2}/\d{2}/\d{4}$")


class APIModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class EmpresaInfo(APIModel):
    cnpj: str
    razao_social: str = ""


class LoginRequest(APIModel):
    cpf: str
    senha: str
    captcha_token: str | None = Field(
        default=None,
        description="Token do Google reCAPTCHA exigido pelo portal atual.",
    )

    @field_validator("cpf")
    @classmethod
    def validate_cpf(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value)
        if len(digits) != 11:
            raise ValueError("cpf deve conter 11 digitos")
        return digits


class LoginResponse(APIModel):
    token_sessao: str
    empresas: list[EmpresaInfo]


class CompanySelectionRequest(APIModel):
    token_sessao: str
    cnpj: str

    @field_validator("cnpj")
    @classmethod
    def validate_cnpj(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value)
        if len(digits) != 14:
            raise ValueError("cnpj deve conter 14 digitos")
        return digits


class CompanySelectionResponse(APIModel):
    ok: bool
    empresa: str


class DownloadXmlsRequest(APIModel):
    token_sessao: str
    tipo: Literal["emitidas", "recebidas", "ambas"]
    data_inicio: str
    data_fim: str

    @field_validator("data_inicio", "data_fim")
    @classmethod
    def validate_date(cls, value: str) -> str:
        if not DATE_PATTERN.match(value):
            raise ValueError("a data deve estar no formato DD/MM/AAAA")
        return value


class NotaXML(APIModel):
    chave_acesso: str
    numero: str = ""
    data_emissao: str = ""
    valor_total: str = ""
    xml_base64: str = ""
    arquivo_salvo: str | None = None
    ja_existia: bool = False
    regime_tributario: str = ""


class DownloadResponse(APIModel):
    total: int
    notas: list[NotaXML]


class AllCompaniesDownloadRequest(APIModel):
    token_sessao: str
    tipo: Literal["emitidas", "recebidas", "ambas"] = "ambas"
    data_inicio: str
    data_fim: str
    incluir_nfce: bool = True

    @field_validator("data_inicio", "data_fim")
    @classmethod
    def validate_date(cls, value: str) -> str:
        if not DATE_PATTERN.match(value):
            raise ValueError("a data deve estar no formato DD/MM/AAAA")
        return value


class NfeSubtipoResult(APIModel):
    total: int
    notas: list[NotaXML]


class NfeResult(APIModel):
    emitidas: NfeSubtipoResult
    recebidas: NfeSubtipoResult


class NfceResult(APIModel):
    total: int
    notas: list[NotaXML]


class CompanyDownloadResult(APIModel):
    empresa: EmpresaInfo
    nfe: NfeResult
    nfce: NfceResult
    erro: str | None = None


class AllCompaniesDownloadResponse(APIModel):
    resultados: dict[str, CompanyDownloadResult]


class DownloadNfceRequest(APIModel):
    token_sessao: str
    data_inicio: str
    data_fim: str

    @field_validator("data_inicio", "data_fim")
    @classmethod
    def validate_date(cls, value: str) -> str:
        if not DATE_PATTERN.match(value):
            raise ValueError("a data deve estar no formato DD/MM/AAAA")
        return value


class ImportarSessaoRequest(APIModel):
    cookies: dict[str, str] = Field(
        description="Cookies exportados do navegador no formato {nome: valor}.",
    )


class ImportarSessaoResponse(APIModel):
    token_sessao: str
    empresas: list[EmpresaInfo]
    importada_via_cookies: bool = True


class ArquivoInfo(APIModel):
    tipo: str
    subtipo: str = ""
    chave_acesso: str
    caminho: str
    tamanho_bytes: int
    data_modificacao: str


class ArquivosResponse(APIModel):
    cnpj: str
    razao_social: str = ""
    total_arquivos: int
    arquivos: list[ArquivoInfo]


class DownloadTaskRequest(APIModel):
    token_sessao: str
    tipo_download: Literal["nfe", "nfce", "ambos"] = "ambos"
    nfe_tipo: Literal["emitidas", "recebidas", "ambas"] = "ambas"
    data_inicio: str
    data_fim: str

    @field_validator("data_inicio", "data_fim")
    @classmethod
    def validate_date(cls, value: str) -> str:
        if not DATE_PATTERN.match(value):
            raise ValueError("a data deve estar no formato DD/MM/AAAA")
        return value


class DownloadTaskResponse(APIModel):
    task_id: str


class ProgressResponse(APIModel):
    status: Literal["running", "done", "error"]
    fase: str = ""
    baixadas: int = 0
    total_estimado: int = 0
    resultados: dict[str, Any] | None = None
    erro: str | None = None


class HealthResponse(APIModel):
    status: Literal["ok"]


class InspectionResponse(APIModel):
    token_sessao: str
    importada_via_cookies: bool = False
    rota_atual: str | None = None
    obj_class_atual: str | None = None
    hash_login_legado: str | None = None
    token_portal: str | None = None
    empresa_ativa: EmpresaInfo | None = None
    empresas: list[EmpresaInfo] = Field(default_factory=list)
    links_candidatos_troca_empresa: list[str] = Field(default_factory=list)
    gxstate_chaves: list[str] = Field(default_factory=list)
    hidden_fields: dict[str, Any] = Field(default_factory=dict)
    ultimo_json: dict[str, Any] | None = None
    ultimo_texto: str | None = None


class FiscalLegalBasis(APIModel):
    title: str
    source_url: str = ""
    description: str = ""


class FiscalConsultRequest(APIModel):
    ncm: str
    regime: Literal["simples_nacional", "lucro_presumido", "lucro_real"]
    tipo_saida: Literal["interna", "interestadual"]
    data_operacao: str | None = None

    @field_validator("ncm")
    @classmethod
    def validate_ncm(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value)
        if len(digits) != 8:
            raise ValueError("ncm deve conter 8 digitos")
        return digits

    @field_validator("data_operacao")
    @classmethod
    def validate_optional_date(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not DATE_PATTERN.match(value):
            raise ValueError("a data_operacao deve estar no formato DD/MM/AAAA")
        return value


class FiscalConsultResponse(APIModel):
    uf: str
    ncm: str
    ncm_formatado: str
    descricao_ncm: str
    regime: str
    tipo_saida: str
    cst_icms: str
    aliq_icms: float
    cst_pis: str
    aliq_pis: float
    cst_cofins: str
    aliq_cofins: float
    incidencia_pis_cofins: str
    fundamento_legal: list[FiscalLegalBasis] = Field(default_factory=list)
    observacoes: list[str] = Field(default_factory=list)
    confianca: Literal["baixa", "media", "alta"]
    revisao_manual: bool = False
