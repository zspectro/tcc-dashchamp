import re
from datetime import datetime, timedelta
from unicodedata import combining, normalize
from urllib.parse import urlencode, urljoin

import requests
import streamlit as st
from bs4 import BeautifulSoup

URL_BUSCA = "https://busca.ebc.com.br/sites/agenciabrasil/nodes"
DIAS_RECENTES = 150
MAX_POR_TEMA = 5
TEMPO_CACHE = 21600

# liga o nome de cada aba aos termos usados na busca
TEMAS = {
    "Apostas e bets": "apostas esportivas bets",
    "Vício e saúde mental": "ludopatia dependência apostas",
    "Endividamento": "endividamento apostas online",
    "Regulamentação": "regulamentação bets fiscalização",
    "Futebol e bets": "bets patrocínio futebol",
}


def _ler_data(texto):
    achou = re.search(r"(\d{2}/\d{2}/\d{4})(?:\s+(?:às|as)\s+(\d{2}:\d{2}))?", texto)
    if not achou:
        return None
    dia, hora = achou.groups()
    try:
        if hora:
            return datetime.strptime(f"{dia} {hora}", "%d/%m/%Y %H:%M")
        return datetime.strptime(dia, "%d/%m/%Y")
    except ValueError:
        return None
    
def _limpar(texto):
    return " ".join(texto.split())


def _palavras(texto):
    # separa palavras inteiras ignorando maiúsculas e acentos
    normalizado = normalize("NFD", texto.casefold())
    sem_acentos = "".join(letra for letra in normalizado if not combining(letra))
    return set(re.findall(r"[^\W_]+", sem_acentos))


@st.cache_data(ttl=TEMPO_CACHE, show_spinner=False)
def buscar_noticias(termo):
    data_limite = datetime.now() - timedelta(days=DIAS_RECENTES)
    palavras_buscadas = _palavras(termo)

    # a busca da ebc usa sort vazio para a opção mais recentes
    url = f"{URL_BUSCA}?{urlencode({'q': termo, 'sort': ''})}"
    resposta = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    resposta.raise_for_status()
    # tenta detectar a codificação para preservar os acentos
    if not resposta.encoding or resposta.encoding.lower() == "iso-8859-1":
        resposta.encoding = resposta.apparent_encoding
    sopa = BeautifulSoup(resposta.text, "html.parser")

    noticias = []
    for item in sopa.select("ul li"):
        link = item.find("a", href=True)
        elemento_titulo = item.find(["h2", "h3", "h4"])
        info_data = item.select_one("p.info-new")
        if not link or not elemento_titulo or not info_data:
            continue

        # ignora a notícia quando nenhuma palavra da busca aparece no título
        titulo = _limpar(elemento_titulo.get_text(" ", strip=True))
        if palavras_buscadas.isdisjoint(_palavras(titulo)):
            continue

        # mantém apenas notícias recentes com uma data válida
        data = _ler_data(info_data.get_text(" ", strip=True))
        if data is None or data < data_limite:
            continue

        # usa o primeiro parágrafo que não contém os dados da publicação
        resumo = ""
        for p in item.find_all("p"):
            if "info-new" not in p.get("class", []):
                resumo = _limpar(p.get_text(" ", strip=True)), "..."
                break

        imagem = item.find("img")
        noticias.append({
            "titulo": titulo,
            "resumo": resumo[:300],
            "url": urljoin("https://agenciabrasil.ebc.com.br/", link["href"]),
            "imagem": urljoin("https://busca.ebc.com.br/", imagem["src"]) if imagem and imagem.get("src") else None,
            "publicada_em": data,
        })

        if len(noticias) >= MAX_POR_TEMA:
            break

    return noticias


def obter_noticias_por_tema():
    """Retorna {nome_do_tema: [notícias]} sem repetir a mesma matéria entre temas."""
    resultado = {}
    # evita mostrar a mesma matéria em mais de uma aba
    links_vistos = set()

    for nome, termo in TEMAS.items():
        noticias = buscar_noticias(termo)

        escolhidas = []
        for n in noticias:
            if n["url"] in links_vistos:
                continue
            links_vistos.add(n["url"])
            escolhidas.append({**n, "categoria": nome})
        resultado[nome] = escolhidas

    return resultado
