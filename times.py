"""Elenco, história e ídolos dos 32 times, para "Conheça os times", e classificação de todas as temporadas, na aba Times.

atualiza.py usa grava_elencos() e grava_classificacao() a cada atualização. O resto só muda uma vez por ano:

Uso: python times.py   (refaz historia.js, classificacao.js e elencos.js, em site/times/)
"""
import html
import json
import os
import re
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from jogadores import API, AQUI, baixa

PASTA = os.path.join(AQUI, "site", "times")
RECORDES = "https://records.nhl.com/site/api/"


def grava(nome, valor):
    os.makedirs(PASTA, exist_ok=True)
    with open(os.path.join(PASTA, f"{nome}.js"), "w", encoding="utf-8", newline="\n") as a:
        a.write(f"(window.TIMES=window.TIMES||{{}})['{nome}']=" + json.dumps(valor, ensure_ascii=False, separators=(",", ":")) + "\n")


def todas(caminho):
    linhas = []
    while True:
        r = baixa(f"{RECORDES}{caminho}{'&' if '?' in caminho else '?'}start={len(linhas)}&limit=1000")
        linhas += r["data"]
        if len(linhas) >= r["total"] or not r["data"]:
            return linhas


def franquias():
    return {x["teamAbbrev"]: x for x in todas("franchise-detail") if x["active"]}


