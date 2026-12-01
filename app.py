"""
app.py
------
Dashboard "Frete Outbound - % sobre Vendas" (Protheus) em Streamlit,
com graficos interativos (clique numa barra = filtro). Baseado no relatorio
Smart View de mesmo nome. Identidade visual Biocaz.

Rode com:  streamlit run app.py   (ou run_dashboard.bat no Windows)
"""

from __future__ import annotations

import base64
import datetime as dt
import io
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import login

pd.set_option("styler.render.max_elements", 5_000_000)

# ---------------------------------------------------------------------------
# Identidade visual Biocaz
# ---------------------------------------------------------------------------
BIOCAZ = {"teal": "#43AA8A", "navy": "#0C1B7D", "navy_claro": "#3A4FC9", "preto": "#000000"}
COR_LIGACAO = {  # ordem fixa: a cor segue o tipo de documento, nunca a posicao
    "Vinculado": BIOCAZ["navy"],
    "Sem vínculo": BIOCAZ["teal"],
    "Autônomo": "#8A93A8",
}
INK_PRIMARIO, INK_SECUNDARIO, INK_MUTED = BIOCAZ["navy"], "#4B5160", "#8A93A8"
GRID, SURFACE, PAGE = "#E3E7EF", "#FFFFFF", "#F5F7FA"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "logo.png")
VERSAO_DADOS = "1.0.3"  # muda quando a regra do db.py muda -> invalida o cache
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

PLOTLY_LAYOUT = dict(
    paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
    font=dict(family="system-ui, -apple-system, 'Segoe UI', sans-serif", color=INK_SECUNDARIO, size=13),
    margin=dict(l=10, r=10, t=30, b=10),
    hoverlabel=dict(bgcolor=SURFACE, font_color=INK_PRIMARIO, bordercolor=GRID),
    separators=",.", barcornerradius=4, bargap=0.25,
    clickmode="event+select",
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text=""),
)


# ---------------------------------------------------------------------------
# Formatacao
# ---------------------------------------------------------------------------
def moeda(v) -> str:
    if v is None or pd.isna(v):
        return "-"
    return f"R$ {v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def moeda_curta(v) -> str:
    if v is None or pd.isna(v):
        return "-"
    if abs(v) >= 1_000_000:
        return f"R$ {v / 1_000_000:,.1f} mi".replace(".", ",")
    if abs(v) >= 1_000:
        return f"R$ {v / 1_000:,.0f} mil".replace(",", ".")
    return moeda(v)


def numero(v) -> str:
    return "-" if v is None or pd.isna(v) else f"{v:,.0f}".replace(",", ".")


def pct(v, casas: int = 2) -> str:
    return "-" if v is None or pd.isna(v) else f"{v:.{casas}f}%".replace(".", ",")


def div(a, b):
    return a / b * 100 if b else 0.0


def logo_base64() -> str:
    if not os.path.exists(LOGO_PATH):
        return ""
    with open(LOGO_PATH, "rb") as f:
        return base64.b64encode(f.read()).decode()


def para_excel(df: pd.DataFrame, aba: str) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name=aba[:31])
        ws = xw.sheets[aba[:31]]
        for col in ws.columns:
            larg = max(len(str(c.value or "")) for c in col[:200])
            ws.column_dimensions[col[0].column_letter].width = min(max(10, larg + 2), 60)
    return buf.getvalue()


