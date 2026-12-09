import re
from unicodedata import normalize

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait


TABELA_GE = "https://ge.globo.com/futebol/brasileirao-serie-a/"


def normalizar_time(nome):
    # padroniza os nomes para comparar os times do ge com os do banco
    nome = normalize("NFKD", nome.casefold()).encode("ascii", "ignore").decode("ascii")
    nome = " ".join(re.findall(r"[a-z0-9]+", nome)).removeprefix("red bull ")
    # aceita também a grafia antiga de athletico pr
    return {"atletico pr": "athletico pr"}.get(nome, nome)


def extrair_resultados(cards, rodada):
    resultados = {}
    pagina = BeautifulSoup("".join(cards), "html.parser")
    jogos = pagina.select(".lista-jogos__jogo")
    # pula o primeiro jogo da rodada 37 porque ele ficou fora do banco
    if rodada == 37:
        jogos = jogos[1:] 

    for card in jogos:
        status = card.select_one(".jogo__transmissao--broadcast")
        # o ge usa saiba como foi para sinalizar jogos encerrados
        if status is None or status.get_text(strip=True).casefold() != "saiba como foi":
            continue

        times = card.select(".equipes__nome")
        gol_mandante = card.select_one(".placar-box__valor--mandante")
        gol_visitante = card.select_one(".placar-box__valor--visitante")
        data = card.select_one('meta[itemprop="startDate"]')
        # usa o ano da partida para distinguir confrontos de temporadas diferentes
        temporada = data.get("content", "")[:4] if data else ""
        if len(times) != 2 or gol_mandante is None or gol_visitante is None or not temporada.isdecimal():
            continue
        placar = [gol.get_text(strip=True) for gol in (gol_mandante, gol_visitante)]
        if not all(gol.isdecimal() for gol in placar):
            continue

        mandante, visitante = (normalizar_time(time.get_text(strip=True)) for time in times)
        casa, fora = map(int, placar)
        resultado = "empate" if casa == fora else "mandante" if casa > fora else "visitante"
        resultados[int(temporada), mandante, visitante] = resultado
    return resultados


def _ler_rodada(navegador):
    rotulo, cards = navegador.execute_script("""
        return [document.querySelector('.lista-jogos__navegacao--rodada')?.textContent,
                [...document.querySelectorAll('.lista-jogos__jogo')].map(j => j.outerHTML)];
    """)
    numero = re.match(r"\s*(\d+)", rotulo or "")
    # se os cartões ainda não apareceram o selenium tenta ler a página de novo
    return (int(numero[1]), cards) if numero and cards else None


def buscar_resultados_ge():
    """busca os resultados da rodada que já abre no ge"""
    opcoes = webdriver.ChromeOptions()
    opcoes.add_argument("--headless=new")
    # começa a leitura com o html pronto sem esperar as imagens
    opcoes.page_load_strategy = "eager"
    with webdriver.Chrome(options=opcoes) as navegador:
        navegador.set_page_load_timeout(30)
        navegador.get(TABELA_GE)
        rodada, cards = WebDriverWait(navegador, 15).until(_ler_rodada)
    return rodada, extrair_resultados(cards, rodada)
