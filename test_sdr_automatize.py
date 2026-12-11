import datetime

import sdr_automatize as sdra

D = datetime.date


def _envio(lead, dia, canal="email", **marcas):
    e = {"lead_id": lead, "dia": dia, "canal": canal}
    e.update({m: marcas.get(m, False) for m in sdra.MARCAS})
    return e


def test_por_lead_junta_envios_e_guarda_primeiro_disparo():
    leads = sdra.por_lead([_envio("a", D(2026, 11, 5), clicou=True),
                           _envio("a", D(2026, 11, 3), canal="whatsapp", respondeu=True),
                           _envio("b", D(2026, 11, 4))])
    a = leads["a"]
    assert a["dia"] == D(2026, 11, 3) and a["canais"] == {"email", "whatsapp"}
    assert a["clicou"] and a["respondeu"] and not leads["b"]["clicou"]


def test_por_semana_separa_email_e_whatsapp():
    envios = [_envio("a", D(2026, 11, 10)), _envio("b", D(2026, 11, 11), "whatsapp"), _envio("c", D(2026, 11, 2))]
    assert sdra.por_semana(envios, D(2026, 11, 12), n=2) == [["02/11", 1, 0], ["09/11", 1, 1]]


def test_por_dia_preenche_dias_sem_envio_com_zero():
    linhas = sdra.por_dia([_envio("a", D(2026, 11, 12))], D(2026, 11, 12), n=3)
    assert linhas == [["10/11", 0, 0], ["11/11", 0, 0], ["12/11", 1, 0]]


def test_ultimo_disparo():
    assert sdra.ultimo_disparo([_envio("a", D(2026, 10, 28)), _envio("b", None)]) == D(2026, 10, 28)
    assert sdra.ultimo_disparo([]) is None


def test_coorte_conta_por_semana_do_primeiro_disparo():
    leads = {"a": {"dia": D(2026, 11, 10), "x": True}, "b": {"dia": D(2026, 11, 11), "x": False},
             "c": {"dia": D(2026, 11, 3), "x": True}}
    linhas = sdra.coorte(leads, D(2026, 11, 12), ["x"], n=2)
    assert linhas == [["02/11", 1, 1, 1.0], ["09/11", 2, 1, 0.5]]


class _Cursor:
    def __init__(self, linhas):
        self.linhas = linhas

    def execute(self, *a):
        pass

    def fetchall(self):
        return self.linhas


class _Conn:
    def __init__(self, linhas):
        self.linhas = linhas

    def cursor(self):
        return _Cursor(self.linhas)


def test_fila_do_dia_separa_enviados_e_espera_com_canal_mais_comum():
    fila = sdra.fila_do_dia(_Conn([("elaboracao", "fila", "whatsapp", 230, 230), ("elaboracao", "adiado", "email", 9, 9),
                                   ("incentivador", "enviado", "email", 8, 8)]))
    assert fila["elaboracao"] == {"enviados": 0, "na_fila": 239, "canal_fila": "whatsapp"}
    assert fila["incentivador"] == {"enviados": 8, "na_fila": 0, "canal_fila": ""}


def test_fila_conta_pessoas_e_nao_vagas_do_plano():
    """Auditoria de 26/11: o plano tem uma vaga por lead x canal. Em 27/11 eram 1.405 vagas para 838 pessoas
    na Elaboracao; a 5a coluna da consulta conta cada lead uma vez so."""
    fila = sdra.fila_do_dia(_Conn([("elaboracao", "fila", "email", 614, 614), ("elaboracao", "fila", "whatsapp", 758, 200),
                                   ("elaboracao", "planejado", "whatsapp", 4, 0),
                                   ("aprovado_selfservice", "enviado_n8n", "email", 1, 1)]))
    assert fila["elaboracao"] == {"enviados": 0, "na_fila": 814, "canal_fila": "whatsapp"}
    assert fila["aprovado_selfservice"] == {"enviados": 0, "na_fila": 0, "canal_fila": ""}
    assert "count(*) filter (where primeira)" in sdra.CONSULTA_FILA


def test_repassado_ao_n8n_nao_conta_como_enviado_nem_como_fila():
    """Rodada 2 de 11/12: `enviado_n8n` no WhatsApp e numero sem WhatsApp que o n8n descartou; no e-mail a vaga
    voltou ao plano e saiu depois como `enviado`. Somar inflaria o envio."""
    fila = sdra.fila_do_dia(_Conn([("elaboracao", "enviado", "whatsapp", 2, 2),
                                   ("elaboracao", "enviado_n8n", "whatsapp", 3, 3),
                                   ("elaboracao", "fila", "email", 4, 4)]))
    assert fila["elaboracao"] == {"enviados": 2, "na_fila": 4, "canal_fila": "email"}
    assert "when 'enviado_n8n' then 2" in sdra.CONSULTA_FILA