def tabela(df: pd.DataFrame, nome: str, moedas=(), pcts=(), datas=(), **kw) -> None:
    """Tabela no padrao brasileiro + botao Excel (o Excel leva os numeros crus)."""
    fmt = {c: moeda for c in moedas}
    fmt.update({c: pct for c in pcts})
    fmt.update({c: (lambda x: "" if pd.isna(x) else f"{x:%d/%m/%Y}") for c in datas})
    st.dataframe(df.style.format(fmt), hide_index=True, width="stretch", **kw)
    x = df.copy()
    for c in datas:
        x[c] = pd.to_datetime(x[c]).dt.strftime("%d/%m/%Y")
    st.download_button("⬇️ Baixar em Excel", data=para_excel(x, nome), key=f"xl_{nome}",
                       file_name=f"{nome}_{date_start:%Y%m%d}_{date_end:%Y%m%d}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------------------
# Clique no grafico = filtro (mesmo mecanismo do dashboard de Pedidos)
# ---------------------------------------------------------------------------
_pend = st.session_state.pop("_pendente_filtro", None)
if _pend:
    _chave, _valor = _pend
    _atual = st.session_state.get(_chave, [])
    st.session_state[_chave] = [v for v in _atual if v != _valor] if _valor in _atual else _atual + [_valor]


def grafico(fig: go.Figure, chave: str, chave_filtro: str | None = None, eixo: str = "y") -> None:
    if not chave_filtro:
        st.plotly_chart(fig, width="stretch", key=chave)
        return
    ev = st.plotly_chart(fig, width="stretch", key=chave,
                         on_select="rerun", selection_mode="points")
    pontos = ((ev or {}).get("selection") or {}).get("points") or []
    valor = pontos[0].get(eixo) if pontos else None
    marcador = f"_ult_{chave}"
    if valor == st.session_state.get(marcador):
        return
    st.session_state[marcador] = valor
    if valor:
        st.session_state["_pendente_filtro"] = (chave_filtro, valor)
        st.rerun()


def _estiliza(fig: go.Figure, altura: int) -> go.Figure:
    fig.update_layout(**PLOTLY_LAYOUT, height=altura)
    fig.update_xaxes(showgrid=False, showline=True, linecolor=GRID, tickfont=dict(color=INK_MUTED))
    fig.update_yaxes(showgrid=True, gridcolor=GRID, zeroline=False, tickfont=dict(color=INK_MUTED),
                     automargin=True)
    return fig


def barras_h(nomes, valores, rotulos, hover, altura=None, cor=BIOCAZ["navy"], max_chars=38) -> go.Figure:
    """Ranking horizontal (maior em cima). `nomes` completos ficam no dado
    (clique e hover); o eixo mostra o nome truncado."""
    nomes = list(nomes)
    curtos = [n if len(n) <= max_chars else n[: max_chars - 1].rstrip() + "…" for n in nomes]
    fig = go.Figure(go.Bar(
        x=list(valores), y=nomes, orientation="h", marker_color=cor,
        text=rotulos, textposition="outside", cliponaxis=False,
        textfont=dict(color=INK_SECUNDARIO, size=12),
        customdata=hover, hovertemplate="%{customdata}<extra></extra>",
    ))
    fig = _estiliza(fig, altura or max(160, 36 * len(nomes) + 50))
    fig.update_layout(showlegend=False, hovermode="closest")
    fig.update_yaxes(showgrid=False, tickmode="array", tickvals=nomes, ticktext=curtos,
                     tickfont=dict(color=INK_SECUNDARIO), autorange="reversed")
    fig.update_xaxes(showgrid=True, gridcolor=GRID, showticklabels=False,
                     range=[0, (max(valores) if len(valores) else 1) * 1.35])
    return fig


def rotulo_mes(p: pd.Period) -> str:
    return f"{MESES[p.month - 1]}/{str(p.year)[2:]}"


# ---------------------------------------------------------------------------
# Pagina
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Frete Outbound - Biocaz",
                   page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "🚚", layout="wide")
st.markdown(
    f"""
    <style>
        .stApp {{ background-color: {PAGE}; }}
        .block-container {{ padding-top: 3.2rem; }}
        .biocaz-header {{ display: flex; align-items: center; gap: 20px; background-color: {SURFACE};
            border-radius: 12px; padding: 16px 24px; border: 1px solid rgba(12,27,125,0.08);
            border-bottom: 4px solid {BIOCAZ['teal']}; margin-bottom: 16px; }}
        .biocaz-header img {{ height: 52px; width: auto; }}
        .biocaz-header .sep {{ width: 1px; align-self: stretch; background: rgba(12,27,125,0.12); }}
        .biocaz-header h1 {{ color: {INK_PRIMARIO}; font-size: 1.5rem; font-weight: 700; margin: 0; padding: 0; }}
        .biocaz-header p {{ color: {INK_SECUNDARIO}; margin: 2px 0 0 0; font-size: 0.92rem; }}
        h2, h3 {{ color: {INK_PRIMARIO} !important; }}
        div[data-testid="stMetric"] {{ background-color: {SURFACE}; border: 1px solid rgba(12,27,125,0.08);
            border-left: 4px solid {BIOCAZ['teal']}; border-radius: 10px; padding: 14px 16px 10px 16px; text-align: right; }}
        div[data-testid="stMetricLabel"] {{ color: {INK_SECUNDARIO}; justify-content: flex-end; text-align: right; }}
        div[data-testid="stMetricValue"] {{ color: {INK_PRIMARIO}; font-size: 1.45rem; white-space: normal;
            overflow-wrap: break-word; line-height: 1.25; justify-content: flex-end; text-align: right; }}
        div[data-testid="stMetricDelta"] {{ justify-content: flex-end; }}
        section[data-testid="stSidebar"] {{ background-color: {SURFACE}; border-right: 1px solid rgba(12,27,125,0.08); }}
        button[data-baseweb="tab"] {{ font-weight: 600; }}
        .nota {{ color: {INK_SECUNDARIO}; font-size: 0.85rem; }}
    </style>
    """,
    unsafe_allow_html=True,
)

