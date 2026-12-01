"""
db.py
-----
Acesso a dados do dashboard "Frete Outbound - % sobre Vendas".

Entrega 3 DataFrames (mesmos nomes de coluna em DEMO e producao):
  vendas     : NF de venda do periodo (valor das mercadorias, UF, CIF/FOB)
  fretes     : documentos de frete Outbound (CT-e vinculado/sem vinculo, NFPS)
  pendencias : NF CIF sem frete e CT-e de venda fora do frete Outbound

Configuracao: st.secrets (Streamlit Cloud) ou .env (local).
DEMO_MODE=True usa dados ficticios (mock_data.py).

Regras identicas ao fonte ZSVFROUT.TLPP (Smart View "Frete Outbound -
% sobre Vendas", v1.0.3), incluindo a Central XML (CONDORCTEXNFS) e o
vinculo de venda por armazem geral (XML do CT-e em CONDORXML).
"""

from __future__ import annotations

import datetime as dt
import os

import pandas as pd
from dotenv import load_dotenv

load_dotenv()


def _cfg(nome: str, padrao: str = "") -> str:
    try:
        import streamlit as st

        if nome in st.secrets:
            return str(st.secrets[nome]).strip()
    except Exception:
        pass
    return (os.getenv(nome) or padrao).strip()


def is_demo_mode() -> bool:
    return _cfg("DEMO_MODE", "True").lower() in ("1", "true", "sim", "yes", "y", "s")


def table_suffix() -> str:
    return _cfg("PROTHEUS_TABLE_SUFFIX", "010")


def filial() -> str:
    return _cfg("FILIAL", "01")


def filial_nome() -> str:
    return _cfg("FILIAL_NOME", "")


def _tbl(p: str) -> str:
    return f"{p}{table_suffix()}"


def _servidor_porta() -> tuple[str, int]:
    servidor = _cfg("DB_SERVER", "localhost").replace("tcp:", "")
    porta = _cfg("DB_PORT", "")
    if "," in servidor:
        servidor, p = servidor.rsplit(",", 1)
        porta = porta or p
    elif servidor.count(":") == 1:
        servidor, p = servidor.split(":", 1)
        porta = porta or p
    return servidor.strip(), int(porta or 1433)


def connection_summary() -> dict:
    if is_demo_mode():
        return {"modo": "DEMO (dados fictícios)"}
    host, porta = _servidor_porta()
    return {"modo": "PRODUÇÃO", "servidor": f"{host}:{porta}", "banco": _cfg("DB_DATABASE", "-"),
            "sufixo das tabelas": table_suffix(), "filial": filial()}


_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from sqlalchemy import create_engine
        from sqlalchemy.engine import URL

        host, porta = _servidor_porta()
        _ENGINE = create_engine(
            URL.create("mssql+pymssql", username=_cfg("DB_USER"), password=_cfg("DB_PASSWORD"),
                       host=host, port=porta, database=_cfg("DB_DATABASE")),
            pool_pre_ping=True, pool_recycle=1800,
            connect_args={"login_timeout": 15, "timeout": 300},
        )
    return _ENGINE


def _query(sql: str, params: dict) -> pd.DataFrame:
    from sqlalchemy import text

    with _engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)



# ---------------------------------------------------------------------------
# Regras do ZSVFROUT.TLPP
# ---------------------------------------------------------------------------
FRETE_CC = "1.04.03"          # ZSVFO_CC
FRETE_PROD = "003645"         # ZSVFO_PROD - FRETE OUTBOUND
FRETE_CFOP = ("351", "352", "353", "354", "355", "356", "357", "358", "359", "360", "933")
FOLGA_DIAS = 120              # busca de documentos de frete antes/depois do periodo
LOTE = 200

COLS_FRETES = ["data", "mes_ref", "documento", "transportadora", "ligacao", "nf_venda",
               "cliente", "uf", "valor", "contabilizado", "alerta"]
COLS_PEND = ["pendencia", "nf", "emissao", "cliente", "uf", "valor_merc", "cte_transp"]
LIGACAO = {"VINCULADO": "Vinculado", "CTE SEM VINCULO": "Sem vínculo", "AUTONOMO": "Autônomo"}


