import datetime

import dashboard_painel as dp
import painel_filtros as fl
import pf_origem as po

D = datetime.date(2026, 12, 4)


def reg(dia=D, src="meta", clique=False, email=True, conta="abcd1234", espacos=1, fotos=1, preco=1, agenda=1,
        doc=True, receb=True, guia=1, pedidos=0, protocolos="PF-2026-0001", medium="cpc", anfitriao=True,
        hospede=False, reservou=False, hunter=False, campanha=None):
    return (dia, src, medium, campanha, clique, email, conta, espacos, fotos, preco, agenda, doc, receb, guia, pedidos,
            protocolos, anfitriao, hospede, reservou, hunter)


def test_origem_separa_clique_no_anuncio_do_link_com_utm():
    assert po.origem("meta", True) == po.CLIQUE_META
    assert po.origem("Facebook", False) == po.LINK_COMERCIAL
    assert po.origem(None, True) == po.CLIQUE_META
    assert po.origem("", False) == po.SEM_UTM
    assert po.origem("ig", True) == "Instagram"
    assert po.origem("whatsapp", False) == "WhatsApp"


def test_utm_comercial_e_link_lead_viram_um_rotulo_so():
    assert po.origem("comercial", False, "whatsapp") == po.LINK_COMERCIAL
    assert po.origem("meta", False, "cpc") == po.LINK_COMERCIAL


def test_disparo_do_hunter_tem_rotulo_proprio_por_canal():
    assert po.origem("whatsapp", False, "disparo") == po.HUNTER_WHATSAPP == "Hunter (WhatsApp)"
    assert po.origem("email", False, "Disparo") == po.HUNTER_EMAIL == "Hunter (e-mail)"
    assert po.origem("whatsapp", False, "social") == "WhatsApp"
    assert po.origem("email", False, "disparo", "espacos") == po.HUNTER_EMAIL


def test_email_de_prospeccao_de_produtores_nao_e_hunter():
    """Mesma UTM do Hunter (email/disparo); so a campanha salic_produtor separa (email-prospeccao.ts da PF)."""
    assert po.origem("email", False, "disparo", "salic_produtor") == po.PROSPECCAO_PRODUTOR
    assert po.origem("email", False, "disparo", "SALIC_PRODUTOR ") == po.PROSPECCAO_PRODUTOR
    assert fl.seguro(po.PROSPECCAO_PRODUTOR)
    assert "o.utm_campaign" in po.CONSULTA


def test_linhas_levam_a_campanha_para_a_origem():
    consulta = [reg(conta="a", src="email", medium="disparo", campanha="salic_produtor"),
                reg(conta="b", src="email", medium="disparo", campanha="espacos")]
    cab = po.BASE.cabecalho
    assert {l[cab.index("Origem")] for l in po.linhas(consulta)} == {po.PROSPECCAO_PRODUTOR, po.HUNTER_EMAIL}


def test_tipo_de_conta_anfitriao_exige_espaco():
    assert po.tipo_conta(2, True, True, True) == "espaco"
    assert po.tipo_conta(0, True, False, False) == "iniciou"
    assert po.tipo_conta(0, False, False, False) == "iniciou"  # conta Google sem aceite gravado: entrou por /conta
    assert po.tipo_conta(0, True, True, False) == "iniciou"  # aceitou os dois termos e nao reservou
    assert po.tipo_conta(0, False, True, False) == "so_reserva"
    assert po.tipo_conta(0, True, False, True) == "so_reserva"  # reservou e nao tem espaco


def test_origem_desconhecida_nao_quebra_formula():
    assert po.origem('x";=IMPORTXML("a', False) == "Outra utm"
    assert po.origem("google", False) == "Google"


def test_passos_completos_so_com_os_8():
    p = po.passos(True, 1, 1, 1, 1, True, True, 1, 0)
    assert p["completos"] == 1 and p["conta"] == 1 and p["pedidos"] == 0
    assert po.passos(True, 1, 1, 1, 1, True, False, 1, 0)["completos"] == 0


def test_onde_parou_na_ordem_da_jornada():
    assert po.onde_parou(po.passos(False, 0, 0, 0, 0, False, False, 0, 0)) == "Nao confirmou o e-mail"
    assert po.onde_parou(po.passos(True, 0, 0, 0, 0, False, False, 0, 0)) == "Entrou e nao cadastrou espaco"
    assert po.onde_parou(po.passos(True, 3, 3, 0, 3, True, False, 3, 0)) == "Falta: Preco, Pix ou conta"
    assert po.onde_parou(po.passos(True, 1, 1, 1, 1, True, True, 1, 0)).startswith("Fez os 8 passos")
    assert po.onde_parou(po.passos(True, 1, 1, 1, 1, True, True, 1, 2)) == "Recebeu pedido de cliente"


