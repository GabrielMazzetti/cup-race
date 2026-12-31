"""Cards colecionáveis dos jogadores: um arquivo pequeno por jogador, que a página só baixa quando alguém clica no nome.

Têm card todos os que jogaram ou estão em um elenco na temporada atual e as lendas: Hall da Fama, os 100 maiores
escolhidos pela NHL, vencedores de prêmios individuais, os 200 maiores pontuadores, os 75 goleiros com mais vitórias
e os líderes de cada franquia. A temporada atual não fica no arquivo: a página soma a partir de site/jogadores/.

atualiza.py usa grava_novos() para quem estreou depois da última geração. O resto só muda uma vez por ano, depois de
jogadores.py e times.py:

Uso: python cards.py   (refaz site/jogadores/cards/ inteiro; leva alguns minutos)
"""
import html
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from jogadores import API, AQUI, baixa

SITE = os.path.join(AQUI, "site")
PASTA = os.path.join(SITE, "jogadores", "cards")
FORA_DO_GELO = {"Lester Patrick Trophy", "Jim Gregory General Manager of the Year Award", "E.J. McGuire Award of Excellence", "NHL Lifetime Achievement Award"}
SEM_FOTO = 20000  # abaixo deste tamanho, em bytes, é a silhueta que a NHL usa quando não há foto (duas versões: 11.875 e 16.126)


def le(caminho):
    """Lê um dos arquivos .js do site."""
    with open(os.path.join(SITE, caminho), encoding="utf-8") as a:
        t = a.read()
    return json.loads(t[t.index("]=") + 2:])


def grava(nome, valor):
    os.makedirs(PASTA, exist_ok=True)
    with open(os.path.join(PASTA, f"{nome}.js"), "w", encoding="utf-8", newline="\n") as a:
        a.write(f"(window.CARDS=window.CARDS||{{}})['{nome}']=" + json.dumps(valor, ensure_ascii=False, separators=(",", ":")) + "\n")


def tem_foto(i):
    pedido = urllib.request.Request(f"https://assets.nhle.com/mugs/nhl/latest/{i}.png", method="HEAD", headers={"User-Agent": "cup-race/1.0"})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as r:
            return int(r.headers["content-length"] or 0) > SEM_FOTO
    except OSError:
        return False


def segundos(t):
    m, s = t.split(":")
    return 60 * int(m) + int(s)


def ficha(i):
    return baixa(f"https://api-web.nhle.com/v1/player/{i}/landing")


def card(d, linhas):
    """linhas: {"P" ou "G": temporadas regulares já encerradas, na ordem}, tiradas de site/jogadores/."""
    nome = lambda x: x and x["default"]
    gol = d["position"] == "G"
    po = {}
    for s in d.get("seasonTotals", []):
        if s["leagueAbbrev"] != "NHL" or s["gameTypeId"] != 3 or not s.get("gamesPlayed"):
            continue
        v = [s["gamesPlayed"]] + ([s.get("wins"), s.get("shotsAgainst"), s.get("goalsAgainst"), s.get("shutouts"),
                                   segundos(s["timeOnIce"]) if s.get("timeOnIce") else None] if gol
                                  else [s.get("goals"), s.get("assists"), s.get("points")])
        # Nos anos 1920, houve quem jogasse por dois times nos mesmos playoffs
        po[s["season"]] = [x if y is None else y if x is None else x + y for x, y in zip(po.get(s["season"], [None] * len(v)), v)]
    dr = d.get("draftDetails")
    return {
        "nome": nome(d["firstName"]) + " " + nome(d["lastName"]), "num": d.get("sweaterNumber"), "pos": d["position"],
        "nasc": d.get("birthDate"), "cidade": nome(d.get("birthCity")), "estado": nome(d.get("birthStateProvince")), "pais": d.get("birthCountry"),
        "cm": d.get("heightInCentimeters"), "kg": d.get("weightInKilograms"), "lado": d.get("shootsCatches"), "foto": tem_foto(d["playerId"]),
        "draft": dr and [dr["year"], dr["teamAbbrev"], dr["round"], dr["overallPick"]],
        "hof": bool(d.get("inHHOF")), "top100": bool(d.get("inTop100AllTime")),
        "premios": [[a["trophy"]["default"], a["trophy"].get("fr"), sorted(s["seasonId"] for s in a["seasons"])] for a in d.get("awards", []) if a["trophy"]["default"] not in FORA_DO_GELO],
        "temporadas": linhas.get("G" if gol else "P", []), "playoffs": [[s] + v for s, v in sorted(po.items())]}


