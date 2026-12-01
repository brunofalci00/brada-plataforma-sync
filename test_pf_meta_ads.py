import datetime

import dashboard_painel as dp
import painel_filtros as fl
import pf_meta_ads as pm
import sync_primeira_fila as pf

AGORA = datetime.datetime(2026, 12, 1, 12, 0)
REG = [
    {"date_start": "2026-11-25", "ad_id": "1", "ad_name": "AD01 [IMG] Seu espaço merece ser descoberto", "spend": "14.71",
     "impressions": "408", "inline_link_clicks": "6",
     "actions": [{"action_type": "landing_page_view", "value": "6"}, {"action_type": "complete_registration", "value": "1"},
                 {"action_type": "omni_complete_registration", "value": "1"}]},
    {"date_start": "2026-11-25", "ad_id": "2", "ad_name": "AD03 [IMG] Tem um espaço para eventos?", "spend": "0.01",
     "impressions": "3"},
    {"date_start": "2026-11-26", "ad_id": "1", "ad_name": "AD01 [IMG] Seu espaço merece ser descoberto", "spend": "17.39",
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
    d25 = [l for l in linhas if l[0] == fl.serial(datetime.date(2026, 11, 25)) and l[1].startswith("AD01")][0]
    assert d25[2:] == [1471, 408, 6, 6, 1]  # so complete_registration conta como cadastro (omni nao soma de novo)
    assert pm.resumo(linhas) == {"pf_meta_investimento": 32.11, "pf_meta_cliques": 13, "pf_meta_cadastros": 1}


def test_blocos_sem_dados_nao_desenham_nada():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    pm.blocos(p, ctl, [])
    assert p.linhas == []


def test_blocos_com_dados_ordenam_anuncios_pelo_gasto():
    p = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", AGORA.date())
    pm.blocos(p, ctl, pm.linhas(REG))
    assert len(p.linhas) == 3
    tabela = p.linhas[2][0]
    assert [l[0] for l in tabela.linhas] == ["AD01 IMG Seu espaço merece ser descoberto", "AD03 IMG Tem um espaço para eventos"]
    assert "/100" in str(p.linhas[0][0].fa)


def test_sem_token_coletar_devolve_none(monkeypatch):
    monkeypatch.setattr(pm, "_credenciais", lambda: (None, None))
    assert pm.coletar(AGORA.date()) is None


def test_aba_primeira_fila_ganha_a_base_da_meta_so_com_dados(monkeypatch):
    from test_sync_primeira_fila import _dados
    _, resumo, bases = pf.montar_painel(_dados(), AGORA, meta=REG)
    assert pm.BASE in [b for b, _ in bases] and resumo["pf_meta_cadastros"] == 1
    _, resumo, bases = pf.montar_painel(_dados(), AGORA)
    assert pm.BASE not in [b for b, _ in bases] and "pf_meta_cadastros" not in resumo
