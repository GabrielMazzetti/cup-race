"""Baixa os resultados do dia, recalcula as chances e grava dashboard/site/dados.js.

É um .js, e não um .json, para a página também funcionar quando aberta direto do disco.

Uso: python dashboard/atualiza.py   (só depende de numpy e de dashboard/modelo.json)
Usa apenas a fase regular da temporada atual: os playoffs dela nunca entram.
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import cards
import jogadores
import motor
import times

API = "https://api-web.nhle.com/v1/"
ENCERRADO = {"FINAL", "OFF"}
PUBLICADO = "https://gabrielmazzetti.github.io/cup-race/"


def baixa(caminho, tentativas=4):
    for i in range(tentativas):
        try:
            pedido = urllib.request.Request(API + caminho, headers={"User-Agent": "cup-race/1.0"})
            with urllib.request.urlopen(pedido, timeout=30) as r:
                return json.load(r)
        except OSError:
            if i == tentativas - 1:
                raise


def calendario(ano):
    """Todos os jogos da fase regular, semana a semana."""
    jogos = {}
    semanas = [(date(ano, 9, 20) + timedelta(days=7 * i)).isoformat() for i in range(33)]  # até o começo de maio
    with ThreadPoolExecutor(6) as ex:
        respostas = list(ex.map(lambda d: baixa("schedule/" + d), semanas))
    for s in respostas:
        for d in s["gameWeek"]:
            for g in d["games"]:
                if g["gameType"] == 2 and g["season"] == ano * 10000 + ano + 1 and g.get("gameScheduleState") != "CNCL":
                    jogos[g["id"]] = {
                        "data": d["date"], "inicio": g["startTimeUTC"], "casa": g["homeTeam"]["abbrev"],
                        "fora": g["awayTeam"]["abbrev"], "fim": g["gameState"] in ENCERRADO,
                        "gc": g["homeTeam"].get("score"), "gf": g["awayTeam"].get("score"),
                        "tipo": g.get("gameOutcome", {}).get("lastPeriodType", "REG")}
    return sorted(jogos.values(), key=lambda g: (g["data"], g["inicio"]))


def main():
    with open(os.path.join(AQUI, "modelo.json"), encoding="utf-8") as a:
        modelo = json.load(a)
    ano, T = modelo["temporada"], modelo["times"]
    nomes = list(T)
    ind = {n: i for i, n in enumerate(nomes)}
    info = {"q": np.array([T[n]["aprov_3_anos"] for n in nomes]),
            "rodadas": np.array([T[n]["rodadas_3_anos"] for n in nomes], float),
            "divisao": np.array([T[n]["divisao"] for n in nomes]),
            "conferencia": np.array([T[n]["conferencia"] for n in nomes])}

    jogos = calendario(ano)
    assert {g["casa"] for g in jogos} == set(nomes), "os times da temporada mudaram: rodar treina.py"
    casa = np.array([ind[g["casa"]] for g in jogos])
    fora = np.array([ind[g["fora"]] for g in jogos])
    fim = np.array([g["fim"] for g in jogos])
    ganhou = np.array([g["fim"] and g["gc"] > g["gf"] for g in jogos])
    ot = np.array([g["tipo"] in ("OT", "SO") for g in jogos])
    so = np.array([g["tipo"] == "SO" for g in jogos])
    data = np.array([g["data"] for g in jogos])
    assert fim.any(), "a temporada ainda não começou"

    def estado(feito):
        return motor.tabela(casa[feito], fora[feito], ganhou[feito], ot[feito], so[feito], len(nomes))

    # Confere com a tabela oficial
    oficial = {s["teamAbbrev"]["default"]: s for s in baixa("standings/now")["standings"]}
    t = estado(fim)
    dif = [n for i, n in enumerate(nomes) if oficial.get(n, {}).get("seasonId") == ano * 10000 + ano + 1 and
           (t["n"][i], t["pontos"][i], t["rw"][i], t["row"][i]) !=
           tuple(oficial[n][k] for k in ["gamesPlayed", "points", "regulationWins", "regulationPlusOtWins"])]
    print("times que diferem da tabela oficial:", dif or "nenhum")
    if len(dif) > 4:  # até 4 pode ser jogo que acabou de terminar
        sys.exit("resultados não batem com a tabela oficial; dados.js não foi alterado")

    # Reconstrói cada dia com o que se sabia nele, inclusive antes do primeiro jogo
    dias = sorted(set(data[fim]))
    vespera = (datetime.fromisoformat(dias[0]) - timedelta(days=1)).date().isoformat()
    semana = (date.fromisoformat(dias[-1]) - timedelta(days=7)).isoformat()
    corte = max(d for d in [vespera] + dias if d <= max(semana, vespera))
    serie = []
    for d in [vespera] + dias:
        feito = fim & (data <= d)
        # Mais simulações hoje e há 7 dias, para a variação não ser ruído
        r = motor.simula(estado(feito), casa[~feito], fora[~feito], info, modelo, 20000 if d in (corte, dias[-1]) else 3000)
        serie.append(r)

    f = motor.forca(t["v"], t["n"], info["q"], modelo["jogo"])
    p_casa = motor.chance_mandante(f, casa, fora, modelo["jogo"])
    falta = np.flatnonzero(~fim)
    proximos = falta[data[falta] == min(data[falta])] if len(falta) else []
    perto = serie[([vespera] + dias).index(corte)]["titulo"], r["titulo"]
    saida = {
        "atualizado": datetime.now(timezone.utc).isoformat(timespec="minutes"), "temporada": f"{ano}-{(ano + 1) % 100:02d}",
        "ultimo_dia": dias[-1], "jogos_feitos": int(fim.sum()), "jogos_total": len(jogos), "simulacoes": 20000,
        "dias": [vespera] + dias,
        "times": {n: {
            "titulo": round(float(r["titulo"][i]), 4), "variacao": round(float(perto[1][i] - perto[0][i]), 4),
            "playoffs": round(float(r["playoffs"][i]), 4), "pontos_previstos": round(float(r["pontos"][i])),
            "jogos": int(t["n"][i]), "vitorias": int(t["vitorias"][i]),
            "derrotas": int(t["n"][i] - t["vitorias"][i] - (t["pontos"][i] - 2 * t["vitorias"][i])),
            "derrotas_ot": int(t["pontos"][i] - 2 * t["vitorias"][i]), "pontos": int(t["pontos"][i]),
            "aproveitamento": round(float(t["v"][i] / max(t["n"][i], 1)), 4),
            # Posição e forma vêm da tabela oficial, que já aplica os critérios de desempate
            "pos_divisao": oficial[n]["divisionSequence"], "wildcard": oficial[n]["wildcardSequence"],
            "ult10": [oficial[n][k] for k in ["l10Wins", "l10Losses", "l10OtLosses"]],
            **T[n], "serie": [round(float(s["titulo"][i]), 4) for s in serie]} for i, n in enumerate(nomes)},
        "ultimos": [{k: g[k] for k in ["casa", "fora", "gc", "gf", "tipo"]} for g in jogos if g["fim"] and g["data"] == dias[-1]],
        "proximos": [{"inicio": jogos[k]["inicio"], "data": jogos[k]["data"], "casa": jogos[k]["casa"],
                      "fora": jogos[k]["fora"], "p_casa": round(float(p_casa[k]), 3)} for k in proximos]}
    assert abs(sum(v["titulo"] for v in saida["times"].values()) - 1) < 0.005
    os.makedirs(os.path.join(AQUI, "site"), exist_ok=True)
    with open(os.path.join(AQUI, "site", "dados.js"), "w", encoding="utf-8") as a:
        a.write("window.DADOS=" + json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n")
    # Um problema nos jogadores ou nos elencos não pode impedir a atualização das chances: mantém a versão que está no ar
    temporada = ano * 10000 + ano + 1
    for grava, arquivo in ((jogadores.grava_temporada, f"jogadores/{temporada}.js"), (times.grava_elencos, "times/elencos.js"),
                          (lambda s: times.grava_classificacao(s, oficial.values()), "times/classificacao_atual.js")):
        try:
            grava(temporada)
        except Exception as e:
            print(arquivo, "não atualizado:", repr(e))
            with urllib.request.urlopen(PUBLICADO + arquivo, timeout=30) as r, open(os.path.join(AQUI, "site", arquivo), "wb") as a:
                a.write(r.read())
    try:
        cards.grava_novos(temporada, PUBLICADO)
    except Exception as e:
        print("cards novos não gerados:", repr(e))
    try:
        cards.confere_fotos(PUBLICADO)
    except Exception as e:
        print("fotos em jogo não conferidas:", repr(e))
    print(saida["ultimo_dia"], saida["jogos_feitos"], "de", saida["jogos_total"], "jogos")
    for n, v in sorted(saida["times"].items(), key=lambda x: -x[1]["titulo"]):
        print(f"{n} título {v['titulo']:6.1%} (7 dias {v['variacao']:+.1%}) playoffs {v['playoffs']:6.1%} "
              f"{v['pontos']:3} pts em {v['jogos']}, aprov. {v['aproveitamento']:.3f}, 3 anos {v['aprov_3_anos']:.3f}, rodadas {v['rodadas_3_anos']}")


if __name__ == "__main__":
    main()
