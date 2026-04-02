# API REST para Sefaz Online do Acre

API em Python com FastAPI para automatizar o acesso ao portal **Sefaz Online do Acre** e consultar/download de XMLs de NF-e e NFC-e usando o padrao AJAX do **GeneXus**.

## Resumo importante

O portal ao vivo foi verificado em **25/03/2026** e hoje apresenta um comportamento diferente do fluxo legado descrito inicialmente:

- a raiz `https://sefazonline.ac.gov.br/sefazonline/` redireciona para `app.sefazonline`;
- o login atual e disparado pelo evento GeneXus `'DOBTNLOGAR'` da home publica;
- a tela de login atual usa **Google reCAPTCHA**;
- o login atual usa `X-GXAUTH-TOKEN`, `GxAjaxRequest: 1`, `gxevent=gxfullajaxEvt` e hashes `gxhash_*` do `GXState`;
- o hash legado `app.sistemabase.login?{hash}` pode nao aparecer mais. O codigo ainda tenta extrai-lo por compatibilidade, mas faz fallback para o fluxo atual quando necessario.

Por isso, o endpoint `/login` aceita um campo extra opcional:

```json
{
  "cpf": "00000000000",
  "senha": "sua_senha",
  "captcha_token": "token-gerado-no-recaptcha"
}
```

Sem `captcha_token`, o portal costuma responder com a mensagem:

`Informe que nao e um ROBO`

## Fluxo completo do portal

O portal funciona assim na pratica:

1. **Login** (via `/login` com captcha ou `/importar-sessao` com cookies)
2. **Contribuinte ja selecionado** na sessao — o componente `WCIdentificacaoContribuinte` (W0009) exibe os dados do contribuinte ativo
3. **NF-e**: rota `app.wmconsultardownloadnfe` — busca com `'DOSEARCH'`, download com `IDENNF.CLICK` e `VGRIDACTIONS.CLICK`
4. **NFC-e**: rota `app.wmconsultardownloadnfce` — busca com `'DOSEARCH'`, download com `NFCENNF.CLICK` e `VGRIDACTIONS.CLICK`

### Limite de 15 dias por busca

O portal aceita no maximo **15 dias** por intervalo de pesquisa. A API divide automaticamente periodos maiores em intervalos de 15 dias. Exemplo para um mes:

- `01/02/2026` a `16/02/2026` (16 dias)
- `17/02/2026` a `28/02/2026` (12 dias)

### Filtros aplicados automaticamente

- **Situacao**: `Autorizada` (`vIDESTATUS=1` para NF-e, `vNFCESTATUS=1` para NFC-e)
- **Tipo pesquisa**: `Periodo` (`vTIPOPESQUISA=P`)
- **NF-e emitidas**: `vCONTRIBTIPO=E`, `vIDETPNF=1` (saida)
- **NF-e recebidas**: `vCONTRIBTIPO=R`, `vIDETPNF=""` (Todas — necessario para retornar todas as notas recebidas)
- **NFC-e**: sempre emitidas pelo contribuinte ativo (nao tem opcao emitidas/recebidas)

## Estrutura

```text
main.py
exportar_cookies.js
fiscal_mvp/
  README.md
  ROADMAP.md
  schema_mvp.sql
  import_ncm.py
  engine.py
  data/
sefaz/
  __init__.py
  auth.py
  scraper.py
  parser.py
models/
  __init__.py
  schemas.py
utils/
  __init__.py
  session_store.py
requirements.txt
README.md
```

## Motor Fiscal MVP

O repositorio agora tambem contem um modulo inicial de motor fiscal em `fiscal_mvp/`.

Escopo atual:

- UF inicial: `AC`
- operacao inicial: `saida`
- tipos de saida: `interna` e `interestadual`
- tributos: `ICMS`, `PIS` e `COFINS`
- regimes: `simples_nacional`, `lucro_presumido`, `lucro_real`

Arquivos principais:

- `fiscal_mvp/ROADMAP.md`: etapas do projeto
- `fiscal_mvp/schema_mvp.sql`: schema inicial do banco
- `fiscal_mvp/import_ncm.py`: gera a carga da NCM
- `fiscal_mvp/engine.py`: motor v1 com regra geral e suporte a excecoes por `NCM`
- `fiscal_mvp/README.md`: plano e estado atual do trabalho