def maiores(tipo, franquia, atual, quantos):
    """Líderes da franquia na fase regular, incluindo a temporada atual. Conta só os jogos por ela."""
    ordem = [{"property": "points" if tipo == "skater" else "wins", "direction": "DESC"}, {"property": "playerId", "direction": "ASC"}]
    q = {"isAggregate": "true", "isGame": "false", "sort": json.dumps(ordem, separators=(",", ":")), "start": 0, "limit": quantos,
         "cayenneExp": f"franchiseId={franquia} and gameTypeId=2 and seasonId<={atual} and seasonId>=19171918"}
    v = baixa(f"{API}{tipo}/summary?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote))["data"]
    if tipo == "skater":
        return [[x["playerId"], x["skaterFullName"], x["positionCode"], x["gamesPlayed"], x["goals"], x["assists"], x["points"]] for x in v]
    return [[x["playerId"], x["goalieFullName"], "G", x["gamesPlayed"], x["wins"], x["shutouts"]] for x in v]


def grava_elencos(atual):
    F = franquias()

    def time(t):
        r = baixa(f"https://api-web.nhle.com/v1/roster/{t}/current")
        elenco = [[p["id"], p["firstName"]["default"] + " " + p["lastName"]["default"], p.get("sweaterNumber"), p["positionCode"],
                   p.get("birthDate"), p.get("heightInCentimeters"), p.get("birthCountry")]
                  for g in ("forwards", "defensemen", "goalies") for p in r[g]]
        assert len(elenco) >= 18, f"elenco de {t} incompleto"
        return t, {"elenco": sorted(elenco, key=lambda p: (p[2] is None, p[2] or 0)),
                   "pontos": maiores("skater", F[t]["id"], atual, 10), "vitorias": maiores("goalie", F[t]["id"], atual, 5)}

    with ThreadPoolExecutor(6) as ex:
        v = dict(ex.map(time, sorted(F)))
    assert len(v) == 32
    grava("elencos", v)
    print("elencos:", sum(len(x["elenco"]) for x in v.values()), "jogadores")


def itens(s):
    return [re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", x))).strip() for x in re.findall(r"<li>(.*?)</li>", s or "", re.S)]


def aposentados(s):
    """[número, nome, anos, vestiu também na WHA ou no Ottawa original]. Homenagens sem jogador ficam sem anos."""
    v = []
    for x in itens(s):
        m = re.fullmatch(r"(\d+) – (.+?)(?: \((.*\d.*)\))?(\*?)", x)
        if m:
            v.append([int(m[1]), m[2], m[3], bool(m[4])])
        else:
            assert x == "None" or x.startswith("*"), x
    return sorted(v, key=lambda r: r[0])


def capitaes(s):
    """[nome, primeiro ano, último ano ou None], do atual ao primeiro."""
    v = []
    for x in itens(s):
        if x.startswith(("(No Captain)", "*", "^")):
            continue
        nome, _, periodo = x.partition(":")
        anos = re.findall(r"\b(1[89]\d\d|20\d\d)\b", periodo)
        assert anos, x
        v.append([nome.strip("*^ "), int(anos[0]), None if "Present" in periodo else int(anos[-1])])
    return v


def historia():
    F, totais = franquias(), todas("franchise-team-totals")
    franquia = {x["teamId"]: x["franchiseId"] for x in totais}
    copas = defaultdict(set)
    for x in todas("award-details?cayenneExp=trophyId=1"):
        if x["status"] == "WINNER" and x["teamId"]:
            copas[franquia.get(x["teamId"])].add(x["seasonId"])
    saida = {}
    for t, f in sorted(F.items()):
        v = sorted((x for x in totais if x["franchiseId"] == f["id"] and x["gameTypeId"] == 2), key=lambda x: x["firstSeasonId"])
        soma = lambda k: sum(x[k] or 0 for x in v)
        anos = sorted(s % 10000 for s in copas[f["id"]])
        saida[t] = {"estreia": f["firstSeasonId"], "copas": anos, "copas_oficial": soma("cups"), "playoffs": soma("playoffSeasons"),
                    "nomes": [[re.sub(r" \(\d+\)$", "", x["teamName"]), x["triCode"], x["firstSeasonId"], x["lastSeasonId"]] for x in v],
                    "numeros": aposentados(f["retiredNumbersSummary"]), "capitaes": capitaes(f["captainHistory"])}
    return saida


def classificacao(tabelas, resultados={}):
    """{"nomes": [nome], "temporadas": {temporada: [linha]}}, com os times na ordem oficial de cada divisão. Linha:
    [sigla, nome, conferência, divisão, posição na divisão, na conferência, na liga, J, V, D, E, DP, PTS, GP, GC, situação]
    Situação: 0 fora dos playoffs, 1 nos playoffs, 2 campeão da Stanley Cup, None na temporada em andamento."""
    nomes, saida = {}, {}
    for s, tabela in tabelas.items():
        linhas = []
        for x in tabela:
            assert x["seasonId"] == s, f"classificação de outra temporada em {s}"
            j, v, d, e, dp = (x[k] for k in ("gamesPlayed", "wins", "losses", "ties", "otLosses"))
            assert j == v + d + e + dp and x["points"] == 2 * v + e + dp, f"pontos não fecham: {s} {x['teamAbbrev']}"
            sigla = {"CBN": "CLE"}.get(x["teamAbbrev"]["default"], x["teamAbbrev"]["default"])  # Barons: igual às estatísticas dos jogadores
            nome = re.sub(r" \(\d+\)$", "", x["teamName"]["default"])
            # Em 2020-21 as divisões levavam nome de patrocinador ("Scotia North")
            div = (x.get("divisionName") or "").split(" ")[-1]
            linhas.append([sigla, nomes.setdefault(nome, len(nomes)), x.get("conferenceName") or "", div, x["divisionSequence"],
                           x["conferenceSequence"], x["leagueSequence"], j, v, d, e, dp, x["points"], x["goalFor"], x["goalAgainst"],
                           resultados.get((s, sigla))])
        saida[s] = sorted(linhas, key=lambda r: (r[2], r[3], r[4], r[6]))
    return {"nomes": list(nomes), "temporadas": saida}


def grava_classificacao(atual, tabela):
    grava("classificacao_atual", classificacao({atual: tabela}))


def grava_classificacoes(atual):
    """Temporadas encerradas. Em 1918-19 a final foi cancelada e em 1924-25 a Copa ficou com um time de outra liga: sem campeão da NHL."""
    fim = {x["id"]: x["standingsEnd"] for x in baixa("https://api-web.nhle.com/v1/standings-season")["seasons"] if x["id"] < atual}
    with ThreadPoolExecutor(6) as ex:
        tabelas = dict(zip(fim, ex.map(lambda d: baixa(f"https://api-web.nhle.com/v1/standings/{d}")["standings"], fim.values())))
    r = {(x["seasonId"], {"CBN": "CLE"}.get(x["triCode"], x["triCode"])): 2 if x["decision"] == "W" and x["seriesTitle"] == "Stanley Cup Final" else int(bool(x["inPlayoffs"]))
         for x in todas("franchise-season-results?cayenneExp=gameTypeId=2")}
    v = classificacao(tabelas, r)
    for s, linhas in v["temporadas"].items():
        assert all(x[15] is not None for x in linhas), f"playoffs sem informação em {s}"
        assert sum(x[15] == 2 for x in linhas) == (s not in (19181919, 19241925)), f"campeão de {s}"
    grava("classificacao", v)
    print("classificação:", len(v["temporadas"]), "temporadas")


def main():
    with open(os.path.join(AQUI, "modelo.json"), encoding="utf-8") as a:
        ano = json.load(a)["temporada"]
    h = historia()
    for t, v in h.items():
        if len(v["copas"]) != v["copas_oficial"]:
            print("copas a conferir:", t, v["copas_oficial"], v["copas"])
    grava("historia", h)
    grava_classificacoes(ano * 10000 + ano + 1)
    grava_elencos(ano * 10000 + ano + 1)


if __name__ == "__main__":
    main()