# ---- Login (mesmo padrao do Dashboard de Compras) ----
login.exigir_login(LOGO_PATH)

# ---- Sidebar: periodo ----
hoje = dt.date.today()
inicio_mes = hoje.replace(day=1)
fim_mes_ant = inicio_mes - dt.timedelta(days=1)
ATALHOS = {
    "Mês atual": (inicio_mes, hoje),
    "Mês anterior": (fim_mes_ant.replace(day=1), fim_mes_ant),
    "Últimos 3 meses": ((pd.Timestamp(inicio_mes) - pd.DateOffset(months=2)).date(), hoje),
    "Últimos 12 meses": ((pd.Timestamp(inicio_mes) - pd.DateOffset(months=11)).date(), hoje),
    "Ano atual": (dt.date(hoje.year, 1, 1), hoje),
    "Personalizado": None,
}
with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width=160)
    st.header("Período")
    atalho = st.selectbox("Emissão", list(ATALHOS), index=2)
    if ATALHOS[atalho] is None:
        per = st.date_input("De / até", value=(fim_mes_ant.replace(day=1), hoje), max_value=hoje,
                            format="DD/MM/YYYY")
        if not (isinstance(per, tuple) and len(per) == 2):
            st.caption("Escolha a data final no calendário.")
            st.stop()
        date_start, date_end = per
    else:
        date_start, date_end = ATALHOS[atalho]
        st.caption(f"{date_start:%d/%m/%Y} a {date_end:%d/%m/%Y}")


@st.cache_data(show_spinner="Carregando fretes e vendas do Protheus...", ttl=300)
def carregar(ini: dt.date, fim: dt.date, versao: str = "") -> dict:
    return db.fetch(ini, fim)


try:
    raw = carregar(date_start, date_end, VERSAO_DADOS)
except Exception as exc:  # noqa: BLE001
    st.error("Não foi possível consultar o Protheus. Confira o .env / Secrets ou use "
             f"DEMO_MODE=True para testar.\n\nDetalhe técnico: {exc}")
    st.stop()

vendas_raw, fretes_raw, pend_raw = raw["vendas"].copy(), raw["fretes"].copy(), raw["pendencias"].copy()
# Garante o tipo certo mesmo com tabela vazia (sem isso o .dt quebra).
for _df, _cols in ((vendas_raw, ["emissao"]), (fretes_raw, ["data", "mes_ref"]), (pend_raw, ["emissao"])):
    for _c in _cols:
        _df[_c] = pd.to_datetime(_df[_c], errors="coerce") if _c in _df else pd.Series(dtype="datetime64[ns]")
for _df, _c in ((vendas_raw, "valor_merc"), (fretes_raw, "valor"), (pend_raw, "valor_merc")):
    _df[_c] = pd.to_numeric(_df[_c], errors="coerce").fillna(0.0) if _c in _df else 0.0
fretes_raw["contabilizado"] = fretes_raw["contabilizado"].fillna(False).astype(bool) if "contabilizado" in fretes_raw else False


def opcoes(*series) -> list[str]:
    partes = [s.dropna().astype(str) for s in series if s is not None and len(s)]
    if not partes:
        return []
    s = pd.concat(partes)
    return sorted(s[s.str.strip() != ""].unique().tolist())


opt_transp = opcoes(fretes_raw.get("transportadora"))
opt_uf = opcoes(vendas_raw.get("uf"), fretes_raw.get("uf"))
opt_cli = opcoes(vendas_raw.get("cliente"), fretes_raw.get("cliente"))
for _k, _o in (("f_transp", opt_transp), ("f_uf", opt_uf), ("f_cli", opt_cli)):
    st.session_state[_k] = [v for v in st.session_state.get(_k, []) if v in _o]

