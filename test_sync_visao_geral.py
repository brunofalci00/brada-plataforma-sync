import datetime

import sync_visao_geral as vg

AGORA = datetime.datetime(2026, 11, 12, 10, 0)


def _resumo():
    r = {
        "plataforma_aptos": 390, "comunidade_membros": 131, "incentivador_pipeline_reuniao": 151,
        "aprovai_mrr": 89.0, "pf_valor_pago": 2000.0, "pf_comissao_mes": 200.0,
        "incentivador_disparados": 632, "incentivador_engajaram": 64, "incentivador_cards": 119, "incentivador_reuniao": 0, "incentivador_cards_reuniao": 1,
        "elaboracao_disparados": 707, "elaboracao_engajaram": 40, "elaboracao_assinantes": 0, "aprovai_assinantes": 0,
        "aptos_sdr_disparados": 1986, "aptos_sdr_cadastros": 59, "aptos_sdr_aptos": 17,
        "plataforma_novos_cadastros": 156, "plataforma_novos_aptos": 57,
        "comunidade_visitantes_30d": 480, "comunidade_login_30d": 120, "comunidade_voltaram_30d": 31, "comunidade_primeira_acao": 84,
        "aprovai_visitas": 130, "aprovai_leads": 1, "aprovai_checkout": 4, "aprovai_compras": 2, "pf_cliques_total": 882, "pf_jornada_visitas": 21,
        "pf_jornada_pag_espaco": 10, "pf_pedidos": 0, "pf_reservas_pagas": 0,
        "pf_produtor_abordados": 59, "pf_cliques_30d": 813, "pf_conversas_30d": 0,
        "incentivador_cards_parados": 119, "incentivador_cards_sem_dono": 55, "plataforma_a_reativar": 49,
        "plataforma_rascunhos_perto": 228, "pf_produtor_clicaram": 0, "pf_produtor_cadastros": 0,
    }
    for chave, dias in (("incentivador", 6), ("elaboracao", 0), ("plataforma", 1)):
        r[f"brenda_{chave}_dias_sem_envio"], r[f"brenda_{chave}_envios_7d"] = dias, 10
        r[f"brenda_{chave}_email_envios_7d"], r[f"brenda_{chave}_email_devolvidos_7d"] = 10, 0
    r.update(brenda_whatsapp_vagas_7d=0, brenda_whatsapp_sem_numero_7d=0, incentivador_agenda_exec_fora=0,
             pf_prospeccao_falhas_7d=0, pf_prospeccao_tentativas_7d=0)
    return r


def _componente(painel, titulo):
    return next(c for linha in painel.linhas for c in linha if getattr(c, "titulo", "").startswith(titulo))


def test_visao_geral_cartoes_alerta_e_funil_por_produto():
    painel, faltando = vg.montar_painel(_resumo(), AGORA)
    assert faltando == []
    assert len(painel.linhas) == 5 and len(painel.linhas[0]) == 5  # +2: custo de IA (custos_ia.py)
    funil = _componente(painel, "Funil de cada produto")
    assert len(funil.linhas) == len(vg.PRODUTOS) and funil.gradiente == ()


def test_reunioes_separam_hubspot_da_brenda():
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    assert _componente(painel, "Reunioes: todas as origens").valor == 151
    assert _componente(painel, "Reunioes: vindas da Brenda").valor == 0


def test_reuniao_da_brenda_so_conta_lead_que_ela_disparou():
    """Auditoria 26/11: o card sem contato (25/11) nao veio do fluxo da Brenda e nao pode virar reuniao dela
    sobre quem clicou. Cartao e funil leem a reuniao do funil por lead, nao a soma por card."""
    r = dict(_resumo(), incentivador_reuniao=2, incentivador_cards_reuniao=3)
    painel, _ = vg.montar_painel(r, AGORA)
    assert _componente(painel, "Reunioes: vindas da Brenda").valor == 2
    inc = next(l for l in _componente(painel, "Funil de cada produto").linhas if l[1] == "Brenda -> incentivadores")
    assert inc[5] == "2 reunioes (3,1%)"  # 2 de 64 que responderam ou clicaram sem robo
    assert "incentivador_cards_reuniao" not in vg.chaves_usadas()


def test_receita_digital_soma_aprovai_e_primeira_fila():
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    assert _componente(painel, "Receita do mes").valor == 289.0  # GMV fica de fora