O que ja foi feito:

- modelagem inicial do banco em PostgreSQL
- carga da `NCM` oficial com `10.515` registros
- regras gerais de `ICMS AC`
- regras gerais de `PIS/COFINS` por regime
- endpoint `POST /consulta-tributaria` integrado na FastAPI

Banco local usado no desenvolvimento atual:

- host: `127.0.0.1`
- porta: `5434`
- banco: `sefaz_fiscal_mvp`

## Como rodar

```bash
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Documentacao Swagger:

- [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## Endpoints

### `POST /login`

Body:

```json
{
  "cpf": "00000000000",
  "senha": "sua_senha",
  "captcha_token": "token-opcional-mas-necessario-no-portal-atual"
}
```

Resposta:

```json
{
  "token_sessao": "uuid-interno",
  "empresas": [
    {
      "cnpj": "00000000000100",
      "razao_social": "EMPRESA EXEMPLO LTDA"
    }
  ]
}
```

### `POST /importar-sessao`

Body:

```json
{
  "cookies": {
    "JSESSIONID": "valor-do-cookie"
  }
}
```

Resposta:

```json
{
  "token_sessao": "uuid-interno",
  "empresas": [...],
  "importada_via_cookies": true
}
```

### `POST /selecionar-empresa`

Body:

```json
{
  "token_sessao": "uuid-interno",
  "cnpj": "00000000000100"
}
```

### `POST /baixar-xmls` (NF-e)

Baixa XMLs de NF-e. Aceita periodos maiores que 15 dias (divididos automaticamente).

Body:

```json
{
  "token_sessao": "uuid-interno",
  "tipo": "emitidas",
  "data_inicio": "01/02/2026",
  "data_fim": "28/02/2026"
}
```

- `tipo`: `"emitidas"`, `"recebidas"` ou `"ambas"`
- Quando `"ambas"`, faz duas buscas separadas (emitidas + recebidas) e une os resultados

Resposta:

```json
{
  "total": 2,
  "notas": [
    {
      "chave_acesso": "00000000000000000000000000000000000000000000",
      "numero": "123",
      "data_emissao": "25/03/2026",
      "valor_total": "100.00",
      "xml_base64": "PG5mZVByb2M..."
    }
  ]
}
```

### `POST /baixar-nfce` (NFC-e)

Baixa XMLs de NFC-e. Mesma logica de split de 15 dias. NFC-e sao sempre emitidas pelo contribuinte ativo.

Body:

```json
{
  "token_sessao": "uuid-interno",
  "data_inicio": "01/02/2026",
  "data_fim": "28/02/2026"
}
```

Resposta: mesmo formato do `/baixar-xmls`.

### `POST /baixar-xmls-todas-empresas`

Itera por todas as empresas descobertas na sessao, baixando NF-e (emitidas/recebidas) e NFC-e.

Body:

```json
{
  "token_sessao": "uuid-interno",
  "tipo": "ambas",
  "data_inicio": "01/03/2026",
  "data_fim": "25/03/2026",
  "incluir_nfce": true
}
```

- `tipo`: `"emitidas"`, `"recebidas"` ou `"ambas"` (padrao: `"ambas"`)
- `incluir_nfce`: se `true` (padrao), tambem baixa NFC-e alem de NF-e

Resposta:

```json
{
  "resultados": {
    "26575590000174": {
      "empresa": { "cnpj": "26575590000174", "razao_social": "EMPRESA LTDA" },
      "nfe": {
        "emitidas": { "total": 67, "notas": [...] },
        "recebidas": { "total": 48, "notas": [...] }
      },
      "nfce": {
        "total": 5,
        "notas": [...]
      },
      "erro": null
    }
  }
}
```

### `GET /inspecionar/{token_sessao}`

Retorna:

- rota atual;
- `GXState` parseado;
- hidden fields atuais;
- empresas encontradas;
- empresa ativa;
- JSON bruto da ultima chamada AJAX;
- links/rotas candidatas de troca de empresa;
- flag `importada_via_cookies`.

Esse endpoint existe justamente para facilitar o ajuste fino das telas autenticadas do GeneXus.

### `GET /health`

Resposta:

```json
{
  "status": "ok"
}
```

## Login via cookies (sem reCAPTCHA)

Como o portal exige reCAPTCHA no login, existe uma alternativa: fazer o login manual uma vez no navegador e importar os cookies da sessao autenticada para a API.

### Passo a passo

1. Abra o Google Chrome e acesse `https://sefazonline.ac.gov.br/sefazonline/app.sefazonline`.
2. Faca login normalmente (CPF, senha, reCAPTCHA).
3. Apos estar logado no portal, abra o DevTools com **F12** e va na aba **Console**.
4. Cole o conteudo do arquivo `exportar_cookies.js` no Console e pressione **Enter**.
5. Os cookies serao copiados para a area de transferencia no formato JSON.
6. Envie os cookies para a API:

