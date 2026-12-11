"""Testes da logica pura de sync_primeira_fila.py (sem banco)."""

import datetime

import sync_primeira_fila as pf

AGORA = datetime.datetime(2026, 11, 12, 10, 0)


def _dados(abordados=4, cadastraram=1, diario=None):
    return {
        "espacos": {"cadastrados": 28, "no_ar": 22, "em_revisao": 1},
        "anfitrioes": {"com_espaco": 30, "plano_rede": 18, "plano_basico": 10, "contas_recebimento": 16, "contas": 40},
        "procura": {"cliques_total": 702, "cliques_30d": 629, "conversas": 4, "pedidos_reserva": 11},
        "reservas": {"pagas": 0, "valor_pago": 0.0, "comissao": 0.0, "canceladas_expiradas": 4, "comissao_mes": 0.0},
        "hunter": {"captados": 154, "abordados": abordados, "responderam": 2, "cadastraram": cadastraram},
        "diario": diario or [],
    }


def _componente(painel, titulo):
    return next(c for linha in painel.linhas for c in linha if getattr(c, "titulo", "") == titulo)


D = datetime.date(2026, 11, 10)


def test_hunter_etapas_cumulativas_e_rotulos_vazios():
    linhas = pf.linhas_hunter([(D, None, "salao", "whatsapp", False, False, False, False, True),
                               (D, None, "salao", None, False, False, False, False, False)])
    por = {tuple(l[1:4]): l[4:] for l in linhas}
    assert por[("sem cidade", "salao", "WhatsApp")] == [1, 1, 0, 1, 1, 1]  # cadastro nao prova resposta
    assert por[("sem cidade", "salao", "Ainda sem contato")] == [1, 0, 0, 0, 0, 0]


def test_demanda_conta_cada_etapa_no_seu_dia():
    linhas = pf.linhas_demanda([(D, "Rio", "cliques"), (D, "Rio", "cliques"), (D, "Rio", "pagas")])
    assert linhas == [[(D - datetime.date(1899, 12, 30)).days, "Rio", 2, 0, 0, 1]]


def test_funis_vivos_e_bases_no_retorno():
    dados = dict(_dados(), hunter_linhas=[(D, "Rio", "salao", "whatsapp", True, False, False, False, False)],
                 demanda_linhas=[(D, "Rio", "cliques")])
    painel, resumo, bases = pf.montar_painel(dados, AGORA)
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert "Anfitriao: prospeccao de espacos, do contato ao cadastro (periodo A)" in titulos
    assert "Produtor: prospeccao de produtores da Rouanet, do contato ao cadastro (periodo A)" in titulos
    assert [b.aba for b, _ in bases] == ["base_pf_hunter", "base_pf_demanda", "base_pf_jornada", "base_pf_produtor"]
    assert resumo["pf_produtor_abordados"] == 0
    assert resumo["pf_cliques_total"] == 702


def test_rosca_de_espacos_reparte_o_total():
    painel, _, _ = pf.montar_painel(_dados(), AGORA)
    fatias = dict(_componente(painel, "Espacos cadastrados (foto de hoje)").fatias)
    assert sum(fatias.values()) == 28 and fatias["Fora do guia"] == 5 and fatias["No guia"] == 22


def test_anfitriao_e_dono_com_espaco():
    painel, resumo, _ = pf.montar_painel(_dados(), AGORA)
    assert _componente(painel, "Anfitrioes com espaco (hoje)").valor == 30
    assert resumo["pf_anfitrioes"] == 30 and resumo["pf_contas"] == 40
    fatias = dict(_componente(painel, "Anfitrioes com espaco por plano (foto de hoje)").fatias)
    assert sum(fatias.values()) == 30 and fatias["Sem plano"] == 2
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert "Anfitrioes (hoje)" not in titulos


def test_no_guia_e_um_criterio_so_na_aba():
    import pf_cruzamentos
    import pf_origem
    assert "no_guia as" in pf.BASE and pf_origem.GUIA in pf.BASE
    assert pf.PARAMS["ocultos"] == pf_origem.OCULTOS_NO_SITE and pf.PARAMS["teste"] == pf.PERFIS_TESTE
    assert "from no_guia" in pf.CONSULTAS["espacos"][0]
    assert "from no_guia" in pf.CONSULTA_ANFITRIAO and "from no_guia" in pf_cruzamentos.CONSULTA_OFERTA
    assert "revisao_status = 'publicado' and not" not in pf.CONSULTA_ANFITRIAO


def test_por_semana_soma_colunas_pedidas():
    diario = [["2026-11-03", 10, 1, 2, 0], ["2026-11-09", 5, 0, 1, 3], ["2026-11-10", 7, 2, 0, 0]]
    semanas = pf.por_semana(diario, AGORA.date(), [1, 2], n=2)
    assert semanas == [["02/11", 10, 1], ["09/11", 12, 2]]  # 09/11/2026 e segunda-feira


def test_etapa_pagina_classifica_espaco_e_criar_conta():
    import sync_primeira_fila as pf
    assert pf.etapa_pagina("/espacos/PF-2026-2180") == "pag_espaco"
    assert pf.etapa_pagina("/conta?aba=criar&plano=rede") == "pag_cadastro"
    assert pf.etapa_pagina("/espacos") is None
    assert pf.etapa_pagina("/conta") is None


def test_linhas_jornada_junta_ga4_e_banco_no_mesmo_dia():
    import datetime
    import sync_primeira_fila as pf
    d = datetime.date(2026, 11, 17)
    web = {"ga": [(d, "Direto", [5, 2, 3]), (d, "Google organico", [2, 1, 1])],
           "paginas": [(d, "/espacos/PF-1", 3), (d, "/conta?aba=criar", 1), (d, "/", 9)]}
    linhas = pf.linhas_jornada([(d, None, "contas"), (d, "Sao Paulo", "espacos")], [(d, "Sao Paulo", "cliques")], web)
    cab = pf.BASE_JORNADA.cabecalho
    sem = next(l for l in linhas if l[1] == "sem cidade")
    sp = next(l for l in linhas if l[1] == "Sao Paulo")
    assert sem[cab.index("Visitas ao site")] == 7
    assert sem[cab.index("Sessoes em pagina de espaco")] == 3
    assert sem[cab.index("Sessoes no criar conta")] == 1
    assert sem[cab.index("Contas criadas")] == 1
    assert sp[cab.index("Anfitrioes com espaco")] == 1 and sp[cab.index("Cliques nos espacos")] == 1
