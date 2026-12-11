import datetime
import urllib.parse

import pytest

import custos_ia as ci
import painel_filtros as fl
import sync
import sync_visao_geral as vg

BRT = ci.BRT
AGORA = datetime.datetime(2026, 12, 11, 19, 30, tzinfo=BRT)
PLAT, APROV, AUTO = ci.PROJETOS[0][0], ci.PROJETOS[1][0], ci.PROJETOS[2][0]


def _ponto(dia, valor):
    fim = datetime.datetime.combine(dia + datetime.timedelta(days=1), datetime.time(3), tzinfo=datetime.UTC)
    return {"interval": {"endTime": fim.strftime("%Y-%m-%dT%H:%M:%SZ")}, "value": {"int64Value": str(valor)}}


def _serie(modelo, pontos, limite=None):
    labels = {"model": modelo} | ({"limit_name": limite} if limite else {})
    return {"metric": {"labels": labels}, "points": [_ponto(d, v) for d, v in pontos]}


def _fake_get(por_metrica, paginas=False):
    """get_json falso: responde por metrica do filtro; com paginas, divide as series em 2 paginas."""
    chamadas = []

    def get_json(url):
        chamadas.append(url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        metrica = q["filter"][0].split('"')[1]
        series = por_metrica.get(metrica, [])
        if paginas and "pageToken" not in q and len(series) > 1:
            return {"timeSeries": series[:1], "nextPageToken": "p2"}
        if paginas and "pageToken" in q:
            return {"timeSeries": series[1:]}
        return {"timeSeries": series}
    return get_json, chamadas


# ---------- precos ----------

def test_flash_dobra_em_janeiro_de_2027():
    assert ci.preco("gemini-3.8-flash", datetime.date(2026, 12, 31)) == (0.75, 3.75)
    assert ci.preco("gemini-3.8-flash", datetime.date(2027, 1, 1)) == (1.50, 7.50)
    assert ci.preco("gemini-3.6-flash", datetime.date(2027, 1, 1)) == (1.50, 7.50)
    assert ci.preco("gemini-4-carbon", datetime.date(2027, 1, 1)) == (4.00, 20.00)  # sem alta


def test_custo_por_milhao_de_tokens():
    assert ci.custo_usd("gemini-4-carbon", datetime.date(2026, 12, 1), 1_000_000, 1_000_000) == 24.0
    assert ci.custo_usd("gemini-3.8-flash", datetime.date(2026, 11, 1), 2_000_000, 0) == 1.5


def test_modelo_sem_preco_confirmado_fica_vazio_e_marcado():
    assert ci.preco("gemini-2.5-flash", datetime.date(2026, 12, 1)) is None
    assert ci.custo_usd("gemini-2.5-flash", datetime.date(2026, 12, 1), 10, 10) is None
    assert ci.marca_preco("gemini-2.5-flash") == ci.SEM_PRECO


def test_rotulo_do_monitoring_sem_preview_usa_o_preco_do_preview_e_diz_isso():
    assert ci.preco("gemini-3-flash", datetime.date(2026, 12, 1)) == ci.preco("gemini-3-flash-preview",
                                                                              datetime.date(2026, 12, 1))
    assert "gemini-3-flash-preview" in ci.marca_preco("gemini-3-flash")
    assert ci.marca_preco("gemini-4-neon") == ci.TABELA


# ---------- leitura do Monitoring ----------

def test_dia_do_ponto_em_horario_de_brasilia():
    assert ci.dia_do_ponto("2026-12-10T03:00:00Z") == datetime.date(2026, 12, 9)


def test_janela_cobre_mes_atual_e_tres_anteriores_ate_amanha():
    ini, fim = ci.janela(AGORA)
    assert ini == datetime.datetime(2026, 9, 1, tzinfo=BRT)
    assert fim == datetime.datetime(2026, 12, 12, tzinfo=BRT)
    ini, _ = ci.janela(datetime.datetime(2027, 2, 3, tzinfo=BRT))
    assert ini == datetime.datetime(2026, 11, 1, tzinfo=BRT)


def test_url_e_get_de_timeseries_list_nunca_query():
    ini, fim = ci.janela(AGORA)
    url = ci.url_serie(AUTO, ci.METRICA_ENTRADA, ini, fim)
    assert url.startswith(f"https://monitoring.googleapis.com/v3/projects/{AUTO}/timeSeries?")
    assert ":query" not in url
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["aggregation.alignmentPeriod"] == ["86400s"]
    assert q["aggregation.groupByFields"] == ["metric.labels.model", "metric.labels.limit_name"]
    assert q["interval.endTime"] == ["2026-12-12T03:00:00Z"]


def test_ler_metrica_soma_por_dia_e_modelo_e_segue_paginas():
    d1, d2 = datetime.date(2026, 12, 1), datetime.date(2026, 12, 2)
    get_json, chamadas = _fake_get({ci.METRICA_ENTRADA: [_serie("gemini-4-neon", [(d1, 10), (d2, 0)]),
                                                         _serie("gemini-4-carbon", [(d1, 5)])]}, paginas=True)
    ini, fim = ci.janela(AGORA)
    out = ci.ler_metrica(get_json, AUTO, ci.METRICA_ENTRADA, ini, fim)
    assert out == {(d1, "gemini-4-neon"): 10, (d1, "gemini-4-carbon"): 5}
    assert len(chamadas) == 2 and "pageToken=p2" in chamadas[1]


def test_ler_metrica_conta_uma_vez_as_series_dos_dois_limites_de_quota():
    # A metrica de quota da entrada repete o mesmo uso em uma serie por limite (por minuto e por minuto por
    # usuario): somar as duas dobrava os tokens (conferido no Monitoring em 11/12).
    d1, d2 = datetime.date(2026, 10, 22), datetime.date(2026, 10, 23)
    get_json, _ = _fake_get({ci.METRICA_ENTRADA: [
        _serie("gemini-3.8-flash", [(d1, 171), (d2, 5)], "GenerateContentPaidTierInputTokensPerModelPerMinute"),
        _serie("gemini-3.8-flash", [(d1, 171), (d2, 5)],
               "GenerateContentPaidTierInputTokensPerModelPerMinutePerUser"),
        _serie("gemini-4-carbon", [(d1, 7)], "GenerateContentPaidTierInputTokensPerModelPerMinute")]},
        paginas=True)
    ini, fim = ci.janela(AGORA)
    out = ci.ler_metrica(get_json, AUTO, ci.METRICA_ENTRADA, ini, fim)
    assert out == {(d1, "gemini-3.8-flash"): 171, (d2, "gemini-3.8-flash"): 5, (d1, "gemini-4-carbon"): 7}


def test_ler_projeto_junta_entrada_e_saida():
    d1 = datetime.date(2026, 11, 20)
    get_json, _ = _fake_get({ci.METRICA_ENTRADA: [_serie("gemini-3.8-flash", [(d1, 1000)])],
                             ci.METRICA_SAIDA: [_serie("gemini-3.8-flash", [(d1, 10)]),
                                                _serie("gemini-4-neon", [(d1, 3)])]})
    ini, fim = ci.janela(AGORA)
    assert ci.ler_projeto(get_json, AUTO, ini, fim) == [(d1, "gemini-3.8-flash", 1000, 10),
                                                         (d1, "gemini-4-neon", 0, 3)]


def _abrir(acessos):
    """acessos: {(nome da credencial, projeto): get_json}. Sem entrada = 403 (SemAcesso)."""
    def abrir(info):
        def get_json(url):
            projeto = url.split("/projects/")[1].split("/")[0]
            fn = acessos.get((info["nome"], projeto))
            if fn is None:
                raise ci.SemAcesso(403)
            return fn(url)
        return get_json
    return abrir


def test_coletar_tenta_a_proxima_credencial_e_pula_projeto_sem_acesso(capsys):
    d1 = datetime.date(2026, 12, 5)
    ok, _ = _fake_get({ci.METRICA_ENTRADA: [_serie("gemini-3.6-flash", [(d1, 100)])]})
    creds = {PLAT: [{"nome": "plat"}], APROV: [{"nome": "velha"}, {"nome": "leitura"}], AUTO: [{"nome": "leitura"}]}
    registros, lidos = ci.coletar(AGORA, abrir=_abrir({("plat", PLAT): ok, ("leitura", APROV): ok}),
                                  buscar_credenciais=lambda candidatos, projeto: creds[projeto])
    assert lidos == {"plataforma", "aprovai"}
    assert {r["produto"] for r in registros} == {ci.PLATAFORMA, ci.APROVAI}
    assert "sem acesso" in capsys.readouterr().out


def test_coletar_sem_credencial_nenhuma_nao_derruba(capsys):
    registros, lidos = ci.coletar(AGORA, abrir=_abrir({}), buscar_credenciais=lambda candidatos, projeto: [])
    assert registros == [] and lidos == set()
    assert "sem credencial" in capsys.readouterr().out


def test_coletar_falha_de_rede_pula_o_projeto(capsys):
    def quebra(url):
        raise ci.FalhaLeitura("URLError")
    registros, lidos = ci.coletar(AGORA, abrir=lambda info: quebra,
                                  buscar_credenciais=lambda candidatos, projeto: [{"nome": "x"}])
    assert lidos == set() and "leitura falhou" in capsys.readouterr().out


def test_credenciais_json_do_ambiente_antes_do_arquivo(tmp_path):
    (tmp_path / "local.json").write_text('{"client_email": "arquivo"}', encoding="utf-8")
    amb = {"VAR_A": '{"client_email": "ambiente"}'}
    out = ci.credenciais([("VAR_A", "local.json"), ("VAR_B", "local.json"), ("VAR_C", "falta.json")],
                         ambiente=amb, pasta=str(tmp_path))
    assert [c["client_email"] for c in out] == ["ambiente", "arquivo"]  # o JSON do ambiente vence o arquivo


# ---------- base e resumo ----------

def _registros():
    r = []
    def add(dia, chave, modelo, ent, sai):
        projeto, produto, _, _ = next(p for p in ci.PROJETOS if p[2] == chave)
        r.append({"dia": dia, "projeto": projeto, "produto": produto, "chave": chave, "modelo": modelo,
                  "entrada": ent, "saida": sai})
    add(datetime.date(2026, 12, 3), "automatize", "gemini-4-carbon", 1_000_000, 100_000)   # 6,00
    add(datetime.date(2026, 12, 10), "automatize", "gemini-4-hydrogen", 2_000_000, 0)     # 3,00
    add(datetime.date(2026, 11, 5), "automatize", "gemini-3.8-flash", 4_000_000, 0)       # 3,00 (mesmos dias)
    add(datetime.date(2026, 11, 20), "automatize", "gemini-3.8-flash", 8_000_000, 0)      # 6,00
    add(datetime.date(2026, 12, 2), "plataforma", "gemini-3-flash", 2_000_000, 0)         # 1,00
    add(datetime.date(2026, 12, 2), "plataforma", "gemini-2.5-flash", 5_000_000, 0)       # sem preco
    return r


def test_linhas_base_sem_pii_com_custo_vazio_marcado():
    linhas = ci.linhas_base(_registros())
    assert ci.BASE.cabecalho[1:] == ["projeto", "produto", "modelo", "tokens_entrada", "tokens_saida",
                                     "custo_estimado_usd", "preco"]
    assert all(len(l) == len(ci.BASE.cabecalho) for l in linhas)
    assert linhas == sorted(linhas, key=lambda l: (l[0], l[1], l[3]))
    sem = next(l for l in linhas if l[3] == "gemini-2.5-flash")
    assert sem[6] == "" and sem[7] == ci.SEM_PRECO
    carbon = next(l for l in linhas if l[3] == "gemini-4-carbon")
    assert carbon[0] == fl.serial(datetime.date(2026, 12, 3)) and carbon[6] == 6.0
    assert sync.pii_scan(ci.BASE.cabecalho, linhas) == []


def test_resumo_mes_atual_anterior_e_mesmos_dias_por_produto():
    r = ci.resumo(_registros(), {"automatize", "plataforma"}, AGORA)
    assert r["ia_custo_mes_usd_automatize"] == 9.0
    assert r["ia_custo_mes_anterior_usd_automatize"] == 9.0
    assert r["ia_custo_mes_anterior_mesmos_dias_usd_automatize"] == 3.0  # ate 11/11
    assert r["ia_custo_mes_usd_plataforma"] == 1.0  # o modelo sem preco nao entra na soma
    assert r["ia_tokens_sem_preco_mes"] == 5_000_000
    assert r["ia_leitura_automatize"] == fl.serial(AGORA.date())
    assert "ia_custo_mes_usd_aprovai" not in r and "ia_custo_mes_usd" not in r  # total so com os 3 lidos


def test_resumo_total_quando_todos_os_projetos_foram_lidos():
    r = ci.resumo(_registros(), {"automatize", "plataforma", "aprovai"}, AGORA)
    assert r["ia_custo_mes_usd"] == 10.0 and r["ia_custo_mes_anterior_usd"] == 9.0
    assert r["ia_custo_mes_usd_aprovai"] == 0


def test_modelo_principal_e_o_de_maior_custo_no_mes():
    linhas = ci.linhas_base(_registros())
    assert ci.modelo_principal(linhas, ci.AUTOMATIZE, AGORA.date()) == "gemini-4-carbon"
    assert ci.modelo_principal(linhas, ci.APROVAI, AGORA.date()) == ""


# ---------- Visao Geral ----------

def _componente(painel, titulo):
    return next(c for linha in painel.linhas for c in linha if getattr(c, "titulo", "").startswith(titulo))


def test_visao_geral_mostra_cartao_e_tabela_de_custo_de_ia():
    resumo = ci.resumo(_registros(), {"automatize", "plataforma"}, AGORA)
    painel, faltando = vg.montar_painel(resumo, AGORA, custos=ci.linhas_base(_registros()))
    cartao = _componente(painel, "IA: custo estimado no mes (US$")
    assert cartao.valor == 10.0 and cartao.titulo == "IA: custo estimado no mes (US$, sem AprovAI)"
    assert _componente(painel, "IA: custo estimado no mes anterior (US$").valor == 9.0
    tabela = _componente(painel, "Custos de IA por produto")
    assert "estimativa pela tabela publica, sem cache nem descontos" in tabela.titulo
    linhas = {l[0]: l for l in tabela.linhas}
    auto = linhas[ci.AUTOMATIZE]
    assert auto[1:4] == [9.0, 9.0, 2.0] and auto[4] == "gemini-4-carbon" and auto[5] == "estimado pelo uso"
    assert auto[6] == fl.serial(AGORA.date())
    assert linhas[ci.APROVAI][1:] == ["", "", "", "", "estimado pelo uso", "sem leitura"]
    assert not any(k.startswith("ia_") for k in faltando)


def test_visao_geral_sem_nenhum_custo_ainda_nao_quebra():
    painel, _ = vg.montar_painel({}, AGORA)
    tabela = _componente(painel, "Custos de IA por produto")
    assert all(l[-1] == "sem leitura" for l in tabela.linhas)
    assert ci.CHAVES_VISAO_GERAL <= vg.chaves_usadas()


def test_variacao_vazia_sem_base_no_mes_anterior():
    assert ci.variacao(5.0, 0) == ""
    assert ci.variacao(3.0, 2.0) == pytest.approx(0.5)


def test_cartao_com_os_3_lidos_hoje_nao_tem_ressalva():
    resumo = ci.resumo(_registros(), {"automatize", "plataforma", "aprovai"}, AGORA)
    painel, _ = vg.montar_painel(resumo, AGORA, custos=ci.linhas_base(_registros()))
    cartao = _componente(painel, "IA: custo estimado no mes (US$")
    assert cartao.titulo == "IA: custo estimado no mes (US$)" and cartao.valor == 10.0


def test_produto_com_leitura_de_outro_dia_sai_do_cartao_e_da_tabela():
    # gravar_resumo mescla: a chave de um produto que falhou hoje fica com o valor do ultimo dia lido.
    resumo = ci.resumo(_registros(), {"automatize", "plataforma", "aprovai"}, AGORA)
    ontem = fl.serial(AGORA.date() - datetime.timedelta(days=1))
    velho = {**resumo, "ia_leitura_automatize": ontem}
    painel, _ = vg.montar_painel(velho, AGORA, custos=ci.linhas_base(_registros()))
    cartao = _componente(painel, "IA: custo estimado no mes (US$")
    assert cartao.valor == 1.0 and cartao.titulo == "IA: custo estimado no mes (US$, sem Automatize)"
    assert _componente(painel, "IA: custo estimado no mes anterior (US$").valor == 0
    auto = next(l for l in _componente(painel, "Custos de IA por produto").linhas if l[0] == ci.AUTOMATIZE)
    assert auto[1:] == ["", "", "", "", "sem leitura hoje", ontem]
    assert velho["ia_leitura_automatize"] == ontem  # nao muta o resumo


def test_cartao_sem_nenhuma_leitura_hoje_diz_isso():
    painel, _ = vg.montar_painel({}, AGORA)
    cartao = _componente(painel, "IA: custo estimado no mes (US$")
    assert cartao.titulo == "IA: custo estimado no mes (US$, sem leitura hoje)" and cartao.valor == 0


def test_credencial_com_json_invalido_pula_o_projeto_sem_derrubar(capsys):
    def quebra(candidatos, projeto):
        raise ValueError("Expecting value")
    registros, lidos = ci.coletar(AGORA, abrir=_abrir({}), buscar_credenciais=quebra)
    assert registros == [] and lidos == set()
    assert "credencial invalida" in capsys.readouterr().out


def test_chave_privada_invalida_pula_o_projeto_sem_derrubar(capsys):
    def abrir(info):
        raise ValueError("Could not deserialize key data")
    registros, lidos = ci.coletar(AGORA, abrir=abrir, buscar_credenciais=lambda candidatos, projeto: [{"nome": "x"}])
    assert lidos == set() and "leitura falhou (ValueError)" in capsys.readouterr().out


def test_contagem_de_tokens_com_11_digitos_nao_e_confundida_com_telefone():
    assert {"tokens_entrada", "tokens_saida"} <= sync.COLUNAS_ISENTAS_DIGITOS
    sync.pii_scan(["dia", "tokens_entrada", "tokens_saida"], [["2026-12-11", 12345678901, 12345678901]])
