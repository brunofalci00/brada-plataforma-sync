"""Anuncios da Primeira Fila na Meta (campanha de anfitrioes do Gui): investimento, cliques e custo por cadastro.

Fonte: API de Marketing da Meta, so leitura (token `ads_read` de um usuario do sistema do portfolio Brada, criado
pelo Gui em 01/12). Sai um registro por anuncio e dia; vai para a base escondida `base_pf_meta` e os blocos da aba
Primeira Fila leem com SUMIFS, entao seguem o periodo A/B do topo.

"Cadastros" sao os que a Meta atribui ao anuncio (evento CompleteRegistration do site, janela padrao da conta). Nao
e a contagem do banco: o dashboard ainda nao le a origem das contas (ela fica em auth.users, fora do esquema dados).

Credenciais: META_ADS_READ_TOKEN e META_AD_ACCOUNT_ID no ambiente (CI); local, cai em
~/.brada-secrets/meta-primeira-fila.env. Sem token, a aba sai sem estes blocos (nao derruba o sync).
"""

import datetime
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import dashboard_painel as dp
import painel_filtros as fl

SECRETS_FILE = os.path.expanduser("~/.brada-secrets/meta-primeira-fila.env")
VERSAO = "v21.0"
INICIO = datetime.date(2026, 11, 17)  # pixel e API de Conversoes no ar (18/11); 1o gasto em 25/11
CAMPOS = "ad_id,ad_name,spend,impressions,inline_link_clicks,actions"
CADASTRO = "complete_registration"
VISITA = "landing_page_view"

BASE = fl.Base("base_pf_meta", [("anuncio", "Anuncio", fl.TODOS)], [
    ("investimento", "Investimento (centavos)"), ("impressoes", "Impressoes"), ("cliques", "Cliques no link"),
    ("visitas", "Visitas a pagina"), ("cadastros", "Cadastros (Meta)")])
FUNIL = [("Cliques no link", "cliques"), ("Visitas a pagina", "visitas"), ("Cadastros (segundo a Meta)", "cadastros")]


def _credenciais():
    token, conta = os.environ.get("META_ADS_READ_TOKEN"), os.environ.get("META_AD_ACCOUNT_ID")
    if token and conta:
        return token, conta
    if not os.path.exists(SECRETS_FILE):
        return None, None
    arq = {}
    with open(SECRETS_FILE, encoding="utf-8") as f:
        for linha in f:
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                arq[k.strip()] = v.strip()
    return arq.get("META_ADS_READ_TOKEN"), arq.get("META_AD_ACCOUNT_ID")


def nome_anuncio(nome, ad_id=""):
    """Nome do anuncio no formato que pode entrar em formula (fl.seguro): tira o que nao passa e corta em 60."""
    limpo = re.sub(r"[^\w .\-/()+]", " ", nome or "")
    limpo = re.sub(r"\s+", " ", limpo).strip()[:60].strip()
    return limpo if limpo and fl.seguro(limpo) else f"anuncio {ad_id}".strip()


def _acao(registro, tipo):
    return sum(int(float(a.get("value", 0))) for a in registro.get("actions", []) if a.get("action_type") == tipo)


def linhas(registros):
    """registros da API (um por anuncio e dia) -> linhas da base. Investimento em centavos (a base soma inteiros)."""
    regs = []
    for r in registros:
        dia = datetime.date.fromisoformat(r["date_start"])
        regs.append((dia, {"anuncio": nome_anuncio(r.get("ad_name"), r.get("ad_id", ""))}, {
            "investimento": round(float(r.get("spend") or 0) * 100),
            "impressoes": int(r.get("impressions") or 0),
            "cliques": int(r.get("inline_link_clicks") or 0),
            "visitas": _acao(r, VISITA),
            "cadastros": _acao(r, CADASTRO)}))
    return BASE.agregar(regs)