with st.sidebar:
    st.divider()
    st.header("Filtros")
    st.caption("Dica: clique numa barra dos gráficos para filtrar; clique de novo para tirar.")
    f_transp = st.multiselect("Transportadora", opt_transp, placeholder="Todas", key="f_transp")
    f_uf = st.multiselect("UF do cliente", opt_uf, placeholder="Todas", key="f_uf")
    f_cli = st.multiselect("Cliente", opt_cli, placeholder="Todos", key="f_cli")
    st.divider()
    st.button("🔄 Atualizar dados", width="stretch", on_click=st.cache_data.clear)
    st.divider()
    if db.is_demo_mode():
        st.warning("Modo DEMO ativo — dados fictícios.")
    else:
        st.success("Conectado ao Protheus")
    with st.expander("Detalhes da conexão"):
        for k, v in db.connection_summary().items():
            st.caption(f"**{k}:** {v}")
    st.divider()
    login.botao_sair()

# ---- Filtros (mesma semantica do Smart View) ----
# Transportadora: filtra os documentos de frete (as vendas continuam todas).
# UF / cliente: filtram vendas, frete vinculado e pendencias; CT-e sem
# vinculo e autonomo nao tem cliente/UF, entao saem quando ha esse filtro.
vendas, fretes, pend = vendas_raw.copy(), fretes_raw.copy(), pend_raw.copy()
if f_transp:
    fretes = fretes[fretes["transportadora"].isin(f_transp)]
if f_uf:
    vendas, fretes, pend = (vendas[vendas["uf"].isin(f_uf)], fretes[fretes["uf"].isin(f_uf)],
                            pend[pend["uf"].isin(f_uf)])
if f_cli:
    vendas, fretes, pend = (vendas[vendas["cliente"].isin(f_cli)], fretes[fretes["cliente"].isin(f_cli)],
                            pend[pend["cliente"].isin(f_cli)])

# ---- Cabecalho ----
logo64 = logo_base64()
logo_html = f'<img src="data:image/png;base64,{logo64}" alt="Biocaz"/><div class="sep"></div>' if logo64 else ""
unidade = db.filial_nome() or (f"Filial {db.filial()}" if not db.is_demo_mode() else "Demonstração")
filtros_txt = " · ".join(
    f"{n}: {', '.join(v)}" for n, v in (("Transportadora", f_transp), ("UF", f_uf), ("Cliente", f_cli)) if v
)
st.markdown(
    f"""<div class="biocaz-header">{logo_html}<div>
        <h1>Frete Outbound — % sobre Vendas</h1>
        <p>Período: {date_start:%d/%m/%Y} a {date_end:%d/%m/%Y} · {unidade}{' · ' + filtros_txt if filtros_txt else ''}</p>
    </div></div>""",
    unsafe_allow_html=True,
)
for e in raw.get("erros", []):
    st.warning(f"⚠️ {e}")

if vendas_raw.empty and fretes_raw.empty:
    st.info("Nenhuma NF de venda ou documento de frete no período selecionado.")
    st.stop()

# ---- Indicadores ----
frete_total = fretes["valor"].sum()
vinc = fretes[fretes["ligacao"] == "Vinculado"]
frete_vinc = vinc["valor"].sum()
sem_vinc = fretes.loc[fretes["ligacao"] == "Sem vínculo", "valor"].sum()
autonomo = fretes.loc[fretes["ligacao"] == "Autônomo", "valor"].sum()
venda_total = vendas["valor_merc"].sum()
n_docs = fretes["documento"].nunique()
n_nfs = vendas["nf"].nunique()
pend_cif = pend[pend["pendencia"].str.startswith("NF CIF")]
pend_cte = pend[~pend["pendencia"].str.startswith("NF CIF")]
nao_contab = fretes.loc[~fretes["contabilizado"].astype(bool), "valor"].sum()

aba_geral, aba_transp, aba_uf, aba_docs, aba_pend = st.tabs(
    ["📊 Visão Geral", "🚚 Transportadoras", "🗺️ UF & Clientes", "📄 Documentos de frete", "⚠️ Pendências"]
)

