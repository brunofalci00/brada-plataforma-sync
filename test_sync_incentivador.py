import datetime

import sdr_automatize as sdra
import sync_incentivador as si

D = datetime.date
REUNIAO = "1246562476"


def _leads():
    envios = []
    for lead, marcas in [("a", {}), ("b", {"clicou": True}), ("c", {"agenda": True}),
                         ("d", {"respondeu": True}), ("e", {})]:
        e = {"lead_id": lead, "dia": D(2026, 11, 10), "canal": "email"}
        e.update({m: marcas.get(m, False) for m in sdra.MARCAS})
        envios.append(e)
    # "c" tem card que chegou a reuniao; "e" tem card perdido sem nenhuma marca (card sozinho e o robo da agenda)
    return si.completar(sdra.por_lead(envios), {"c": "d1", "e": "d2"}, {"d1": REUNIAO, "d2": "closedlost"})


def test_funil_cumulativo_nunca_sobe():
    etapas = [v for _, v in si.funil(_leads())]
    assert etapas == [5, 2, 1]  # engajaram: "d" respondeu e "c" teve reuniao; clique de "b" e card de "e" nao
    assert etapas == sorted(etapas, reverse=True)
    assert [n for n, _ in si.funil(_leads())][1] == "Responderam ou clicaram (sem robo)"


def test_clique_do_robo_nao_e_engajamento():
    """Revisao de 11/12: 234 dos 237 envios com clique tinham o clique ate 15 min do envio; 257 leads "clicaram ou
    responderam" e so 22 responderam. Engajou = respondeu, clicou 15+ min depois, visita real ou reuniao."""
    leads = si.completar(sdra.por_lead([
        _lead("robo", clicou=True, agenda=True, clicou_agendar=True), _lead("gente", clicou=True, clicou_real=True),
        _lead("resp", respondeu=True), _lead("visita"), _lead("card", card=True)]),
        {}, {}, visitas_reais=frozenset({"visita"}))
    assert {k for k, l in leads.items() if l["engajou"]} == {"gente", "resp", "visita"}
    assert leads["robo"]["agenda"] and leads["card"]["card"]  # o raw legado segue igual


def _lead(lead, **marcas):
    e = {"lead_id": lead, "dia": D(2026, 11, 10), "canal": "email"}
    e.update({m: marcas.get(m, False) for m in sdra.MARCAS})
    return e


def test_clique_em_agendar_nao_e_visita_nem_agendamento():
    """Rodada 2 de 11/12: 168 de 169 visitas a agenda vieram ate 10 min do envio (robo do e-mail corporativo)."""
    leads = si.completar(sdra.por_lead([_lead("robo", clicou_agendar=True), _lead("gente"), _lead("veio")]),
                         {}, {}, visitas_reais=frozenset({"gente"}))
    assert [v for _, v in si.funil_agenda(leads)] == [2, 1, 0, 0]
    assert leads["robo"]["clicou_agendar"] and not leads["robo"]["visita_real"]
    assert leads["gente"]["clicou_agendar"] and leads["gente"]["engajou"]  # visita sem clique (link no WhatsApp)
    assert [n for n, _ in si.funil_agenda(leads)] == [si.CLICOU_AGENDAR, si.VISITA_REAL, "Pediu horario", "Compareceu"]


def test_funil_da_agenda_e_cumulativo():
    leads = si.completar(sdra.por_lead([_lead("c", compareceu=True), _lead("p", pediu_horario=True)]), {}, {})
    assert [v for _, v in si.funil_agenda(leads)] == [2, 2, 2, 1]


def test_completar_nao_muda_a_entrada():
    leads = sdra.por_lead([_lead("x")])
    antes = {k: dict(v) for k, v in leads.items()}
    si.completar(leads, {"x": "d1"}, {"d1": REUNIAO}, visitas_reais=frozenset({"x"}))
    assert leads == antes


def test_raw_tem_uma_coluna_por_cabecalho():
    linhas = si.montar_raw(_leads())
    assert all(len(l) == len(si.HEADER_RAW) for l in linhas) and si.HEADER_RAW[-4:] == [
        "clicou_agendar", "visita_fora_15min", "pediu_horario", "compareceu"]


