"""Estatísticas dos jogadores na fase regular, de 1917-18 até hoje, para a aba Jogadores.

atualiza.py usa grava_temporada() para a temporada atual. O resto só muda uma vez por ano:

Uso: python jogadores.py   (refaz site/jogadores/ inteiro: temporadas, carreiras, melhores e escudos; leva alguns minutos)
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(AQUI, "site", "jogadores")
API = "https://api.nhle.com/stats/rest/en/"
# Colunas de cada linha, na ordem usada pela página
PATINADOR = ["playerId", "skaterFullName", "positionCode", "teamAbbrevs", "gamesPlayed", "goals", "assists", "points", "plusMinus",
             "penaltyMinutes", "ppGoals", "gameWinningGoals", "shots", "timeOnIcePerGame"]
GOLEIRO = ["playerId", "goalieFullName", "teamAbbrevs", "gamesPlayed", "wins", "losses", "empates", "savePct",
           "goalsAgainstAverage", "shutouts", "saves", "shotsAgainst", "goalsAgainst", "timeOnIce"]
MELHORES = 100


def baixa(url, tentativas=5):
    for i in range(tentativas):
        try:
            # A API só aceita quem se identifica
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cup-race/1.0"}), timeout=40) as r:
                return json.load(r)
        except OSError:
            if i == tentativas - 1:
                raise
            time.sleep(2 ** i)


def relatorio(tipo, s):
    """Todas as linhas do resumo, de 100 em 100 (o máximo da API)."""
    ordem = [{"property": "points" if tipo == "skater" else "wins", "direction": "DESC"}, {"property": "playerId", "direction": "ASC"}]
    linhas = []
    while True:
        q = {"isAggregate": "false", "isGame": "false", "sort": json.dumps(ordem, separators=(",", ":")), "start": len(linhas), "limit": 100,
             "cayenneExp": f"gameTypeId=2 and seasonId<={s} and seasonId>={s}"}
        r = baixa(f"{API}{tipo}/summary?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote))
        linhas += r["data"]
        if len(linhas) >= r["total"] or not r["data"]:
            return linhas


def temporada(s, minimo):
    p, g = relatorio("skater", s), relatorio("goalie", s)
    for x in g:  # empates (até 2003-04) e derrotas na prorrogação ocupam a mesma coluna
        v = [x.get("ties"), x.get("otLosses")]
        x["empates"] = None if v == [None, None] else sum(y or 0 for y in v)
    for t in (p, g):
        assert len({x["playerId"] for x in t}) == len(t), f"jogador repetido em {s}"
        for x in t:
            for k in ("timeOnIcePerGame", "savePct", "goalsAgainstAverage"):
                if isinstance(x.get(k), float):
                    x[k] = round(x[k], {"timeOnIcePerGame": 0, "savePct": 4, "goalsAgainstAverage": 3}[k])
    return {"min": minimo, "p": [[x.get(k) for k in PATINADOR] for x in p], "g": [[x.get(k) for k in GOLEIRO] for x in g]}


def grava(nome, valor):
    os.makedirs(PASTA, exist_ok=True)
    with open(os.path.join(PASTA, f"{nome}.js"), "w", encoding="utf-8", newline="\n") as a:
        a.write(f"(window.NHL=window.NHL||{{}})['{nome}']=" + json.dumps(valor, ensure_ascii=False, separators=(",", ":")) + "\n")


def minimos():
    """Mínimo de jogos para um goleiro entrar nas médias, segundo a NHL. Na temporada em andamento, cresce com os jogos."""
    return {t["id"]: t["minimumRegularGamesForGoalieStatsLeaders"] for t in baixa(API + "season")["data"]}


def grava_temporada(s):
    r = temporada(s, minimos()[s])
    assert r["p"] and r["g"], "a API não devolveu jogadores"
    grava(str(s), r)
    print(f"jogadores de {s}: {len(r['p'])} patinadores e {len(r['g'])} goleiros")


def soma(v):
    v = [x for x in v if x is not None]
    return sum(v) if v else None


def carreiras(todas):
    """Totais por jogador. Times na ordem em que jogou e, separado, o time em que jogou mais partidas."""
    saida = {}
    for tipo, it, ij in (("p", 3, 4), ("g", 2, 3)):
        jog = {}
        for s in sorted(todas):
            for r in todas[s][tipo]:
                jog.setdefault(r[0], []).append((s, r))
        linhas = []
        for i, v in jog.items():
            times, jogos = [], {}
            for s, r in v:
                ts = (r[it] or "").replace(" ", "").split(",")
                for t in ts:
                    times += [t] if t not in times else []
                    jogos[t] = jogos.get(t, 0) + r[ij] / len(ts)
            c = lambda k: soma(r[k] for _, r in v)
            ult, principal = v[-1][1], max(jogos, key=jogos.get)
            # última temporada pelo time principal, para usar o escudo da época
            epoca = max(s for s, r in v if principal in (r[it] or ""))
            base = [i, ult[1]] + ([ult[2]] if tipo == "p" else []) + [",".join(times)]
            if tipo == "p":
                com_tempo = [(r[4], r[13]) for _, r in v] if all(r[13] is not None for _, r in v) else []  # como a NHL, só se for a carreira toda
                nums = [c(k) for k in range(4, 13)] + [round(sum(a * b for a, b in com_tempo) / sum(a for a, _ in com_tempo)) if com_tempo else None]
            else:
                # Como a NHL, sem porcentagem se os chutes só foram registrados em parte da carreira
                completo = all(r[11] is not None for _, r in v)
                def_, chutes = (c(10), c(11)) if completo else (None, None)
                nums = [c(k) for k in range(3, 7)] + [round(def_ / chutes, 4) if chutes else None,
                        round(3600 * c(12) / c(13), 3) if c(13) else None, c(9), def_, chutes, c(12), c(13)]
            linhas.append(base + nums + [v[0][0], v[-1][0], principal, epoca])
        saida[tipo] = sorted(linhas, key=lambda r: -(r[7 if tipo == "p" else 4] or 0))
    return saida


def melhores(todas):
    """União das 100 maiores marcas de uma temporada em cada coluna. A temporada entra no fim da linha."""
    saida = {}
    for tipo, colunas, menor in (("p", range(4, 14), ()), ("g", range(3, 10), (8,))):
        linhas = [(r + [s], todas[s]["min"]) for s in todas for r in todas[s][tipo]]
        fica = {}
        for k in colunas:
            v = [r for r, m in linhas if r[k] is not None and (tipo == "p" or k not in (7, 8) or r[3] >= m)]
            v.sort(key=lambda r: r[k], reverse=k not in menor)
            corte = v[MELHORES - 1][k]  # inclui os empatados na última posição, sem passar do dobro
            for r in [r for r in v if (r[k] <= corte if k in menor else r[k] >= corte)][:2 * MELHORES]:
                fica[r[0], r[-1]] = r
        saida[tipo] = list(fica.values())
    return saida


def escudos():
    """Escudo claro de cada time em cada época: {sigla: [[primeira, última temporada, final do endereço]]}."""
    sigla = {t["id"]: t["triCode"] for t in baixa(API + "team")["data"]}
    saida = {}
    for x in baixa("https://records.nhl.com/site/api/logo?limit=2000")["data"]:
        m = re.fullmatch(r"https://assets\.nhle\.com/logos/nhl/svg/(.+)_light\.svg", x["secureUrl"] or "")
        if x["background"] == "light" and m and x["teamId"] in sigla:
            saida.setdefault(sigla[x["teamId"]], []).append([x["startSeason"], x["endSeason"], m[1]])
    return {k: sorted(v) for k, v in sorted(saida.items())}


def main():
    with open(os.path.join(AQUI, "modelo.json"), encoding="utf-8") as a:
        ano = json.load(a)["temporada"]
    atual, m = ano * 10000 + ano + 1, minimos()
    passadas = [s for s in sorted(m) if s < atual]
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda s: temporada(s, m[s]), passadas))
    todas = {s: r for s, r in zip(passadas, res) if r["p"]}  # 2004-05 não teve jogos
    for s, r in todas.items():
        grava(str(s), r)
    grava("carreiras", carreiras(todas))
    grava("melhores", melhores(todas))
    grava("indice", {"atual": atual, "temporadas": [[s, m[s]] for s in sorted(todas, reverse=True)], "escudos": escudos()})
    grava_temporada(atual)
    print(len(todas), "temporadas,", sum(len(r["p"]) + len(r["g"]) for r in todas.values()), "linhas")


if __name__ == "__main__":
    sys.exit(main())
