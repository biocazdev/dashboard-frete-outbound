# Frete Outbound — % sobre Vendas (Biocaz / Protheus)

Dashboard Streamlit com gráficos interativos, baseado no relatório Smart View
"Frete Outbound - % sobre Vendas". Identidade visual Biocaz.

## Telas

- **Visão Geral** — Frete Outbound, Vendas (mercadorias), % frete s/ vendas,
  frete vinculado, NF CIF sem frete, CT-e pendentes; frete por mês (vinculado /
  sem vínculo / autônomo), % frete s/ vendas por mês e tabela mensal com total.
- **Transportadoras** — frete por transportadora (emitente) e não contabilizado.
- **UF & Clientes** — vendas e % de frete vinculado por UF de destino e por cliente,
  com frete médio por NF.
- **Documentos de frete** — lista dos CT-e/NFPS (chave "Mostrar CT-e sem vínculo",
  igual ao parâmetro do Smart View).
- **Pendências** — NF CIF sem frete Outbound e CT-e de venda fora do frete Outbound.

**Interatividade:** clicar numa barra de transportadora, UF ou cliente aplica o
filtro no dashboard inteiro; clicar de novo remove. Passe o mouse para ver os
valores. Toda tabela tem **Baixar em Excel**.

## Semântica dos filtros (igual ao Smart View)

- Frete vinculado entra no mês da NF de venda; CT-e sem vínculo e autônomo (NFPS)
  entram no mês de emissão do documento e não têm cliente/UF.
- Transportadora filtra os documentos de frete (as vendas continuam todas).
- UF / cliente filtram vendas, frete vinculado e pendências.

## Regras (iguais ao ZSVFROUT.TLPP v1.0.3)

- **Frete Outbound** = notas de entrada (SD1/SF1, D1_TIPO N) com o produto
  003645 - FRETE OUTBOUND, ou serviço de transporte (CFOP x351-x360, x933) no
  CC 1.04.03; com rateio (SDE) entra só o percentual do CC. Busca documentos
  120 dias antes/depois do período. Cada documento conta uma vez.
- **Vinculado**: chave do CT-e (F1_CHVNFE) ligada a NF de venda na Central XML
  (CONDORCTEXNFS); CT-e com várias NF é rateado pelo valor das mercadorias
  (F2_VALMERC). Competência = emissão da NF de venda.
- **Armazém geral**: CT-e sem ligação cuja NF citada (XML em CONDORXML) é de
  outro CNPJ → procura uma única NF de venda do destinatário (A1_CGC) com valor
  = vCarga (F2_VALBRUT ou F2_VALMERC), emitida até 30 dias antes do CT-e.
- **Sem vínculo / autônomo**: competência = emissão do documento; sem cliente/UF.
- **Vendas**: NF normal (F2_TIPO N), soma de D2_TOTAL dos itens com TES que gera
  duplicata. UF = F2_EST.
- **Pendências**: NF CIF sem frete vinculado (exceto transportadora BIOCAZ,
  entrega própria) e CT-e da Central XML ligado a NF do período fora do frete
  Outbound (não lançado no Protheus ou lançado fora do CC/produto).

## Rodar local

Duplo clique em `run_dashboard.bat` → http://localhost:8508.
Configuração no `.env` (modelo `.env.example`).

## Publicar (GitHub + Streamlit Cloud)

```bat
cd C:\LDO\COMPRAS\frete-outbound
git init && git add . && git commit -m "Dashboard Frete Outbound"
git branch -M main
git remote add origin https://github.com/biocazdev/dashboard-frete-outbound.git
git push -u origin main
```

No Streamlit Cloud: New app → `app.py` → Settings → Secrets com o conteúdo de
`.streamlit/secrets.toml.example`.

## Login (mesmo padrão do Dashboard de Compras)

O dashboard pede usuário e senha (`login.py` + `auth.py` + `acessos.py`, os
mesmos do dashboard-suplly). Usuários e senhas são os mesmos do Compras:

- **Streamlit Cloud:** `usuarios.xlsx` do repositório privado `biocazdev/Dash-GPE`,
  lido com o segredo `API_TOKEN` (o mesmo usado no dashboard-suplly). Os logins
  ficam registrados em `acessos.xlsx` (rastreabilidade do portal).
- **Local / rede:** `usuarios.xlsx` nesta pasta (cópia do C:\LDO\COMPRAS).
  `usuarios.xlsx` e `acessos.xlsx` estão no `.gitignore` e não vão para o GitHub.