def test_etapas_escritas_com_percentual_sobre_a_anterior_e_periodo():
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    linhas = {l[1]: l for l in _componente(painel, "Funil de cada produto").linhas}
    inc = linhas["Brenda -> incentivadores"]
    assert inc[2] == "desde 01/09" and inc[3].endswith("disparados") and "(" in inc[4]
    assert inc[4].startswith("64 responderam/clicaram (sem robo)")  # clique do robo de e-mail nao e interesse
    plat = linhas["Plataforma, todas as origens"]
    assert plat[4] == "" and round(plat[6], 4) == round(57 / 156, 4)


def test_uma_linha_por_publico_sem_repetir_a_brenda():
    """Revisao do Bruno (25/11): proponente plataforma e elaboracao tinham a linha da Brenda e a do produto."""
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    publicos = [l[0] for l in _componente(painel, "Funil de cada produto").linhas]
    assert publicos.count("Proponente plataforma") == 1 and publicos.count("Proponente elaboracao") == 1
    assert publicos.count("Primeira Fila") == 2  # anfitriao e produtor sao publicos diferentes
    assert not any("ONG" in str(c) for l in _componente(painel, "Funil de cada produto").linhas for c in l)


def test_precisa_de_acao_agir_vem_primeiro():
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    linhas = _componente(painel, "O que fazer agora").linhas
    alerta = {l[0]: l for l in linhas}
    assert alerta["Brenda: disparos para Incentivador"][-1] == "Agir"
    assert alerta["Brenda: disparos para Elaboracao"][-1] == "Em dia"
    assert any(k.startswith("Primeira Fila: quem clica") and l[-1] == "Agir" for k, l in alerta.items())
    assert all(len(l) == 4 for l in linhas)  # sem coluna de dono por enquanto
    situacoes = [l[-1] for l in linhas]
    assert situacoes == sorted(situacoes, key=lambda s: s != "Agir")


def test_chave_ausente_vira_zero_e_e_reportada():
    resumo = _resumo()
    del resumo["aprovai_visitas"]
    painel, faltando = vg.montar_painel(resumo, AGORA)
    assert faltando == ["aprovai_visitas"]
    linha = next(l for l in _componente(painel, "Funil de cada produto").linhas if l[1] == "AprovAI (site e app)")
    assert linha[3] == "0 visitas"


def test_foto_da_capacidade_e_da_fila_vai_para_a_aba_brenda():
    import explorar_disparos as ex
    foto = ex.componentes_visao_geral([], {}, AGORA.date())
    painel = ex.montar_painel([[46329, "Incentivador", "E-mail", "salic", 2, 2, 1, 0, 0, 0]], AGORA, foto)
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert painel.aba == "Brenda"
    assert titulos[-1] == "Fila de envio hoje (sem filtro)"
    assert "Capacidade da Brenda por semana (foto de hoje, sem filtro)" in titulos


def test_aprovai_mede_compra_sobre_quem_foi_ao_checkout():
    painel, _ = vg.montar_painel(_resumo(), AGORA)
    linha = next(l for l in _componente(painel, "Funil de cada produto").linhas if l[1] == "AprovAI (site e app)")
    assert linha[4] == "4 foram ao checkout (3,1%)" and linha[5] == "2 compraram (50%)"


def test_frente_da_brenda_sem_dado_vira_alerta():
    resumo = _resumo()
    del resumo["brenda_plataforma_dias_sem_envio"]
    painel, _ = vg.montar_painel(resumo, AGORA)
    alerta = {l[0]: l for l in _componente(painel, "O que fazer agora").linhas}
    assert alerta["Brenda: disparos para Plataforma"][-1] == "Agir"


def test_numero_velho_aparece_no_rodape():
    painel, _ = vg.montar_painel(_resumo(), AGORA, velhas=["aprovai_mrr"])
    assert "ATENCAO: 1 numero" in painel.rodape


def test_chaves_usadas_cobrem_tudo_que_a_visao_geral_le():
    _, faltando = vg.montar_painel({}, AGORA)
    assert set(faltando) <= vg.chaves_usadas() and "elaboracao_cadastros" not in vg.chaves_usadas()


