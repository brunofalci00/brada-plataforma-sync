"""Anuncios da Primeira Fila na Meta: investimento, cliques e custo por cadastro, por campanha e por anuncio.

Fonte: API de Marketing da Meta, so leitura (token `ads_read` de um usuario do sistema do portfolio Brada, criado
pelo Gui em 01/12). Sai um registro por anuncio e dia, com a campanha; vai para a base escondida `base_pf_meta` e os
blocos da aba Primeira Fila leem com SUMIFS, entao seguem o periodo A/B do topo. A tabela por campanha separa a
campanha de anfitrioes da de produtores (11/12), para o custo por cadastro de uma nao misturar com o da outra.

Trafego pago sai em dois numeros com rotulos diferentes: "Cadastros atribuidos pela Meta" (evento
CompleteRegistration, atribuicao do Gerenciador, janela padrao da conta) e "Contas com clique no anuncio" (banco da
PF: conta cuja origem e o clique no anuncio, de pf_origem). Nao sao a mesma coisa e nao precisam bater.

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
CAMPOS = "campaign_id,campaign_name,ad_id,ad_name,spend,impressions,inline_link_clicks,actions"
CADASTRO = "complete_registration"
VISITA = "landing_page_view"
DIGITOS_ID = 6  # fim do id da Meta no rotulo: separa nomes iguais sem expor o id inteiro
MAX_NOME = 60  # teto de fl.SEGURO

BASE = fl.Base("base_pf_meta", [("campanha", "Campanha", fl.TODAS), ("anuncio", "Anuncio", fl.TODOS)], [
    ("investimento", "Investimento (centavos)"), ("impressoes", "Impressoes"), ("cliques", "Cliques no link"),
    ("visitas", "Visitas a pagina"), ("cadastros", "Cadastros (Meta)")])
FUNIL = [("Cliques no link", "cliques"), ("Visitas a pagina", "visitas"), ("Cadastros (segundo a Meta)", "cadastros")]


def _credenciais(var_conta="META_AD_ACCOUNT_ID"):
    """Token e conta de anuncios. var_conta escolhe a conta (a do AprovAI usa o mesmo token, 14/12)."""
    token, conta = os.environ.get("META_ADS_READ_TOKEN"), os.environ.get(var_conta)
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
    return arq.get("META_ADS_READ_TOKEN"), arq.get(var_conta)


def _nome_seguro(nome, reserva, item_id=""):
    """Nome no formato que pode entrar em formula (fl.seguro): tira o que nao passa e corta em 60. Com id, termina nos
    6 ultimos digitos dele: copia de campanha ou anuncio (mesmo nome ate o corte) nao soma na mesma linha do SUMIFS."""
    sufixo = f" ({str(item_id)[-DIGITOS_ID:]})" if item_id else ""
    limpo = re.sub(r"[^\w .\-/()+]", " ", nome or "")
    limpo = re.sub(r"\s+", " ", limpo).strip()[:MAX_NOME - len(sufixo)].strip()
    return limpo + sufixo if limpo and fl.seguro(limpo + sufixo) else reserva.strip()


def nome_anuncio(nome, ad_id=""):
    return _nome_seguro(nome, f"anuncio {ad_id}", ad_id)


def nome_campanha(nome, campaign_id=""):
    return _nome_seguro(nome, f"campanha {campaign_id}", campaign_id)


def acao(registro, tipo):
    return sum(int(float(a.get("value", 0))) for a in registro.get("actions", []) if a.get("action_type") == tipo)


def dimensoes(r):
    """Campanha e anuncio do registro, com nome seguro para formula."""
    return {"campanha": nome_campanha(r.get("campaign_name"), r.get("campaign_id", "")),
            "anuncio": nome_anuncio(r.get("ad_name"), r.get("ad_id", ""))}


def numeros(r):
    """Investimento (em centavos: a base soma inteiros), impressoes, cliques no link e visitas a pagina."""
    return {"investimento": round(float(r.get("spend") or 0) * 100), "impressoes": int(r.get("impressions") or 0),
            "cliques": int(r.get("inline_link_clicks") or 0), "visitas": acao(r, VISITA)}


def linhas(registros):
    """registros da API (um por anuncio e dia) -> linhas da base."""
    return BASE.agregar((datetime.date.fromisoformat(r["date_start"]), dimensoes(r),
                         dict(numeros(r), cadastros=acao(r, CADASTRO))) for r in registros)


# Falha de rede ou da API. A mensagem de erro da Meta nao leva o token; a URL leva, por isso so o tipo e o codigo
# saem no log.
ERROS = (urllib.error.URLError, TimeoutError, ValueError)


def url_api(caminho, token, **params):
    return f"https://graph.facebook.com/{VERSAO}/{caminho}?" + urllib.parse.urlencode(dict(params, access_token=token))


def ler_json(url):
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.load(resp)


def insights(token, conta, desde, ate):
    """Insights por anuncio e dia, todas as paginas. Levanta ERROS se a API falhar."""
    url = url_api(f"{conta}/insights", token, level="ad", time_increment=1, fields=CAMPOS, limit=500,
                  time_range=json.dumps({"since": desde.isoformat(), "until": ate.isoformat()}))
    registros = []
    while url:
        pagina = ler_json(url)
        registros += pagina.get("data", [])
        url = pagina.get("paging", {}).get("next")
    return registros


def aviso_falha(e):
    print(f"[AVISO] Meta Ads: leitura falhou ({type(e).__name__} {getattr(e, 'code', '')}); aba sai sem os anuncios")


def coletar(hoje):
    """Insights por anuncio e dia desde INICIO. None = sem token ou API fora (a aba sai sem os blocos)."""
    token, conta = _credenciais()
    if not token or not conta:
        print("[AVISO] Meta Ads: sem META_ADS_READ_TOKEN/META_AD_ACCOUNT_ID; aba sai sem os anuncios")
        return None
    try:
        return insights(token, conta, INICIO, hoje)
    except ERROS as e:
        aviso_falha(e)
        return None


def brl(formula_centavos):
    return f"({formula_centavos})/100"


def _custo(s):
    return fl.F(f'IF({s["cadastros"]}=0;"";{brl(s["investimento"])}/{s["cadastros"]})')


def _tabela_campanhas(flt, campanhas):
    linhas = []
    for c in campanhas:
        s = {k: flt.soma_p(k, campanha=c) for k in ("investimento", "cliques", "cadastros")}
        linhas.append([c, fl.F(brl(s["investimento"])), fl.F(s["cliques"]), fl.F(s["cadastros"]), _custo(s)])
    return dp.Tabela("Meta por campanha no periodo A (anfitriao e produtor separados)",
                     ["Campanha", "Investimento", "Cliques no link", "Cadastros atribuidos pela Meta",
                      "Custo por cadastro"], linhas,
                     formatos=[None, dp.FMT_BRL, dp.FMT_INT, dp.FMT_INT, dp.FMT_BRL], spans=[4, 2, 2, 2, 2])


def blocos(painel, ctl, linhas_base, cartao_banco=None):
    """Cartoes A x B, tabela por campanha, funil do clique ao cadastro e tabela por anuncio, todos no periodo A.
    cartao_banco: contas do banco com clique no anuncio (pf_origem.cartao_clique), ao lado do numero da Meta."""
    if not linhas_base:
        return
    flt = fl.Filtros(ctl, BASE)
    inv = {p: brl(flt.soma_p("investimento", p)) for p in "AB"}
    cad = {p: flt.soma_p("cadastros", p) for p in "AB"}
    painel.linha(
        fl.CartaoVivo("Investimento nos anuncios da Meta", inv["A"], inv["B"], dp.FMT_BRL),
        fl.CartaoVivo("Cliques no link dos anuncios", flt.soma_p("cliques", "A"), flt.soma_p("cliques", "B")),
        fl.CartaoVivo("Cadastros atribuidos pela Meta", cad["A"], cad["B"]),
        cartao_banco,
        fl.CartaoVivo("Custo por cadastro (Meta)", f"IFERROR({inv['A']}/{cad['A']};0)",
                      f"IFERROR({inv['B']}/{cad['B']};0)", dp.FMT_BRL))
    painel.linha(_tabela_campanhas(flt, BASE.opcoes(linhas_base, "campanha")))
    anuncios = BASE.opcoes(linhas_base, "anuncio")
    tabela = []
    for a in anuncios:
        s = {k: flt.soma_p(k, anuncio=a) for k, _ in BASE.etapas}
        tabela.append([a, fl.F(brl(s["investimento"])), fl.F(s["impressoes"]), fl.F(s["cliques"]),
                       fl.F(f"IFERROR({s['cliques']}/{s['impressoes']};0)"), fl.F(s["visitas"]), fl.F(s["cadastros"]),
                       _custo(s)])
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
