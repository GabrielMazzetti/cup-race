# Cup Race

Daily Stanley Cup chances for every NHL team, from a statistical model fed with regular-season results.

**Live:** https://gabrielmazzetti.github.io/cup-race/

**Credits:** the model is by Gabriel Mazzetti, who set the question, the hypotheses and the statistical direction. The programming was done with the support of [Claude](https://claude.com/claude-code), Anthropic's AI.

---

# Corrida pela Stanley Cup

**Créditos:** o modelo é de Gabriel Mazzetti, que definiu a pergunta, as hipóteses e a direção estatística. A programação foi feita com o suporte do Claude, a IA da Anthropic.

Chances de título de cada time da NHL, recalculadas com os resultados da fase regular.

| Arquivo | Papel |
|---|---|
| `modelo.json` | M10 congelado (treino de 2008 a 2024), modelo de jogo e histórico de cada time |
| `motor.py` | Simula os jogos que faltam e aplica o M10 aos 16 classificados |
| `atualiza.py` | Baixa os resultados, confere com a tabela oficial e grava `site/dados.js` |
| `jogadores.py` | Estatísticas dos jogadores desde 1917-18. O `atualiza.py` usa para a temporada atual; rodar inteiro uma vez por ano, depois do `treina.py` |
| `cards.py` | Cards dos jogadores: todos os atuais e as lendas (Hall da Fama, 100 maiores da NHL, premiados e recordistas). O `atualiza.py` usa para quem estreia; rodar inteiro uma vez por ano, depois do `jogadores.py` e do `times.py`. Também confere, uma vez por dia, se a foto em jogo do verso é mesmo do jogador e procura uma no acervo da NHL para quem estreou. As fotos escolhidas olhando uma por uma estão em `site/jogadores/cards/verso.js`, com o crédito, que aparece no card; as de licença livre (Wikimedia Commons) ficam em `site/jogadores/fotos/` |
| `times.py` | Elenco, história e ídolos dos 32 times, e a classificação de todas as temporadas. O `atualiza.py` usa para os elencos e a classificação atual; rodar inteiro uma vez por ano |
| `site/textos.js` | Os textos nos cinco idiomas |
| `site/index.html` | A página, com cinco abas. Funciona publicada ou aberta direto do disco |
| `treina.py` | Gera o `modelo.json`. Só roda no projeto completo, uma vez por temporada (mudar `ANO`) |
| `.github/workflows/atualiza.yml` | Atualiza e publica no GitHub Pages |

**Atualizar à mão:** `python atualiza.py` (precisa só de numpy).

**Publicar:** esta pasta é a raiz do repositório. No GitHub, em Settings > Pages, escolher "GitHub Actions" como fonte. O GitHub pausa agendamentos de repositórios públicos sem atividade por 60 dias.

Resultados: API pública da NHL (não documentada oficialmente). Treino: dados do MoneyPuck, uso não comercial com crédito.