def test_uma_unidade_fica_no_singular():
    import sync_visao_geral as vg
    assert vg.celula_etapa(1, "reunioes", 222) == "1 reuniao (0,45%)"
    assert vg.celula_etapa(1, "clicaram/responderam") == "1 clicou/respondeu"
    assert vg.celula_etapa(1, "responderam/clicaram (sem robo)") == "1 respondeu/clicou (sem robo)"
    assert vg.celula_etapa(2, "reunioes") == "2 reunioes"
    assert vg.singular("com projeto apto") == "com projeto apto"


def test_queda_de_volume_da_brenda_vira_agir_mesmo_sem_parar():
    import sync_visao_geral as vg
    r = {"brenda_elaboracao_dias_sem_envio": 0, "brenda_elaboracao_envios_7d": 30,
         "brenda_elaboracao_envios_7d_antes": 175}
    linha = next(l for l in vg.linhas_alerta(lambda k: r.get(k, 0), r) if "Elaboracao" in l[0])
    assert linha[-1] == "Agir" and "175 na anterior" in linha[1]
    assert not vg.caiu_pela_metade(5, 12)  # semana anterior pequena demais para alertar
    assert not vg.caiu_pela_metade(100, 175)


def test_resumo_traz_a_semana_anterior():
    import datetime
    import explorar_disparos as ed
    import sdr_automatize as sdr
    hoje = datetime.date(2026, 11, 24)
    envios = [{"modalidade": sdr.APTOS, "dia": hoje - datetime.timedelta(days=d)} for d in (1, 8, 9, 13, 14, 20)]
    out = ed.resumo_saude(envios, hoje)
    assert out["brenda_plataforma_envios_7d"] == 1 and out["brenda_plataforma_envios_7d_antes"] == 3


def _alertas(r):
    return {l[0]: l for l in vg.linhas_alerta(lambda k: r.get(k, 0), r)}


def _canal(r, frente, canal, dias, sete, antes, trinta, total=None):
    r.update({f"brenda_{frente}_{canal}_dias_sem_envio": dias, f"brenda_{frente}_{canal}_envios_7d": sete,
              f"brenda_{frente}_{canal}_envios_7d_antes": antes, f"brenda_{frente}_{canal}_envios_30d": trinta})
    if total is not None:
        r[f"brenda_{frente}_{canal}_envios_total"] = total
    return r


def test_email_parado_vira_agir_mesmo_com_o_whatsapp_disparando():
    """11/12: o e-mail da Elaboracao parou em 02/12; o alerta por frente seguia "Em dia" porque o WhatsApp saia."""
    r = {"brenda_elaboracao_dias_sem_envio": 0, "brenda_elaboracao_envios_7d": 5}
    _canal(r, "elaboracao", "email", 7, 0, 7, 157)
    _canal(r, "elaboracao", "whatsapp", 0, 5, 4, 28)
    alerta = _alertas(r)
    assert alerta["Brenda: e-mail para Elaboracao"][-1] == "Agir"
    assert "7 dias uteis sem envio" in alerta["Brenda: e-mail para Elaboracao"][1]
    assert alerta["Brenda: WhatsApp para Elaboracao"][-1] == "Em dia"
    assert "Brenda: disparos para Elaboracao" not in alerta


def test_canal_parado_ha_mais_de_30_dias_nao_some_com_o_outro_canal_ativo():
    """Revisao de 11/12: com o corte de 30 dias, o e-mail da Elaboracao (ultimo envio 02/12) sumiria da lista em
    01/01 com os leads ainda na fila; o WhatsApp da Plataforma (56 dias uteis parado) ja tinha sumido."""
    r = {"brenda_plataforma_dias_sem_envio": 0, "brenda_elaboracao_dias_sem_envio": 0}
    _canal(r, "plataforma", "email", 0, 70, 65, 300, total=2000)
    _canal(r, "plataforma", "whatsapp", 56, 0, 0, 0, total=40)
    _canal(r, "elaboracao", "email", 21, 0, 0, 0, total=397)  # ultimo envio ha 31 dias
    _canal(r, "elaboracao", "whatsapp", 0, 5, 4, 28, total=60)
    alerta = _alertas(r)
    assert alerta["Brenda: WhatsApp para Plataforma"][-1] == "Agir"
    assert "56 dias uteis sem envio" in alerta["Brenda: WhatsApp para Plataforma"][1]
    assert alerta["Brenda: e-mail para Elaboracao"][-1] == "Agir"
    assert alerta["Brenda: e-mail para Plataforma"][-1] == "Em dia"
    assert alerta["Brenda: WhatsApp para Elaboracao"][-1] == "Em dia"