# ===========================================================================
# Visao Geral
# ===========================================================================
with aba_geral:
    c = st.columns(3) + st.columns(3)
    c[0].metric("Frete Outbound", moeda(frete_total),
                help=f"{numero(n_docs)} documento(s) de frete. CT-e vinculado + CT-e sem vínculo + autônomo (NFPS).")
    c[1].metric("Vendas (mercadorias)", moeda(venda_total),
                help=f"{numero(n_nfs)} NF de venda. Valor das mercadorias das NF de saída normais com TES "
                     "que gera duplicata (sem remessas, bonificações e devoluções).")
    c[2].metric("% frete s/ vendas", pct(div(frete_total, venda_total)),
                help=f"Frete Outbound ÷ vendas. Só o frete vinculado: {pct(div(frete_vinc, venda_total))}.")
    c[3].metric("Frete vinculado a NF", moeda(frete_vinc),
                help=f"Sem vínculo: {moeda(sem_vinc)} · autônomo: {moeda(autonomo)}.")
    c[4].metric("NF CIF sem frete", numero(len(pend_cif)),
                help=f"{moeda(pend_cif['valor_merc'].sum())} em mercadorias (fora entrega própria).")
    c[5].metric("CT-e pendentes", numero(len(pend_cte)),
                help="CT-e ligado a NF de venda do período não lançado no Protheus ou lançado fora do CC Outbound.")
    st.markdown(
        f'<span class="nota">{numero(n_docs)} documento(s) de frete · {numero(n_nfs)} NF de venda · '
        f'só vinculado: {pct(div(frete_vinc, venda_total))} · sem vínculo: {moeda(sem_vinc)} · '
        f'autônomo: {moeda(autonomo)} · não contabilizado: {moeda(nao_contab)}</span>',
        unsafe_allow_html=True,
    )

    st.divider()
    # Mensal: frete vinculado entra no mes da NF de venda; sem vinculo e
    # autonomo no mes de emissao do documento (coluna mes_ref).
    fm = fretes.assign(mes=fretes["mes_ref"].dt.to_period("M"))
    vm = vendas.assign(mes=vendas["emissao"].dt.to_period("M"))
    meses = sorted(set(fm["mes"]).union(vm["mes"]))
    tab_mes = pd.DataFrame({"mes": meses})
    tab_mes = tab_mes.merge(vm.groupby("mes").agg(nfs=("nf", "nunique"), vendas=("valor_merc", "sum")).reset_index(),
                            on="mes", how="left")
    piv = fm.pivot_table(index="mes", columns="ligacao", values="valor", aggfunc="sum").reset_index()
    tab_mes = tab_mes.merge(piv, on="mes", how="left").fillna(0)
    for lig in COR_LIGACAO:
        if lig not in tab_mes:
            tab_mes[lig] = 0.0
    tab_mes["frete"] = tab_mes[list(COR_LIGACAO)].sum(axis=1)
    tab_mes["pct"] = [div(f, v) for f, v in zip(tab_mes["frete"], tab_mes["vendas"])]
    tab_mes["pct_vinc"] = [div(f, v) for f, v in zip(tab_mes["Vinculado"], tab_mes["vendas"])]
    rot = [rotulo_mes(m) for m in tab_mes["mes"]]

    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Frete Outbound por mês")
        fig = go.Figure()
        for lig, cor in COR_LIGACAO.items():
            if tab_mes[lig].sum() == 0:
                continue
            fig.add_bar(x=rot, y=tab_mes[lig], name=lig, marker=dict(color=cor, line=dict(color=SURFACE, width=2)),
                        customdata=[moeda(v) for v in tab_mes[lig]],
                        hovertemplate=f"<b>%{{x}}</b> · {lig}<br>%{{customdata}}<extra></extra>")
        fig = _estiliza(fig, 360)
        fig.update_layout(barmode="stack", hovermode="closest")
        fig.update_yaxes(tickprefix="R$ ", tickformat=",.0f")
        fig.update_xaxes(type="category")
        grafico(fig, "g_mes_frete")
    with g2:
        st.subheader("% frete sobre vendas por mês")
        fig = go.Figure()
        fig.add_scatter(x=rot, y=tab_mes["pct"], name="Frete total", mode="lines+markers",
                        line=dict(color=BIOCAZ["navy"], width=2), marker=dict(size=8),
                        customdata=[[moeda(f), moeda(v)] for f, v in zip(tab_mes["frete"], tab_mes["vendas"])],
                        hovertemplate="<b>%{x}</b> · frete total<br>%{y:.2f}%<br>frete %{customdata[0]} ÷ vendas %{customdata[1]}<extra></extra>")
        fig.add_scatter(x=rot, y=tab_mes["pct_vinc"], name="Só vinculado", mode="lines+markers",
                        line=dict(color=BIOCAZ["teal"], width=2, dash="dot"), marker=dict(size=8),
                        hovertemplate="<b>%{x}</b> · só vinculado<br>%{y:.2f}%<extra></extra>")
        fig = _estiliza(fig, 360)
        fig.update_layout(hovermode="x unified")
        fig.update_yaxes(ticksuffix="%", rangemode="tozero")
        fig.update_xaxes(type="category")
        grafico(fig, "g_mes_pct")

    st.subheader("Frete Outbound por mês")
    t = tab_mes.assign(mes=[f"{m.month:02d}/{m.year}" for m in tab_mes["mes"]]).rename(columns={
        "mes": "Mês", "nfs": "NFs", "vendas": "Vendas (mercadorias)", "Vinculado": "Frete vinculado",
        "Sem vínculo": "CT-e sem vínculo", "Autônomo": "Autônomo (NFPS)", "frete": "Frete total",
        "pct": "% frete s/ vendas", "pct_vinc": "% só vinculado"})
    cols = ["Mês", "NFs", "Vendas (mercadorias)", "Frete vinculado", "CT-e sem vínculo", "Autônomo (NFPS)",
            "Frete total", "% frete s/ vendas", "% só vinculado"]
    t = t[cols]
    tot = {"Mês": "TOTAL", "NFs": t["NFs"].sum(), "Vendas (mercadorias)": t["Vendas (mercadorias)"].sum(),
           "Frete vinculado": t["Frete vinculado"].sum(), "CT-e sem vínculo": t["CT-e sem vínculo"].sum(),
           "Autônomo (NFPS)": t["Autônomo (NFPS)"].sum(), "Frete total": t["Frete total"].sum()}
    tot["% frete s/ vendas"] = div(tot["Frete total"], tot["Vendas (mercadorias)"])
    tot["% só vinculado"] = div(tot["Frete vinculado"], tot["Vendas (mercadorias)"])
    t = pd.concat([t, pd.DataFrame([tot])], ignore_index=True)
    t["NFs"] = t["NFs"].astype(int)
    tabela(t, "frete_por_mes", moedas=cols[2:7], pcts=cols[7:])
    st.markdown('<span class="nota">Frete vinculado entra no mês da NF de venda; CT-e sem vínculo e notas de '
                'autônomo entram no mês de emissão do documento de frete.</span>', unsafe_allow_html=True)

