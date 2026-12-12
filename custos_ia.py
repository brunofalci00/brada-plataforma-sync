"""Custo de IA estimado pelo uso (decisao D4 do Bruno, 11/12/2026): enquanto nao ha leitura da fatura.

Fonte: Cloud Monitoring dos 3 projetos Google com Gemini, so leitura e so GET (`projects.timeSeries.list`):
tokens de entrada e de saida por modelo e por dia. Custo = tokens x tabela publica de precos (abaixo, com data de
vigencia). E estimativa: sem cache, lote, credito, imposto nem cambio. Modelo sem preco confirmado fica com o custo
vazio e marcado na base, nunca chutado.

Saidas: base escondida `base_custos_ia` (dia, projeto, produto, modelo, tokens, custo) e chaves `ia_*` no
`dados_resumo`, que a Visao Geral le (cartoes e tabela "Custos de IA por produto").

Credencial: cada conta de servico so le o Monitoring do proprio projeto (conferido em 11/12). O token e um JWT
assinado localmente com a chave da conta (sem troca de token). Projeto sem credencial ou sem acesso sai como
"sem leitura" e o resto segue; nada aqui derruba o sync.
"""

import argparse
import datetime
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import dashboard_painel as dp
import painel_filtros as fl

ABA = "base_custos_ia"
BRT = datetime.timezone(datetime.timedelta(hours=-3))
MONITORING = "https://monitoring.googleapis.com/"
# A metrica de quota da entrada publica o mesmo uso em uma serie por limite (limit_name: por minuto e por minuto por
# usuario, conferido em 11/12): agrupa tambem pelo limite e fica com o maior por dia e modelo, nunca a soma.
METRICA_ENTRADA = "generativelanguage.googleapis.com/quota/generate_content_paid_tier_input_token_count/usage"
METRICA_SAIDA = "generativelanguage.googleapis.com/generate_content_usage_output_token_count"
MESES_ANTES = 3  # le o mes atual e os 3 anteriores inteiros
TENTATIVAS = 4
PASTA_SEGREDOS = os.path.expanduser("~/.brada-secrets")

PLATAFORMA, APROVAI, AUTOMATIZE = "Plataforma", "AprovAI", "Automatize (Brada + PF, a confirmar)"
# (projeto Google, produto, chave do resumo, credenciais em ordem: (env com o JSON no CI, arquivo local)).
# brada-comunidade-c1ba5: o app da Comunidade usa gemini-2.5-flash, que nao aparece la; o uso bate com os disparos
# da Automatize (hipotese: as 2 chaves dela estao nesse projeto; a confirmar com o responsavel pela conta Google).
PROJETOS = [
    ("gen-lang-client-0225656939", PLATAFORMA, "plataforma", [("FIREBASE_SERVICE_ACCOUNT_JSON", "firebase-sa.json")]),
    ("aprovai-de156", APROVAI, "aprovai", [("APROVAI_FIREBASE_SERVICE_ACCOUNT_JSON", "aprovai-sa.json"),
                                           ("COMUNIDADE_SA_JSON", None)]),
    ("brada-comunidade-c1ba5", AUTOMATIZE, "automatize",
     [("COMUNIDADE_SA_JSON", "comunidade-dashboard-sa.json")]),
]

