import pathlib

import dashboard_painel as dp


def test_toda_chamada_ao_sheets_do_painel_tenta_de_novo_quando_estoura_a_cota():
    # 30/11 e 03/12: a Visao Geral caiu com 429 (cota de escrita por minuto); sem num_retries a chamada desiste na hora
    assert dp.RETENTATIVAS >= 7
    for arq in ("dashboard_painel.py", "painel_filtros.py"):
        assert ".execute()" not in pathlib.Path(arq).read_text(encoding="utf-8"), arq