# ===========================================================================
# Transportadoras
# ===========================================================================
with aba_transp:
    st.subheader("Frete Outbound por transportadora")
    st.caption("Clique numa barra para filtrar o dashboard por essa transportadora.")
    if fretes.empty:
        st.info("Nenhum documento de frete no período/filtros.")
    else:
        tp = (fretes.pivot_table(index="transportadora", columns="ligacao", values="valor", aggfunc="sum")
              .reindex(columns=list(COR_LIGACAO)).fillna(0))
        tp["Frete total"] = tp.sum(axis=1)
        tp["Documentos"] = fretes.groupby("transportadora")["documento"].nunique()
        tp["Não contabilizado"] = fretes[~fretes["contabilizado"].astype(bool)].groupby("transportadora")["valor"].sum()
        tp = tp.fillna(0).sort_values("Frete total", ascending=False).reset_index()

        nomes = tp["transportadora"].tolist()
        curtos = [n if len(n) <= 38 else n[:37] + "…" for n in nomes]
        fig = go.Figure()
        for lig, cor in COR_LIGACAO.items():
            if tp[lig].sum() == 0:
                continue
            fig.add_bar(y=nomes, x=tp[lig], name=lig, orientation="h",
                        marker=dict(color=cor, line=dict(color=SURFACE, width=2)),
                        customdata=[moeda(v) for v in tp[lig]],
                        hovertemplate=f"<b>%{{y}}</b> · {lig}<br>%{{customdata}}<extra></extra>")
        fig.add_scatter(y=nomes, x=tp["Frete total"], mode="text", showlegend=False, hoverinfo="skip",
                        text=[f"  {moeda_curta(v)}" for v in tp["Frete total"]], textposition="middle right",
                        textfont=dict(color=INK_SECUNDARIO, size=12), cliponaxis=False)
        fig = _estiliza(fig, max(200, 44 * len(nomes) + 80))
        fig.update_layout(barmode="stack", hovermode="closest")
        fig.update_yaxes(showgrid=False, tickmode="array", tickvals=nomes, ticktext=curtos,
                         tickfont=dict(color=INK_SECUNDARIO), autorange="reversed")
        fig.update_xaxes(showgrid=True, gridcolor=GRID, showticklabels=False,
                         range=[0, tp["Frete total"].max() * 1.25])
        grafico(fig, "g_transp", "f_transp")

        tt = tp.rename(columns={"transportadora": "Transportadora (emitente do frete)",
                                "Vinculado": "Frete vinculado", "Sem vínculo": "CT-e sem vínculo",
                                "Autônomo": "Autônomo (NFPS)"})
        cols = ["Transportadora (emitente do frete)", "Documentos", "Frete vinculado", "CT-e sem vínculo",
                "Autônomo (NFPS)", "Frete total", "Não contabilizado"]
        tt = tt[cols]
        tot = {c: tt[c].sum() for c in cols[1:]}
        tot[cols[0]] = "TOTAL"
        tt = pd.concat([tt, pd.DataFrame([tot])], ignore_index=True)
        tt["Documentos"] = tt["Documentos"].astype(int)
        tabela(tt, "frete_por_transportadora", moedas=cols[2:])

