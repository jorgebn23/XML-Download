from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, datetime

import psycopg
from psycopg.rows import dict_row

from models.schemas import FiscalConsultResponse, FiscalLegalBasis


def normalize_ncm_digits(value: str) -> str:
    digits = re.sub(r"\D+", "", value)
    if len(digits) != 8:
        raise ValueError("ncm deve conter 8 digitos")
    return digits


def parse_operation_date(value: str | None) -> date:
    if value is None:
        return date.today()
    return datetime.strptime(value, "%d/%m/%Y").date()


@dataclass(frozen=True)
class DbConfig:
    host: str
    port: int | None
    dbname: str
    user: str
    password: str | None

    @classmethod
    def from_env(cls) -> "DbConfig":
        raw_port = os.getenv("PGPORT")
        return cls(
            host=os.getenv("PGHOST", "127.0.0.1"),
            port=int(raw_port) if raw_port else None,
            dbname=os.getenv("PGDATABASE", "sefaz_fiscal_mvp"),
            user=os.getenv("PGUSER", "postgres"),
            password=os.getenv("PGPASSWORD") or os.getenv("POSTGRES_PASSWORD"),
        )


class FiscalEngine:
    def __init__(self, db_config: DbConfig | None = None) -> None:
        self.db_config = db_config

    def _connect(self) -> psycopg.Connection:
        config = self.db_config or DbConfig.from_env()
        candidate_ports = [config.port] if config.port is not None else [5434, 5432]
        last_error: Exception | None = None

        for candidate_port in candidate_ports:
            try:
                return psycopg.connect(
                    host=config.host,
                    port=candidate_port,
                    dbname=config.dbname,
                    user=config.user,
                    password=config.password,
                    row_factory=dict_row,
                    connect_timeout=3,
                )
            except Exception as exc:
                last_error = exc

        if last_error is not None:
            raise last_error
        raise RuntimeError("Nao foi possivel determinar uma configuracao valida de conexao com o PostgreSQL.")

    def _fetch_ncm(self, conn: psycopg.Connection, ncm_digits: str) -> dict:
        query = """
            SELECT
                code,
                description
            FROM fiscal_mvp.fiscal_ncm
            WHERE regexp_replace(code, '\\D', '', 'g') = %(ncm)s
            LIMIT 1
        """
        row = conn.execute(query, {"ncm": ncm_digits}).fetchone()
        if row is None:
            raise KeyError(f"NCM nao encontrado na base: {ncm_digits}")
        return row

    def _fetch_icms_rule(
        self,
        conn: psycopg.Connection,
        ncm_digits: str,
        tipo_saida: str,
        operation_date: date,
    ) -> dict:
        query = """
            SELECT
                r.cst_icms,
                r.icms_rate,
                r.confidence_level,
                r.review_required,
                r.notes,
                lb.title,
                lb.source_url,
                lb.description
            FROM fiscal_mvp.fiscal_icms_rule_ac r
            LEFT JOIN fiscal_mvp.fiscal_legal_basis lb
                ON lb.id = r.legal_basis_id
            WHERE r.output_type = %(tipo_saida)s
              AND r.valid_from <= %(operation_date)s
              AND r.valid_to >= %(operation_date)s
              AND (
                    r.applies_to_all_ncm = TRUE
                    OR (r.ncm_code IS NOT NULL AND regexp_replace(r.ncm_code, '\\D', '', 'g') = %(ncm)s)
                    OR (r.ncm_prefix IS NOT NULL AND %(ncm)s LIKE r.ncm_prefix || '%%')
                  )
            ORDER BY
                CASE
                    WHEN r.ncm_code IS NOT NULL THEN 0
                    WHEN r.ncm_prefix IS NOT NULL THEN 1
                    ELSE 2
                END,
                length(coalesce(r.ncm_prefix, '')) DESC,
                r.priority ASC,
                r.valid_from DESC
            LIMIT 1
        """
        row = conn.execute(
            query,
            {
                "ncm": ncm_digits,
                "tipo_saida": tipo_saida,
                "operation_date": operation_date,
            },
        ).fetchone()
        if row is None:
            raise KeyError(f"Nenhuma regra de ICMS encontrada para {tipo_saida}.")
        return row

    def _fetch_general_pis_cofins_rule(
        self,
        conn: psycopg.Connection,
        regime: str,
        tipo_saida: str,
        operation_date: date,
    ) -> dict:
        query = """
            SELECT
                r.cst_pis,
                r.pis_rate,
                r.cst_cofins,
                r.cofins_rate,
                r.confidence_level,
                r.review_required,
                r.notes,
                lb.title,
                lb.source_url,
                lb.description
            FROM fiscal_mvp.fiscal_pis_cofins_general_rule r
            LEFT JOIN fiscal_mvp.fiscal_legal_basis lb
                ON lb.id = r.legal_basis_id
            WHERE r.regime_code = %(regime)s
              AND r.output_type = %(tipo_saida)s
              AND r.valid_from <= %(operation_date)s
              AND r.valid_to >= %(operation_date)s
            ORDER BY r.valid_from DESC
            LIMIT 1
        """
        row = conn.execute(
            query,
            {
                "regime": regime,
                "tipo_saida": tipo_saida,
                "operation_date": operation_date,
            },
        ).fetchone()
        if row is None:
            raise KeyError(f"Nenhuma regra geral de PIS/COFINS encontrada para {regime}/{tipo_saida}.")
        return row

    def _fetch_exception_pis_cofins_rule(
        self,
        conn: psycopg.Connection,
        ncm_digits: str,
        regime: str,
        tipo_saida: str,
        operation_date: date,
    ) -> dict | None:
        query = """
            SELECT
                r.incidence_type,
                r.cst_pis,
                r.pis_rate,
                r.cst_cofins,
                r.cofins_rate,
                r.confidence_level,
                r.review_required,
                r.notes,
                lb.title,
                lb.source_url,
                lb.description
            FROM fiscal_mvp.fiscal_pis_cofins_exception_rule r
            LEFT JOIN fiscal_mvp.fiscal_legal_basis lb
                ON lb.id = r.legal_basis_id
            WHERE r.output_type = %(tipo_saida)s
              AND (r.regime_code IS NULL OR r.regime_code = %(regime)s)
              AND r.valid_from <= %(operation_date)s
              AND r.valid_to >= %(operation_date)s
              AND (
                    (r.ncm_code IS NOT NULL AND regexp_replace(r.ncm_code, '\\D', '', 'g') = %(ncm)s)
                    OR (r.ncm_prefix IS NOT NULL AND %(ncm)s LIKE r.ncm_prefix || '%%')
                  )
            ORDER BY
                CASE
                    WHEN r.ncm_code IS NOT NULL THEN 0
                    ELSE 1
                END,
                length(coalesce(r.ncm_prefix, '')) DESC,
                r.priority ASC,
                r.valid_from DESC
            LIMIT 1
        """
        return conn.execute(
            query,
            {
                "ncm": ncm_digits,
                "regime": regime,
                "tipo_saida": tipo_saida,
                "operation_date": operation_date,
            },
        ).fetchone()

    def _build_legal_basis(
        self,
        regime: str,
        icms_rule: dict,
        pis_cofins_rule: dict,
    ) -> list[FiscalLegalBasis]:
        items: list[FiscalLegalBasis] = []
        seen: set[tuple[str, str]] = set()

        def add(title: str | None, source_url: str | None, description: str | None) -> None:
            if not title:
                return
            key = (title, source_url or "")
            if key in seen:
                return
            seen.add(key)
            items.append(
                FiscalLegalBasis(
                    title=title,
                    source_url=source_url or "",
                    description=description or "",
                )
            )

        add(icms_rule.get("title"), icms_rule.get("source_url"), icms_rule.get("description"))
        add(
            pis_cofins_rule.get("title"),
            pis_cofins_rule.get("source_url"),
            pis_cofins_rule.get("description"),
        )

        if regime == "lucro_real":
            add(
                "Regra geral PIS - regime nao cumulativo",
                "https://www.planalto.gov.br/ccivil_03/leis/2002/l10637.htm",
                "Base legal inicial para a regra geral do PIS no lucro real.",
            )
            add(
                "Regra geral COFINS - regime nao cumulativo",
                "https://www.planalto.gov.br/ccivil_03/leis/2003/l10.833.htm",
                "Base legal inicial para a regra geral da COFINS no lucro real.",
            )

        return items

    def consult(
        self,
        ncm: str,
        regime: str,
        tipo_saida: str,
        data_operacao: str | None = None,
    ) -> FiscalConsultResponse:
        ncm_digits = normalize_ncm_digits(ncm)
        operation_date = parse_operation_date(data_operacao)

        with self._connect() as conn:
            ncm_row = self._fetch_ncm(conn, ncm_digits)
            icms_rule = self._fetch_icms_rule(conn, ncm_digits, tipo_saida, operation_date)
            general_rule = self._fetch_general_pis_cofins_rule(conn, regime, tipo_saida, operation_date)
            exception_rule = self._fetch_exception_pis_cofins_rule(
                conn,
                ncm_digits,
                regime,
                tipo_saida,
                operation_date,
            )

        used_exception = exception_rule is not None
        pis_cofins_rule = exception_rule or general_rule

        observacoes = [
            icms_rule.get("notes") or "Regra de ICMS aplicada.",
            pis_cofins_rule.get("notes") or "Regra de PIS/COFINS aplicada.",
        ]
        if used_exception:
            observacoes.append("Excecao de PIS/COFINS por NCM aplicada sobre a regra geral.")
        else:
            observacoes.append("Nenhuma excecao de PIS/COFINS encontrada na base; regra geral aplicada.")

        confidence_values = {
            icms_rule.get("confidence_level", "media"),
            pis_cofins_rule.get("confidence_level", "media"),
        }
        if "baixa" in confidence_values:
            confianca = "baixa"
        elif "media" in confidence_values:
            confianca = "media"
        else:
            confianca = "alta"

        revisao_manual = bool(
            icms_rule.get("review_required") or pis_cofins_rule.get("review_required")
        )

        return FiscalConsultResponse(
            uf="AC",
            ncm=ncm_digits,
            ncm_formatado=ncm_row["code"],
            descricao_ncm=ncm_row["description"],
            regime=regime,
            tipo_saida=tipo_saida,
            cst_icms=icms_rule["cst_icms"],
            aliq_icms=float(icms_rule["icms_rate"]),
            cst_pis=pis_cofins_rule["cst_pis"],
            aliq_pis=float(pis_cofins_rule["pis_rate"]),
            cst_cofins=pis_cofins_rule["cst_cofins"],
            aliq_cofins=float(pis_cofins_rule["cofins_rate"]),
            incidencia_pis_cofins=pis_cofins_rule.get("incidence_type") or "tributada",
            fundamento_legal=self._build_legal_basis(regime, icms_rule, pis_cofins_rule),
            observacoes=observacoes,
            confianca=confianca,
            revisao_manual=revisao_manual,
        )