def test_executivo_da_agenda_sem_usuario_ativo_no_hubspot():
    """11/12: os dois executivos ativos na agenda tinham sido arquivados no HubSpot em 02/12. Casa pelo e-mail; sem
    e-mail conhecido, pelo primeiro nome (prefixo: apelido e nome)."""
    agenda = [("teo", "Teo", "mail-teo"), ("caio", "Caio", "mail-desconhecido"),
              ("ana", "Ana", None), ("bia", "Bia", "mail-bia"), ("iara", "Iara", "")]
    ativos = [{"firstName": "Ana Clara", "email": "mail-ana"}, {"firstName": "Beatriz", "email": "MAIL-BIA"},
              {"firstName": "Iara", "email": "mail-iara"}]
    arquivados = [{"firstName": "Teodoro", "email": "mail-teo"}]
    assert si.executivos_fora(agenda, ativos, arquivados) == 2
    # Teo sem e-mail casaria pelo nome com um Teodoro ativo; com o e-mail de usuario arquivado, saiu
    assert si.executivos_fora([("teo", "Teo", None)], [{"firstName": "Teodoro", "email": "x"}]) == 0
    assert si.executivos_fora([("teo", "Teo", "mail-teo")], [{"firstName": "Teodoro", "email": "x"}],
                              arquivados) == 1
    assert si.executivos_fora([], ativos) == 0


def test_card_perdido_que_passou_por_reuniao_conta_reuniao():
    envios = [{"lead_id": "p", "dia": D(2026, 11, 10), "canal": "email", **{m: False for m in sdra.MARCAS}}]
    leads = si.completar(sdra.por_lead(envios), {"p": "d9"}, {"d9": "closedlost"}, {"d9": True})
    assert leads["p"]["reuniao"] and not leads["p"]["ganho"]


def test_base_um_lead_por_linha_cumulativa_com_ganho():
    envios = [{"lead_id": "g", "dia": D(2026, 11, 11), "canal": "email", "fonte": "patrocinadores-brada",
               **{m: False for m in sdra.MARCAS}}]
    leads = dict(_leads(), **si.completar(sdra.por_lead(envios), {"g": "d3"}, {"d3": "1253324968"}))
    linhas = si.linhas_base(leads)
    # 10/11: 5 leads sem fonte; 11/11: 1 lead que fechou patrocinio (card puxa engajou e abriu, nao a agenda)
    assert linhas[0][:3] == [46336, "E-mail", "sem fonte"] and linhas[0][3] == 5
    assert linhas[1] == [46337, "E-mail", "patrocinadores-brada", 1, 1, 1, 1, 0, 0, 0, 0, 1, 1, 1]


def test_pipeline_hubspot_conta_reuniao_por_quem_trabalha():
    hs = {"total_automatize": 123, "total_executivo": 656,
          "rows": [["1", "x", "Automatize"], ["2", "y", "Executivo Brada"], ["3", "z", "Executivo Brada"]]}
    assert si.pipeline_hubspot(hs) == [["Agendados pela Brenda", 123, 1], ["Trazidos pelos executivos", 656, 2]]


def test_pipeline_hubspot_inclui_sem_origem_para_bater_com_o_total():
    """Auditoria 26/11: 145 reunioes no cartao, 139 no grafico (6 deals com trabalhado_por vazio)."""
    hs = {"total_automatize": 183, "total_executivo": 658, "total_sem_origem": 12,
          "rows": [["1", "x", "Automatize"], ["2", "y", "Executivo Brada"], ["3", "z", "(vazio)"], ["4", "w", "(vazio)"]]}
    linhas = si.pipeline_hubspot(hs)
    assert linhas[-1] == ["Sem origem (campo vazio no HubSpot)", 12, 2]
    assert sum(l[2] for l in linhas) == len(hs["rows"])


def test_comparacao_ab_mostra_as_datas_dos_dois_periodos_no_titulo():
    hs = {"total_automatize": 1, "total_executivo": 2, "rows": []}
    painel, _, _ = si.montar_painel(_leads(), hs, datetime.datetime(2026, 11, 12, 9))
    titulo = next(c.titulo for linha in painel.linhas[1:] for c in linha if "contra período B" in c.titulo)
    assert titulo.startswith('="Período A contra período B (só contatos de 14+ dias')
    assert titulo.count('-14;"dd/mm")') == 4 and '&" vs "&' in titulo