def _s(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def _limpa(v) -> str:
    return "".join(c for c in _s(v) if ord(c) >= 32 and c != '"')


def _f(v) -> float:
    x = pd.to_numeric(v, errors="coerce")
    return 0.0 if pd.isna(x) else float(x)


def _query_lista(sql: str, params: dict, nome: str, valores: list[str]) -> pd.DataFrame:
    """Executa a consulta em lotes de 200 valores (IN :nome)."""
    from sqlalchemy import bindparam, text

    partes = []
    stmt = text(sql).bindparams(bindparam(nome, expanding=True))
    with _engine().connect() as conn:
        for i in range(0, len(valores), LOTE):
            partes.append(pd.read_sql(stmt, conn, params={**params, nome: valores[i:i + LOTE]}))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


# 1) Documentos de frete Outbound (valor por documento; rateio SDE so a parte do CC)
def _sql_docs() -> str:
    cfops = ",".join(f"'{c}'" for c in FRETE_CFOP)
    return f"""
        SELECT D1.D1_DOC, D1.D1_SERIE, D1.D1_FORNECE, D1.D1_LOJA,
               MAX(F1.F1_ESPECIE) AS ESPECIE, MAX(F1.F1_EMISSAO) AS EMISSAO,
               MAX(F1.F1_CHVNFE) AS CHAVE, MAX(F1.F1_DTLANC) AS DTLANC,
               MAX(COALESCE(A2.A2_NOME, ' ')) AS NOMEF,
               SUM(CASE WHEN D1.D1_RATEIO = '1'
                        THEN TRY_CONVERT(float, D1.D1_TOTAL) * COALESCE(DE.PERC, 0) / 100
                        ELSE TRY_CONVERT(float, D1.D1_TOTAL) END) AS VALOR
          FROM {_tbl('SD1')} D1
          JOIN {_tbl('SF1')} F1
            ON F1.F1_FILIAL = D1.D1_FILIAL AND F1.F1_DOC = D1.D1_DOC AND F1.F1_SERIE = D1.D1_SERIE
           AND F1.F1_FORNECE = D1.D1_FORNECE AND F1.F1_LOJA = D1.D1_LOJA AND F1.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SA2')} A2
            ON :fil LIKE RTRIM(A2.A2_FILIAL) + '%' AND A2.A2_COD = D1.D1_FORNECE
           AND A2.A2_LOJA = D1.D1_LOJA AND A2.D_E_L_E_T_ = ' '
          LEFT JOIN ( SELECT DE_FILIAL, DE_DOC, DE_SERIE, DE_FORNECE, DE_LOJA, DE_ITEMNF,
                             SUM(TRY_CONVERT(float, DE_PERC)) AS PERC
                        FROM {_tbl('SDE')}
                       WHERE DE_CC = '{FRETE_CC}' AND D_E_L_E_T_ = ' '
                       GROUP BY DE_FILIAL, DE_DOC, DE_SERIE, DE_FORNECE, DE_LOJA, DE_ITEMNF ) DE
            ON DE.DE_FILIAL = D1.D1_FILIAL AND DE.DE_DOC = D1.D1_DOC AND DE.DE_SERIE = D1.D1_SERIE
           AND DE.DE_FORNECE = D1.D1_FORNECE AND DE.DE_LOJA = D1.D1_LOJA AND DE.DE_ITEMNF = D1.D1_ITEM
         WHERE D1.D1_FILIAL = :fil AND D1.D_E_L_E_T_ = ' '
           AND D1.D1_TIPO = 'N'
           AND D1.D1_EMISSAO BETWEEN :ini_bus AND :fim_bus
           AND ( D1.D1_COD = '{FRETE_PROD}' OR SUBSTRING(D1.D1_CF, 2, 3) IN ({cfops}) )
           AND ( (D1.D1_RATEIO <> '1' AND (D1.D1_CC = '{FRETE_CC}' OR D1.D1_COD = '{FRETE_PROD}'))
              OR (D1.D1_RATEIO = '1' AND COALESCE(DE.PERC, 0) > 0) )
         GROUP BY D1.D1_DOC, D1.D1_SERIE, D1.D1_FORNECE, D1.D1_LOJA
    """


# 2) Ligacao CT-e x NF de venda (Central XML)
def _sql_ligacao() -> str:
    return f"""
        SELECT X.XCN_CHVCTE AS CHVCTE, F2.F2_DOC, F2.F2_SERIE, F2.F2_CLIENTE, F2.F2_LOJA,
               F2.F2_EMISSAO, F2.F2_EST, TRY_CONVERT(float, F2.F2_VALMERC) AS F2_VALMERC,
               COALESCE(A1.A1_NOME, ' ') AS NOMEC
          FROM CONDORCTEXNFS X
          JOIN {_tbl('SF2')} F2
            ON F2.F2_FILIAL = :fil AND F2.F2_CHVNFE = X.XCN_CHVNFS AND F2.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SA1')} A1
            ON :fil LIKE RTRIM(A1.A1_FILIAL) + '%' AND A1.A1_COD = F2.F2_CLIENTE
           AND A1.A1_LOJA = F2.F2_LOJA AND A1.D_E_L_E_T_ = ' '
         WHERE X.D_E_L_E_T_ = ' ' AND X.XCN_CHVCTE IN :chaves
    """


# 2b) Armazem geral: trechos do XML do CT-e
_SQL_XML = """
    SELECT T.CHAVE,
           CASE WHEN CHARINDEX('<infNFe><chave>', T.X) > 0
                THEN SUBSTRING(T.X, CHARINDEX('<infNFe><chave>', T.X) + 15, 44) ELSE ' ' END AS CHVNF,
           CASE WHEN CHARINDEX('<dest>', T.X) > 0
                THEN SUBSTRING(T.X, CHARINDEX('<dest>', T.X), 200) ELSE ' ' END AS DESTBLK,
           CASE WHEN CHARINDEX('<vCarga>', T.X) > 0
                THEN SUBSTRING(T.X, CHARINDEX('<vCarga>', T.X) + 8, 20) ELSE ' ' END AS VCARGA,
           CASE WHEN CHARINDEX('<dhEmi>', T.X) > 0
                THEN SUBSTRING(T.X, CHARINDEX('<dhEmi>', T.X) + 7, 10) ELSE ' ' END AS DHEMI
      FROM ( SELECT MAX(XML_CHAVE) AS CHAVE,
                    MAX(CAST(CAST(XML_ARQ AS VARBINARY(MAX)) AS VARCHAR(MAX))) AS X
               FROM CONDORXML
              WHERE D_E_L_E_T_ = ' ' AND XML_CHAVE IN :chaves
              GROUP BY XML_CHAVE ) T
"""


def _sql_nf_por_destinatario() -> str:
    return f"""
        SELECT F2.F2_DOC, F2.F2_SERIE, F2.F2_CLIENTE, F2.F2_LOJA, F2.F2_EMISSAO, F2.F2_EST,
               TRY_CONVERT(float, F2.F2_VALMERC) AS F2_VALMERC, COALESCE(A1.A1_NOME, ' ') AS NOMEC
          FROM {_tbl('SF2')} F2
          JOIN {_tbl('SA1')} A1
            ON :fil LIKE RTRIM(A1.A1_FILIAL) + '%' AND A1.A1_COD = F2.F2_CLIENTE
           AND A1.A1_LOJA = F2.F2_LOJA AND A1.D_E_L_E_T_ = ' '
         WHERE F2.F2_FILIAL = :fil AND F2.D_E_L_E_T_ = ' '
           AND F2.F2_TIPO = 'N' AND A1.A1_CGC = :cnpj
           AND F2.F2_EMISSAO BETWEEN :de AND :ate
           AND ( ABS(TRY_CONVERT(float, F2.F2_VALBRUT) - :carga) < 0.01
              OR ABS(TRY_CONVERT(float, F2.F2_VALMERC) - :carga) < 0.01 )
    """


def _sql_cnpj_empresa() -> str:
    # CNPJ da empresa (SM0->M0_CGC no TLPP) = emitente das proprias NF de saida.
    return f"""
        SELECT TOP 1 SUBSTRING(F2_CHVNFE, 7, 14) AS CNPJ FROM {_tbl('SF2')}
         WHERE F2_FILIAL = :fil AND D_E_L_E_T_ = ' ' AND LEN(RTRIM(F2_CHVNFE)) = 44
         ORDER BY F2_EMISSAO DESC
    """


# 3) Vendas: NF normal, valor das mercadorias dos itens com TES que gera duplicata
def _sql_vendas() -> str:
    return f"""
        SELECT F2.F2_DOC, F2.F2_SERIE, F2.F2_CLIENTE, F2.F2_LOJA, F2.F2_EMISSAO, F2.F2_EST,
               F2.F2_TRANSP, F2.F2_TPFRETE,
               MAX(COALESCE(A1.A1_NOME, ' ')) AS NOMEC, MAX(COALESCE(A4.A4_NOME, ' ')) AS NOMET,
               SUM(TRY_CONVERT(float, D2.D2_TOTAL)) AS VMERC
          FROM {_tbl('SF2')} F2
          JOIN {_tbl('SD2')} D2
            ON D2.D2_FILIAL = F2.F2_FILIAL AND D2.D2_DOC = F2.F2_DOC AND D2.D2_SERIE = F2.F2_SERIE
           AND D2.D2_CLIENTE = F2.F2_CLIENTE AND D2.D2_LOJA = F2.F2_LOJA AND D2.D_E_L_E_T_ = ' '
          JOIN {_tbl('SF4')} F4
            ON :fil LIKE RTRIM(F4.F4_FILIAL) + '%' AND F4.F4_CODIGO = D2.D2_TES
           AND F4.F4_DUPLIC = 'S' AND F4.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SA1')} A1
            ON :fil LIKE RTRIM(A1.A1_FILIAL) + '%' AND A1.A1_COD = F2.F2_CLIENTE
           AND A1.A1_LOJA = F2.F2_LOJA AND A1.D_E_L_E_T_ = ' '
          LEFT JOIN {_tbl('SA4')} A4
            ON :fil LIKE RTRIM(A4.A4_FILIAL) + '%' AND A4.A4_COD = F2.F2_TRANSP AND A4.D_E_L_E_T_ = ' '
         WHERE F2.F2_FILIAL = :fil AND F2.D_E_L_E_T_ = ' '
           AND F2.F2_TIPO = 'N'
           AND F2.F2_EMISSAO BETWEEN :ini AND :fim
         GROUP BY F2.F2_DOC, F2.F2_SERIE, F2.F2_CLIENTE, F2.F2_LOJA, F2.F2_EMISSAO, F2.F2_EST,
                  F2.F2_TRANSP, F2.F2_TPFRETE
    """


# 4) Pendencias: CT-e ligado a NF de venda do periodo e fora do frete Outbound
def _sql_pendencias() -> str:
    return f"""
        SELECT X.XCN_CHVCTE AS CHVCTE, X.XCN_NUMCTE AS NUMCTE, X.XCN_SERCTE AS SERCTE,
               F2.F2_DOC, F2.F2_SERIE, F2.F2_CLIENTE, F2.F2_LOJA, F2.F2_EMISSAO, F2.F2_EST,
               COALESCE(A1.A1_NOME, ' ') AS NOMEC,
               CASE WHEN EXISTS ( SELECT 1 FROM {_tbl('SF1')} F1
                                   WHERE F1.F1_FILIAL = :fil AND F1.F1_CHVNFE = X.XCN_CHVCTE
                                     AND F1.D_E_L_E_T_ = ' ' ) THEN 'S' ELSE 'N' END AS LANCADO
          FROM CONDORCTEXNFS X
          JOIN {_tbl('SF2')} F2
            ON F2.F2_FILIAL = :fil AND F2.F2_CHVNFE = X.XCN_CHVNFS
           AND F2.D_E_L_E_T_ = ' ' AND F2.F2_TIPO = 'N'
           AND F2.F2_EMISSAO BETWEEN :ini AND :fim
          LEFT JOIN {_tbl('SA1')} A1
            ON :fil LIKE RTRIM(A1.A1_FILIAL) + '%' AND A1.A1_COD = F2.F2_CLIENTE
           AND A1.A1_LOJA = F2.F2_LOJA AND A1.D_E_L_E_T_ = ' '
         WHERE X.D_E_L_E_T_ = ' '
           AND NOT EXISTS ( SELECT 1 FROM {_tbl('SF1')} F1B
                 JOIN {_tbl('SD1')} D1
                   ON D1.D1_FILIAL = F1B.F1_FILIAL AND D1.D1_DOC = F1B.F1_DOC AND D1.D1_SERIE = F1B.F1_SERIE
                  AND D1.D1_FORNECE = F1B.F1_FORNECE AND D1.D1_LOJA = F1B.F1_LOJA AND D1.D_E_L_E_T_ = ' '
                WHERE F1B.F1_FILIAL = :fil AND F1B.F1_CHVNFE = X.XCN_CHVCTE AND F1B.D_E_L_E_T_ = ' '
                  AND (D1.D1_CC = '{FRETE_CC}' OR D1.D1_COD = '{FRETE_PROD}'
                       OR EXISTS ( SELECT 1 FROM {_tbl('SDE')} DE
                            WHERE DE.DE_FILIAL = D1.D1_FILIAL AND DE.DE_DOC = D1.D1_DOC
                              AND DE.DE_SERIE = D1.D1_SERIE AND DE.DE_FORNECE = D1.D1_FORNECE
                              AND DE.DE_LOJA = D1.D1_LOJA AND DE.DE_ITEMNF = D1.D1_ITEM
                              AND DE.DE_CC = '{FRETE_CC}' AND DE.D_E_L_E_T_ = ' ' )) )
    """


def _tag(xml: str, tag: str) -> str:
    ini = xml.find(f"<{tag}>")
    if ini < 0:
        return ""
    ini += len(tag) + 2
    fim = xml.find(f"</{tag}>", ini)
    return xml[ini:fim].strip() if fim >= 0 else ""


def _lig(nf_row, obs: str = "") -> dict:
    return {
        "nf": f"{_s(nf_row.F2_SERIE)}-{_s(nf_row.F2_DOC)}",
        "emissao": _s(nf_row.F2_EMISSAO),
        "cliente": f"{_s(nf_row.F2_CLIENTE)}/{_s(nf_row.F2_LOJA)}" + (f" - {_limpa(nf_row.NOMEC)}" if _limpa(nf_row.NOMEC) else ""),
        "uf": _s(nf_row.F2_EST),
        "merc": _f(nf_row.F2_VALMERC),
        "obs": obs,
    }


def _armazem_geral(params: dict, sem: list[str], ligs: dict, erros: list[str]) -> None:
    """CT-e sem NF de venda ligada cuja NF citada e de outro CNPJ (armazem
    geral): procura uma UNICA NF de venda do mesmo destinatario, com valor
    igual ao da carga e emitida ate 30 dias antes do CT-e (ZSVFOArmGer)."""
    try:
        cnpj_df = _query(_sql_cnpj_empresa(), params)
        cnpj_emp = _s(cnpj_df.iloc[0, 0]) if not cnpj_df.empty else ""
        xml = _query_lista(_SQL_XML, {}, "chaves", sem)
    except Exception as exc:  # noqa: BLE001
        erros.append(f"Etapa XML DO CT-E (ARMAZEM GERAL): {exc}")
        return
    for r in xml.itertuples(index=False):
        chvnf = _s(r.CHVNF)
        cnpj = _tag(_s(r.DESTBLK), "CNPJ")
        carga = _s(r.VCARGA).split("<")[0]
        emi = _s(r.DHEMI).replace("-", "")
        try:
            v_carga = float(carga)
        except ValueError:
            v_carga = 0.0
        if not (len(chvnf) == 44 and chvnf[6:20] != cnpj_emp and len(cnpj) == 14
                and v_carga > 0 and len(emi) == 8):
            continue
        de = (dt.datetime.strptime(emi, "%Y%m%d") - dt.timedelta(days=30)).strftime("%Y%m%d")
        try:
            nfs = _query(_sql_nf_por_destinatario(),
                         {**params, "cnpj": cnpj, "de": de, "ate": emi, "carga": v_carga})
        except Exception as exc:  # noqa: BLE001
            erros.append(f"Etapa NF DE VENDA POR DESTINATARIO E VALOR: {exc}")
            return
        if len(nfs) == 1:  # so vincula quando a NF e unica
            ligs[_s(r.CHAVE)] = [_lig(next(nfs.itertuples(index=False)),
                                      "VINCULADO PELO DESTINATARIO E VALOR (ARMAZEM GERAL)")]


def _fetch_protheus(inicio: dt.date, fim: dt.date) -> dict:
    ini, fi = inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d")
    params = {"fil": filial(), "ini": ini, "fim": fi}
    erros: list[str] = []
    no_per = lambda d: bool(d) and ini <= d <= fi  # noqa: E731

    # ---- 1) Documentos de frete ----
    fretes_rows: list[dict] = []
    nfs_com_frete: set[str] = set()
    try:
        docs = _query(_sql_docs(), {**params,
                                    "ini_bus": (inicio - dt.timedelta(days=FOLGA_DIAS)).strftime("%Y%m%d"),
                                    "fim_bus": (fim + dt.timedelta(days=FOLGA_DIAS)).strftime("%Y%m%d")})
    except Exception as exc:  # noqa: BLE001
        docs = pd.DataFrame()
        erros.append(f"Etapa FRETE OUTBOUND (SD1): {exc}")

    if not docs.empty:
        docs["ESPECIE"] = docs["ESPECIE"].map(_s)
        docs["CHAVE"] = docs["CHAVE"].map(_s)
        chaves = sorted({c for e, c in zip(docs["ESPECIE"], docs["CHAVE"])
                         if e == "CTE" and len(c) == 44 and c.isdigit()})

        # ---- 2) Ligacao CT-e x NF de venda (Central XML) ----
        ligs: dict[str, list[dict]] = {}
        if chaves:
            try:
                lg = _query_lista(_sql_ligacao(), params, "chaves", chaves)
                for r in lg.itertuples(index=False):
                    lista = ligs.setdefault(_s(r.CHVCTE), [])
                    item = _lig(r)
                    if all(x["nf"] != item["nf"] for x in lista):
                        lista.append(item)
            except Exception as exc:  # noqa: BLE001
                erros.append(f"Etapa LIGACAO CT-E X NF (CENTRAL XML): {exc}")
            sem = [c for c in chaves if c not in ligs]
            if sem:
                _armazem_geral(params, sem, ligs, erros)

        # ---- 3) Linhas de frete (cada documento conta uma vez) ----
        for d in docs.itertuples(index=False):
            valor = round(_f(d.VALOR), 2)
            if valor == 0:
                continue
            base = {
                "documento": f"{d.ESPECIE} {_s(d.D1_SERIE)}-{_s(d.D1_DOC)}".strip(),
                "transportadora": f"{_s(d.D1_FORNECE)} - {_limpa(d.NOMEF)}" if _limpa(d.NOMEF) else _s(d.D1_FORNECE),
                "contabilizado": _s(d.DTLANC) != "",
            }
            alerta_base = "" if base["contabilizado"] else "NAO CONTABILIZADO"
            lig = ligs.get(d.CHAVE, []) if d.CHAVE else []
            if lig:
                tot = sum(x["merc"] for x in lig)
                soma = 0.0
                for j, x in enumerate(lig):
                    if j == len(lig) - 1:
                        parte = round(valor - soma, 2)
                    elif tot > 0:
                        parte = round(valor * x["merc"] / tot, 2)
                    else:
                        parte = round(valor / len(lig), 2)
                    soma += parte
                    if not no_per(x["emissao"]):
                        continue
                    alertas = [a for a in (alerta_base,
                                           f"CT-E RATEADO ENTRE {len(lig)} NF" if len(lig) > 1 else "",
                                           x["obs"]) if a]
                    fretes_rows.append({**base, "data": x["emissao"], "mes_ref": x["emissao"],
                                        "ligacao": LIGACAO["VINCULADO"], "nf_venda": x["nf"],
                                        "cliente": x["cliente"], "uf": x["uf"], "valor": parte,
                                        "alerta": " | ".join(alertas)})
                    nfs_com_frete.add(x["nf"])
            else:
                emi = _s(d.EMISSAO)
                if not no_per(emi):
                    continue
                cte = d.ESPECIE == "CTE"
                alertas = [a for a in (alerta_base, "CT-E SEM NF DE VENDA VINCULADA" if cte else "") if a]
                fretes_rows.append({**base, "data": emi, "mes_ref": emi,
                                    "ligacao": LIGACAO["CTE SEM VINCULO" if cte else "AUTONOMO"],
                                    "nf_venda": "", "cliente": "", "uf": "", "valor": valor,
                                    "alerta": " | ".join(alertas)})

    fretes = pd.DataFrame(fretes_rows, columns=COLS_FRETES)
    for c in ("data", "mes_ref"):
        fretes[c] = pd.to_datetime(fretes[c], format="%Y%m%d", errors="coerce")

    # ---- 4) Vendas ----
    vendas_rows: list[dict] = []
    try:
        for r in _query(_sql_vendas(), params).itertuples(index=False):
            tp = _s(r.F2_TPFRETE)
            vendas_rows.append({
                "nf": f"{_s(r.F2_SERIE)}-{_s(r.F2_DOC)}",
                "emissao": _s(r.F2_EMISSAO),
                "cliente": f"{_s(r.F2_CLIENTE)}/{_s(r.F2_LOJA)} - {_limpa(r.NOMEC)}",
                "uf": _s(r.F2_EST),
                "valor_merc": round(_f(r.VMERC), 2),
                "tipo_frete": {"C": "CIF", "F": "FOB", "T": "TERCEIROS", "R": "PROPRIO", "D": "PROPRIO"}.get(tp, "SEM FRETE"),
                "transp_nf": f"{_s(r.F2_TRANSP)} - {_limpa(r.NOMET)}" if _s(r.F2_TRANSP) else "",
            })
    except Exception as exc:  # noqa: BLE001
        erros.append(f"Etapa VENDAS (SF2/SD2): {exc}")
    vendas = pd.DataFrame(vendas_rows, columns=["nf", "emissao", "cliente", "uf", "valor_merc",
                                                "tipo_frete", "transp_nf"])
    vendas["emissao"] = pd.to_datetime(vendas["emissao"], format="%Y%m%d", errors="coerce")

    # ---- 5) Pendencias ----
    # NF CIF sem frete Outbound vinculado (exceto entrega propria, transportadora BIOCAZ)
    cif = vendas[(vendas["tipo_frete"] == "CIF") & (~vendas["nf"].isin(nfs_com_frete))
                 & (~vendas["transp_nf"].str.upper().str.contains("BIOCAZ", na=False))]
    pend_rows = [{"pendencia": "NF CIF SEM FRETE OUTBOUND", "nf": r.nf, "emissao": r.emissao,
                  "cliente": r.cliente, "uf": r.uf, "valor_merc": r.valor_merc, "cte_transp": r.transp_nf}
                 for r in cif.itertuples(index=False)]
    merc = dict(zip(vendas["nf"], vendas["valor_merc"]))
    try:
        for r in _query(_sql_pendencias(), params).itertuples(index=False):
            nf = f"{_s(r.F2_SERIE)}-{_s(r.F2_DOC)}"
            pend_rows.append({
                "pendencia": "CT-E LANCADO FORA DO CC OUTBOUND" if _s(r.LANCADO) == "S"
                else "CT-E NAO LANCADO NO PROTHEUS",
                "nf": nf, "emissao": pd.to_datetime(_s(r.F2_EMISSAO), format="%Y%m%d", errors="coerce"),
                "cliente": f"{_s(r.F2_CLIENTE)}/{_s(r.F2_LOJA)} - {_limpa(r.NOMEC)}",
                "uf": _s(r.F2_EST), "valor_merc": merc.get(nf, 0.0),
                "cte_transp": f"CT-e {_s(r.SERCTE)}-{_s(r.NUMCTE)} · {_s(r.CHVCTE)}",
            })
    except Exception as exc:  # noqa: BLE001
        erros.append(f"Etapa PENDENCIAS (CENTRAL XML): {exc}")
    pend = pd.DataFrame(pend_rows, columns=COLS_PEND)

    return {"vendas": vendas, "fretes": fretes, "pendencias": pend, "erros": erros}


def fetch(inicio: dt.date, fim: dt.date) -> dict:
    """Ponto de entrada do app: vendas, fretes, pendencias e erros por etapa."""
    if is_demo_mode():
        import mock_data

        return mock_data.fetch(inicio, fim)
    return _fetch_protheus(inicio, fim)
