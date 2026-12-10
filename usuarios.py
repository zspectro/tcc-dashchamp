import logging

import firebase_admin
from dotenv import load_dotenv
from firebase_admin import auth, credentials, firestore
from google.api_core.exceptions import GoogleAPIError


logger = logging.getLogger(__name__)
_COLECAO_FOTOS_PERFIL = "fotos_perfil"
MEDALHAS = (
    ("🥇", "Ouro", "medalhas_ouro"),
    ("🥈", "Prata", "medalhas_prata"),
    ("🥉", "Bronze", "medalhas_bronze"),
)


def salvar_foto_perfil(db, uid, foto):
    db.collection(_COLECAO_FOTOS_PERFIL).document(uid).set({"imagem": foto})


def obter_fotos_perfil(db, uids):
    colecao = db.collection(_COLECAO_FOTOS_PERFIL)
    referencias = [colecao.document(uid) for uid in uids]
    return {
        doc.id: doc.get("imagem")
        for doc in db.get_all(referencias)
        if doc.exists
    }


def totais_medalhas(dados):
    return {campo: dados.get(campo, 0) for _, _, campo in MEDALHAS}


@firestore.transactional
def _salvar_dados(transacao, referencia, dados):
    atuais = referencia.get(transaction=transacao).to_dict() or {}
    alteracoes = dict(dados)
    # preenche apenas os contadores que ainda não existem no perfil
    alteracoes.update({campo: 0 for _, _, campo in MEDALHAS if campo not in atuais})
    if alteracoes:
        transacao.set(referencia, alteracoes, merge=True)


def salvar_usuario(db, usuario):
    dados = {}

    if usuario.display_name is not None:
        dados["nome"] = usuario.display_name
    if usuario.email is not None:
        dados["email"] = usuario.email

    _salvar_dados(db.transaction(), db.collection("usuarios").document(usuario.uid), dados)


def sincronizar_usuario(db, usuario):
    try:
        salvar_usuario(db, usuario)
    # registra a falha de sincronização para que o fluxo possa continuar
    except GoogleAPIError as erro:
        logger.warning("Falha na sincronização do usuário com o Firestore (%s)", type(erro).__name__)


if __name__ == "__main__":
    load_dotenv()
    firebase_admin.initialize_app(
        credentials.Certificate("serviceAccountKey.json")
    )
    db = firestore.client()

    total = 0
    for usuario in auth.list_users().iterate_all():
        salvar_usuario(db, usuario)
        total += 1

    # completa os contadores também nos perfis que já estavam no banco
    perfis = list(db.collection("usuarios").select([campo for _, _, campo in MEDALHAS]).stream())
    for perfil in perfis:
        if any(campo not in perfil.to_dict() for _, _, campo in MEDALHAS):
            _salvar_dados(db.transaction(), perfil.reference, {})

    print(f"{total} contas sincronizadas e {len(perfis)} perfis com contadores de medalhas.")
