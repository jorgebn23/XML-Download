# Fiscal MVP

Pacote inicial do motor fiscal para consulta humana.

## Escopo do MVP

- UF inicial: `AC`
- Operacao inicial: `saida`
- Tipos de saida: `interna` e `interestadual`
- Tributos: `ICMS`, `PIS` e `COFINS`
- Regimes: `simples_nacional`, `lucro_presumido`, `lucro_real`
- Resposta esperada: `CST`, `aliquotas`, `fundamento legal`, `observacoes` e sinalizacao de revisao

## Arquivos

- `schema_mvp.sql`: estrutura inicial do banco em PostgreSQL
- `import_ncm.py`: normaliza a NCM oficial e gera a carga para `fiscal_mvp.fiscal_ncm`
- `data/ncm_normalized.csv`: CSV gerado no formato da tabela `fiscal_ncm`
- `data/load_ncm.sql`: carga idempotente para `psql`
- `engine.py`: motor fiscal v1 com regra geral e suporte a excecoes por `NCM`
- `data/pis_cofins_exceptions.csv`: base inicial de excecoes de `PIS/COFINS`

## O que ja foi feito

- schema inicial do banco modelado
- base `NCM` oficial baixada, normalizada e carregada
- banco `sefaz_fiscal_mvp` criado no PostgreSQL local
- tabela `fiscal_mvp.fiscal_ncm` populada com `10.515` NCMs
- regras gerais de `PIS/COFINS` por regime cadastradas
- regras gerais de `ICMS AC` cadastradas
- endpoint `POST /consulta-tributaria` integrado na API
- motor v1 ajustado para consultar o PostgreSQL local em vez de usar CSV em memoria
- suporte a `data_operacao` no runtime com filtro por vigencia das regras
- consulta v1 validada localmente com retorno de `CST`, aliquotas, base legal e observacoes

## Banco local usado neste ambiente

- servidor: `127.0.0.1`
- porta: `5434`
- banco: `sefaz_fiscal_mvp`
- usuario: `postgres`
- senha: via `PGPASSWORD` ou `POSTGRES_PASSWORD`

## Carga inicial da NCM

Gerar os arquivos da NCM:

```bash
python fiscal_mvp/import_ncm.py
```

Depois executar o schema e a carga no PostgreSQL:

```bash
psql -h 127.0.0.1 -p 5434 -U postgres -d sefaz_fiscal_mvp -f fiscal_mvp/schema_mvp.sql
psql -h 127.0.0.1 -p 5434 -U postgres -d sefaz_fiscal_mvp -f fiscal_mvp/data/load_ncm.sql
```

No ambiente atual, a carga foi executada com sucesso no banco local `sefaz_fiscal_mvp`.

Para o endpoint consultar o banco em runtime, defina estas variaveis:

```bash
set PGHOST=127.0.0.1
set PGPORT=5434
set PGDATABASE=sefaz_fiscal_mvp
set PGUSER=postgres
set PGPASSWORD=sua_senha
```

Se `PGPORT` nao for informado, o runtime tenta automaticamente:

1. `5434`
2. `5432`

Isso existe para tolerar ambientes locais com mais de uma instancia instalada.

## Endpoint do motor v1

`POST /consulta-tributaria`

Exemplo de body:

```json
{
  "ncm": "22030000",
  "regime": "lucro_real",
  "tipo_saida": "interna"
}
```

Exemplo de resposta:

```json
{
  "uf": "AC",
  "ncm": "22030000",
  "ncm_formatado": "2203.00.00",
  "descricao_ncm": "Cervejas de malte.",
  "regime": "lucro_real",
  "tipo_saida": "interna",
  "cst_icms": "00",
  "aliq_icms": 19.0,
  "cst_pis": "01",
  "aliq_pis": 1.65,
  "cst_cofins": "01",
  "aliq_cofins": 7.6,
  "incidencia_pis_cofins": "tributada",
  "confianca": "alta",
  "revisao_manual": false
}
```

## Estrategia de regras

1. O motor consulta a `fiscal_ncm`.
2. Aplica `fiscal_icms_rule_ac` conforme tipo de saida, vigencia e prioridade.
3. Aplica a regra geral de `PIS/COFINS` por regime em `fiscal_pis_cofins_general_rule`.
4. Sobrescreve a regra geral por excecoes em `fiscal_pis_cofins_exception_rule`.
5. Monta a resposta com base legal e observacoes.

## Observacoes de modelagem

- `ncm_code` guarda o NCM completo quando a regra for exata.
- `ncm_prefix` cobre excecoes por familia de NCM.
- `applies_to_all_ncm` permite regras gerais que valem para toda a base, como a aliquota padrao do ICMS no AC.
- `priority` decide desempate entre regras do mesmo tributo.
- `review_required` permite marcar casos que precisam de confirmacao humana.
- `valid_from` e `valid_to` permitem controlar vigencia sem sobrescrever historico.
