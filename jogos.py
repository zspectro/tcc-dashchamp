from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from football_data import ErroFootballData, consultar_football_data


BRASILEIRAO = "/competitions/BSA"
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")
DIAS_A_FRENTE = 7
# guarda as respostas da api por 30 minutos para evitar consultas repetidas
TEMPO_CACHE = 1800
DIAS_DA_SEMANA = (
    "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
    "Sexta-feira", "Sábado", "Domingo",
)
# usa os nomes pelos quais os times são mais conhecidos
NOMES_POPULARES = {
    "Cruzeiro EC": "Cruzeiro",
    "EC Bahia": "Bahia",
    "EC Vitória": "Vitória",
    "Fluminense FC": "Fluminense",
    "Mirassol FC": "Mirassol",
    "CA Mineiro": "Atlético-MG",
    "Chapecoense AF": "Chapecoense",
    "CR Vasco da Gama": "Vasco",
    "Coritiba FBC": "Coritiba",
    "Santos FC": "Santos",
    "Clube do Remo": "Remo",
    "SE Palmeiras": "Palmeiras",
    "CR Flamengo": "Flamengo",
    "CA Paranaense": "Athletico-PR",
    "SC Corinthians Paulista": "Corinthians",
    "Botafogo FR": "Botafogo",
    "Grêmio FBPA": "Grêmio",
    "São Paulo FC": "São Paulo",
    "SC Internacional": "Internacional",
    "RB Bragantino": "Bragantino",
}


@st.cache_data(ttl=TEMPO_CACHE, max_entries=4, show_spinner=False)
def _buscar_partidas(hoje, ultimo_dia):
    dados = consultar_football_data(
        f"{BRASILEIRAO}/matches",
        params={
            "dateFrom": hoje.isoformat(),
            # amplia a busca para incluir jogos noturnos que viram o dia em utc
            "dateTo": (ultimo_dia + timedelta(days=2)).isoformat(),
            "status": "TIMED",
        },
    )
    partidas = dados.get("matches")
    if not isinstance(partidas, list):
        raise ErroFootballData("A football-data.org retornou uma lista de jogos inválida.")
    return partidas


def _rotulo_dia(dia, hoje):
    dias_relativos = {hoje: "Hoje", hoje + timedelta(days=1): "Amanhã"}
    nome_dia = dias_relativos.get(dia, DIAS_DA_SEMANA[dia.weekday()])
    return f"{nome_dia}, {dia:%d/%m}"


def obter_jogos_por_dia():
    agora = datetime.now(FUSO_BRASILIA)
    hoje = agora.date()
    ultimo_dia = hoje + timedelta(days=DIAS_A_FRENTE)
    por_dia = {}

    for partida in _buscar_partidas(hoje, ultimo_dia):
        data_utc = partida.get("utcDate")
        if partida.get("status") != "TIMED" or not data_utc:
            continue

        # usa o horário de brasília para filtrar e agrupar os jogos
        inicio = datetime.fromisoformat(data_utc.replace("Z", "+00:00"))
        inicio = inicio.astimezone(FUSO_BRASILIA)
        if inicio < agora or inicio.date() > ultimo_dia:
            continue

        casa = partida.get("homeTeam") or {}
        fora = partida.get("awayTeam") or {}
        mandante = casa.get("name") or casa.get("shortName")
        visitante = fora.get("name") or fora.get("shortName")
        if not mandante or not visitante:
            continue

        por_dia.setdefault(inicio.date(), []).append({
            "mandante": NOMES_POPULARES.get(mandante, mandante),
            "visitante": NOMES_POPULARES.get(visitante, visitante),
            "escudo_mandante": casa.get("crest"),
            "escudo_visitante": fora.get("crest"),
            "horario": inicio.strftime("%H:%M"),
        })

    # ordena os dias por data e os jogos de cada dia por horário
    return [
        (_rotulo_dia(dia, hoje), sorted(jogos, key=lambda jogo: jogo["horario"]))
        for dia, jogos in sorted(por_dia.items())
    ]


@st.cache_data(ttl=TEMPO_CACHE, show_spinner="Consultando a rodada do Brasileirão...")
def obter_rodada_atual() -> int | None:
    dados = consultar_football_data(BRASILEIRAO)
    return (dados.get("currentSeason") or {}).get("currentMatchday")


if __name__ == "__main__":
    for rotulo, jogos in obter_jogos_por_dia():
        print(rotulo)
        for jogo in jogos:
            print("  ", jogo["horario"], jogo["mandante"], "x", jogo["visitante"])
