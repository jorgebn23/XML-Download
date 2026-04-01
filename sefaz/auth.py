from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests
import urllib3
from urllib3.exceptions import InsecureRequestWarning

from sefaz.parser import (
    build_hsh_from_gxstate,
    extract_active_company,
    extract_auth_token,
    extract_company_candidates,
    extract_company_selection_candidates,
    extract_form_action,
    extract_gxstate,
    extract_hidden_inputs,
    extract_login_hash,
    extract_messages,
    extract_server_class_from_url,
    find_redirect_url,
    is_close_window_page,
    looks_like_login_page,
    normalize_digits,
    normalize_route,
    normalize_text,
)
from utils.session_store import StoredSession


BASE_URL = "https://sefazonline.ac.gov.br/sefazonline/"
HOME_ROUTE = "app.sefazonline"
LOGIN_ROUTE = "app.sistemabase.login"
XML_ROUTE = "app.wmconsultardownloadnfe"
REQUEST_TIMEOUT_SECONDS = 30
REQUEST_DELAY_SECONDS = 0.5
MAX_RETRIES = 3
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"

logger = logging.getLogger(__name__)

urllib3.disable_warnings(InsecureRequestWarning)

_SSL_WARNING_EMITTED = False


def log_event(level: int, message: str, **fields: Any) -> None:
    payload = {"message": message, **fields}
    logger.log(level, json.dumps(payload, ensure_ascii=False, default=str))


def build_requests_session() -> requests.Session:
    global _SSL_WARNING_EMITTED

    if not _SSL_WARNING_EMITTED:
        log_event(logging.WARNING, "ssl_verification_disabled", verify=False, reason="portal government certificate may be invalid")
        _SSL_WARNING_EMITTED = True

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        }
    )
    return session


class SefazPortalError(Exception):
    """Erro base do portal Sefaz Online."""


class CaptchaRequiredError(SefazPortalError):
    """Erro quando o portal exige reCAPTCHA."""


class InvalidSessionError(SefazPortalError):
    """Erro quando a sessão expirou ou o token interno é inválido."""


class AuthenticationError(SefazPortalError):
    """Erro de autenticação."""


class CompanySelectionError(SefazPortalError):
    """Erro ao localizar ou selecionar a empresa ativa."""