def nesta_temporada(atual):
    n = le(f"jogadores/{atual}.js")
    return {r[0] for t in "pg" for r in n[t]} | {p[0] for t in le("times/elencos.js").values() for p in t["elenco"]}


def grava_novos(atual, publicado):
    """Quem estreou desde a última geração. Reaproveita o card que já está no ar para não consultar a NHL a cada rodada."""
    indice = le("jogadores/cards/indice.js")
    novos = sorted(nesta_temporada(atual) - set(indice["tem"]))

    def um(i):
        try:
            with urllib.request.urlopen(f"{publicado}jogadores/cards/{i}.js", timeout=20) as r, open(os.path.join(PASTA, f"{i}.js"), "wb") as a:
                a.write(r.read())
        except OSError:
            try:
                grava(i, card(ficha(i), {}))
            except Exception as e:
                return print("card não gerado:", i, repr(e))
        return i

    with ThreadPoolExecutor(4) as ex:
        feitos = [i for i in ex.map(um, novos) if i]
    grava("indice", {**indice, "tem": sorted(indice["tem"] + feitos)})
    print("cards novos:", len(feitos), "de", len(novos))


def simples(t):
    return unicodedata.normalize("NFKD", html.unescape(t)).encode("ascii", "ignore").decode().lower()


ACERVO = "https://forge-dapi.d3.nhle.com/v2/content/en-us/photos?$limit=100&"
JOGANDO = re.compile(r"\b(skates|saves?|defends|shoots|controls|handles|tends|warms up|battles|passes|plays the puck|moves the puck|carries)\b")
FORA_DE_JOGO = re.compile(r"practice|training camp|media|poses|headshot|portrait|interview|locker|draft|bench|anthem|ceremony|statue|former|coach")


def acervo_da_nhl(filtro):
    pedido = urllib.request.Request(ACERVO + filtro, headers={"User-Agent": "cup-race/1.0"})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as r:
            return json.load(r)["items"]
    except (OSError, ValueError, KeyError):
        return []


def escolhe_foto(nome, fotos):
    """A foto de jogo mais nova entre estas: o nome do jogador antes de qualquer outro na legenda, com o número e um
    verbo de jogo logo depois. As legendas de vídeo não têm número e às vezes mostram o adversário, então ficam de fora."""
    for f in sorted(fotos, key=lambda f: f["contentDate"], reverse=True):
        legenda = simples(f["fields"].get("caption") or "")
        onde, imagem = legenda.find(simples(nome)), (f.get("image") or {}).get("templateUrl") or ""
        depois = legenda[onde + len(nome):onde + len(nome) + 75]
        if (0 <= onde < 90 and "#" not in legenda[:onde] and JOGANDO.search(depois) and re.match(r" ?[#(]\d", depois) and not FORA_DE_JOGO.search(legenda)
                and "/prd/" in imagem and sum(t["slug"].startswith("playerid-") for t in f.get("tags", [])) < 2):
            autor = re.findall(r"\(Photo by ([^)]+)\)", f["fields"]["caption"]) or [f["fields"].get("credit") or "NHL"]
            return [imagem.split("/prd/")[1], autor[0]]


