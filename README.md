# **DashChamp**

Projeto de TCC por: Bernardo William (bernardo5.bw@gmail.com), Jhonathas Oliveira (jhonathasoliveirasouza@gmail.com), Miguel Ferraz (miguelferrazsm@gmail.com) e Miguel Mathias (miguelmathias08@gmail.com)\
Orientador(a): Michelle Freitas (michelle.freitas@gsuite.iff.edu.br) \
Coorientador(a): Guilherme Godoy (g.godoy@gsuite.iff.edu.br)

## Executar o DashChamp

Use `streamlit run app.py`. A sessão da conta é restaurada no mesmo navegador por até sete dias. Para encerrá-la, use **Perfil → Sair da conta**.

## Código de cadastro por e-mail

Para enviar os códigos pelo Gmail, ative a verificação em duas etapas na conta Google que vai enviar as mensagens. Gere uma senha de app chamada `DashChamp`. [Senhas de app do Google](https://myaccount.google.com/apppasswords)

Acrescente estas linhas ao arquivo `.env`, na mesma pasta de `app.py`. Preencha `SMTP_USER` com o Gmail remetente e `SMTP_PASSWORD` com a senha de app gerada, sem espaços.

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=seuemail@gmail.com
SMTP_PASSWORD=cole_a_senha_de_app_aqui
```

Reinicie o Streamlit. No DashChamp, abra **Cadastre-se**, digite um e-mail ao qual você tenha acesso e clique em **Enviar código**. Confira também a pasta de spam.

Se o app estiver hospedado, configure essas mesmas variáveis no ambiente da hospedagem. Para usar outro provedor SMTP, preencha os dados dele. `SMTP_FROM` é opcional e assume o valor de `SMTP_USER`.