# ===========================================================================
# UF & Clientes (so frete ligado a NF de venda)
# ===========================================================================
with aba_uf:
    st.caption("Só o frete vinculado à NF de venda tem UF e cliente. Clique numa barra para filtrar.")
    fv_uf = vinc.groupby("uf").agg(frete=("valor", "sum"), nf_com_frete=("nf_venda", "nunique"))
    vu = vendas.groupby("uf").agg(nfs=("nf", "nunique"), vendas=("valor_merc", "sum")).join(fv_uf, how="outer").fillna(0)
    vu["pct"] = [div(f, v) for f, v in zip(vu["frete"], vu["vendas"])]
    vu = vu.sort_values("vendas", ascending=False).reset_index()

    u1, u2 = st.columns(2)
    with u1:
        st.subheader("Vendas por UF de destino")
        if not vu.empty:
            grafico(barras_h(vu["uf"], vu["vendas"], [f"{moeda_curta(v)} · {pct(p)} frete" for v, p in zip(vu["vendas"], vu["pct"])],
                             [f"<b>{u}</b><br>Vendas {moeda(v)}<br>Frete vinculado {moeda(f)}<br>{pct(p)} s/ vendas"
                              for u, v, f, p in zip(vu["uf"], vu["vendas"], vu["frete"], vu["pct"])],
                             max_chars=6), "g_uf", "f_uf")
    with u2:
        st.subheader("% frete vinculado s/ vendas por UF")
        if not vu.empty:
            vp = vu.sort_values("pct", ascending=False)
            grafico(barras_h(vp["uf"], vp["pct"], [pct(p) for p in vp["pct"]],
                             [f"<b>{u}</b><br>{pct(p)}<br>{numero(n)} NF com frete" for u, p, n in
                              zip(vp["uf"], vp["pct"], vp["nf_com_frete"])],
                             cor=BIOCAZ["teal"], max_chars=6), "g_uf_pct", "f_uf")

    tu = vu.rename(columns={"uf": "UF de destino", "nfs": "NF de venda", "vendas": "Vendas (mercadorias)",
                            "frete": "Frete vinculado", "pct": "% frete s/ vendas", "nf_com_frete": "NF com frete"})
    cols = ["UF de destino", "NF de venda", "Vendas (mercadorias)", "Frete vinculado", "% frete s/ vendas", "NF com frete"]
    tu = tu[cols]
    tot = {"UF de destino": "TOTAL", "NF de venda": tu["NF de venda"].sum(),
           "Vendas (mercadorias)": tu["Vendas (mercadorias)"].sum(), "Frete vinculado": tu["Frete vinculado"].sum(),
           "NF com frete": tu["NF com frete"].sum()}
    tot["% frete s/ vendas"] = div(tot["Frete vinculado"], tot["Vendas (mercadorias)"])
    tu = pd.concat([tu, pd.DataFrame([tot])], ignore_index=True)
    tu[["NF de venda", "NF com frete"]] = tu[["NF de venda", "NF com frete"]].astype(int)
    tabela(tu, "frete_por_uf", moedas=cols[2:4], pcts=[cols[4]])

    st.divider()
    st.subheader("Frete vinculado por cliente")
    fc = vinc.groupby("cliente")["valor"].sum().rename("frete")
    vc = vendas.groupby(["cliente", "uf"]).agg(nfs=("nf", "nunique"), vendas=("valor_merc", "sum")).reset_index()
    vc = vc.merge(fc, on="cliente", how="left").fillna({"frete": 0})
    vc["pct"] = [div(f, v) for f, v in zip(vc["frete"], vc["vendas"])]
    vc["medio"] = vc["frete"] / vc["nfs"].where(vc["nfs"] > 0)
    top = vc.nlargest(15, "vendas")
    if not top.empty:
        grafico(barras_h(top["cliente"], top["vendas"],
                         [f"{moeda_curta(v)} · {pct(p)}" for v, p in zip(top["vendas"], top["pct"])],
                         [f"<b>{c}</b> ({u})<br>Vendas {moeda(v)} em {n} NF<br>Frete vinculado {moeda(f)} · {pct(p)}"
                          for c, u, v, n, f, p in zip(top["cliente"], top["uf"], top["vendas"], top["nfs"], top["frete"], top["pct"])],
                         max_chars=44), "g_cli", "f_cli")
        st.markdown('<span class="nota">Top 15 clientes por vendas; o rótulo mostra o % de frete vinculado.</span>',
                    unsafe_allow_html=True)
    tc = vc.sort_values("cliente").rename(columns={
        "cliente": "Cliente", "uf": "UF", "nfs": "NFs", "vendas": "Vendas (mercadorias)",
        "frete": "Frete vinculado", "pct": "% frete s/ vendas", "medio": "Frete médio por NF"})
    tabela(tc[["Cliente", "UF", "NFs", "Vendas (mercadorias)", "Frete vinculado", "% frete s/ vendas", "Frete médio por NF"]],
           "frete_por_cliente", moedas=["Vendas (mercadorias)", "Frete vinculado", "Frete médio por NF"],
           pcts=["% frete s/ vendas"])