```bash
curl -X POST http://127.0.0.1:8000/importar-sessao \
  -H "Content-Type: application/json" \
  -d '{
    "cookies": {
      "JSESSIONID": "valor-do-cookie"
    }
  }'
```

7. Use o `token_sessao` retornado nos demais endpoints normalmente.

### Observacoes

- A sessao importada dura enquanto os cookies forem validos no portal (geralmente alguns minutos a poucas horas).
- Se a sessao expirar, repita o processo de login manual e importacao.

## Arquivos XML baixados

Quando a API baixa XMLs, alem de retornar no JSON (base64), salva cada arquivo fisico em disco na seguinte estrutura:

```text
downloads/
  {CNPJ}/
    nfe/
      emitidas/
        {ano}/
          {mes}/
            {chave_acesso}.xml
      recebidas/
        {ano}/
          {mes}/
            {chave_acesso}.xml
    nfce/
      {ano}/
        {mes}/
          {chave_acesso}.xml
```

Exemplo real:

```text
downloads/26575590000174/nfe/emitidas/2026/02/12260226575590000174550010000044481348357164.xml
```

### Mudar a pasta de destino

Por padrao a pasta e `downloads/` dentro do projeto. Para mudar, defina a variavel de ambiente:

```bash
set SEFAZ_DOWNLOAD_DIR=C:\notas_fiscais
```

### Listar arquivos salvos

```
GET /arquivos/{token_sessao}
```

Retorna todos os XMLs salvos para a empresa ativa da sessao.

### Abrir pasta no explorador

```bash
python abrir_pasta.py                    # abre a pasta raiz
python abrir_pasta.py 26575590000174     # abre a pasta do CNPJ
```

### Campos extras na resposta

A resposta de `/baixar-xmls` e `/baixar-nfce` agora inclui:

- `arquivo_salvo`: caminho relativo do arquivo salvo (null se XML vazio)
- `ja_existia`: true se o arquivo ja estava no disco e foi pulado

## Detalhes tecnicos implementados

- `requests.Session()` para preservar cookies;
- store em memoria `token_sessao -> requests.Session`;
- retry automatico com 3 tentativas e backoff `1s`, `2s`, `4s`;
- timeout de `30s` por requisicao;
- `sleep(1.5)` entre requisicoes;
- `verify=False` com warning em log;
- logs estruturados via `logging`;
- `HTTP 401` para sessao interna expirada;
- Pydantic v2 para validacao;
- suporte ao padrao AJAX GeneXus com `objClass`, `pkgName`, `events`, `parms` e `hsh`;
- split automatico de periodos maiores que 15 dias;
- parametros DOSEARCH mapeados a partir dos JS publicos do portal (`wmconsultardownloadnfe.js`, `wmconsultardownloadnfce.js`);
- filtro `Autorizada` (vIDESTATUS=1 / vNFCESTATUS=1) aplicado por padrao.

## Rotas do portal mapeadas

| Documento | Rota GeneXus | objClass |
|-----------|-------------|----------|
| NF-e | `app.wmconsultardownloadnfe` | `wmconsultardownloadnfe` |
| NFC-e | `app.wmconsultardownloadnfce` | `wmconsultardownloadnfce` |
| CT-e | `app.wmdownloadcte` | `wmdownloadcte` |
| Dashboard | `app.dashboardsefaz` | `dashboardsefaz` |

## Limites atuais

- o portal atual exige reCAPTCHA no login;
- a troca automatica de empresa pode variar conforme a sessao autenticada e a conta do contribuinte/procurador;
- o download do XML usa tentativa real pelos eventos publicamente mapeados, mas algumas contas podem exigir ajuste adicional do evento/rota final de download.
