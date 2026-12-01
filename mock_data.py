"""
mock_data.py
------------
Dados ficticios para DEMO_MODE=True, no MESMO formato que db.py entrega
(ja tratados): vendas, documentos de frete e pendencias.
"""

from __future__ import annotations

import datetime as dt
import random
from functools import lru_cache

import pandas as pd

CLIENTES = [
    ("000006/0001", "AGROTERRA REPRESENTACOES LTDA", "MG"),
    ("000018/0005", "BRUNO MELGACO VAZ", "MT"),
    ("000036/0001", "IMPERIO RURAL LTDA", "MG"),
    ("000053/0001", "OSVANDER RODRIGUES DE SOUZA", "MG"),
    ("000072/0001", "VIRGINIA BARCELOS VELOSO", "MG"),
    ("000089/0001", "CARITON LOPES PIMENTA LTDA", "MG"),
    ("000100/0001", "G J DA SILVA COMERCIO LTDA", "MA"),
    ("000109/0001", "NUTRIFOL COMERCIAL AGRICOLA LTDA", "GO"),
    ("000110/0073", "OURO SAFRA S/A", "MG"),
    ("000114/0001", "PMG COMERCIAL EXPORTADORA LTDA", "MG"),
    ("000115/0001", "PONTO AGRICOLA COMERCIO E REPRESENTACOES", "BA"),
    ("000118/0001", "SOMOS AGRONEGOCIO LTDA", "MT"),
    ("000129/0001", "THOP AGRO COMERCIO PRODUTOS AGROPECUARIOS", "MT"),
    ("000131/0001", "CAMPO FORTE INSUMOS LTDA", "SP"),
    ("000140/0002", "SEMENTES DO SUL LTDA", "PR"),
]
PESO_CLIENTE = [2, 2, 8, 1, 1, 1, 3, 2, 2, 1, 1, 3, 1, 2, 1]
TRANSPORTADORAS = [
    "000764 - TRANSDELLAS LTDA", "000871 - FUSAO LOG LTDA",
    "000005 - RODONAVES TRANSPORTES E ENCOMENDAS LTDA", "000004 - ALEXANDRE EURICO",
]
PCT_FRETE_UF = {"MG": 0.035, "MT": 0.07, "MA": 0.09, "GO": 0.05, "BA": 0.06, "SP": 0.03, "PR": 0.045}


@lru_cache(maxsize=1)
def _base() -> dict:
    rnd = random.Random(7)
    hoje = dt.date.today()
    dia = dt.date(hoje.year - 1, 1, 1)
    vendas, fretes, pend = [], [], []
    nf_seq, cte_seq = 100, 3000
    while dia <= hoje:
        if dia.weekday() < 5 and rnd.random() < 0.7:
            for _ in range(rnd.randint(1, 3)):
                nf_seq += 1
                cod, nome, uf = rnd.choices(CLIENTES, weights=PESO_CLIENTE)[0]
                valor = round(rnd.lognormvariate(9.3, 0.9), 2)
                cif = rnd.random() < 0.55
                propria = cif and rnd.random() < 0.35
                transp = "BIOCAZ (ENTREGA PROPRIA)" if propria else rnd.choice(TRANSPORTADORAS)
                nf = f"001-{nf_seq:09d}"
                vendas.append(dict(nf=nf, emissao=dia, cliente=f"{cod} - {nome}", uf=uf,
                                   valor_merc=valor, tipo_frete="CIF" if cif else "FOB",
                                   transp_nf=transp))
                if cif and not propria:
                    r = rnd.random()
                    if r < 0.45:   # CT-e vinculado a NF de venda
                        cte_seq += 1
                        frete = round(valor * PCT_FRETE_UF[uf] * rnd.uniform(0.6, 1.4), 2)
                        contab = rnd.random() < 0.8
                        fretes.append(dict(
                            data=dia + dt.timedelta(days=rnd.randint(0, 4)), mes_ref=dia,
                            documento=f"CTE 1-{cte_seq:09d}", transportadora=transp,
                            ligacao="Vinculado", nf_venda=nf, cliente=f"{cod} - {nome}", uf=uf,
                            valor=frete, contabilizado=contab,
                            alerta="" if contab else "NAO CONTABILIZADO"))
                    elif r < 0.75:  # CT-e sem vinculo
                        cte_seq += 1
                        d2 = dia + dt.timedelta(days=rnd.randint(0, 6))
                        fretes.append(dict(
                            data=d2, mes_ref=d2, documento=f"CTE 1-{cte_seq:09d}",
                            transportadora=transp, ligacao="Sem vínculo", nf_venda="", cliente="",
                            uf="", valor=round(valor * PCT_FRETE_UF[uf] * rnd.uniform(0.6, 1.4), 2),
                            contabilizado=rnd.random() < 0.6, alerta="SEM VINCULO COM NF DE VENDA"))
                    elif r < 0.85:  # NF CIF sem frete
                        pend.append(dict(pendencia="NF CIF SEM FRETE OUTBOUND", nf=nf, emissao=dia,
                                         cliente=f"{cod} - {nome}", uf=uf, valor_merc=valor,
                                         cte_transp=transp))
                    elif r < 0.90:  # CT-e de venda fora do frete outbound
                        pend.append(dict(pendencia="CT-E NAO LANCADO NO FRETE OUTBOUND", nf=nf,
                                         emissao=dia, cliente=f"{cod} - {nome}", uf=uf,
                                         valor_merc=valor, cte_transp=f"3526{nf_seq:040d}"[:44]))
            if rnd.random() < 0.04:  # frete autonomo (NFPS)
                fretes.append(dict(
                    data=dia, mes_ref=dia, documento=f"NFPS {rnd.randint(1, 999):06d}",
                    transportadora="000910 - JOSE CARLOS (AUTONOMO)", ligacao="Autônomo",
                    nf_venda="", cliente="", uf="", valor=round(rnd.uniform(800, 3500), 2),
                    contabilizado=True, alerta=""))
        dia += dt.timedelta(days=1)
    to_dt = lambda df, cols: df.assign(**{c: pd.to_datetime(df[c]) for c in cols})
    return {
        "vendas": to_dt(pd.DataFrame(vendas), ["emissao"]),
        "fretes": to_dt(pd.DataFrame(fretes), ["data", "mes_ref"]),
        "pendencias": to_dt(pd.DataFrame(pend), ["emissao"]),
    }


def fetch(inicio: dt.date, fim: dt.date) -> dict:
    b = _base()
    ini, fi = pd.Timestamp(inicio), pd.Timestamp(fim)
    v = b["vendas"]
    f = b["fretes"]
    p = b["pendencias"]
    return {
        "vendas": v[(v.emissao >= ini) & (v.emissao <= fi)].reset_index(drop=True),
        "fretes": f[(f.mes_ref >= ini) & (f.mes_ref <= fi)].reset_index(drop=True),
        "pendencias": p[(p.emissao >= ini) & (p.emissao <= fi)].reset_index(drop=True),
        "erros": [],
    }
