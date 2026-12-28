"""Simula o resto da fase regular e aplica o M10 congelado aos 16 classificados de cada simulação.

Só depende de numpy. Vitória no shootout conta como meia vitória para cada lado, como no treino do M10.
"""
import numpy as np


def forca(v, n, q, m):
    """Força de cada time na escala logística: campanha atual encolhida em direção ao histórico de 3 anos."""
    peso = n + m["k"]
    return m["b_campanha"] * (v - 0.5 * n) / peso + m["b_historico"] * m["k"] / peso * (q - 0.5)


def chance_mandante(f, casa, fora, m):
    return 1 / (1 + np.exp(-(m["mando"] + f[..., casa] - f[..., fora])))


def tabela(casa, fora, venceu_casa, prorrogacao, shootout, times):
    """Totais por time a partir de jogos encerrados (vetores de mesmo tamanho)."""
    t = {k: np.zeros(times) for k in ["n", "v", "pontos", "rw", "row", "vitorias"]}
    vence, perde = np.where(venceu_casa, casa, fora), np.where(venceu_casa, fora, casa)
    np.add.at(t["n"], casa, 1)
    np.add.at(t["n"], fora, 1)
    np.add.at(t["v"], vence, np.where(shootout, 0.5, 1))
    np.add.at(t["v"], perde, np.where(shootout, 0.5, 0))
    np.add.at(t["pontos"], vence, 2)
    np.add.at(t["pontos"], perde, prorrogacao.astype(float))
    np.add.at(t["rw"], vence, (~prorrogacao).astype(float))
    np.add.at(t["row"], vence, (~shootout).astype(float))
    np.add.at(t["vitorias"], vence, 1)
    return t


def classifica(chave, divisao, conferencia):
    """3 primeiros de cada divisão + 2 melhores restantes de cada conferência. chave: simulações x times."""
    dentro = np.zeros(chave.shape, bool)
    linhas = np.arange(len(chave))[:, None]
    for d in np.unique(divisao):
        idx = np.flatnonzero(divisao == d)
        dentro[linhas, idx[np.argsort(-chave[:, idx], axis=1)[:, :3]]] = True
    resto = np.where(dentro, -np.inf, chave)
    for c in np.unique(conferencia):
        idx = np.flatnonzero(conferencia == c)
        dentro[linhas, idx[np.argsort(-resto[:, idx], axis=1)[:, :2]]] = True
    return dentro


def m10(aprov, rodadas, historico, dentro, coef):
    """Probabilidade de título de cada time em cada simulação (0 para quem não se classificou)."""
    score = np.full(aprov.shape, coef["intercepto"])
    for x, b in [(aprov, coef["aproveitamento"]), (rodadas, coef["rodadas_3_anos"]), (historico, coef["aprov_3_anos"])]:
        x = np.broadcast_to(x, aprov.shape)
        n = dentro.sum(1, keepdims=True)
        media = (x * dentro).sum(1, keepdims=True) / n
        dp = np.sqrt((((x - media) ** 2) * dentro).sum(1, keepdims=True) / (n - 1))
        score = score + b * np.divide(x - media, dp, out=np.zeros(aprov.shape), where=dp > 0)
    p = dentro / (1 + np.exp(-score))
    return p / p.sum(1, keepdims=True)


def simula(t, casa, fora, times, modelo, sims=10000, semente=2026):
    """t: tabela() atual; casa e fora: índices dos jogos restantes; times: dict com q, rodadas, divisao, conferencia."""
    g = np.random.default_rng(semente)
    m, T = modelo["jogo"], len(times["q"])
    f = forca(t["v"], t["n"], times["q"], m) + g.normal(0, m["incerteza"], (sims, T))
    pontos, v, rw, row = (np.tile(t[k], (sims, 1)) for k in ["pontos", "v", "rw", "row"])
    J = len(casa)
    if J:
        ganha = g.random((sims, J)) < chance_mandante(f, casa, fora, m)
        r = g.random((sims, J))
        ot, so = r < m["prorrogacao"], r < m["shootout"]
        for lado, venceu in [(casa, ganha), (fora, ~ganha)]:
            M = np.zeros((J, T), np.float32)
            M[np.arange(J), lado] = 1  # soma os jogos de cada time
            def soma(x):
                return x.astype(np.float32) @ M
            sem_so = soma(venceu & ~so)
            pontos += 2 * soma(venceu) + soma(~venceu & ot)
            v += sem_so + 0.5 * soma(so)
            rw += soma(venceu & ~ot)
            row += sem_so
    jogos = t["n"] + np.bincount(casa, minlength=T) + np.bincount(fora, minlength=T)
    chave = pontos * 1e6 + rw * 1e3 + row + g.random((sims, T))
    dentro = classifica(chave, times["divisao"], times["conferencia"])
    p = m10(v / jogos, times["rodadas"], times["q"], dentro, modelo["m10"])
    return {"titulo": p.mean(0), "playoffs": dentro.mean(0), "pontos": pontos.mean(0),
            "titulo_se_classificar": p.sum(0) / np.maximum(dentro.sum(0), 1)}