def test_vagas_de_whatsapp_gastas_com_numero_sem_whatsapp():
    assert sdra.vagas_whatsapp(_Conn([(25, 13)]), D(2026, 12, 11)) == (25, 13)
    assert sdra.vagas_whatsapp(_Conn([(None, None)]), D(2026, 12, 11)) == (0, 0)
    sql = sdra.CONSULTA_VAGAS_WHATSAPP
    assert "status = 'enviado_n8n'" in sql and "->>'sem_whatsapp_valido'" in sql
    assert "l.nome" not in sql and "l.email" not in sql and "telefone" not in sql


def test_visita_real_usa_o_corte_de_15_min_e_ignora_teste():
    assert sdra.leads_visita_real(_Conn([("u-1",), ("u-2",)])) == frozenset({"u-1", "u-2"})
    sql = sdra.CONSULTA_VISITA_REAL
    assert "interval '15 minutes'" in sql and "<> 'teste'" in sql and "not exists" in sql


def test_agenda_le_so_os_executivos_ativos():
    assert sdra.agenda_executivos_ativos(_Conn([["teo", "Teo", "x"]])) == [("teo", "Teo", "x")]
    assert sdra.CONSULTA_AGENDA_EXECUTIVOS.endswith("where ativo")


def test_clique_real_e_15_min_depois_do_envio_nas_duas_consultas():
    assert sdra.MARCAS[-1] == "clicou_real"
    assert "coalesce(clicou_em > enviado_em + interval '15 minutes', false), fonte_slug" in sdra.CONSULTA
    assert "coalesce(e.clicou_em > e.enviado_em + interval '15 minutes', false), l.origem" in sdra.CONSULTA_FRENTES


def test_consultas_trazem_as_etapas_da_agenda_na_ordem_das_marcas():
    for m in ("clicou_agendar", "pediu_horario", "compareceu"):
        assert m in sdra.MARCAS
    import re
    trio = "clicou_agendar_em is not null, agendamento_pedido_em is not null, compareceu_em is not null"
    for consulta in (sdra.CONSULTA, sdra.CONSULTA_FRENTES):
        consulta = re.sub(r"\be\.", "", consulta)
        assert consulta.index("bounce_em is not null,") < consulta.index(trio)


def test_fonte_vazia_vem_da_origem_do_lead_e_lead_de_teste_fica_fora():
    """Auditoria de 26/11: 240 envios da Elaboracao sem fonte eram da planilha da Kiwify (leads.origem)."""
    marcas = (False,) * len(sdra.MARCAS)
    kiwify = sdra.envio_da_linha(("elaboracao", D(2026, 11, 20), "email", None) + marcas + ("kiwify-aprovai", "id-1"))
    assert kiwify["fonte"] == "Kiwify (planilha importada)" and "origem" not in kiwify
    assert kiwify["lead_hash"] == sdra.hash_lead("id-1") and "lead_id" not in kiwify
    outra = sdra.envio_da_linha(("elaboracao", D(2026, 11, 20), "email", None) + marcas + ("xpto", "id-2"))
    assert outra["fonte"] is None  # origem desconhecida segue "sem fonte"
    salic = sdra.envio_da_linha(("elaboracao", D(2026, 11, 20), "email", "salic") + marcas + ("kiwify-aprovai", "id-3"))
    assert salic["fonte"] == "salic"  # fonte_slug do envio manda
    assert "<> all(%s)" in sdra.CONSULTA_FRENTES and sdra.LEADS_TESTE
    assert all(len(i) == 36 for i in sdra.LEADS_TESTE)  # por id (uuid), nunca por nome


def test_cadastro_e_card_so_contam_depois_do_disparo():
    """3 dos 4 cadastros da elaboracao (e 5 dos 52 dos aprovados) eram de quem ja tinha
    conta antes do e-mail. As duas consultas tem que exigir data >= dia do envio."""
    import re
    import sdr_automatize as sdra
    for consulta in (sdra.CONSULTA, sdra.CONSULTA_FRENTES):
        consulta = re.sub(r"\be\.", "", consulta)  # CONSULTA_FRENTES usa o apelido `e` (junta com dados.leads)
        assert "coalesce(cadastro_em::date >= dia, false)" in consulta
        assert "coalesce(card_hubspot_em::date >= dia, false)" in consulta
        assert "cadastro_em is not null" not in consulta
