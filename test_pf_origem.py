import datetime

import dashboard_painel as dp
import painel_filtros as fl
import pf_origem as po

D = datetime.date(2026, 12, 4)


def reg(dia=D, src="meta", clique=False, email=True, conta="abcd1234", espacos=1, fotos=1, preco=1, agenda=1,
        doc=True, receb=True, guia=1, pedidos=0, protocolos="PF-2026-0001"):
    return (dia, src, clique, email, conta, espacos, fotos, preco, agenda, doc, receb, guia, pedidos, protocolos)


def test_origem_separa_clique_no_anuncio_do_link_com_utm():
    assert po.origem("meta", True) == po.CLIQUE_META
    assert po.origem("Facebook", False) == po.LINK_META
    assert po.origem(None, True) == po.CLIQUE_META
    assert po.origem("", False) == po.SEM_UTM
    assert po.origem("ig", True) == "Instagram"
    assert po.origem("whatsapp", False) == "WhatsApp"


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
    assert set(por) == {po.CLIQUE_META, po.LINK_META, po.SEM_UTM}
    assert por[po.LINK_META][cab.index("Os 8 passos")] == 0
    assert por[po.CLIQUE_META][cab.index("Os 8 passos")] == 1
    assert por[po.SEM_UTM][cab.index("Espaco cadastrado")] == 0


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


def test_sem_dados_nao_cria_bloco():
    ctl = fl.controles("Teste", D)
    painel = dp.Painel("Teste", "t", "s")
    po.blocos(painel, ctl, [], [])
    assert not painel.linhas


def test_rotulos_passam_no_padrao_de_formula():
    for rotulo in (po.SEM_UTM, po.CLIQUE_META, po.LINK_META):
        assert fl.seguro(rotulo), rotulo


def test_rotulo_do_filtro_avisa_que_vale_so_para_contas():
    campo = po.campo([])
    assert campo.rotulo == po.ROTULO_FILTRO
    assert len(po.ROTULO_FILTRO) <= 30  # cabe nas 2 colunas do filtro