def test_linhas_somam_por_dia_e_origem():
    consulta = [reg(clique=True, conta="a"), reg(clique=False, conta="b", receb=False),
                reg(src=None, conta="c", espacos=0, fotos=0, preco=0, agenda=0, guia=0, doc=False, receb=False)]
    linhas = po.linhas(consulta)
    cab = po.BASE.cabecalho
    por = {l[cab.index("Origem")]: l for l in linhas}
    assert set(por) == {po.CLIQUE_META, po.LINK_COMERCIAL, po.SEM_UTM}
    assert por[po.LINK_COMERCIAL][cab.index("Os 8 passos")] == 0
    assert por[po.CLIQUE_META][cab.index("Os 8 passos")] == 1
    assert por[po.SEM_UTM][cab.index("Espaco cadastrado")] == 0


def test_linhas_separam_tipo_de_conta_hunter_e_clique():
    sem = dict(espacos=0, fotos=0, preco=0, agenda=0, guia=0, doc=False, receb=False)
    consulta = [reg(conta="a", hunter=True), reg(conta="b", **sem), reg(conta="c", anfitriao=False, hospede=True, **sem),
                reg(conta="d", src=None, clique=True, **sem), reg(conta="e", src="ig", clique=True, **sem)]
    linhas = po.linhas(consulta)
    cab = po.BASE.cabecalho
    total = {c: sum(l[cab.index(c)] for l in linhas) for c in cab[2:]}
    assert total["Contas criadas"] == 5
    assert total["Espaco cadastrado"] == 1 and total[po.ROTULO_INICIOU] == 3 and total[po.ROTULO_SO_RESERVA] == 1
    assert total[po.ROTULO_HUNTER] == 1
    assert total[po.ROTULO_CLIQUE] == 1  # link da bio do Instagram tambem leva fbclid: nao e clique no anuncio


def test_lista_so_contas_com_utm_mais_nova_primeiro_e_sem_pii():
    consulta = [reg(conta="velha123", dia=datetime.date(2026, 11, 25)), reg(conta="nova4567", espacos=0, fotos=0,
                preco=0, agenda=0, guia=0, protocolos=None), reg(src=None, conta="semutm00")]
    lista = po.lista(consulta)
    assert [l[0] for l in lista] == ["nova4567", "velha123"]
    assert lista[0][3] == "Nenhum" and lista[0][4] == "Entrou e nao cadastrou espaco"
    assert lista[1][1] == "25/11/26"
    import sync
    assert not sync.pii_scan(po.CAB_LISTA, lista)


def test_blocos_entram_na_aba_com_o_campo_de_origem():
    consulta = [reg(clique=True), reg(conta="b")]
    ol = po.linhas(consulta)
    ctl = fl.controles("Teste", D, [po.campo(ol)])
    painel = dp.Painel("Teste", "t", "s")
    painel.linha(ctl)
    po.blocos(painel, ctl, ol, consulta)
    titulos = [getattr(c, "titulo", "") for linha in painel.linhas for c in linha]
    assert any("Anfitriao por origem" in t for t in titulos)
    assert any("Onde parou" in t for t in titulos)
    for rotulo in ("Contas criadas", po.ROTULO_COM_ESPACO, po.ROTULO_INICIOU, po.ROTULO_SO_RESERVA,
                   po.ROTULO_HUNTER):
        assert rotulo in titulos, rotulo


def test_cartao_de_clique_no_anuncio_ignora_o_filtro_de_origem():
    ctl = fl.controles("Teste", D, [po.campo(po.linhas([reg()]))])
    cartao = po.cartao_clique(ctl)
    assert cartao.titulo == "Contas com clique no anuncio"
    assert "base_pf_origem" in cartao.fa
    assert ctl.ref("origem_conta") not in cartao.fa


def test_criterio_do_guia_e_um_so():
    for trecho in ("pausado", "revisao_oculto", "fora_busca_ate", "aprovacao", "%(ocultos)s", "fotos_espacos",
                   "bloqueio_status", "revisoes_anuncios", "'suspenso_equipe'", "'liberado_equipe'"):
        assert trecho in po.GUIA, trecho
    assert "no_guia as" not in po.CONSULTA and "from no_guia" in po.CONSULTA  # o CTE vive na BASE do sync, para o painel inteiro usar o mesmo


def test_sem_dados_nao_cria_bloco():
    ctl = fl.controles("Teste", D)
    painel = dp.Painel("Teste", "t", "s")
    po.blocos(painel, ctl, [], [])
    assert not painel.linhas


def test_rotulos_passam_no_padrao_de_formula():
    for rotulo in (po.SEM_UTM, po.CLIQUE_META, po.LINK_COMERCIAL, po.HUNTER_WHATSAPP, po.HUNTER_EMAIL):
        assert fl.seguro(rotulo), rotulo


def test_rotulo_do_filtro_avisa_que_vale_so_para_contas():
    campo = po.campo([])
    assert campo.rotulo == po.ROTULO_FILTRO
    assert len(po.ROTULO_FILTRO) <= 30  # cabe nas 2 colunas do filtro
