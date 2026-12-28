"""Congela o M10, ajusta o modelo de jogo e confere a simulação em temporadas passadas. Saída: dashboard/modelo.json

Rodar uma vez por ano, na máquina que tem as bases. O site usa só o modelo.json.
"""
import importlib
import json
import os
import sys

import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(AQUI), AQUI]
import motor

m1 = importlib.import_module("01_tratamento")
h2 = importlib.import_module("02_base_modelo")
h4 = importlib.import_module("04_variaveis_hipoteses")
h8 = importlib.import_module("08_experiencia_ou_qualidade")
h5 = h8.h5
ANO = 2026
V = ["aproveitamento", "rodadas_3_anos", "aprov_3_anos"]
DIVISOES = {
    "Atlântico": "BOS BUF DET FLA MTL OTT TBL TOR", "Metropolitana": "CAR CBJ NJD NYI NYR PHI PIT WSH",
    "Central": "CHI COL DAL MIN NSH STL UTA WPG", "Pacífico": "ANA CGY EDM LAK SEA SJS VAN VGK",
}
FRANQUIA = {"ATL": "WPG", "ARI": "UTA"}


def le_jogos():
    t = pd.read_csv(m1.original("all_teams.csv"), usecols=[
        "season", "gameId", "gameDate", "playerTeam", "opposingTeam", "home_or_away", "situation", "iceTime",
        "goalsFor", "goalsAgainst", "playoffGame"])
    return t[t.situation == "all"].replace({"playerTeam": m1.SIGLAS})


def historico(t):
    """aprov_3_anos e rodadas_3_anos de cada franquia, de 2008 a ANO."""
    base = pd.read_csv(os.path.join(h8.PASTA, "base_modelo.csv"),
                       usecols=["temporada", "time", "aproveitamento", "rodadas_vencidas"])
    u = t[t.season == ANO - 1]
    r = u[u.playoffGame == 0]
    novo = ((r.goalsFor > r.goalsAgainst) + 0.5 * (r.goalsFor == r.goalsAgainst)).groupby(r.playerTeam).mean()
    novo = novo.rename("aproveitamento").to_frame()
    novo["rodadas_vencidas"] = h2.respostas(u).droplevel(0).rodadas_vencidas
    atual = pd.DataFrame({"temporada": ANO, "time": novo.index})
    b = pd.concat([base, novo.rename_axis("time").reset_index().assign(temporada=ANO - 1), atual], ignore_index=True)
    b["rodadas_3_anos"] = h4.rodadas_anteriores(b)
    b["aprov_3_anos"] = h8.aproveitamento_anterior(b)
    b["time"] = b.time.replace(FRANQUIA)
    return b


def jogos_em_linhas(t, b):
    """Uma linha por jogo da fase regular, com a campanha de cada lado antes do jogo."""
    r = t[t.playoffGame == 0].sort_values(["season", "gameDate", "gameId"]).copy()
    # Em 106 jogos do ARI em casa os dois lados constam como visitantes (ver 01_tratamento)
    sem_mandante = r.groupby("gameId").home_or_away.transform(lambda x: (x == "HOME").sum()) == 0
    r.loc[sem_mandante & (r.playerTeam == "ARI"), "home_or_away"] = "HOME"
    r["playerTeam"] = r.playerTeam.replace(FRANQUIA)
    r["v"] = (r.goalsFor > r.goalsAgainst) + 0.5 * (r.goalsFor == r.goalsAgainst)
    g = r.groupby(["season", "playerTeam"])
    r["antes_n"], r["antes_v"] = g.cumcount(), g.v.cumsum() - r.v
    q = b.set_index(["temporada", "time"]).aprov_3_anos
    r["q"] = pd.Series(q.reindex(pd.MultiIndex.from_frame(r[["season", "playerTeam"]])).to_numpy(), r.index).fillna(0.5)
    c, f = (r[r.home_or_away == x].set_index("gameId") for x in ["HOME", "AWAY"])
    j = c.join(f[["playerTeam", "antes_n", "antes_v", "q"]], rsuffix="_f", how="inner")
    assert len(j) == len(c) == len(f)
    j["ot"], j["so"] = j.iceTime > 3600, j.goalsFor == j.goalsAgainst
    return j


def ajusta_jogo(j):
    """Logística do resultado (shootout = 0,5); k, o peso do histórico, é escolhido prevendo cada ano pelos outros."""
    def X(d, k):
        lado = [((d["antes_v" + s] - 0.5 * d["antes_n" + s]) / (d["antes_n" + s] + k),
                 k * (d["q" + s] - 0.5) / (d["antes_n" + s] + k)) for s in ["", "_f"]]
        return np.column_stack([np.ones(len(d)), lado[0][0] - lado[1][0], lado[0][1] - lado[1][1]])

    def newton(A, y):
        b = np.zeros(A.shape[1])
        for _ in range(30):
            p = 1 / (1 + np.exp(-A @ b))
            b += np.linalg.solve(A.T @ (A * (p * (1 - p))[:, None]), A.T @ (y - p))
        return b

    d = j[j.season >= 2009]
    y, s, notas = d.v.to_numpy(), d.season.to_numpy(), {}
    for k in [10, 20, 30, 40, 60, 80, 120]:
        A, perda = X(d, k), []
        for a in np.unique(s):
            p = 1 / (1 + np.exp(-A[s == a] @ newton(A[s != a], y[s != a])))
            perda.append(-(y[s == a] * np.log(p) + (1 - y[s == a]) * np.log(1 - p)))
        notas[k] = np.concatenate(perda).mean()
    k = min(notas, key=notas.get)
    b = newton(X(d, k), y)
    m = y.mean()
    print("log loss por jogo:", {a: round(x, 5) for a, x in notas.items()},
          "| só mando:", round(-(m * np.log(m) + (1 - m) * np.log(1 - m)), 5))
    rec = j[j.season >= 2021]
    return {"k": k, "mando": b[0], "b_campanha": b[1], "b_historico": b[2],
            "prorrogacao": rec.ot.mean(), "shootout": rec.so.mean(), "incerteza": 0.0}


