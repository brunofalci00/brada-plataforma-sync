"""Anuncios do AprovAI na Meta: investimento, cliques, checkout e compras, por campanha e por anuncio.

Conta de anuncios "BRADA!", a mesma da marca: posts impulsionados e campanhas da Brada tambem rodam la. Leitura
liberada pelo Gui em 14/12 para o mesmo usuario do sistema da Primeira Fila (mesmo token). Entra so o que e do
AprovAI: campanha com "AprovAI" no nome, ou anuncio cujo criativo (link, UTM ou texto) fala do AprovAI.

Compra sai em dois numeros com rotulos diferentes, como o cadastro na aba Primeira Fila: "Compras atribuidas pela
Meta" (evento Purchase, pixel e API de Conversoes, atribuicao do Gerenciador) e "Assinantes vindos da Meta" (assinatura
ativa no app com origem de anuncio da Meta, de sync_aprovai). O custo por assinante usa o segundo, que e o que paga.

Credenciais: META_ADS_READ_TOKEN (o da PF) e META_AD_ACCOUNT_ID_APROVAI no ambiente (CI); local, as duas em
~/.brada-secrets/meta-primeira-fila.env. Sem elas, a aba sai sem estes blocos (nao derruba o sync).
"""

import datetime
import json
import re
import unicodedata

import dashboard_painel as dp
import painel_filtros as fl
import pf_meta_ads as pm

VAR_CONTA = "META_AD_ACCOUNT_ID_APROVAI"
INICIO = datetime.date(2026, 12, 1)  # verba nova da Tamyris (dez/26); as campanhas de 2024-25 ficam fora
CHECKOUT = "initiate_checkout"
COMPRA = "purchase"
CAMPOS_CRIATIVO = "creative{object_story_spec,asset_feed_spec,url_tags}"
# aprovai, aprova ai, AprovAi, aprovai-ai.brada.social, utm aprovai_lp; "aprova ainda" e "aprovados" nao
_APROVAI = re.compile(r"aprov(a\W)?ai(?![a-z])")

BASE = fl.Base("base_aprovai_meta", [("campanha", "Campanha", fl.TODAS), ("anuncio", "Anuncio", fl.TODOS)], [
    ("investimento", "Investimento (centavos)"), ("impressoes", "Impressoes"), ("cliques", "Cliques no link"),
    ("visitas", "Visitas a pagina"), ("checkout", "Checkout iniciado (Meta)"), ("compras", "Compras (Meta)")])
FUNIL = [("Cliques no link", "cliques"), ("Visitas a pagina", "visitas"), ("Checkout iniciado", "checkout"),
         ("Compras (segundo a Meta)", "compras")]
SEM_GASTO = f"Nenhum anuncio do AprovAI gastou desde {INICIO.strftime('%d/%m')} (rascunho ou pausado)"


def _sem_acento(texto):
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()


def e_do_aprovai(campanha, criativo=None):
    """Campanha com AprovAI no nome, ou criativo que fala dele (link para aprovai.brada.social ou
    aprovai-ai.brada.social, utm_campaign=aprovai). "Projetos aprovados" nao entra."""
    texto = _sem_acento(campanha) + " " + _sem_acento(json.dumps(criativo or {}, ensure_ascii=False))
    return bool(_APROVAI.search(texto))


def criativos(token, ad_ids):
    """{ad_id: criativo}, um pedido por anuncio que gastou (sao poucos; o `?ids=` em lote saiu da API na v26).
    Levanta pm.ERROS se a API falhar."""
    return {i: pm.ler_json(pm.url_api(i, token, fields=CAMPOS_CRIATIVO)).get("creative") or {}
            for i in sorted({str(i) for i in ad_ids if i})}


def filtrar(registros, criativos_por_anuncio):
    return [r for r in registros
            if e_do_aprovai(r.get("campaign_name"), criativos_por_anuncio.get(str(r.get("ad_id"))))]


def coletar(hoje):
    """Insights por anuncio e dia desde INICIO, so do AprovAI. [] = nada gastou ainda; None = sem token ou API fora."""
    token, conta = pm._credenciais(VAR_CONTA)
    if not token or not conta:
        print(f"[AVISO] Meta Ads do AprovAI: sem META_ADS_READ_TOKEN/{VAR_CONTA}; aba sai sem os anuncios")
        return None
    try:
        registros = pm.insights(token, conta, INICIO, hoje)
        return filtrar(registros, criativos(token, (r.get("ad_id") for r in registros)))
    except pm.ERROS as e:
        pm.aviso_falha(e)
        return None


def linhas(registros):
    """registros da API (um por anuncio e dia) -> linhas da base."""
    return BASE.agregar((datetime.date.fromisoformat(r["date_start"]), pm.dimensoes(r),
                         dict(pm.numeros(r), checkout=pm.acao(r, CHECKOUT), compras=pm.acao(r, COMPRA)))
                        for r in registros)