def test_painel_e_resumo():
    hs = {"total_automatize": 1, "total_executivo": 2, "rows": []}
    leads = _leads()
    painel, resumo, linhas = si.montar_painel(leads, hs, datetime.datetime(2026, 11, 12, 9))
    assert resumo["incentivador_disparados"] == 5 and "incentivador_agenda" not in resumo
    assert resumo["incentivador_clicou_agendar"] == 0 and resumo["incentivador_pediu_horario"] == 0
    assert painel.linhas[0][0].__class__.__name__ == "Controles"  # filtros sempre na 1a linha
    titulos = [c.titulo for linha in painel.linhas[1:] for c in linha]
    assert "Do disparo ao ganho (periodo A)" in titulos and "Conversao por semana de disparo" not in titulos
    assert "Agenda: do clique ao comparecimento (periodo A)" in titulos
    assert "Abriram a agenda" not in titulos  # clique nao e agendamento
    funil = next(c for linha in painel.linhas[1:] for c in linha if c.titulo == "Do disparo ao ganho (periodo A)")
    assert all(str(v).startswith("=") for linha in funil.bloco()[1:] for v in linha[1:])  # tudo vivo


def test_por_executivo_conta_parados_avanco_e_sem_dono():
    import datetime
    import sync_incentivador as si
    hoje = datetime.date(2026, 11, 16)
    cards = {
        "1": {"estagio": "appointmentscheduled", "dono": "", "criado": "2026-11-01", "entrou_estagio": "2026-11-01T10:00:00Z"},
        "2": {"estagio": "appointmentscheduled", "dono": "9", "criado": "2026-11-14", "entrou_estagio": "2026-11-14T10:00:00Z"},
        "3": {"estagio": "1246562476", "dono": "9", "criado": "2026-11-01", "entrou_estagio": "2026-11-05T10:00:00Z"},
        "4": {"estagio": "closedlost", "dono": "9", "criado": "2026-10-01", "entrou_estagio": "2026-10-02T10:00:00Z"},
    }
    linhas = si.por_executivo(cards, {"9": "Ana"}, hoje)
    assert linhas[0] == ["Ana", 3, 1, 0, 2, 1, 0, 1, 1 / 3]
    assert linhas[1] == [si.SEM_DONO, 1, 1, 1, 15, 0, 0, 0, 0.0]


def test_painel_com_executivos_mostra_tabela_de_cobranca():
    import datetime
    import sync_incentivador as si
    hs = {"total_automatize": 1, "total_executivo": 2, "rows": []}
    execs = [["Ana", 3, 1, 0, 2, 1, 0, 1, 1 / 3], [si.SEM_DONO, 1, 1, 1, 15, 0, 0, 0, 0.0]]
    painel, _, _ = si.montar_painel({}, hs, datetime.datetime(2026, 11, 16, 9), execs)
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert any(t.startswith("Cards da Brenda por executivo") for t in titulos)
    assert not any("Agendamento" in str(t) for t in titulos)
    assert "Cards sem executivo dono (hoje)" in titulos
    assert "Reunioes de cards da Automatize (desde o inicio)" in titulos and "Card ate reuniao" not in titulos
    assert not any(t.startswith("A Brenda esta disparando") for t in titulos)  # alerta mora na Brenda e na Visao Geral


def test_card_sem_contato_sai_do_funil_mas_volta_para_a_conta_de_cards():
    """Card de 25/11: da Automatize em Reuniao agendada sem contato ligado conta como reuniao da Brenda."""
    import sync_incentivador as si
    ligados, sem = si.separar_cards([("l1", "d1"), (None, "d2"), ("l3", "d3")])
    assert ligados == {"l1": "d1", "l3": "d3"} and sem == ["d2"]
    cards = {"d1": {"estagio": "x", "dono": "", "criado": "", "entrou_estagio": "", "passou_reuniao": False},
             "d2": {"estagio": "1246562476", "dono": "", "criado": "", "entrou_estagio": "", "passou_reuniao": True}}
    linhas = si.por_executivo(cards, {}, None)
    assert sum(r[5] for r in linhas) == 1  # a reuniao do card sem contato conta
