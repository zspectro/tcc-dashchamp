from datetime import datetime, timezone

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from palpites_db import (
    PALPITES,
    colecao_palpites,
    em_prazo,
    listar_palpites_para_exclusao,
    obter_rodada,
    palpites_confirmados,
)
from usuarios import MEDALHAS, totais_medalhas


def _instante_entrada(dados):
    entrou_em = dados.get("entrouEm")
    if isinstance(entrou_em, datetime) and entrou_em.tzinfo is not None:
        return entrou_em
    return datetime.max.replace(tzinfo=timezone.utc)


def ordenar_participantes(participantes):
    # ordena por pontos e usa a entrada mais antiga para desempatar
    return sorted(
        participantes.items(),
        key=lambda jogador: (-jogador[1].get("pontos", 0), _instante_entrada(jogador[1]), jogador[0]),
    )


def obter_participacoes(db, salas, uid):
    referencias = [sala.reference.collection("participantes").document(uid) for sala in salas]
    if not referencias:
        return {}
    return {
        doc.reference.parent.parent.id: doc
        for doc in db.get_all(referencias)
        if doc.exists
    }


def consulta_salas_da_rodada(db, rodada, transacao=None):
    ids = [rodada.id]
    # inclui salas antigas que guardavam o número da rodada como referência
    numero = rodada.to_dict().get("numero")
    if type(numero) is int and rodada.id in (str(numero), f"rodada-{numero}"):
        rodada_legada = obter_rodada(db, numero, transacao)
        if rodada_legada is not None and rodada_legada.id == rodada.id:
            ids.extend([str(numero), numero])
    return db.collection("salas").where(filter=FieldFilter("rodadaId", "in", list(dict.fromkeys(ids))))


@firestore.transactional
def sair_da_sala(transacao, db, sala_ref, uid):
    sala = sala_ref.get(transaction=transacao).to_dict()
    if sala is None:
        return "Sala não encontrada."
    if sala.get("encerradaEm") or not em_prazo(sala.get("fechaEm"), datetime.now(timezone.utc)):
        return "O prazo para sair desta sala terminou."
    rodada = obter_rodada(db, sala.get("rodadaId"), transacao)
    if rodada is not None and rodada.to_dict().get("encerradaEm"):
        return "O prazo para sair desta sala terminou."

    jogadores = {doc.id: doc for doc in sala_ref.collection("participantes").stream(transaction=transacao)}
    participante = jogadores.pop(uid, None)
    if participante is None:
        return "Você não participa desta sala."

    palpites = listar_palpites_para_exclusao(transacao, participante.reference)
    if not em_prazo(sala.get("fechaEm"), datetime.now(timezone.utc)):
        return "O prazo para sair desta sala terminou."

    for palpite in palpites:
        transacao.delete(palpite.reference)
    transacao.delete(participante.reference)
    # apaga a sala vazia ou passa a administração ao participante mais antigo
    if not jogadores:
        transacao.delete(sala_ref)
    else:
        alteracoes = {"totalParticipantes": len(jogadores)}
        if sala.get("donoUid") == uid:
            alteracoes["donoUid"] = min(
                jogadores, key=lambda id_: (_instante_entrada(jogadores[id_].to_dict()), id_)
            )
        transacao.update(sala_ref, alteracoes)
    return None


@firestore.transactional
def _encerrar_rodada(transacao, rodada_ref):
    rodada = rodada_ref.get(transaction=transacao).to_dict()
    if rodada is None:
        return None

    jogos = {doc.id: doc.to_dict() for doc in rodada_ref.collection("jogos").stream(transaction=transacao)}
    agora = datetime.now(timezone.utc)
    teste_encerrado = rodada.get("teste") and rodada.get("encerradaEm")
    if not jogos or any(
        jogo.get("resultado") not in PALPITES
        or not isinstance(jogo.get("inicioEm"), datetime)
        or jogo["inicioEm"].tzinfo is None
        or (jogo["inicioEm"] > agora and not teste_encerrado)
        for jogo in jogos.values()
    ):
        return None

    if not rodada.get("encerradaEm"):
        transacao.update(rodada_ref, {"aberta": "nao", "encerradaEm": firestore.SERVER_TIMESTAMP})
    return {jogo_id: jogo["resultado"] for jogo_id, jogo in jogos.items()}