def test_canal_que_nunca_mandou_fica_fora_e_frente_sem_canal_vira_uma_linha():
    r = {"brenda_plataforma_dias_sem_envio": 0, "brenda_incentivador_dias_sem_envio": 40}
    _canal(r, "plataforma", "email", 0, 70, 65, 300, total=2000)
    _canal(r, "plataforma", "whatsapp", 99, 0, 0, 0, total=0)
    _canal(r, "incentivador", "email", 40, 0, 0, 0)  # rodada antiga sem envios_total: vale o de 30 dias
    alerta = _alertas(r)
    assert "Brenda: WhatsApp para Plataforma" not in alerta and alerta["Brenda: e-mail para Plataforma"][-1] == "Em dia"
    assert alerta["Brenda: disparos para Incentivador"][-1] == "Agir"


def test_devolucao_acima_de_5_por_cento_em_7_dias():
    r = {"brenda_incentivador_email_envios_7d": 70, "brenda_incentivador_email_devolvidos_7d": 6,
         "brenda_plataforma_email_envios_7d": 70, "brenda_plataforma_email_devolvidos_7d": 3,
         "brenda_elaboracao_email_envios_7d": 10, "brenda_elaboracao_email_devolvidos_7d": 2}
    alerta = _alertas(r)
    inc = alerta["Brenda: e-mails devolvidos (Incentivador)"]
    assert inc[-1] == "Agir" and inc[1] == "6 de 70 em 7 dias (8,6%)" and inc[2] == "mais de 5% (20+ e-mails)"
    assert alerta["Brenda: e-mails devolvidos (Plataforma)"][-1] == "Em dia"
    assert alerta["Brenda: e-mails devolvidos (Elaboracao)"][-1] == "Em dia"  # 10 e-mails: taxa engana


def test_frente_sem_email_na_semana_nao_tem_linha_de_devolucao():
    assert not any("devolvidos" in k for k in _alertas({}))


def test_vagas_de_whatsapp_gastas_com_numero_sem_whatsapp():
    alerta = _alertas({"brenda_whatsapp_vagas_7d": 25, "brenda_whatsapp_sem_numero_7d": 13})
    linha = alerta["Brenda: vagas de WhatsApp gastas com numero sem WhatsApp"]
    assert linha[1:] == ["13 de 25 vagas em 7 dias", "mais de 20% das vagas", "Agir"]
    assert not any(k.startswith("Brenda: vagas") for k in _alertas({"brenda_whatsapp_vagas_7d": 0}))


def test_agenda_com_executivo_que_saiu_e_prospeccao_da_pf_falhando():
    alerta = _alertas({"incentivador_agenda_exec_fora": 2, "pf_prospeccao_falhas_7d": 23,
                       "pf_prospeccao_tentativas_7d": 23})
    assert alerta["Incentivador: agenda sugere executivo que saiu do HubSpot"][1:] == ["2", "mais de 0", "Agir"]
    pf = alerta["Primeira Fila: e-mails de prospeccao que falharam"]
    assert pf[1:] == ["23 de 23 tentativas em 7 dias", "mais de 0", "Agir"]


def test_chaves_novas_de_saude_estao_nas_usadas():
    usadas = vg.chaves_usadas()
    for k in ("brenda_elaboracao_email_dias_sem_envio", "brenda_elaboracao_whatsapp_envios_30d",
              "brenda_plataforma_whatsapp_envios_total",
              "brenda_incentivador_email_devolvidos_7d", "brenda_whatsapp_sem_numero_7d",
              "incentivador_agenda_exec_fora", "pf_prospeccao_falhas_7d"):
        assert k in usadas


def test_prospeccao_da_pf_sem_tentativas_nao_fica_em_dia():
    alerta = _alertas({"pf_prospeccao_falhas_7d": 0, "pf_prospeccao_tentativas_7d": 0})
    assert "Primeira Fila: e-mails de prospeccao que falharam" not in alerta
    assert alerta["Primeira Fila: e-mails de prospeccao"][1:] == ["sem tentativas em 7 dias", "parado ou sem leitura",
                                                                  "Verificar"]
