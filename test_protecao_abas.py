import types

import dashboard_painel as dp
import painel_filtros as fl
import datetime


def test_aba_fica_trancada_menos_as_celulas_de_periodo():
    ctl = fl.controles("Primeira Fila", datetime.date(2026, 12, 3))
    livres = ctl.celulas_livres(7, (0, dp.Controles.LINHA * dp.ALTURA_LINHA))
    assert [(r["startRowIndex"], r["startColumnIndex"], r["endColumnIndex"]) for r in livres] == [
        (dp.Controles.LINHA + 1, i, i + 1) for i in range(5)]
    reqs = dp.proteger({"sheets": []}, 7, "sync@x.iam.gserviceaccount.com", livres)
    faixa = reqs[-1]["addProtectedRange"]["protectedRange"]
    assert faixa["range"] == {"sheetId": 7} and faixa["unprotectedRanges"] == livres
    assert faixa["editors"]["users"] == ["sync@x.iam.gserviceaccount.com"] and not faixa["warningOnly"]


def test_protecao_da_rodada_anterior_e_trocada_e_a_de_outra_pessoa_fica():
    meta = {"sheets": [{"properties": {"sheetId": 7}, "protectedRanges": [
        {"protectedRangeId": 1, "description": dp.PROTECAO}, {"protectedRangeId": 2, "description": "do Bruno"}]},
        {"properties": {"sheetId": 8}, "protectedRanges": [{"protectedRangeId": 3, "description": dp.PROTECAO}]}]}
    reqs = dp.proteger(meta, 7, "sync@x")
    assert reqs[0] == {"deleteProtectedRange": {"protectedRangeId": 1}} and len(reqs) == 2
    assert "unprotectedRanges" not in reqs[1]["addProtectedRange"]["protectedRange"]


def test_sem_conta_de_servico_nao_protege():
    assert dp.conta_do_servico(types.SimpleNamespace()) is None
    cred = types.SimpleNamespace(service_account_email="sync@x")
    assert dp.conta_do_servico(types.SimpleNamespace(_http=types.SimpleNamespace(credentials=cred))) == "sync@x"