# ===========================================================================
# Documentos de frete
# ===========================================================================
with aba_docs:
    st.subheader("Documentos de frete Outbound")
    mostrar_sem = st.toggle("Mostrar CT-e sem vínculo e autônomo", value=False,
                            help="Igual ao parâmetro 'Mostrar CT-e sem vínculo' do Smart View.")
    d = fretes if mostrar_sem else fretes[fretes["ligacao"] == "Vinculado"]
    if d.empty:
        st.info("Nenhum documento para os filtros atuais.")
    else:
        td = d.sort_values(["data", "documento"]).rename(columns={
            "data": "Data", "documento": "Documento", "transportadora": "Transportadora", "ligacao": "Ligação",
            "nf_venda": "NF de venda", "cliente": "Cliente", "uf": "UF", "valor": "Frete", "alerta": "Alertas"})
        tabela(td[["Data", "Documento", "Transportadora", "Ligação", "NF de venda", "Cliente", "UF", "Frete", "Alertas"]],
               "documentos_frete", moedas=["Frete"], datas=["Data"], height=480)
        st.caption(f"{numero(d['documento'].nunique())} documento(s) · total {moeda(d['valor'].sum())}")

# ===========================================================================
# Pendencias
# ===========================================================================
with aba_pend:
    st.subheader("Pendências")
    p1, p2, p3 = st.columns(3)
    p1.metric("NF CIF sem frete Outbound", numero(len(pend_cif)))
    p2.metric("Mercadorias dessas NF", moeda(pend_cif["valor_merc"].sum()))
    p3.metric("CT-e de venda fora do frete Outbound", numero(len(pend_cte)))
    if pend.empty:
        st.success("✅ Nenhuma pendência no período/filtros.")
    else:
        pu = pend.groupby("uf").size().sort_values(ascending=False)
        st.markdown("**Pendências por UF** (clique para filtrar)")
        grafico(barras_h(pu.index, pu.values, [numero(v) for v in pu.values],
                         [f"<b>{u}</b><br>{n} pendência(s)" for u, n in zip(pu.index, pu.values)],
                         cor=BIOCAZ["navy"], max_chars=6), "g_pend_uf", "f_uf")
        tp_ = pend.sort_values(["pendencia", "emissao"]).rename(columns={
            "pendencia": "Pendência", "nf": "NF de venda", "emissao": "Emissão", "cliente": "Cliente", "uf": "UF",
            "valor_merc": "Valor mercad.", "cte_transp": "Transportadora da NF / chave do CT-e"})
        tabela(tp_[["Pendência", "NF de venda", "Emissão", "Cliente", "UF", "Valor mercad.",
                    "Transportadora da NF / chave do CT-e"]],
               "pendencias_frete", moedas=["Valor mercad."], datas=["Emissão"])
    st.markdown('<span class="nota">NF CIF sem frete Outbound vinculado (exceto entrega própria, transportadora '
                'BIOCAZ); CT-e ligado a NF de venda do período não lançado no Protheus ou lançado fora do CC '
                'Outbound.</span>', unsafe_allow_html=True)
