# -*- coding: utf-8 -*-
"""
Aviso de "venceu" segurado nas festas.

O prazo anual vence em 31/12. Sem esta regra, a regua mandaria o lote de "venceu"
em 01/01/2027, no feriado. O aviso volta sozinho em 05/01/2027, sem ninguem
precisar religar.
"""
import datetime as dt

import pytest

import regua_expiracao as regua

TODOS = ["d30", "d15", "d7", "expirado"]


class _Doc:
    def __init__(self, id_, dados):
        self.id, self._dados = id_, dados

    def to_dict(self):
        return dict(self._dados)


class _Banco:
    """Firestore de mentira: so o que `coletar` usa."""
    def __init__(self, **colecoes):
        self._colecoes = colecoes

    def collection(self, nome):
        docs = [_Doc(i, d) for i, d in self._colecoes.get(nome, {}).items()]
        return type("Colecao", (), {"stream": lambda _self: iter(docs)})()


def _banco(**vencimentos):
    return _Banco(
        users={"dono": {"email": "pessoa@exemplo.com", "name": "Maria"}},
        projects={i: {"status": "Disponível", "ownerId": "dono", "title": i,
                      "cacExpirationDate": data} for i, data in vencimentos.items()},
    )


def _fila(banco, hoje):
    return {c["project_id"]: c["toque"]
            for c in regua.coletar(banco, hoje, regua.toques_do_dia(TODOS, hoje))}


@pytest.mark.parametrize("hoje", [
    dt.date(2026, 12, 23), dt.date(2027, 1, 1), dt.date(2027, 1, 4),
])
def test_expirado_fica_de_fora_ate_a_volta(hoje):
    assert regua.toques_do_dia(TODOS, hoje) == ["d30", "d15", "d7"]


@pytest.mark.parametrize("hoje", [dt.date(2027, 1, 5), dt.date(2027, 6, 1)])
def test_expirado_volta_sozinho(hoje):
    assert regua.toques_do_dia(TODOS, hoje) == TODOS


def test_lote_de_24_12_continua_saindo():
    assert _fila(_banco(ano="2026-12-31"), dt.date(2026, 12, 24)) == {"ano": "d7"}


def test_quem_venceu_na_virada_so_recebe_em_05_01():
    banco = _banco(ano="2026-12-31")
    assert _fila(banco, dt.date(2027, 1, 1)) == {}
    assert _fila(banco, dt.date(2027, 1, 5)) == {"ano": "expirado"}


def test_ninguem_perde_o_aviso_por_causa_da_espera():
    """Quem venceu no primeiro dia segurado ainda esta na janela quando o aviso volta."""
    banco = _banco(primeiro="2026-12-22")
    assert _fila(banco, regua.EXPIRADO_VOLTA_EM) == {"primeiro": "expirado"}


def test_nao_altera_a_lista_recebida():
    pedidos = list(TODOS)
    regua.toques_do_dia(pedidos, dt.date(2026, 12, 24))
    assert pedidos == TODOS