def coletar(hoje):
    """Insights por anuncio e dia desde INICIO. None = sem token ou API fora (a aba sai sem os blocos)."""
    token, conta = _credenciais()
    if not token or not conta:
        print("[AVISO] Meta Ads: sem META_ADS_READ_TOKEN/META_AD_ACCOUNT_ID; aba sai sem os anuncios")
        return None
    params = {"access_token": token, "level": "ad", "time_increment": 1, "fields": CAMPOS, "limit": 500,
              "time_range": json.dumps({"since": INICIO.isoformat(), "until": hoje.isoformat()})}
    url = f"https://graph.facebook.com/{VERSAO}/{conta}/insights?" + urllib.parse.urlencode(params)
    registros = []
    try:
        while url:
            with urllib.request.urlopen(url, timeout=60) as resp:
                pagina = json.load(resp)
            registros += pagina.get("data", [])
            url = pagina.get("paging", {}).get("next")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        # a mensagem de erro da Meta nao leva o token; a URL leva, por isso so o tipo e o codigo saem no log
        print(f"[AVISO] Meta Ads: leitura falhou ({type(e).__name__} {getattr(e, 'code', '')}); aba sai sem os anuncios")
        return None
    return registros


def _brl(formula_centavos):
    return f"({formula_centavos})/100"


def blocos(painel, ctl, linhas_base):
    """Cartoes A x B, funil do clique ao cadastro e tabela por anuncio, todos no periodo A."""
    if not linhas_base:
        return
    flt = fl.Filtros(ctl, BASE)
    inv = {p: _brl(flt.soma_p("investimento", p)) for p in "AB"}
    cad = {p: flt.soma_p("cadastros", p) for p in "AB"}
    painel.linha(
        fl.CartaoVivo("Investimento nos anuncios da Meta", inv["A"], inv["B"], dp.FMT_BRL),
        fl.CartaoVivo("Cliques no link dos anuncios", flt.soma_p("cliques", "A"), flt.soma_p("cliques", "B")),
        fl.CartaoVivo("Cadastros atribuidos pela Meta", cad["A"], cad["B"]),
        fl.CartaoVivo("Custo por cadastro (Meta)", f"IFERROR({inv['A']}/{cad['A']};0)",
                      f"IFERROR({inv['B']}/{cad['B']};0)", dp.FMT_BRL))
    anuncios = BASE.opcoes(linhas_base, "anuncio")
    tabela = []
    for a in anuncios:
        s = {k: flt.soma_p(k, anuncio=a) for k, _ in BASE.etapas}
        tabela.append([a, fl.F(_brl(s["investimento"])), fl.F(s["impressoes"]), fl.F(s["cliques"]),
                       fl.F(f"IFERROR({s['cliques']}/{s['impressoes']};0)"), fl.F(s["visitas"]), fl.F(s["cadastros"]),
                       fl.F(f'IF({s["cadastros"]}=0;"";{_brl(s["investimento"])}/{s["cadastros"]})')])
    painel.linha(fl.FunilVivo("Anuncios da Meta: do clique ao cadastro (periodo A)", flt, FUNIL, altura=320,
                              subtitulo="Cadastro = o que a Meta atribui ao anuncio, nao a contagem do banco"),
                 fl.evolucao("Cliques no link dos anuncios da Meta no periodo A", flt, "cliques", "anuncio",
                             anuncios[:5], subtitulo="Por dia ou semana, empilhado pelos 5 anuncios que mais gastaram"))
    painel.linha(dp.Tabela("Anuncios da Meta no periodo A (do que mais gastou ao que menos gastou)",
                           ["Anuncio", "Investimento", "Impressoes", "Cliques no link", "CTR", "Visitas a pagina",
                            "Cadastros", "Custo por cadastro"], tabela,
                           formatos=[None, dp.FMT_BRL, dp.FMT_INT, dp.FMT_INT, dp.FMT_PCT, dp.FMT_INT, dp.FMT_INT,
                                     dp.FMT_BRL], spans=[4, 1, 1, 1, 1, 1, 1, 2]))


def resumo(linhas_base):
    """Totais desde o inicio para a Visao Geral (chaves novas, nao renomeiam nada)."""
    i = {k: 1 + len(BASE.dimensoes) + n for n, (k, _) in enumerate(BASE.etapas)}
    soma = {k: sum(l[c] for l in linhas_base) for k, c in i.items()}
    return {"pf_meta_investimento": round(soma["investimento"] / 100, 2), "pf_meta_cliques": soma["cliques"],
            "pf_meta_cadastros": soma["cadastros"]}
