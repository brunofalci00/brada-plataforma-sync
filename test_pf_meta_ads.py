import datetime

import dashboard_painel as dp
import painel_filtros as fl
import pf_meta_ads as pm
import sync_primeira_fila as pf

AGORA = datetime.datetime(2026, 12, 1, 12, 0)
REG = [
    {"date_start": "2026-11-25", "ad_id": "1", "campaign_id": "10", "campaign_name": "[PF] Anfitrioes | Site", "ad_name": "AD01 [IMG] Seu espaço merece ser descoberto", "spend": "14.71",
     "impressions": "408", "inline_link_clicks": "6",
     "actions": [{"action_type": "landing_page_view", "value": "6"}, {"action_type": "complete_registration", "value": "1"},
                 {"action_type": "omni_complete_registration", "value": "1"}]},
    {"date_start": "2026-11-25", "ad_id": "2", "campaign_id": "20", "campaign_name": "[PF] Produtores", "ad_name": "AD03 [IMG] Tem um espaço para eventos?", "spend": "0.01",
     "impressions": "3"},
    {"date_start": "2026-11-26", "ad_id": "1", "campaign_id": "10", "campaign_name": "[PF] Anfitrioes | Site", "ad_name": "AD01 [IMG] Seu espaço merece ser descoberto", "spend": "17.39",
     "impressions": "390", "inline_link_clicks": "7", "actions": [{"action_type": "landing_page_view", "value": "5"}]},
]


def test_nome_do_anuncio_vira_texto_seguro_para_formula():
    nome = pm.nome_anuncio("AD01 [IMG] Seu espaço merece ser descoberto | 18+", "1")
    assert nome == "AD01 IMG Seu espaço merece ser descoberto 18+" and fl.seguro(nome)
    assert pm.nome_anuncio("", "99") == "anuncio 99"
    assert len(pm.nome_anuncio("x" * 200)) == 60


def test_linhas_somam_por_dia_e_anuncio_com_investimento_em_centavos():
    linhas = pm.linhas(REG)
    assert len(linhas) == 3
    d25 = [l for l in linhas if l[0] == fl.serial(datetime.date(2026, 11, 25)) and l[2].startswith("AD01")][0]
    assert d25[1] == "PF Anfitrioes Site"
    assert d25[3:] == [1471, 408, 6, 6, 1]  # so complete_registration conta como cadastro (omni nao soma de novo)
    assert pm.resumo(linhas) == {"pf_meta_investimento": 32.11, "pf_meta_cliques": 13, "pf_meta_cadastros": 1}


def test_campanha_entra_no_pedido_e_tem_nome_seguro():
    assert "campaign_name" in pm.CAMPOS.split(",")
    assert pm.nome_campanha("[PF] Anfitrioes | Site", "10") == "PF Anfitrioes Site"
    assert pm.nome_campanha("", "77") == "campanha 77"
    assert pm.linhas([dict(REG[0], campaign_name=None)])[0][1] == "campanha 10"


def test_blocos_sem_dados_nao_desenham_nada():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    pm.blocos(p, ctl, [])
    assert p.linhas == []


def test_blocos_com_dados_ordenam_anuncios_pelo_gasto():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    pm.blocos(p, ctl, pm.linhas(REG))
    assert len(p.linhas) == 4
    tabela = p.linhas[3][0]
    assert [l[0] for l in tabela.linhas] == ["AD01 IMG Seu espaço merece ser descoberto", "AD03 IMG Tem um espaço para eventos"]
    assert "/100" in str(p.linhas[0][0].fa)


def test_tabela_por_campanha_separa_anfitriao_de_produtor():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    pm.blocos(p, ctl, pm.linhas(REG))
    tabela = next(c for linha in p.linhas for c in linha if c.titulo.startswith("Meta por campanha"))
    assert [l[0] for l in tabela.linhas] == ["PF Anfitrioes Site", "PF Produtores"]
    assert tabela.cabecalho == ["Campanha", "Investimento", "Cliques no link", "Cadastros atribuidos pela Meta",
                                "Custo por cadastro"]
    assert '"PF Produtores"' in str(tabela.linhas[1][1])


def test_cartao_do_banco_fica_ao_lado_do_numero_da_meta():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    extra = fl.CartaoVivo("Contas com clique no anuncio", "1", "2")
    pm.blocos(p, ctl, pm.linhas(REG), extra)
    titulos = [c.titulo for c in p.linhas[0]]
    assert titulos == ["Investimento nos anuncios da Meta", "Cliques no link dos anuncios",
                       "Cadastros atribuidos pela Meta", "Contas com clique no anuncio", "Custo por cadastro (Meta)"]


def test_sem_token_coletar_devolve_none(monkeypatch):
    monkeypatch.setattr(pm, "_credenciais", lambda: (None, None))
    assert pm.coletar(AGORA.date()) is None


def test_aba_primeira_fila_ganha_a_base_da_meta_so_com_dados(monkeypatch):
    from test_sync_primeira_fila import _dados
    _, resumo, bases = pf.montar_painel(_dados(), AGORA, meta=REG)
    assert pm.BASE in [b for b, _ in bases] and resumo["pf_meta_cadastros"] == 1
    import test_pf_origem
    dados = dict(_dados(), origem=[test_pf_origem.reg(clique=True)])
    painel, _, _ = pf.montar_painel(dados, AGORA, meta=REG)
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert "Contas com clique no anuncio" in titulos and "Cadastros atribuidos pela Meta" in titulos
    _, resumo, bases = pf.montar_painel(_dados(), AGORA)
    assert pm.BASE not in [b for b, _ in bases] and "pf_meta_cadastros" not in resumo
