# Roadmap do Motor Fiscal

## Objetivo do MVP

Construir um motor fiscal para consulta humana com:

- UF inicial: `AC`
- operacao inicial: `saida`
- tipos de saida: `interna` e `interestadual`
- tributos: `ICMS`, `PIS` e `COFINS`
- regimes: `simples_nacional`, `lucro_presumido`, `lucro_real`
- foco inicial: regra geral + excecoes comuns por `NCM`

## Etapa 1 - Fundacao do MVP

### Objetivo

Fechar o desenho funcional e estrutural do motor.

### Entregaveis

- definicao do escopo do MVP
- entradas e saidas do motor
- schema inicial do banco
- tabelas-base de `CST`
- estrategia de vigencia e prioridade

### Status

Concluida.

## Etapa 2 - Base estrutural de dados

### Objetivo

Montar a base minima que permite responder consultas com regra geral.

### Entregaveis

- importar tabela `NCM`
- popular `fiscal_ncm`
- cadastrar `CST ICMS`
- cadastrar `CST PIS`
- cadastrar `CST COFINS`
- cadastrar regimes tributarios
- cadastrar tipos de saida
- cadastrar fundamentos legais
- cadastrar regra geral de `PIS/COFINS`
- cadastrar regra geral de `ICMS AC`

### Criterio de saida

O banco deve conseguir responder:

`Para este NCM, neste regime e neste tipo de saida, qual a regra geral aplicavel?`

### Status

Concluida.

## Etapa 3 - Motor de decisao v1

### Objetivo

Implementar a primeira versao do motor de consulta.

### Entregaveis

- servico de consulta por `NCM`
- busca da regra geral por regime
- busca da regra de `ICMS AC`
- retorno consolidado com `CST`, aliquotas e base legal
- log da consulta

### Regras da versao 1

- primeiro validar o `NCM`
- aplicar regra geral de `PIS/COFINS`
- aplicar regra geral de `ICMS`
- montar resposta com observacoes
- marcar casos inseguros para revisao

### Status

Concluida em versao inicial.

## Etapa 4 - Excecoes comuns de PIS/COFINS

### Objetivo

Introduzir inteligencia fiscal real alem da regra geral.

### Entregaveis

- tabela de excecoes por `NCM`
- suporte a `NCM` exato
- suporte a `prefixo de NCM`
- prioridades entre excecao e regra geral
- base inicial para:
  - monofasico
  - aliquota zero
  - isencao
  - suspensao
  - nao incidencia

### Criterio de saida

O motor deve sobrescrever a regra geral quando encontrar excecao valida e vigente.

### Status

Pendente.

## Etapa 5 - API de consulta

### Objetivo

Expor o motor por API para uso do sistema e testes.

### Entregaveis

- endpoint `POST /consulta-tributaria`
- validacao de entrada
- resposta padronizada
- documentacao Swagger
- tratamento de erros

### Resposta esperada

- `ncm`
- `regime`
- `tipo_saida`
- `cst_icms`
- `aliq_icms`
- `cst_pis`
- `aliq_pis`
- `cst_cofins`
- `aliq_cofins`
- `fundamento_legal`
- `observacao`
- `confianca`
- `revisao_manual`

### Status

Concluida em versao inicial.

## Etapa 6 - Tela de consulta humana

### Objetivo

Criar uma interface simples para consulta fiscal manual.

### Entregaveis

- campo de busca por `NCM`
- seletor de regime
- seletor de tipo de saida
- exibicao da resposta consolidada
- bloco de base legal
- destaque visual para revisao manual

### Status

Pendente.

## Etapa 7 - Curadoria interna

### Objetivo

Permitir manutencao continua da base sem depender de alterar SQL bruto toda vez.

### Entregaveis

- cadastro de excecoes
- edicao de regras
- controle de vigencia
- historico de alteracoes
- sinalizacao de confianca

### Status

Pendente.

## Etapa 8 - Qualidade, auditoria e expansao

### Objetivo

Preparar o motor para crescer sem perder confiabilidade.

### Entregaveis

- testes de regressao
- conjunto de casos fiscais de referencia
- revisao de conflitos de regra
- cobertura por grupo de `NCM`
- planejamento para:
  - outras UFs
  - operacoes de entrada
  - beneficios fiscais
  - `ST`

### Status

Pendente.

## Ordem recomendada de implementacao

1. executar a `Etapa 2`
2. implementar a `Etapa 3`
3. validar consultas reais com regra geral
4. iniciar a `Etapa 4`
5. so depois abrir `API` e `tela` para uso mais amplo

## Proximo passo

O proximo passo tecnico recomendado e:

- popular e revisar `fiscal_pis_cofins_exception_rule`
- importar excecoes comuns para o banco
- fazer o endpoint consultar excecoes reais alem da regra geral