def confere_fotos(publicado):
    """Fotos em jogo do verso do card. A NHL usa uma vista da arena, igual para vários jogadores, quando não tem foto de alguém
    (é comum depois de uma troca de time), então a página só mostra as fotos aprovadas aqui; nos outros cards, repete o retrato.

    verso.js: fotos escolhidas olhando uma por uma, que valem antes de qualquer outra: {id: [foto, autoria]} no acervo da NHL
    ou {id: [autoria, página, licença, endereço da licença]} nas de licença livre, guardadas em jogadores/fotos/.
    fotos.js: {"dia", "ok": {id: versão da foto}, "nao": {id: versão}, "acervo": {id: [foto, autoria]}}.
    A lista inicial foi conferida olhando foto por foto. Quando a NHL troca uma foto, a nova só é aprovada se a legenda gravada no arquivo tiver o nome do jogador e ninguém mais usar a mesma.
    Consulta a NHL uma vez por dia; nas outras rodadas, reaproveita a lista que já está no ar."""
    F, hoje = le("jogadores/cards/fotos.js"), time.strftime("%Y-%m-%d", time.gmtime())
    try:
        with urllib.request.urlopen(f"{publicado}jogadores/cards/fotos.js?t={int(time.time())}", timeout=20) as r:
            t = r.read().decode("utf-8")
        no_ar = json.loads(t[t.index("]=") + 2:])
        if no_ar["dia"] > F["dia"]:
            F = no_ar
    except (OSError, ValueError, KeyError) as e:
        print("lista de fotos publicada não lida:", repr(e))
    if F["dia"] >= hoje:
        return grava("fotos", F)

    def pede(i, **extra):
        p = urllib.request.Request(f"https://assets.nhle.com/mugs/actionshots/1296x729/{i}.jpg", **extra)
        p.add_header("User-Agent", "cup-race/1.0")
        return urllib.request.urlopen(p, timeout=30)

    def versao(i):
        for espera in (1, 3, 0):
            try:
                with pede(i, method="HEAD") as r:
                    return r.headers["etag"].strip('"')[:10]
            except (OSError, AttributeError):
                time.sleep(espera)

    def tem_nome(i):
        try:
            with pede(i, headers={"Range": "bytes=0-65535"}) as r:  # a legenda fica no começo do arquivo
                return simples(le(f"jogadores/cards/{i}.js")["nome"]) in simples(r.read(65536).decode("utf-8", "ignore"))
        except OSError:
            return False

    ids = [str(i) for i in le("jogadores/cards/indice.js")["tem"]]
    with ThreadPoolExecutor(8) as ex:  # sem resposta da NHL, vale a última versão conhecida
        V = {i: v or F["ok"].get(i) or F["nao"].get(i) for i, v in zip(ids, ex.map(versao, ids))}
        vezes = {}
        for v in V.values():
            vezes[v] = vezes.get(v, 0) + 1
        mudou = [i for i in ids if V[i] and V[i] not in (F["ok"].get(i), F["nao"].get(i))]
        nome = dict(zip(mudou, ex.map(lambda i: vezes[V[i]] == 1 and tem_nome(i), mudou)))
    ok = {i: V[i] for i in ids if V[i] and (nome[i] if i in nome else i in F["ok"])}
    # Quem ficou sem foto (estreantes e trocados de time): procura nas marcadas com o jogador e nas 2.000 últimas da NHL, uns três dias
    acervo, escolhidas = {i: x for i, x in F.get("acervo", {}).items() if i not in ok}, le("jogadores/cards/verso.js")
    faltam = {i: le(f"jogadores/cards/{i}.js")["nome"] for i in ids if i not in ok and i not in escolhidas and i not in acervo}
    with ThreadPoolExecutor(4) as ex:
        novas = [f for v in ex.map(lambda k: acervo_da_nhl(f"$skip={k}"), range(0, 2000, 100)) for f in v] if faltam else []
        for i, marcadas in zip(faltam, ex.map(lambda i: acervo_da_nhl(f"tags.slug=playerid-{i}"), faltam)):
            if x := escolhe_foto(faltam[i], novas + marcadas):
                acervo[i] = x
    grava("fotos", {"dia": hoje, "ok": ok, "nao": {i: V[i] for i in ids if V[i] and i not in ok}, "acervo": acervo})
    print("fotos em jogo:", len(ok), "aprovadas de", len(ids), "|", len(mudou), "mudaram,", sum(nome.values()), "aprovadas pela legenda,", len(acervo), "do acervo")


