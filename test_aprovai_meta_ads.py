import datetime
import urllib.parse

import aprovai_meta_ads as am
import dashboard_painel as dp
import painel_filtros as fl
import pf_meta_ads as pm
import sync_aprovai as sa

AGORA = datetime.datetime(2026, 12, 15, 9, 0)
REG = [
    {"date_start": "2026-12-15", "ad_id": "1", "campaign_id": "10", "campaign_name": "[Vendas] AprovAI | LP",
     "ad_name": "AD01 [IMG] Aprove seu projeto", "spend": "20.50", "impressions": "900", "inline_link_clicks": "30",
     "actions": [{"action_type": "landing_page_view", "value": "25"}, {"action_type": "initiate_checkout", "value": "4"},
                 {"action_type": "purchase", "value": "1"}, {"action_type": "omni_purchase", "value": "1"},
                 {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "1"}]},
    {"date_start": "2026-12-15", "ad_id": "2", "campaign_id": "20", "campaign_name": "[Vendas] Checkout direto",
     "ad_name": "AD02 [IMG] Garanta seu acesso", "spend": "8.00", "impressions": "300", "inline_link_clicks": "9",
     "actions": [{"action_type": "initiate_checkout", "value": "2"}]},
]


def _painel():
    return dp.Painel(sa.ABA, "t", "s"), fl.controles(sa.ABA, AGORA.date())


def _titulos(painel):
    return [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]


def test_reconhece_o_aprovai_pelo_nome_da_campanha_ou_pelo_criativo():
    assert am.e_do_aprovai("[Vendas] AprovAI | LP")
    assert am.e_do_aprovai("APROVA AI [RMKT] - VENDA")
    assert am.e_do_aprovai("[Vendas] Aprovaí")
    link = {"object_story_spec": {"link_data": {"link": "https://aprovai-ai.brada.social/?utm_campaign=aprovai"}}}
    assert am.e_do_aprovai("[Vendas] Checkout direto", link)
    assert am.e_do_aprovai("Teste LP", {"url_tags": "utm_source=meta&utm_campaign=aprovai_lp"})


def test_campanha_da_brada_fica_fora_mesmo_com_palavra_parecida():
    assert not am.e_do_aprovai("[Leads] Cadastro de Projetos",
                               {"object_story_spec": {"link_data": {"link": "https://cadastro-investidor.brada.social/"}}})
    assert not am.e_do_aprovai("[Leads] Projetos aprovados em 2025")
    assert not am.e_do_aprovai("[Tráfego] brada.social (views)", {"object_story_spec": {
        "link_data": {"message": "O edital aprova ainda mais projetos este ano"}}})
    assert not am.e_do_aprovai(None, None)


def test_filtrar_usa_o_criativo_de_cada_anuncio():
    regs = REG + [dict(REG[1], ad_id="3", campaign_name="[Leads] Cadastro de Projetos")]
    criativos = {"2": {"url_tags": "utm_campaign=aprovai"}, "3": {"link": "https://cadastro-investidor.brada.social/"}}
    assert [r["ad_id"] for r in am.filtrar(regs, criativos)] == ["1", "2"]


def test_linhas_contam_checkout_e_compra_sem_somar_duas_vezes():
    linhas = am.linhas(REG)
    d1 = next(l for l in linhas if l[2].startswith("AD01"))
    assert d1[1] == "Vendas AprovAI LP (10)"
    assert d1[3:] == [2050, 900, 30, 25, 4, 1]  # so `purchase` conta; omni e pixel nao somam de novo
    d2 = next(l for l in linhas if l[2].startswith("AD02"))
    assert d2[3:] == [800, 300, 9, 0, 2, 0]


def test_coletar_pede_os_criativos_e_devolve_so_o_aprovai(monkeypatch):
    regs = REG + [dict(REG[1], ad_id="3", campaign_name="[Tráfego] brada.social (views)")]
    pedidos = []

    def ler_json(url):
        pedidos.append(url)
        if "/insights?" in url:
            return {"data": regs}
        return {"id": "x", "creative": {"url_tags": "utm_campaign=aprovai"}} if "/2?" in url else {"id": "x"}

    monkeypatch.setattr(am.pm, "_credenciais", lambda var="": ("tok", "act_9"))
    monkeypatch.setattr(am.pm, "ler_json", ler_json)
    out = am.coletar(AGORA.date())
    assert [r["ad_id"] for r in out] == ["1", "2"]
    assert "act_9/insights?" in pedidos[0] and '"since": "2026-12-01"' in urllib.parse.unquote_plus(pedidos[0])
    assert [u.split("?")[0].rsplit("/", 1)[1] for u in pedidos[1:]] == ["1", "2", "3"]
    assert all("ids=" not in u for u in pedidos)


