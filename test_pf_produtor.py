"""Testes da prospeccao de produtores da Primeira Fila (sem banco)."""

import datetime

import dashboard_painel as dp
import painel_filtros as fl
import pf_produtor as pp

D = datetime.date(2026, 11, 20)
HOJE = D + datetime.timedelta(days=3)


def test_cadastro_conta_como_clique_e_canal_combina_email_e_whatsapp():
    linhas = pp.linhas([(D, "Rouanet", "sp", True, True, False, True, False),
                        (D, None, None, True, False, False, False, True)])
    por = {tuple(l[1:4]): l[4:] for l in linhas}
    assert por[("Rouanet", "SP", "E-mail e WhatsApp")] == [1, 1, 1, 1, 1, 0]
    assert por[("sem lei", "sem UF", "E-mail")] == [1, 1, 0, 0, 0, 1]


def test_blocos_devolvem_base_e_resumo_do_produtor():
    painel = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", HOJE, [fl.campo_lista("cidade", "Cidade", ["Rio"])])
    dados = {"produtor_linhas": [(D, "Rouanet", "RJ", True, False, True, True, False),
                                 (D, "Rouanet", "RJ", True, False, False, False, False)],
             "produtor_fila": {"total": 1235, "abordados": 2, "com_telefone": 982}}
    pl, resumo = pp.blocos(painel, ctl, dados)
    assert resumo == {"pf_produtor_abordados": 2, "pf_produtor_clicaram": 1, "pf_produtor_cadastros": 1}
    cartoes = {c.titulo: c.valor for linha in painel.linhas for c in linha if isinstance(c, dp.Cartao)}
    assert cartoes["Ainda nao abordados (hoje)"] == 1233
    assert len(pl) == 1


def test_falha_do_email_de_prospeccao_vai_para_o_resumo():
    """11/12: a caixa de envio da prospeccao travou em 26/11 (erro 535) e tudo saia como `falhou`."""
    painel = dp.Painel("Primeira Fila", "t", "s")
    ctl = fl.controles("Primeira Fila", HOJE, [fl.campo_lista("cidade", "Cidade", ["Rio"])])
    dados = {"produtor_linhas": [], "produtor_fila": {"total": 0, "abordados": 0, "com_telefone": 0},
             "prospeccao_email_7d": {"falhas": 23, "tentativas": 23}}
    _, resumo = pp.blocos(painel, ctl, dados)
    assert resumo["pf_prospeccao_falhas_7d"] == 23 and resumo["pf_prospeccao_tentativas_7d"] == 23
    assert "resultado = 'falhou'" in pp.CONSULTA_FALHAS and "interval '7 days'" in pp.CONSULTA_FALHAS


def test_coletar_le_falhas_sem_dado_pessoal():
    class Cur:
        def __init__(self):
            self.sqls, self.respostas = [], [[], (10, 2, 5), (3, 4)]

        def execute(self, sql, *a):
            self.sqls.append(sql)

        def fetchall(self):
            return self.respostas.pop(0)

        def fetchone(self):
            return self.respostas.pop(0)
    cur = Cur()
    dados = pp.coletar(cur)
    assert dados["prospeccao_email_7d"] == {"falhas": 3, "tentativas": 4}
    assert not any("email," in s or "nome" in s for s in cur.sqls[2:])
