from datetime import datetime, timezone

from google.cloud import firestore


PALPITES = ("mandante", "empate", "visitante")
_CAMPO_CONFIRMACAO = "palpitesConfirmadosEm"
# mantém os nomes antigos para acessar palpites salvos antes da mudança
_CAMPO_CONFIRMACAO_LEGADO = "apostasConfirmadasEm"
_COLECAO_PALPITES = "palpites"
_COLECAO_LEGADA = "apostas"


def palpites_confirmados(dados_participante):
    return bool(
        dados_participante.get(_CAMPO_CONFIRMACAO)
        or dados_participante.get(_CAMPO_CONFIRMACAO_LEGADO)
    )


def colecao_palpites(participante_ref, dados_participante):
    if (
        not dados_participante.get(_CAMPO_CONFIRMACAO)
        and dados_participante.get(_CAMPO_CONFIRMACAO_LEGADO)
    ):
        return participante_ref.collection(_COLECAO_LEGADA)
    return participante_ref.collection(_COLECAO_PALPITES)


def listar_palpites_para_exclusao(transacao, participante_ref):
    return [
        palpite
        for nome in (_COLECAO_PALPITES, _COLECAO_LEGADA)
        for palpite in participante_ref.collection(nome).stream(transaction=transacao)
    ]


def obter_rodada(db, rodada_id, transacao=None):
    if rodada_id is None:
        return None

    rodada_id = str(rodada_id)
    rodadas = db.collection("rodadas")
    rodada = rodadas.document(rodada_id).get(transaction=transacao)
    if rodada_id.isdecimal() and (not rodada.exists or rodada.to_dict().get("numero") is None):
        # salas antigas guardavam apenas o número como 38
        alternativa = rodadas.document(f"rodada-{rodada_id}").get(transaction=transacao)
        if alternativa.exists:
            rodada = alternativa
    return rodada if rodada.exists else None


def rotulo_rodada(rodada_id, dados):
    rotulo = f"Rodada {dados.get('numero', rodada_id)}"
    if dados.get("teste"):
        rotulo += f" (teste · {rodada_id[:6]})"
    return rotulo


def em_prazo(data, agora):
    return isinstance(data, datetime) and data.tzinfo is not None and data > agora


def confirmar_palpites(transacao, sala_ref, participante_ref, rodada_id_sala, rodada, palpites):
    sala = sala_ref.get(transaction=transacao).to_dict() or {}
    participante = participante_ref.get(transaction=transacao)
    if not participante.exists or sala.get("rodadaId") != rodada_id_sala:
        return "A sala ou a rodada mudou. Volte aos detalhes da sala."
    dados_participante = participante.to_dict()
    if palpites_confirmados(dados_participante):
        return "Seus palpites já foram confirmados."

    jogos_ref = rodada.reference.collection("jogos")
    jogos = {doc.id: doc.to_dict() for doc in jogos_ref.stream(transaction=transacao)}
    if not jogos or jogos.keys() != palpites.keys() or any(p not in PALPITES for p in palpites.values()):
        return "Escolha um palpite para cada jogo da rodada."

    # confere o prazo da sala e de cada jogo antes de gravar
    agora = datetime.now(timezone.utc)
    if sala.get("encerradaEm") or not em_prazo(sala.get("fechaEm"), agora) or any(
        not em_prazo(jogo.get("inicioEm"), agora) or jogo.get("resultado") is not None
        for jogo in jogos.values()
    ):
        return "O prazo para palpitar nesta sala terminou."

    # grava a confirmação e os palpites juntos preservando registros existentes
    palpites_ref = colecao_palpites(participante_ref, dados_participante)
    for jogo_id, palpite in palpites.items():
        transacao.create(palpites_ref.document(jogo_id), {
            "rodadaId": rodada.id,
            "palpite": palpite,
            "enviadaEm": firestore.SERVER_TIMESTAMP,
            "pontosRecebidos": None,
        })
    transacao.update(participante_ref, {_CAMPO_CONFIRMACAO: firestore.SERVER_TIMESTAMP})
    return None