def test_coletar_usa_a_conta_do_aprovai_e_nao_a_da_pf(monkeypatch):
    pedidas = []
    monkeypatch.setattr(am.pm, "_credenciais", lambda var="": pedidas.append(var) or (None, None))
    assert am.coletar(AGORA.date()) is None and pedidas == ["META_AD_ACCOUNT_ID_APROVAI"]


def test_coletar_devolve_none_se_a_meta_falhar(monkeypatch):
    import urllib.error

    def falha(url):
        raise urllib.error.URLError("fora")

    monkeypatch.setattr(am.pm, "_credenciais", lambda var="": ("tok", "act_9"))
    monkeypatch.setattr(am.pm, "ler_json", falha)
    assert am.coletar(AGORA.date()) is None


def test_criativos_pedem_uma_vez_cada_anuncio(monkeypatch):
    pedidos = []
    monkeypatch.setattr(am.pm, "ler_json", lambda url: pedidos.append(url) or {})
    assert am.criativos("tok", ["7", "5", None, "5"]) == {"5": {}, "7": {}}
    assert len(pedidos) == 2


def test_sem_gasto_os_cartoes_aparecem_e_a_tabela_explica():
    p, ctl = _painel()
    am.blocos(p, ctl, [], 0)
    titulos = _titulos(p)
    assert "Investimento nos anuncios do AprovAI (Meta)" in titulos and "Custo por compra (Meta)" in titulos
    tabela = next(c for linha in p.linhas for c in linha if c.titulo.startswith("Anuncios do AprovAI por campanha"))
    assert tabela.linhas == [[am.SEM_GASTO, "", "", "", "", ""]]
    assert not any(t.startswith("Anuncios do AprovAI: do clique") for t in titulos)


def test_com_gasto_tem_campanhas_funil_e_anuncios():
    p, ctl = _painel()
    am.blocos(p, ctl, am.linhas(REG), 2)
    titulos = _titulos(p)
    assert "Anuncios do AprovAI: do clique a compra (periodo A)" in titulos
    tabela = next(c for linha in p.linhas for c in linha if c.titulo.startswith("Anuncios do AprovAI por campanha"))
    assert [l[0] for l in tabela.linhas] == ["Vendas AprovAI LP (10)", "Vendas Checkout direto (20)"]
    anuncios = next(c for linha in p.linhas for c in linha if c.titulo.startswith("Anuncios do AprovAI no periodo"))
    assert [l[0] for l in anuncios.linhas][0].startswith("AD01")


def test_custo_por_assinante_divide_o_total_pelos_assinantes_da_meta():
    p, ctl = _painel()
    am.blocos(p, ctl, am.linhas(REG), 2)
    custo = next(c for linha in p.linhas for c in linha if c.titulo.startswith("Custo por assinante"))
    assert custo.fb is None and custo.fa.startswith("IF(2=0;") and "/2)" in custo.fa
    assert "base_aprovai_meta!$D:$D" in custo.fa


def test_aba_aprovai_ganha_os_anuncios_so_com_leitura():
    resumo = {"assinantes_reais_ativos": 1, "mrr_real": 89}
    pre = {"total_ativos_no_app": 1, "migrados_kiwify_sem_billing_asaas": 0, "com_billing_asaas_real": 1,
           "campanhas": [("Anuncio da Meta", "aprovai", "conj", "ad", 3), ("google_ads", "x", "y", "z", 1)]}
    assert sa.assinantes_da_meta(pre) == 3
    painel, _, bases = sa.montar_painel([["2026-12-15", 7, 1, 1, "f"]], resumo, pre, [], None, None, AGORA, meta=REG)
    assert am.BASE in [b for b, _ in bases]
    assert "Compras atribuidas pela Meta" in _titulos(painel) and "anuncios da Meta" in painel.rodape
    painel, _, bases = sa.montar_painel([["2026-12-15", 7, 1, 1, "f"]], resumo, pre, [], None, None, AGORA, meta=[])
    assert am.BASE in [b for b, _ in bases]
    assert [[am.SEM_GASTO, "", "", "", "", ""]] in [c.linhas for linha in painel.linhas for c in linha
                                                   if isinstance(c, dp.Tabela)]
    painel, _, bases = sa.montar_painel([["2026-12-15", 7, 1, 1, "f"]], resumo, pre, [], None, None, AGORA)
    assert am.BASE not in [b for b, _ in bases] and "Compras atribuidas pela Meta" not in _titulos(painel)


def test_pf_continua_igual_depois_da_divisao_das_funcoes():
    assert pm.acao({"actions": [{"action_type": "x", "value": "2"}]}, "x") == 2
    assert pm.brl("A1") == "(A1)/100"