@firestore.transactional
def _encerrar_sala(transacao, db, sala_ref, rodada_id, resultados, teste_encerrado=False):
    sala = sala_ref.get(transaction=transacao).to_dict()
    if (
        sala is None
        or sala.get("encerradaEm")
        or sala.get("rodadaId") != rodada_id
        or (not teste_encerrado and em_prazo(sala.get("fechaEm"), datetime.now(timezone.utc)))
    ):
        return False

    jogadores = list(sala_ref.collection("participantes").stream(transaction=transacao))
    # corrige os palpites pendentes antes de calcular a classificação final
    classificacao = {}
    correcoes = []
    for jogador in jogadores:
        dados = jogador.to_dict()
        dados["pontos"] = dados.get("pontos", 0)
        classificacao[jogador.id] = dados
        if not palpites_confirmados(dados):
            continue
        palpites = colecao_palpites(jogador.reference, dados)
        for palpite in palpites.stream(transaction=transacao):
            dados_palpite = palpite.to_dict()
            if dados_palpite.get("pontosRecebidos") is None and palpite.id in resultados:
                pontos = int(dados_palpite.get("palpite") == resultados[palpite.id])
                dados["pontos"] += pontos
                correcoes.append((palpite.reference, pontos))

    premiacoes = []
    for (_, _, campo), (uid, _) in zip(MEDALHAS, ordenar_participantes(classificacao)):
        perfil = db.collection("usuarios").document(uid)
        dados_perfil = perfil.get(transaction=transacao).to_dict() or {}
        medalhas = totais_medalhas(dados_perfil)
        medalhas[campo] += 1
        premiacoes.append((perfil, medalhas))

    # grava a classificação e as medalhas junto com o encerramento da sala
    for palpite, pontos in correcoes:
        transacao.update(palpite, {"pontosRecebidos": pontos, "corrigidaEm": firestore.SERVER_TIMESTAMP})
    for jogador in jogadores:
        pontos = classificacao[jogador.id]["pontos"]
        if pontos != jogador.to_dict().get("pontos"):
            transacao.update(jogador.reference, {"pontos": pontos})
    for perfil, medalhas in premiacoes:
        transacao.set(perfil, medalhas, merge=True)
    transacao.update(sala_ref, {"encerradaEm": firestore.SERVER_TIMESTAMP})
    return True


def encerrar_rodadas(db, rodadas_apuradas=(), salas=None):
    if salas is None:
        salas = db.collection("salas").stream()

    agora = datetime.now(timezone.utc)
    rodadas = {rodada.id: rodada for rodada in rodadas_apuradas}
    referencias_rodadas = {}
    # agrupa as salas para conferir os resultados uma vez por rodada
    salas_por_rodada = {}
    for sala in salas:
        dados = sala.to_dict()
        if dados.get("encerradaEm"):
            continue
        rodada_id = dados.get("rodadaId")
        if rodada_id not in referencias_rodadas:
            referencias_rodadas[rodada_id] = rodadas.get(rodada_id) or obter_rodada(db, rodada_id)
        rodada = referencias_rodadas[rodada_id]
        if rodada is not None:
            dados_rodada = rodada.to_dict()
            teste_encerrado = dados_rodada.get("teste") and dados_rodada.get("encerradaEm")
            if not teste_encerrado and em_prazo(dados.get("fechaEm"), agora):
                continue
            rodadas[rodada.id] = rodada
            salas_por_rodada.setdefault(rodada.id, []).append((sala, rodada_id))

    encerradas = set()
    for rodada in rodadas.values():
        dados = rodada.to_dict()
        teste_encerrado = bool(dados.get("teste") and dados.get("encerradaEm"))
        resultados = _encerrar_rodada(db.transaction(), rodada.reference)
        if resultados is None:
            continue
        for sala, rodada_id in salas_por_rodada.get(rodada.id, ()):
            if _encerrar_sala(db.transaction(), db, sala.reference, rodada_id, resultados, teste_encerrado):
                encerradas.add(sala.id)
    return encerradas