def main():
    indice = le("jogadores/indice.js")
    atual, temporadas = indice["atual"], sorted(s for s, _ in indice["temporadas"] if s < indice["atual"])
    linhas = {}
    for s in temporadas:
        n = le(f"jogadores/{s}.js")
        for r in n["p"]:
            linhas.setdefault(r[0], {}).setdefault("P", []).append([s, r[3].replace(" ", ""), r[4], r[5], r[6], r[7]])
        for r in n["g"]:  # jogos, vitórias, chutes, gols sofridos, jogos sem sofrer gol e tempo; a página calcula as médias
            linhas.setdefault(r[0], {}).setdefault("G", []).append([s, r[2].replace(" ", ""), r[3], r[4], r[11], r[12], r[9], r[13]])
    car, elencos, agora = le("jogadores/carreiras.js"), le("times/elencos.js"), nesta_temporada(atual)
    p, g = [r[0] for r in car["p"]], [r[0] for r in car["g"]]
    certos = agora | set(p[:200]) | set(g[:75]) | {r[0] for t in elencos.values() for k in ("pontos", "vitorias") for r in t[k]}
    # O Hall da Fama só aparece na ficha de cada um: consulta quem jogou bastante para a sua época
    minimo = lambda ultima: 60 if ultima < 19501951 else 300 if ultima < 19701971 else 550
    veteranos = {r[0] for r in car["p"] if r[4] >= minimo(r[15])} | {r[0] for r in car["g"] if r[3] >= minimo(r[15]) / 2}
    premiados = {x["playerId"] for x in baixa("https://records.nhl.com/site/api/award-details?limit=-1")["data"]
                 if x["playerId"] and x["trophyId"] != 1 and x["status"] == "WINNER"}
    pedir = sorted(certos | veteranos | {i for i in premiados if i in linhas})
    print(len(pedir), "fichas a consultar")
    with ThreadPoolExecutor(8) as ex:
        F = dict(zip(pedir, ex.map(ficha, pedir)))
    fica = [i for i, d in F.items() if i in certos or d.get("inHHOF") or d.get("inTop100AllTime")
            or any(a["trophy"]["default"] not in FORA_DO_GELO | {"Stanley Cup"} for a in d.get("awards", []))]
    with ThreadPoolExecutor(8) as ex:
        C = dict(zip(fica, ex.map(lambda i: card(F[i], linhas.get(i, {})), fica)))
    fotos, verso = le("jogadores/cards/fotos.js"), le("jogadores/cards/verso.js")
    shutil.rmtree(PASTA, ignore_errors=True)
    grava("fotos", fotos)
    grava("verso", verso)
    for i, c in C.items():
        grava(i, c)
    nomes = {x["triCode"]: x["fullName"].split(" (")[0] for x in baixa(API + "team")["data"]}
    usados = {t for c in C.values() for x in c["temporadas"] for t in x[1].split(",")} | {c["draft"][1] for c in C.values() if c["draft"]}
    grava("indice", {"tem": sorted(C), "times": {k: v for k, v in sorted(nomes.items()) if k in usados}})
    print(len(C), "cards:", len(agora & set(C)), "desta temporada,", sum(c["hof"] for c in C.values()), "do Hall da Fama,",
          sum(c["top100"] for c in C.values()), "dos 100 maiores,", sum(not c["foto"] for c in C.values()), "sem foto")


if __name__ == "__main__":
    sys.exit(main())