# Precos em US$ por milhao de tokens (entrada, saida), nivel pago "Standard", texto.
# Fonte: https://aistudio.google.com/docs/pricing (pagina oficial; ai.google.dev/gemini-api/docs/pricing redireciona
# para ela), lida em 11/12/2026. Cada modelo: [(vigente desde, entrada, saida)]; None = desde antes da leitura.
JAN_2027 = datetime.date(2027, 1, 1)
PRECOS = {
    "gemini-3.8-flash": [(None, 0.75, 3.75), (JAN_2027, 1.50, 7.50)],  # dobra em 01/01/2027
    "gemini-3.6-flash": [(None, 0.75, 3.75), (JAN_2027, 1.50, 7.50)],  # dobra em 01/01/2027
    "gemini-4-carbon": [(None, 4.00, 20.00)],
    "gemini-4-neon": [(None, 3.00, 15.00)],
    "gemini-4-hydrogen": [(None, 1.50, 7.50)],
    "gemini-4-argon": [(None, 4.00, 20.00)],  # descontinuado; vai para o Carbon, a preco do Carbon
    "gemini-3-flash-preview": [(None, 0.50, 3.00)],
    "gemini-2.5-flash-lite": [(None, 0.10, 0.40)],
}
# O Monitoring rotula o modelo sem o "-preview". A pagina do gemini-3-flash-preview aponta para o model card
# "gemini-3-flash" e nao ha outro modelo com esse nome na tabela. Fica marcado na base.
ALIAS = {"gemini-3-flash": "gemini-3-flash-preview"}
TABELA, SEM_PRECO = "tabela publica", "sem preco confirmado"
FONTE = "estimado pelo uso"
FMT_USD = {"type": "CURRENCY", "pattern": '"US$" #,##0'}
FMT_USD_CENTAVOS = {"type": "CURRENCY", "pattern": '"US$" #,##0.00'}

BASE = fl.Base(ABA, [("projeto", "projeto", fl.TODOS), ("produto", "produto", fl.TODOS),
                     ("modelo", "modelo", fl.TODOS)],
               [("tokens_entrada", "tokens_entrada"), ("tokens_saida", "tokens_saida"),
                ("custo_estimado_usd", "custo_estimado_usd"), ("preco", "preco")])
COL_DIA, COL_PRODUTO, COL_MODELO, COL_CUSTO = 0, 2, 3, 6


class SemAcesso(Exception):
    """401/403: a credencial nao le o Monitoring desse projeto (tenta a proxima)."""


class FalhaLeitura(Exception):
    """Rede ou erro do Google depois das tentativas (pula o projeto)."""


# ---------- precos ----------

def preco(modelo, dia):
    """(entrada, saida) em US$ por milhao vigente no dia, ou None (modelo sem preco confirmado)."""
    vigencias = PRECOS.get(ALIAS.get(modelo, modelo))
    if not vigencias:
        return None
    validos = [(ent, sai) for desde, ent, sai in vigencias if desde is None or desde <= dia]
    return validos[-1] if validos else None


def custo_usd(modelo, dia, entrada, saida):
    p = preco(modelo, dia)
    if p is None:
        return None
    return round((entrada * p[0] + saida * p[1]) / 1_000_000, 4)


def marca_preco(modelo):
    if ALIAS.get(modelo) in PRECOS:
        return f"{TABELA} (como {ALIAS[modelo]})"
    return TABELA if modelo in PRECOS else SEM_PRECO


# ---------- leitura (so GET) ----------

