# -*- coding: utf-8 -*-
"""
Saudacao dos e-mails das reguas.

Em 16/12/2026 a regua de expiracao mandou "Ola, A," para uma produtora cujo nome
comeca com o artigo "A": o nome do cadastro era o da organizacao e a regua pegava
a primeira palavra. Na base de proponentes, a mesma regra gerava "Ola, Associacao," (35
cadastros) e "Ola, Instituto," (26). Quando o nome nao parece de pessoa, a
saudacao fica so "Ola".
"""
import datetime as dt

import pytest

from regua_expiracao import montar_copy, montar_saudacao as saudacao


@pytest.mark.parametrize("nome, esperado", [
    ("Maria Silva", "Olá, Maria"),
    ("MARIA SILVA", "Olá, Maria"),
    ("maria silva", "Olá, Maria"),
    ("José Produções Culturais", "Olá, José"),
    ("Ana", "Olá, Ana"),
    ("McArthur Lima", "Olá, McArthur"),
])
def test_nome_de_pessoa_usa_o_primeiro_nome(nome, esperado):
    assert saudacao(nome) == esperado


@pytest.mark.parametrize("nome", [
    "A Trupe do Bairro",
    "Associação Cultural Vila Nova",
    "ASSOCIACAO DOS AMIGOS DO BAIRRO",
    "Instituto Brincar",
    "Fundação Esporte Vivo",
    "Fundacao Esporte Vivo",
    "Confederação Brasileira de Xadrez",
    "Centro de Memória",
    "Cia. de Teatro Andante",
    "Grupo Teatral Lume",
    "Coletivo Ocupa",
    "Produtora Imagem",
    "Escola de Samba Unidos",
    "No Ritmo da Rua",
    "E Cultura",
    "B. Souza",
    "R.G.S Eventos",
])
def test_nome_de_organizacao_ou_inicial_fica_so_ola(nome):
    assert saudacao(nome) == "Olá"


@pytest.mark.parametrize("nome", ["", "   ", None])
def test_sem_nome_fica_so_ola(nome):
    assert saudacao(nome) == "Olá"


def test_email_da_regua_de_expiracao_nao_cumprimenta_a_organizacao_pelo_artigo():
    _, html = montar_copy("d15", "A Trupe do Bairro", "Leitura na Praça - 2a edição",
                          15, dt.date(2026, 12, 31))
    assert "Olá,</p>" in html
    assert "Olá, A," not in html
