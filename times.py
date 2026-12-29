"""Elenco, história e ídolos dos 32 times, para "Conheça os times", na aba Times.

atualiza.py usa grava_elencos() a cada atualização. A história só muda uma vez por ano:

Uso: python times.py   (refaz site/times/historia.js e site/times/elencos.js)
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


def main():
    with open(os.path.join(AQUI, "modelo.json"), encoding="utf-8") as a:
        ano = json.load(a)["temporada"]
    h = historia()
    for t, v in h.items():
        if len(v["copas"]) != v["copas_oficial"]:
            print("copas a conferir:", t, v["copas_oficial"], v["copas"])
    grava("historia", h)
    grava_elencos(ano * 10000 + ano + 1)


if __name__ == "__main__":
    main()