def info_times(b, ano):
    nomes = sorted(" ".join(DIVISOES.values()).split())
    div = {t: d for d, l in DIVISOES.items() for t in l.split()}
    h = b[b.temporada == ano].set_index("time").reindex(nomes)
    # Sem histórico completo de 3 anos usa-se o que existe; sem nenhum, a média da liga
    return nomes, {"q": h.aprov_3_anos.fillna(0.5).to_numpy(float), "rodadas": h.rodadas_3_anos.fillna(0).to_numpy(float),
                   "divisao": np.array([div[t] for t in nomes]),
                   "conferencia": np.array(["Leste" if div[t] in ("Atlântico", "Metropolitana") else "Oeste" for t in nomes])}


def confere(j, b, t, modelo, fracoes=(0.1, 0.25, 0.45, 0.7, 0.9)):
    """Refaz as previsões de 2021 a 2025 (mesmas divisões de hoje) em vários pontos da temporada."""
    linhas = []
    for ano in range(2021, 2026):
        nomes, info = info_times(b, ano)
        ind = {n: i for i, n in enumerate(nomes)}
        d = j[j.season == ano].sort_values("gameDate")
        casa, fora = d.playerTeam.map(ind).to_numpy(), d.playerTeam_f.map(ind).to_numpy()
        # A base não diz quem venceu o shootout: sorteio
        so = d.so.to_numpy()
        ganhou = np.where(so, np.random.default_rng(ano).random(len(d)) < 0.5, d.goalsFor > d.goalsAgainst)
        po = t[(t.season == ano) & (t.playoffGame == 1)].playerTeam.replace(FRANQUIA).unique()
        campeao = b[(b.temporada == ano) & (b.rodadas_vencidas == 4)].time.item()
        for f in fracoes:
            c = int(len(d) * f)
            tab = motor.tabela(casa[:c], fora[:c], ganhou[:c], d.ot.to_numpy()[:c], so[:c], len(nomes))
            r = motor.simula(tab, casa[c:], fora[c:], info, modelo, 3000)
            linhas.append(pd.DataFrame({"ano": ano, "fracao": f, "time": nomes, "playoffs": r["playoffs"],
                                        "titulo": r["titulo"], "foi": np.isin(nomes, po), "campeao": np.array(nomes) == campeao}))
    return pd.concat(linhas, ignore_index=True)


def main():
    t = le_jogos()
    b = historico(t)
    d = pd.read_csv(os.path.join(h8.PASTA, "base_h18_h19.csv"))
    coef, _, _ = h5.logistica(h5.padroniza(d, V), d.campeao.to_numpy())
    print("M10, razões de chances:", dict(zip(V, np.exp(coef[1:]).round(2))))
    j = jogos_em_linhas(t[t.season < ANO], b)
    modelo = {"temporada": ANO, "treino": "2008 a 2024", "m10": dict(zip(["intercepto"] + V, coef.tolist())),
              "jogo": ajusta_jogo(j)}
    resultados = {}
    for inc in [0.0, 0.1, 0.2, 0.3]:
        modelo["jogo"]["incerteza"] = inc
        c = confere(j, b, t, modelo)
        p = c.playoffs.clip(0.0005, 0.9995)
        c["perda"] = -np.where(c.foi, np.log(p), np.log(1 - p))
        resultados[inc] = c
        print(f"incerteza {inc}: log loss de classificação {c.perda.mean():.4f}", c.groupby("fracao").perda.mean().round(3).to_dict())
    melhor = min(resultados, key=lambda i: resultados[i].perda.mean())
    modelo["jogo"]["incerteza"] = melhor
    c = resultados[melhor]
    faixa = pd.cut(c.playoffs, [-0.01, 0.1, 0.3, 0.5, 0.7, 0.9, 1])
    print("\nCalibração da chance de playoffs:\n", c.groupby(faixa, observed=True).agg(
        previsto=("playoffs", "mean"), observado=("foi", "mean"), n=("foi", "size")).round(3).to_string())
    x = c[c.campeao].assign(perda=lambda z: -np.log(z.titulo.clip(1e-4)))
    print("\nChance dada ao futuro campeão (1/32 = log loss 3,466):\n",
          x.pivot(index="ano", columns="fracao", values="titulo").round(3).to_string(),
          "\nlog loss:", x.groupby("fracao").perda.mean().round(3).to_dict())

    nomes, info = info_times(b, ANO)
    modelo["times"] = {n: {"aprov_3_anos": round(float(info["q"][i]), 5), "rodadas_3_anos": int(info["rodadas"][i]),
                           "divisao": info["divisao"][i], "conferencia": info["conferencia"][i]}
                       for i, n in enumerate(nomes)}
    with open(os.path.join(AQUI, "modelo.json"), "w", encoding="utf-8") as a:
        json.dump(modelo, a, ensure_ascii=False, indent=1)
    print("\n", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in modelo["jogo"].items()})
    print({n: (v["aprov_3_anos"], v["rodadas_3_anos"]) for n, v in modelo["times"].items()})


if __name__ == "__main__":
    main()
