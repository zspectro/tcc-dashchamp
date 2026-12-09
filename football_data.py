import os

import requests
from dotenv import load_dotenv


BASE_URL = "https://api.football-data.org/v4"

load_dotenv()


class ErroFootballData(RuntimeError):
    """Falha ao consultar a football-data.org."""


def consultar_football_data(endpoint, *, params=None):
    chave = os.getenv("API_KEY", "").strip()
    if not chave:
        raise ErroFootballData("Configure a API_KEY da football-data.org.")

    try:
        resposta = requests.get(
            f"{BASE_URL}{endpoint}",
            headers={"X-Auth-Token": chave},
            params=params,
            timeout=(5, 30),
        )
        resposta.raise_for_status()
        dados = resposta.json()
    # mostra mensagens específicas para problemas de acesso e limite de consultas
    except requests.HTTPError as erro:
        status = erro.response.status_code
        if status in (401, 403):
            mensagem = "Verifique a chave e as permissões na football-data.org."
        elif status == 429:
            mensagem = "Limite de consultas da football-data.org atingido. Tente novamente em instantes."
        else:
            mensagem = f"Erro HTTP {status} ao consultar a football-data.org."
        raise ErroFootballData(mensagem) from erro
    except requests.exceptions.JSONDecodeError as erro:
        raise ErroFootballData("A football-data.org retornou uma resposta inválida.") from erro
    except requests.RequestException as erro:
        raise ErroFootballData("Falha na conexão com a football-data.org. Tente novamente.") from erro

    # as telas esperam receber um objeto json da api
    if not isinstance(dados, dict):
        raise ErroFootballData("A football-data.org retornou uma resposta inválida.")
    return dados