def _custo(s):
    return fl.F(f'IF({s["compras"]}=0;"";{pm.brl(s["investimento"])}/{s["compras"]})')


def _cartoes(painel, flt, assinantes_meta):
    inv = {p: pm.brl(flt.soma_p("investimento", p)) for p in "AB"}
    compras = {p: flt.soma_p("compras", p) for p in "AB"}
    painel.linha(
        fl.CartaoVivo("Investimento nos anuncios do AprovAI (Meta)", inv["A"], inv["B"], dp.FMT_BRL),
        fl.CartaoVivo("Cliques no link dos anuncios", flt.soma_p("cliques", "A"), flt.soma_p("cliques", "B")),
        fl.CartaoVivo("Checkout iniciado (Meta)", flt.soma_p("checkout", "A"), flt.soma_p("checkout", "B")),
        fl.CartaoVivo("Compras atribuidas pela Meta", compras["A"], compras["B"]),
        fl.CartaoVivo("Custo por compra (Meta)", f"IFERROR({inv['A']}/{compras['A']};0)",
                      f"IFERROR({inv['B']}/{compras['B']};0)", dp.FMT_BRL))
    total = pm.brl(f"SUM({BASE.coluna('investimento')})")
    painel.linha(
        fl.CartaoVivo(f"Investimento desde {INICIO.strftime('%d/%m')}", total, None, dp.FMT_BRL),
        dp.Cartao("Assinantes vindos da Meta (ativos hoje, app)", assinantes_meta),
        fl.CartaoVivo(f"Custo por assinante vindo da Meta (desde {INICIO.strftime('%d/%m')})",
                      f'IF({assinantes_meta}=0;"";{total}/{assinantes_meta})', None, dp.FMT_BRL))


def _tabela_campanhas(flt, campanhas):
    linhas_tab = []
    for c in campanhas:
        s = {k: flt.soma_p(k, campanha=c) for k in ("investimento", "cliques", "checkout", "compras")}
        linhas_tab.append([c, fl.F(pm.brl(s["investimento"])), fl.F(s["cliques"]), fl.F(s["checkout"]),
                           fl.F(s["compras"]), _custo(s)])
    return dp.Tabela("Anuncios do AprovAI por campanha no periodo A (LP e app separados)",
                     ["Campanha", "Investimento", "Cliques no link", "Checkout iniciado", "Compras (Meta)",
                      "Custo por compra"], linhas_tab or [[SEM_GASTO, "", "", "", "", ""]],
                     formatos=[None, dp.FMT_BRL, dp.FMT_INT, dp.FMT_INT, dp.FMT_INT, dp.FMT_BRL],
                     spans=[3, 2, 2, 2, 1, 2])


def blocos(painel, ctl, linhas_base, assinantes_meta=0):
    """Cartoes A x B, custo por assinante, tabela por campanha e, quando ja houver gasto, funil e tabela por anuncio.
    Sem gasto ainda, os cartoes saem zerados e a tabela diz por que: a aba mostra que a leitura esta ligada."""
    flt = fl.Filtros(ctl, BASE)
    _cartoes(painel, flt, assinantes_meta)
    painel.linha(_tabela_campanhas(flt, BASE.opcoes(linhas_base, "campanha")))
    anuncios = BASE.opcoes(linhas_base, "anuncio")
    if not anuncios:
        return
    tabela = []
    for a in anuncios:
        s = {k: flt.soma_p(k, anuncio=a) for k, _ in BASE.etapas}
        tabela.append([a, fl.F(pm.brl(s["investimento"])), fl.F(s["impressoes"]), fl.F(s["cliques"]),
                       fl.F(f"IFERROR({s['cliques']}/{s['impressoes']};0)"), fl.F(s["checkout"]),
                       fl.F(s["compras"]), _custo(s)])
    painel.linha(fl.FunilVivo("Anuncios do AprovAI: do clique a compra (periodo A)", flt, FUNIL, altura=320,
                              subtitulo="Checkout e compra = o que a Meta atribui ao anuncio, nao a contagem do app"),
                 fl.evolucao("Cliques no link dos anuncios do AprovAI no periodo A", flt, "cliques", "anuncio",
                             anuncios[:5], subtitulo="Por dia ou semana, empilhado pelos 5 anuncios que mais gastaram"))
    painel.linha(dp.Tabela("Anuncios do AprovAI no periodo A (do que mais gastou ao que menos gastou)",
                           ["Anuncio", "Investimento", "Impressoes", "Cliques no link", "CTR", "Checkout iniciado",
                            "Compras (Meta)", "Custo por compra"], tabela,
                           formatos=[None, dp.FMT_BRL, dp.FMT_INT, dp.FMT_INT, dp.FMT_PCT, dp.FMT_INT, dp.FMT_INT,
                                     dp.FMT_BRL], spans=[4, 1, 1, 1, 1, 1, 1, 2]))