class SefazPortalClient:
    def __init__(self, stored_session: StoredSession):
        self.stored_session = stored_session

    @property
    def session(self) -> requests.Session:
        return self.stored_session.requests_session

    def _sleep_between_requests(self) -> None:
        last_request_ts = self.stored_session.discovery.get("last_request_ts")
        if not isinstance(last_request_ts, (int, float)):
            return

        elapsed = time.monotonic() - last_request_ts
        if elapsed < REQUEST_DELAY_SECONDS:
            time.sleep(REQUEST_DELAY_SECONDS - elapsed)

    def _resolve_url(self, route_or_url: str) -> str:
        return normalize_route(BASE_URL, route_or_url)

    def _build_headers(self, referer: str | None = None, auth_token: str | None = None, is_ajax: bool = False) -> dict[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        }

        if referer:
            headers["Referer"] = referer

        if is_ajax:
            headers["Content-Type"] = "application/json"
            headers["GxAjaxRequest"] = "1"

        if auth_token:
            headers["X-GXAUTH-TOKEN"] = auth_token

        return headers

    def _request(
        self,
        method: str,
        route_or_url: str,
        *,
        referer: str | None = None,
        auth_token: str | None = None,
        json_body: dict[str, Any] | None = None,
        form_data: dict[str, Any] | None = None,
        allow_redirects: bool = True,
    ) -> requests.Response:
        url = self._resolve_url(route_or_url)
        headers = self._build_headers(referer=referer, auth_token=auth_token, is_ajax=json_body is not None)
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES):
            self._sleep_between_requests()
            try:
                response = self.session.request(
                    method=method.upper(),
                    url=url,
                    headers=headers,
                    json=json_body,
                    data=form_data,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    verify=False,
                    allow_redirects=allow_redirects,
                )
                self.stored_session.discovery["last_request_ts"] = time.monotonic()

                log_event(
                    logging.INFO,
                    "portal_request",
                    method=method.upper(),
                    url=response.url,
                    status_code=response.status_code,
                    attempt=attempt + 1,
                )

                if response.status_code >= 500 and attempt < MAX_RETRIES - 1:
                    wait_seconds = 2**attempt
                    log_event(
                        logging.ERROR,
                        "retry_after_server_error",
                        method=method.upper(),
                        url=response.url,
                        status_code=response.status_code,
                        wait_seconds=wait_seconds,
                    )
                    time.sleep(wait_seconds)
                    continue

                return response
            except requests.RequestException as exc:
                last_error = exc
                if attempt >= MAX_RETRIES - 1:
                    break
                wait_seconds = 2**attempt
                log_event(
                    logging.ERROR,
                    "retry_after_exception",
                    method=method.upper(),
                    url=url,
                    error=str(exc),
                    wait_seconds=wait_seconds,
                )
                time.sleep(wait_seconds)

        raise SefazPortalError(f"Falha ao acessar o portal: {last_error or 'erro desconhecido'}")

    def _update_page_state(self, url: str, html_text: str) -> None:
        gxstate = extract_gxstate(html_text)
        hidden_fields = extract_hidden_inputs(html_text)
        server_class = extract_server_class_from_url(url) or self.stored_session.current_obj_class
        auth_token = extract_auth_token(gxstate, server_class)

        self.stored_session.current_url = url
        self.stored_session.current_html = html_text
        self.stored_session.current_gxstate = gxstate
        self.stored_session.current_hidden_fields = hidden_fields
        self.stored_session.current_auth_token = auth_token
        self.stored_session.current_obj_class = server_class

        active_company = extract_active_company(gxstate=gxstate, hidden_fields=hidden_fields)
        if active_company:
            self.stored_session.active_company = active_company

    def open_page(self, route_or_url: str) -> requests.Response:
        response = self._request("GET", route_or_url, allow_redirects=True)
        self.stored_session.last_raw_response = response.text
        self.stored_session.last_json_response = None
        self._update_page_state(response.url, response.text)
        return response

    def post_event(
        self,
        *,
        route_or_url: str,
        obj_class: str,
        event_name: str,
        parms: list[Any],
        hsh: list[dict[str, str]] | None = None,
        referer: str | None = None,
        auth_token: str | None = None,
        grids: dict[str, Any] | None = None,
        cmp_ctx: str = "",
        mpage: bool = False,
        follow_redirect: bool = True,
    ) -> dict[str, Any]:
        url = self._resolve_url(route_or_url)
        separator = "&" if "?" in url else "?"
        event_url = f"{url}{separator}gxevent=gxfullajaxEvt&gx-no-cache={int(time.time() * 1000)}"

        payload = {
            "objClass": obj_class,
            "pkgName": "app",
            "MPage": mpage,
            "cmpCtx": cmp_ctx,
            "events": [event_name],
            "grids": grids or {},
            "hsh": hsh or [],
            "parms": parms,
        }

        response = self._request(
            "POST",
            event_url,
            referer=referer or self.stored_session.current_url,
            auth_token=auth_token or self.stored_session.current_auth_token,
            json_body=payload,
            allow_redirects=True,
        )
        self.stored_session.last_raw_response = response.text

        try:
            parsed = response.json()
        except ValueError as exc:
            raise SefazPortalError(f"Resposta JSON invalida do portal em {event_name}: {exc}") from exc

        self.stored_session.last_json_response = parsed

        if follow_redirect:
            redirect_url = find_redirect_url(parsed)
            if redirect_url:
                self.open_page(redirect_url)

        return parsed

    def post_form_event(
        self,
        *,
        route_or_url: str,
        event_name: str,
        extra_fields: dict[str, Any] | None = None,
        referer: str | None = None,
    ) -> requests.Response:
        """Submit a non-AJAX GeneXus server event as a form POST (isAjax=false).

        Builds the form body from the current page's hidden inputs, overlays
        extra_fields, sets the classic GeneXus event fields, and POSTs as
        application/x-www-form-urlencoded.
        """
        form_data: dict[str, str] = {k: str(v) for k, v in self.stored_session.current_hidden_fields.items()}

        if extra_fields:
            for k, v in extra_fields.items():
                form_data[k] = str(v) if v is not None else ""

        # GeneXus non-AJAX form submissions use the legacy event triplet instead
        # of the AJAX gxfullajaxEvt payload. Without these fields the portal
        # re-renders the page but does not execute the server-side search.
        normalized_event_name = normalize_text(event_name)
        form_data["_EventName"] = (
            normalized_event_name
            if normalized_event_name.startswith("E") and normalized_event_name.endswith(".")
            else f"E{normalized_event_name}."
        )
        form_data["_EventGridId"] = form_data.get("_EventGridId", "")
        form_data["_EventRowId"] = form_data.get("_EventRowId", "")
        form_data.pop("GXEvent", None)

        response = self._request(
            "POST",
            route_or_url,
            referer=referer or self.stored_session.current_url,
            form_data=form_data,
        )
        self.stored_session.last_raw_response = response.text
        self.stored_session.last_json_response = None
        self._update_page_state(response.url, response.text)
        return response

    def fetch_login_page(self) -> None:
        root_response = self.open_page(BASE_URL)
        legacy_hash = extract_login_hash(root_response.text)
        if legacy_hash:
            self.stored_session.discovery["legacy_login_hash"] = legacy_hash

        home_response = self.open_page(HOME_ROUTE)
        if not self.stored_session.discovery.get("legacy_login_hash"):
            fallback_hash = extract_login_hash(home_response.text)
            if fallback_hash:
                self.stored_session.discovery["legacy_login_hash"] = fallback_hash

        home_gxstate = self.stored_session.current_gxstate
        auth_token = extract_auth_token(home_gxstate, "sefazonline")
        if not auth_token:
            raise SefazPortalError("Nao foi possivel extrair o X-GXAUTH-TOKEN da pagina inicial.")

        self.post_event(
            route_or_url=HOME_ROUTE,
            obj_class="sefazonline",
            event_name="'DOBTNLOGAR'",
            parms=[],
            referer=home_response.url,
            auth_token=auth_token,
        )

        if not looks_like_login_page(self.stored_session.current_html or ""):
            self.open_page(LOGIN_ROUTE)

        if is_close_window_page(self.stored_session.current_html or ""):
            raise SefazPortalError("O portal retornou uma pagina de fechamento de janela ao abrir o login.")

        if not looks_like_login_page(self.stored_session.current_html or ""):
            raise SefazPortalError("Nao foi possivel carregar a pagina de login do portal.")

    def login(self, cpf: str, senha: str, captcha_token: str | None = None) -> dict[str, Any]:
        self.fetch_login_page()

        gxstate = self.stored_session.current_gxstate
        hidden_fields = self.stored_session.current_hidden_fields
        login_action = extract_form_action(self.stored_session.current_html or "") or LOGIN_ROUTE
        legacy_hash = normalize_text(self.stored_session.discovery.get("legacy_login_hash"))
        if legacy_hash and login_action == LOGIN_ROUTE:
            login_action = f"{LOGIN_ROUTE}?{legacy_hash}"

        hsh = build_hsh_from_gxstate(gxstate, ["vSISTEMAID", "vSDTSISTEMA"])
        parms = [
            normalize_text(captcha_token),
            normalize_digits(cpf),
            senha,
            normalize_text(hidden_fields.get("USUARIOLOGIN")),
            hidden_fields.get("USUARIOEXCLUIDO") in {"true", "True", "1"},
            int(hidden_fields.get("USUARIOSTATUS") or 0),
            normalize_text(hidden_fields.get("USUARIOSENHADESCRIPTO")),
            int(hidden_fields.get("USUARIOID") or 0),
            gxstate.get("vSISTEMAID", 1),
            gxstate.get("vCONTEXTOACESSO", ""),
            int(hidden_fields.get("USUARIOTIPO") or 0),
            normalize_text(hidden_fields.get("USUARIONOME")),
            gxstate.get("vSDTSISTEMA", {}),
            hidden_fields.get("USUARIOREINICIAR") in {"true", "True", "1"},
        ]

        payload = self.post_event(
            route_or_url=login_action,
            obj_class="sistemabase.login",
            event_name="ENTER",
            parms=parms,
            hsh=hsh,
            referer=self.stored_session.current_url,
        )

        messages = extract_messages(payload)
        if any("ROB" in message.upper() or "CAPTCHA" in message.upper() for message in messages):
            raise CaptchaRequiredError(
                "O portal do Sefaz Online do Acre, verificado em 25/03/2026, exige reCAPTCHA no login. "
                "Envie captcha_token junto com cpf e senha no endpoint /login."
            )

        if messages and find_redirect_url(payload) is None:
            raise AuthenticationError("; ".join(messages))

        self.open_xml_page()
        self.stored_session.portal_token = (
            normalize_text(self.stored_session.current_gxstate.get("vCONTEXTO"))
            or normalize_text(self.stored_session.current_gxstate.get("vCONTEXTOACESSO"))
            or None
        )

        empresas = extract_company_candidates(payload)
        empresas.extend(extract_company_candidates(self.stored_session.current_gxstate))
        if self.stored_session.active_company:
            empresas.append(self.stored_session.active_company)
        self.stored_session.empresas = empresas and list({empresa["cnpj"]: empresa for empresa in empresas}.values()) or []

        company_candidates = extract_company_selection_candidates(
            self.stored_session.current_html,
            self.stored_session.last_json_response,
        )
        self.stored_session.discovery["company_selection_candidates"] = company_candidates

        log_event(
            logging.INFO,
            "login_completed",
            internal_token=self.stored_session.internal_token,
            empresas=len(self.stored_session.empresas),
            empresa_ativa=self.stored_session.active_company,
        )

        return {"empresas": self.stored_session.empresas}

    def open_xml_page(self) -> None:
        response = self.open_page(XML_ROUTE)
        html_text = response.text

        if is_close_window_page(html_text) or looks_like_login_page(html_text):
            raise InvalidSessionError("Sessao expirada no portal ou autenticacao nao concluida.")

        active_company = extract_active_company(
            gxstate=self.stored_session.current_gxstate,
            hidden_fields=self.stored_session.current_hidden_fields,
            payload=self.stored_session.last_json_response,
        )
        if active_company:
            self.stored_session.active_company = active_company

    def _try_gx_company_switch(self, desired_cnpj: str) -> dict[str, str] | None:
        """Tenta trocar a empresa ativa usando eventos GeneXus comuns do portal."""
        gxstate = self.stored_session.current_gxstate
        obj_class = self.stored_session.current_obj_class or "wmconsultardownloadnfe"
        hsh = build_hsh_from_gxstate(gxstate, ["vCONTEXTO", "vSEPARADOR", "vTODAY", "vCNPJ", "vCONINSCNPJ"])

        gx_event_names = [
            "'DOSELECIONARCONTRIBUINTE'",
            "'DOSELECTCONTRIBUINTE'",
            "'DOTROCARCONTRIBUINTE'",
            "'DOSELECIONAR'",
            "'DOTROCAR'",
            "CONTRIBUINTE.CLICK",
        ]

        for event_name in gx_event_names:
            parms = [
                desired_cnpj,
                normalize_text(gxstate.get("vCONTEXTO", "")),
                normalize_text(gxstate.get("vSEPARADOR", "")),
                normalize_text(gxstate.get("vTODAY", "")),
            ]
            try:
                payload = self.post_event(
                    route_or_url=self.stored_session.current_url or XML_ROUTE,
                    obj_class=obj_class,
                    event_name=event_name,
                    parms=parms,
                    hsh=hsh,
                    referer=self.stored_session.current_url,
                    follow_redirect=True,
                )
            except SefazPortalError:
                continue

            active_company = extract_active_company(
                gxstate=self.stored_session.current_gxstate,
                hidden_fields=self.stored_session.current_hidden_fields,
                payload=payload,
            )
            if active_company and normalize_digits(active_company.get("cnpj")) == desired_cnpj:
                self.stored_session.active_company = active_company
                log_event(
                    logging.INFO,
                    "company_switched_via_gx_event",
                    event=event_name,
                    cnpj=desired_cnpj,
                )
                return active_company

        return None

    def select_company(self, cnpj: str) -> dict[str, str]:
        desired_cnpj = normalize_digits(cnpj)
        if len(desired_cnpj) != 14:
            raise CompanySelectionError("CNPJ invalido para troca de empresa.")

        if self.stored_session.active_company and normalize_digits(self.stored_session.active_company.get("cnpj")) == desired_cnpj:
            return self.stored_session.active_company

        self.open_xml_page()

        # Tentativa 1: navegar para URLs candidatas (links de troca de empresa)
        candidates = extract_company_selection_candidates(
            self.stored_session.current_html,
            self.stored_session.last_json_response,
        )
        self.stored_session.discovery["company_selection_candidates"] = candidates

        for candidate in candidates:
            try:
                self.open_page(candidate)
            except SefazPortalError:
                continue

            active_company = extract_active_company(
                gxstate=self.stored_session.current_gxstate,
                hidden_fields=self.stored_session.current_hidden_fields,
                payload=self.stored_session.last_json_response,
            )
            if active_company and normalize_digits(active_company.get("cnpj")) == desired_cnpj:
                self.stored_session.active_company = active_company
                return active_company

        # Tentativa 2: disparar eventos GeneXus de troca de contribuinte
        self.open_xml_page()
        gx_result = self._try_gx_company_switch(desired_cnpj)
        if gx_result:
            return gx_result

        known_company = next(
            (empresa for empresa in self.stored_session.empresas if normalize_digits(empresa.get("cnpj")) == desired_cnpj),
            None,
        )

        if known_company:
            raise CompanySelectionError(
                "A empresa foi encontrada na procuracao, mas a rota/evento de troca automatica nao foi detectada "
                "nesta sessao. Use /inspecionar/{token_sessao} para mapear a tela autenticada da sua conta."
            )

        raise CompanySelectionError("Nao foi possivel localizar automaticamente a tela de troca de empresa no portal.")