def janela(agora):
    """(inicio, fim): do dia 1 de MESES_ANTES meses atras ate a meia-noite de amanha, horario de Brasilia.
    O fim no futuro e aceito e faz os baldes diarios fecharem na meia-noite de Brasilia (hoje entra parcial)."""
    hoje = agora.astimezone(BRT).date()
    mes = hoje.year * 12 + hoje.month - 1 - MESES_ANTES
    ini = datetime.datetime(mes // 12, mes % 12 + 1, 1, tzinfo=BRT)
    fim = datetime.datetime.combine(hoje + datetime.timedelta(days=1), datetime.time(), tzinfo=BRT)
    return ini, fim


def _iso(dt):
    return dt.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def url_serie(projeto, metrica, ini, fim, pagina=None):
    """projects.timeSeries.list (GET), soma diaria por modelo e limite de quota (a saida nao tem limite)."""
    params = [("filter", f'metric.type="{metrica}"'), ("interval.startTime", _iso(ini)),
              ("interval.endTime", _iso(fim)), ("aggregation.alignmentPeriod", "86400s"),
              ("aggregation.perSeriesAligner", "ALIGN_SUM"), ("aggregation.crossSeriesReducer", "REDUCE_SUM"),
              ("aggregation.groupByFields", "metric.labels.model"),
              ("aggregation.groupByFields", "metric.labels.limit_name"), ("pageSize", 100000)]
    if pagina:
        params.append(("pageToken", pagina))
    return f"{MONITORING}v3/projects/{projeto}/timeSeries?" + urllib.parse.urlencode(params)


def dia_do_ponto(fim_iso):
    """O balde termina na meia-noite de Brasilia do dia seguinte: '2026-12-10T03:00:00Z' -> 09/12."""
    fim = datetime.datetime.fromisoformat(fim_iso.replace("Z", "+00:00")).astimezone(BRT)
    return (fim - datetime.timedelta(seconds=1)).date()


def ler_metrica(get_json, projeto, metrica, ini, fim):
    """{(dia, modelo): tokens}, sem zeros. Series de limites diferentes repetem o mesmo uso: conta uma vez."""
    por_limite, pagina = {}, None
    while True:
        resp = get_json(url_serie(projeto, metrica, ini, fim, pagina))
        for serie in resp.get("timeSeries", []):
            labels = serie.get("metric", {}).get("labels", {})
            modelo, limite = labels.get("model") or "sem modelo", labels.get("limit_name", "")
            for ponto in serie.get("points", []):
                n = int(ponto.get("value", {}).get("int64Value", 0))
                if n:
                    chave = (dia_do_ponto(ponto["interval"]["endTime"]), modelo, limite)
                    por_limite[chave] = por_limite.get(chave, 0) + n
        pagina = resp.get("nextPageToken")
        if not pagina:
            return _maior_por_limite(por_limite)


def _maior_por_limite(por_limite):
    out = {}
    for (dia, modelo, _), n in por_limite.items():
        out[(dia, modelo)] = max(out.get((dia, modelo), 0), n)
    return out


def ler_projeto(get_json, projeto, ini, fim):
    """[(dia, modelo, tokens de entrada, tokens de saida)] em ordem."""
    ent = ler_metrica(get_json, projeto, METRICA_ENTRADA, ini, fim)
    sai = ler_metrica(get_json, projeto, METRICA_SAIDA, ini, fim)
    return [(d, m, ent.get((d, m), 0), sai.get((d, m), 0)) for d, m in sorted(set(ent) | set(sai))]


def credenciais(candidatos, ambiente=None, pasta=PASTA_SEGREDOS):
    """Contas de servico (dict do JSON) na ordem: JSON do ambiente (CI) antes do arquivo local."""
    ambiente = os.environ if ambiente is None else ambiente
    out = []
    for var, arquivo in candidatos:
        if ambiente.get(var):
            out.append(json.loads(ambiente[var].encode("utf-8").decode("utf-8-sig")))
        elif arquivo and os.path.exists(os.path.join(pasta, arquivo)):
            with open(os.path.join(pasta, arquivo), encoding="utf-8-sig") as f:
                out.append(json.load(f))
    return out


def abrir_monitoring(info, dormir=time.sleep):
    """get_json(url) com um JWT assinado localmente (audiencia = Monitoring): nenhuma chamada alem do GET."""
    from google.auth import jwt
    cred = jwt.Credentials.from_service_account_info(info, audience=MONITORING)

    def get_json(url):
        for tentativa in range(TENTATIVAS):
            if not cred.valid:
                cred.refresh(None)
            token = cred.token.decode() if isinstance(cred.token, bytes) else cred.token
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise SemAcesso(e.code) from None
                erro = f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
                erro = type(e).__name__
            dormir(2 * (tentativa + 1))
        raise FalhaLeitura(erro)
    return get_json


def _ler_com_credenciais(projeto, infos, abrir, ini, fim):
    """Primeira credencial com acesso le o projeto. None = nenhuma tem acesso."""
    for info in infos:
        try:
            return ler_projeto(abrir(info), projeto, ini, fim)
        except SemAcesso:
            continue
    return None


def coletar(agora, abrir=abrir_monitoring, buscar_credenciais=lambda candidatos, projeto: credenciais(candidatos)):
    """(registros, chaves dos produtos lidos). Projeto sem leitura so gera aviso."""
    ini, fim = janela(agora)
    registros, lidos = [], set()
    for projeto, produto, chave, candidatos in PROJETOS:
        try:
            infos = buscar_credenciais(candidatos, projeto)
        except ValueError as e:  # segredo colado com erro (JSON invalido); a mensagem nao traz o conteudo
            print(f"[AVISO] custos de IA: {produto}: credencial invalida ({type(e).__name__}); sai como sem leitura")
            continue
        if not infos:
            print(f"[AVISO] custos de IA: {produto} sem credencial ({' ou '.join(v for v, _ in candidatos)}); "
                  "sai como sem leitura")
            continue
        try:
            linhas = _ler_com_credenciais(projeto, infos, abrir, ini, fim)
        except FalhaLeitura as e:
            print(f"[AVISO] custos de IA: {produto}: leitura falhou ({e}); sai como sem leitura")
            continue
        except (ValueError, KeyError) as e:  # chave privada invalida ou resposta fora do formato
            print(f"[AVISO] custos de IA: {produto}: leitura falhou ({type(e).__name__}); sai como sem leitura")
            continue
        if linhas is None:
            print(f"[AVISO] custos de IA: {produto}: credencial sem acesso ao Monitoring do projeto; "
                  "sai como sem leitura")
            continue
        lidos.add(chave)
        registros += [{"dia": d, "projeto": projeto, "produto": produto, "chave": chave, "modelo": m,
                       "entrada": e, "saida": s} for d, m, e, s in linhas]
    return registros, lidos


# ---------- base e resumo ----------

def linhas_base(registros):
    """[dia (serial), projeto, produto, modelo, tokens_entrada, tokens_saida, custo_estimado_usd, preco]."""
    linhas = []
    for r in registros:
        c = custo_usd(r["modelo"], r["dia"], r["entrada"], r["saida"])
        linhas.append([fl.serial(r["dia"]), r["projeto"], r["produto"], r["modelo"], r["entrada"], r["saida"],
                       "" if c is None else c, marca_preco(r["modelo"])])
    return sorted(linhas, key=lambda l: (l[0], l[1], l[3]))


def _inicio_mes_anterior(hoje):
    return (hoje.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)


def _somar(registros, chave, de, ate):
    return round(sum(custo_usd(r["modelo"], r["dia"], r["entrada"], r["saida"]) or 0 for r in registros
                     if r["chave"] == chave and de <= r["dia"] <= ate), 2)


def resumo(registros, lidos, agora):
    """Chaves ia_* por produto lido (custo do mes, do mes anterior e do anterior ate o mesmo dia) e a data da
    leitura. O total so sai com os 3 projetos lidos (senao ficaria menor sem aviso). A Visao Geral nao le o total:
    soma so os produtos lidos hoje e diz quem ficou de fora (ver blocos_visao_geral)."""
    hoje = agora.astimezone(BRT).date()
    mes, ant = hoje.replace(day=1), _inicio_mes_anterior(hoje)
    fim_ant = mes - datetime.timedelta(days=1)
    mesmo_dia = ant.replace(day=min(hoje.day, fim_ant.day))
    out = {}
    for _, _, chave, _ in PROJETOS:
        if chave not in lidos:
            continue
        out[f"ia_custo_mes_usd_{chave}"] = _somar(registros, chave, mes, hoje)
        out[f"ia_custo_mes_anterior_usd_{chave}"] = _somar(registros, chave, ant, fim_ant)
        out[f"ia_custo_mes_anterior_mesmos_dias_usd_{chave}"] = _somar(registros, chave, ant, mesmo_dia)
        out[f"ia_leitura_{chave}"] = fl.serial(hoje)
    if lidos and lidos >= {p[2] for p in PROJETOS}:
        out["ia_custo_mes_usd"] = round(sum(out[f"ia_custo_mes_usd_{p[2]}"] for p in PROJETOS), 2)
        out["ia_custo_mes_anterior_usd"] = round(sum(out[f"ia_custo_mes_anterior_usd_{p[2]}"] for p in PROJETOS), 2)
    if lidos:
        out["ia_tokens_sem_preco_mes"] = sum(r["entrada"] + r["saida"] for r in registros
                                             if r["dia"] >= mes and preco(r["modelo"], r["dia"]) is None)
    return out


# ---------- Visao Geral ----------

CHAVES_VISAO_GERAL = {f"ia_{k}_{p[2]}" for p in PROJETOS for k in (
    "custo_mes_usd", "custo_mes_anterior_usd", "custo_mes_anterior_mesmos_dias_usd", "leitura")} | {
    "ia_tokens_sem_preco_mes"}


def ler_base(svc, spreadsheet_id):
    """Linhas da base (para o modelo principal). Falha de leitura = [] (a coluna sai vazia)."""
    try:
        pedido = svc.spreadsheets().values().get(spreadsheetId=spreadsheet_id, range=f"'{ABA}'!A2:H",
                                                 valueRenderOption="UNFORMATTED_VALUE")
        resp = pedido.execute(num_retries=dp.RETENTATIVAS)
    except Exception as e:  # noqa: BLE001 - aba ainda nao existe na primeira rodada
        print(f"[custos_ia] sem leitura de {ABA}: {str(e)[:120]}")
        return []
    return [(l + [""] * len(BASE.cabecalho))[:len(BASE.cabecalho)] for l in resp.get("values", []) if l]


def modelo_principal(linhas, produto, hoje):
    """Modelo de maior custo no mes (sem custo: o de mais tokens); sem uso no mes, o do mes anterior."""
    for desde in (hoje.replace(day=1), _inicio_mes_anterior(hoje)):
        peso = {}
        for l in linhas:
            if l[COL_PRODUTO] == produto and dp._numero(l[COL_DIA]) >= fl.serial(desde):
                c, t = dp._numero(l[COL_CUSTO]), dp._numero(l[4]) + dp._numero(l[5])
                a = peso.get(l[COL_MODELO], (0, 0))
                peso[l[COL_MODELO]] = (a[0] + c, a[1] + t)
        if peso:
            return max(sorted(peso), key=lambda m: peso[m])
    return ""


def variacao(atual, base):
    return (atual - base) / base if base else ""


def lido_hoje(r, chave, hoje):
    """O resumo mescla: chave de produto que falhou hoje guarda o valor do ultimo dia lido."""
    return dp._numero(r.get(f"ia_leitura_{chave}")) == fl.serial(hoje)


def linhas_tabela(r, linhas, hoje):
    out = []
    for _, produto, chave, _ in PROJETOS:
        if f"ia_leitura_{chave}" not in r:
            out.append([produto, "", "", "", "", FONTE, "sem leitura"])
            continue
        if not lido_hoje(r, chave, hoje):
            out.append([produto, "", "", "", "", "sem leitura hoje", dp._numero(r[f"ia_leitura_{chave}"])])
            continue
        atual = dp._numero(r.get(f"ia_custo_mes_usd_{chave}"))
        out.append([produto, atual, dp._numero(r.get(f"ia_custo_mes_anterior_usd_{chave}")),
                    variacao(atual, dp._numero(r.get(f"ia_custo_mes_anterior_mesmos_dias_usd_{chave}"))),
                    modelo_principal(linhas, produto, hoje), FONTE, dp._numero(r[f"ia_leitura_{chave}"])])
    return out


def _nome_curto(produto):
    return produto.split(" (")[0]


def ressalva_cartao(r, hoje):
    """'' com os 3 lidos hoje; senao ', sem X e Y' (ou ', sem leitura hoje'), para o total nao encolher calado."""
    faltam = [_nome_curto(p[1]) for p in PROJETOS if not lido_hoje(r, p[2], hoje)]
    if not faltam:
        return ""
    return ", sem leitura hoje" if len(faltam) == len(PROJETOS) else ", sem " + " e ".join(faltam)


def blocos_visao_geral(painel, r, linhas, hoje):
    """Cartoes do mes e do mes anterior (soma so dos produtos lidos hoje, com quem falta no rotulo) e a tabela por
    produto. Chave ausente = sem leitura; leitura de outro dia = sem leitura hoje."""
    lidos = [p[2] for p in PROJETOS if lido_hoje(r, p[2], hoje)]
    ressalva = ressalva_cartao(r, hoje)

    def total(k):
        return round(sum(dp._numero(r.get(f"ia_{k}_{chave}")) for chave in lidos), 2)
    painel.linha(dp.Cartao(f"IA: custo estimado no mes (US${ressalva})", total("custo_mes_usd"), FMT_USD),
                 dp.Cartao(f"IA: custo estimado no mes anterior (US${ressalva})", total("custo_mes_anterior_usd"),
                           FMT_USD))
    sem_preco = dp._numero(r.get("ia_tokens_sem_preco_mes"))
    aviso = f" · {sem_preco / 1e6:.1f} M tokens sem preco confirmado fora da soma".replace(".", ",") if sem_preco else ""
    painel.linha(dp.Tabela("Custos de IA por produto (estimativa pela tabela publica, sem cache nem descontos)" + aviso,
                           ["Produto", "Mes atual", "Mes anterior", "Variacao (mesmos dias)", "Modelo principal",
                            "Fonte", "Ultima leitura"], linhas_tabela(r, linhas, hoje),
                           formatos=[None, FMT_USD_CENTAVOS, FMT_USD_CENTAVOS, dp.FMT_PCT, None, None, dp.FMT_DATA],
                           spans=[3, 1, 1, 1, 2, 2, 2]))


# ---------- execucao ----------

def _mes(dia):
    return dia.strftime("%Y-%m")


def imprimir(registros, lidos, r):
    """Dry-run: tokens e custo por projeto e mes, sem valor de segredo."""
    soma = {}
    for x in registros:
        k = (x["produto"], _mes(x["dia"]))
        a = soma.get(k, [0, 0, 0.0, 0])
        c = custo_usd(x["modelo"], x["dia"], x["entrada"], x["saida"])
        soma[k] = [a[0] + x["entrada"], a[1] + x["saida"], a[2] + (c or 0), a[3] + (0 if c is not None else 1)]
    print(f"  produtos lidos: {sorted(lidos)}")
    for (produto, mes), (e, s, c, sem) in sorted(soma.items()):
        print(f"  {produto:38} {mes}  entrada {e / 1e6:9.1f} M  saida {s / 1e6:6.2f} M  US$ {c:9.2f}"
              + (f"  ({sem} linha(s) sem preco)" if sem else ""))
    print("  resumo:", r)


def main():
    import sync
    ap = argparse.ArgumentParser(description="Custo de IA estimado pelo uso -> Sheets")
    ap.add_argument("--dry-run", action="store_true", help="le o Monitoring, imprime, nao escreve")
    args = ap.parse_args()
    agora = datetime.datetime.now(BRT)
    print("Lendo tokens por modelo no Cloud Monitoring (so leitura, GET)...")
    registros, lidos = coletar(agora)
    linhas = linhas_base(registros)
    r = resumo(registros, lidos, agora)
    if args.dry_run:
        imprimir(registros, lidos, r)
        for l in linhas_tabela(r, linhas, agora.date()):
            print("  tabela:", l)
        return
    if not lidos:
        print("[AVISO] custos de IA: nenhum projeto lido; base e resumo ficam como estavam")
        return
    sh = sync.get_sheets_client().open_by_key(sync.SPREADSHEET_ID)
    svc = sync.build_sheets_service()
    BASE.publicar(sh, svc, sync.SPREADSHEET_ID, linhas)
    dp.gravar_resumo(sh, svc, sync.SPREADSHEET_ID, r, agora)
    print(f"Custos de IA: base ({len(linhas)} linhas) e resumo gravados.")


if __name__ == "__main__":
    main()
