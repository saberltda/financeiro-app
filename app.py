import streamlit as st
import pandas as pd
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import plotly.express as px
from sqlalchemy import create_engine, text
import streamlit.components.v1 as components
import secrets
import hashlib
import extra_streamlit_components as stx
import io
import json
import logging
from xml.sax.saxutils import escape as xml_escape

# Importações do ReportLab para o Relatório PDF
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

# Registro simples de erros no log do servidor (segurança/correção M2):
# erro de banco não some mais em silêncio — fica gravado no log para
# investigar, em vez de a tela só mostrar "tente novamente".
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("saber_uber99")

st.set_page_config(
    page_title="Saber Uber99", 
    page_icon="🚗", 
    layout="wide",
    initial_sidebar_state="collapsed"
)

FUSO_SP = ZoneInfo("America/Sao_Paulo")

def obter_data_hoje():
    return datetime.now(FUSO_SP).date()

# Oculta Share, Menu Streamlit, Rodapé e ajusta espaçamento do topo
st.markdown("""
<style>
    #MainMenu {visibility: hidden;}
    header {visibility: hidden;}
    footer {visibility: hidden;}
    div[data-testid="stDecoration"] {display: none;}
    div[data-testid="stToolbar"] {visibility: hidden; height: 0%; position: fixed;}
    
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 2rem !important;
    }

    div[data-testid="stMetricValue"] > div {
        font-size: 1.35rem !important;
        font-weight: 700 !important;
    }
    .stButton button {
        border-radius: 8px;
        min-height: 44px;
    }
    .card-fechamento-km {
        padding: 14px 18px;
        border-radius: 10px;
        background-color: rgba(0, 204, 150, 0.08);
        border: 1px solid rgba(0, 204, 150, 0.3);
        margin-bottom: 12px;
    }
    div[data-testid="stDateInput"] input {
        caret-color: transparent !important;
        cursor: pointer !important;
    }

    /* Celular (tela estreita): fileiras de cartões de resumo (métricas)
       passam a caber 2 por linha, em vez de apertar 3–4 lado a lado.
       Só vale para fileiras que contêm métricas; no computador nada muda. */
    @media (max-width: 640px) {
        div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) {
            flex-wrap: wrap !important;
        }
        div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div[data-testid="stColumn"],
        div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div[data-testid="column"] {
            flex: 1 1 44% !important;
            min-width: 44% !important;
        }
    }
</style>
""", unsafe_allow_html=True)

# Conexão com o Supabase
raw_url = st.secrets["database"]["url"]
if raw_url.startswith("postgresql://"):
    raw_url = raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
elif raw_url.startswith("postgres://"):
    raw_url = raw_url.replace("postgres://", "postgresql+psycopg://", 1)

if "sslmode" not in raw_url:
    raw_url += "?sslmode=require" if "?" not in raw_url else "&sslmode=require"

@st.cache_resource
def get_db_engine():
    return create_engine(raw_url, pool_pre_ping=True, pool_recycle=300)

engine = get_db_engine()

# --- "MANTER CONECTADO": bilhete (cookie) de 30 dias (item 43) ---
# Troca do link permanente de acesso (primeira revisão, A2; ver
# MUDANCAS.md, itens 35 e 43): em vez de uma chave eterna escrita no
# endereço da página, o login por senha grava um bilhete DENTRO do
# navegador da pessoa (cookie "saber_sessao", válido por 30 dias).
# No banco fica só o RESUMO (hash SHA-256) do bilhete, na tabela
# sessoes_lembrete — o bilhete em si nunca é guardado no banco.
# Venceu o prazo, foi revogado ou a pessoa clicou em sair: o bilhete
# para de valer e a entrada volta a ser e-mail e senha, que seguem
# intactos (bcrypt) como entrada garantida.
COOKIE_SESSAO_NOME = "saber_sessao"
COOKIE_SESSAO_DIAS = 30

cookie_manager = stx.CookieManager()

# --- AUTENTICAÇÃO SEGURA ---
# Item 43: garantir_chave_acesso e buscar_usuario_por_chave são LEGADO.
# Nenhum caminho de login usa mais a chave_acesso (o link permanente foi
# aposentado); as duas funções ficam definidas só para não mexer em nada
# além do necessário — podem ser apagadas numa limpeza futura, junto com
# a coluna, se o Diego aprovar. A coluna usuarios.chave_acesso NÃO foi
# tocada.
def garantir_chave_acesso(user_id):
    nova_chave = secrets.token_urlsafe(24)
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE usuarios 
                SET chave_acesso = :k 
                WHERE id = :uid AND chave_acesso IS NULL;
            """), {"k": nova_chave, "uid": user_id})
        return nova_chave
    except Exception:
        return None

def buscar_usuario_por_chave(chave_acesso):
    if not chave_acesso:
        return None
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT id, email, nome, ativo, chave_acesso
                FROM usuarios 
                WHERE chave_acesso = :chave
                LIMIT 1;
            """)
            result = conn.execute(query, {"chave": chave_acesso.strip()}).fetchone()
            if result:
                return {
                    "id": result[0],
                    "email": result[1],
                    "nome": result[2],
                    "ativo": bool(result[3]),
                    "chave_acesso": result[4]
                }
            return None
    except Exception:
        return None

# --- Sessões do "manter conectado" (item 43) ---
def _agora_sp_sem_fuso():
    # O banco guarda os horários sem fuso (mesmo padrão usado em
    # dias_fechados): hora de São Paulo com o fuso retirado antes de
    # gravar e de comparar.
    return datetime.now(FUSO_SP).replace(tzinfo=None)

def _garantir_tabela_sessoes():
    # PASSO DE BANCO (item 43): a tabela do "manter conectado" é criada
    # com "IF NOT EXISTS" no primeiro uso, igual à tabela de metas
    # (item 27). Se o banco não aceitar, o bilhete simplesmente não é
    # criado nem conferido, e o login por senha segue sozinho.
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS sessoes_lembrete (
                    id SERIAL PRIMARY KEY,
                    usuario_id INTEGER NOT NULL,
                    token_hash TEXT NOT NULL,
                    criado_em TIMESTAMP NOT NULL,
                    expira_em TIMESTAMP NOT NULL,
                    revogado BOOLEAN NOT NULL DEFAULT FALSE
                );
            """))
    except Exception:
        pass

def _hash_token_sessao(token_puro):
    return hashlib.sha256(token_puro.encode("utf-8")).hexdigest()

def criar_sessao_lembrete(user_id):
    # Cria o bilhete de 30 dias logo depois de um login por senha que
    # deu certo. Devolve (token_puro, expira_em, sessao_id) ou None se
    # o banco falhar — nesse caso a pessoa continua logada nesta
    # visita, só não fica "lembrada" na próxima.
    try:
        _garantir_tabela_sessoes()
        token_puro = secrets.token_urlsafe(32)
        agora = _agora_sp_sem_fuso()
        expira = agora + timedelta(days=COOKIE_SESSAO_DIAS)
        with engine.begin() as conn:
            res = conn.execute(text("""
                INSERT INTO sessoes_lembrete (usuario_id, token_hash, criado_em, expira_em)
                VALUES (:uid, :th, :agora, :expira)
                RETURNING id;
            """), {"uid": user_id, "th": _hash_token_sessao(token_puro), "agora": agora, "expira": expira}).fetchone()
        return token_puro, expira, (res[0] if res else None)
    except Exception:
        logger.exception("Falha de banco ao criar a sessão de 'manter conectado'.")
        return None

def buscar_usuario_por_token_sessao(token_puro):
    # Entrada silenciosa pelo bilhete: confere o resumo do token contra
    # as sessões NÃO revogadas e dentro do prazo. Devolve o mesmo
    # formato de usuário do login por senha, mais o "_sessao_id" da
    # sessão que abriu a porta (para o botão "Sair" revogar esta).
    if not token_puro:
        return None
    try:
        _garantir_tabela_sessoes()
        with engine.connect() as conn:
            res = conn.execute(text("""
                SELECT u.id, u.email, u.nome, u.ativo, u.chave_acesso, s.id
                FROM sessoes_lembrete s
                JOIN usuarios u ON u.id = s.usuario_id
                WHERE s.token_hash = :th
                  AND s.revogado = FALSE
                  AND s.expira_em > :agora
                LIMIT 1;
            """), {"th": _hash_token_sessao(token_puro), "agora": _agora_sp_sem_fuso()}).fetchone()
            if res:
                return {
                    "id": res[0],
                    "email": res[1],
                    "nome": res[2],
                    "ativo": bool(res[3]),
                    "chave_acesso": res[4],
                    "_sessao_id": res[5]
                }
            return None
    except Exception:
        logger.exception("Falha de banco ao conferir a sessão de 'manter conectado'.")
        return None

def revogar_sessao_lembrete(sessao_id):
    # Revoga UMA sessão (a deste navegador) — é o que o "Sair" faz.
    if not sessao_id:
        return
    try:
        _garantir_tabela_sessoes()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE sessoes_lembrete SET revogado = TRUE WHERE id = :sid;
            """), {"sid": sessao_id})
    except Exception:
        logger.exception("Falha de banco ao revogar a sessão de 'manter conectado'.")

def revogar_todas_sessoes_lembrete(user_id):
    # Revoga TODAS as sessões do usuário de uma vez — é o botão
    # "Sair de todos os aparelhos", o cancelamento que o link
    # permanente não permitia fazer.
    try:
        _garantir_tabela_sessoes()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE sessoes_lembrete SET revogado = TRUE
                WHERE usuario_id = :uid AND revogado = FALSE;
            """), {"uid": user_id})
    except Exception:
        logger.exception("Falha de banco ao revogar todas as sessões de 'manter conectado'.")

def _apagar_cookie_sessao():
    try:
        cookie_manager.delete(COOKIE_SESSAO_NOME)
    except Exception:
        pass

def autenticar_usuario_senha(email_digitado, senha_digitada):
    # Segurança A1: o login aceita SOMENTE a senha guardada com bcrypt
    # (crypt). A comparação com a senha em texto puro (OR senha_hash =
    # :senha) foi retirada — quem ainda tiver a senha antiga gravada sem
    # criptografia NÃO consegue mais entrar e precisa de redefinição
    # feita pelo administrador (ver MUDANCAS.md, item 31).
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT id, email, nome, ativo, chave_acesso
                FROM usuarios 
                WHERE LOWER(email) = LOWER(:email) 
                  AND senha_hash = crypt(:senha, senha_hash)
                LIMIT 1;
            """)
            result = conn.execute(query, {
                "email": email_digitado.strip(),
                "senha": senha_digitada
            }).fetchone()
            
            if result:
                user_dict = {
                    "id": result[0],
                    "email": result[1],
                    "nome": result[2],
                    "ativo": bool(result[3]),
                    "chave_acesso": result[4]
                }
                # Item 43: a chave_acesso não é mais gerada nem usada.
                # Quem mantém a pessoa logada ao recarregar é o bilhete
                # de 30 dias (tabela sessoes_lembrete), criado no login
                # em verificar_login. O campo segue no dicionário só
                # para manter o formato de usuário que o resto do
                # arquivo já conhecia.
                return user_dict
            return None
    except Exception:
        logger.exception("Falha de banco ao autenticar usuário.")
        st.error("Não foi possível entrar agora. Verifique sua conexão e tente novamente.")
        return None

def atualizar_senha_usuario(user_id, senha_atual, nova_senha):
    # Segurança A1: a conferência da senha atual também é só com bcrypt,
    # igual ao login — sem o atalho da senha em texto puro.
    try:
        with engine.begin() as conn:
            check_query = text("""
                SELECT id FROM usuarios 
                WHERE id = :uid 
                  AND senha_hash = crypt(:senha_atual, senha_hash);
            """)
            valido = conn.execute(check_query, {"uid": user_id, "senha_atual": senha_atual}).fetchone()
            if not valido:
                return False, "A senha atual informada está incorreta."

            up_query = text("""
                UPDATE usuarios 
                SET senha_hash = crypt(:nova_senha, gen_salt('bf')),
                    primeiro_acesso = FALSE
                WHERE id = :uid;
            """)
            conn.execute(up_query, {"uid": user_id, "nova_senha": nova_senha})
            return True, "Senha alterada com sucesso!"
    except Exception:
        logger.exception("Falha de banco ao atualizar a senha.")
        return False, "Não foi possível atualizar a senha agora. Tente novamente em instantes."

# Proteção contra tentativa repetida de senha (segurança M1):
# a contagem de erros fica na memória do servidor (st.cache_resource),
# valendo para todas as sessões deste processo — não só para a aba de
# quem está tentando. Depois de 5 erros seguidos no mesmo e-mail, aquele
# e-mail fica 10 minutos sem conseguir entrar, nem com a senha certa.
# Se o servidor reiniciar, a contagem zera: limitação aceita, pelo
# tamanho do sistema (a alternativa seria tabela nova no banco).
@st.cache_resource
def _registro_tentativas_login():
    return {}

def _login_bloqueado_segundos(email_norm):
    reg = _registro_tentativas_login().get(email_norm)
    if not reg or not reg.get("bloqueado_ate"):
        return 0
    restante = (reg["bloqueado_ate"] - datetime.now(FUSO_SP)).total_seconds()
    return int(restante) + 1 if restante > 0 else 0

def _registrar_erro_login(email_norm):
    reg = _registro_tentativas_login()
    atual = reg.get(email_norm, {"erros": 0, "bloqueado_ate": None})
    atual["erros"] += 1
    if atual["erros"] >= 5:
        atual["bloqueado_ate"] = datetime.now(FUSO_SP) + timedelta(minutes=10)
        atual["erros"] = 0
        logger.warning("Login bloqueado por 10 minutos após 5 senhas erradas seguidas: %s", email_norm)
    reg[email_norm] = atual

def _limpar_erros_login(email_norm):
    _registro_tentativas_login().pop(email_norm, None)

def verificar_usuario_ativo_banco(user_id):
    # Reconferência de assinatura durante a sessão (auditoria 2, item C12):
    # devolve True/False do campo "ativo" no banco. Se a consulta falhar,
    # devolve True — erro de conexão não pode derrubar quem está usando.
    try:
        with engine.connect() as conn:
            res = conn.execute(
                text("SELECT ativo FROM usuarios WHERE id = :uid LIMIT 1;"),
                {"uid": user_id}
            ).fetchone()
            return bool(res[0]) if res else False
    except Exception:
        return True

# --- VERIFICAÇÃO DE LOGIN STRICT ---
def verificar_login():
    if "usuario_logado" not in st.session_state:
        st.session_state["usuario_logado"] = None

    if st.session_state["usuario_logado"] is not None:
        return True

    # "Manter conectado" (item 43): sem usuário na sessão, tenta o
    # bilhete guardado no navegador. A tentativa acontece NO MÁXIMO uma
    # vez por sessão de verdade: o CookieManager pode devolver o
    # dicionário de cookies vazio na primeira passada (o componente
    # ainda está carregando), então a tentativa só é dada por feita
    # quando um token aparece — e esta função NUNCA chama rerun por
    # causa do cookie (sem loop). Sem token, nenhuma consulta ao banco
    # é feita. Achou sessão válida e não revogada: entra em silêncio.
    # Não achou: cai na tela de login normal logo abaixo, que é a
    # entrada garantida. O antigo login pelo endereço (?acesso=...)
    # foi removido: endereço antigo com a chave não entra mais.
    if not st.session_state.get("_cookie_sessao_resolvido"):
        token_cookie = None
        try:
            todos_cookies = cookie_manager.get_all()
            if todos_cookies:
                token_cookie = todos_cookies.get(COOKIE_SESSAO_NOME)
        except Exception:
            token_cookie = None
        if token_cookie:
            st.session_state["_cookie_sessao_resolvido"] = True
            user_cookie = buscar_usuario_por_token_sessao(token_cookie)
            if user_cookie:
                if user_cookie["ativo"]:
                    st.session_state["usuario_logado"] = user_cookie
                    st.session_state["_sessao_lembrete_id"] = user_cookie.get("_sessao_id")
                    return True
                else:
                    st.error("⛔ Sua assinatura está inativa ou cancelada.")
                    st.stop()

    col_vazia1, col_centro, col_vazia2 = st.columns([1, 2.5, 1])
    with col_centro:
        st.markdown("<div style='height: 40px;'></div>", unsafe_allow_html=True)
        st.markdown("<h3 style='text-align: center;'>🔒 Saber Uber99</h3>", unsafe_allow_html=True)
        st.caption("<p style='text-align: center;'>Digite seu e-mail e senha cadastrados:</p>", unsafe_allow_html=True)

        with st.form("form_login_seguro"):
            email_input = st.text_input("E-mail:", placeholder="seu_email@exemplo.com").strip().lower()
            senha_input = st.text_input("Senha:", type="password", placeholder="••••••••")
            btn_entrar = st.form_submit_button("🔓 Entrar", use_container_width=True, type="primary")

            if btn_entrar:
                if not email_input or not senha_input:
                    st.error("Por favor, preencha o e-mail e a senha.")
                else:
                    # Trava de tentativas (segurança M1): com o e-mail em
                    # espera por excesso de erros, nem a senha certa entra
                    # até a espera passar.
                    espera_seg = _login_bloqueado_segundos(email_input)
                    if espera_seg > 0:
                        espera_min = max(1, (espera_seg + 59) // 60)
                        st.error(f"⛔ Muitas tentativas com a senha errada. Aguarde {espera_min} minuto(s) e tente de novo.")
                    else:
                        dados_user = autenticar_usuario_senha(email_input, senha_input)
                        if dados_user:
                            _limpar_erros_login(email_input)
                            if not dados_user["ativo"]:
                                st.error("⛔ Sua assinatura está inativa.")
                            else:
                                st.session_state["usuario_logado"] = dados_user
                                # Item 43: em vez de escrever a chave no
                                # endereço da página, grava o bilhete de
                                # 30 dias dentro do navegador. Se a
                                # criação do bilhete falhar, o login
                                # desta visita continua valendo igual.
                                nova_sessao = criar_sessao_lembrete(dados_user["id"])
                                if nova_sessao:
                                    token_novo, expira_novo, sessao_id_nova = nova_sessao
                                    st.session_state["_sessao_lembrete_id"] = sessao_id_nova
                                    try:
                                        cookie_manager.set(COOKIE_SESSAO_NOME, token_novo, expires_at=expira_novo)
                                    except Exception:
                                        logger.exception("Falha ao gravar o cookie de 'manter conectado'.")
                                st.rerun()
                        else:
                            _registrar_erro_login(email_input)
                            st.error("E-mail ou senha incorretos.")

    return False

if not verificar_login():
    st.stop()

usuario_atual = st.session_state["usuario_logado"]
USUARIO_ID = usuario_atual["id"]
NOME_EXIBICAO = usuario_atual["nome"] if usuario_atual["nome"] else usuario_atual["email"]
# Item 43: a chave de acesso não é mais escrita no endereço da página.
# Quem mantém a pessoa logada ao recarregar ou reabrir é o bilhete de
# 30 dias (cookie "saber_sessao"), conferido em verificar_login.

# C12 (auditoria 2): o "ativo" era conferido só no login — quem era desativado
# com a sessão aberta continuava usando até sair. Agora, a cada abertura do
# sistema, a assinatura é reconferida no banco; inativa, a sessão cai na hora.
if not verificar_usuario_ativo_banco(USUARIO_ID):
    st.error("⛔ Sua assinatura está inativa ou cancelada.")
    st.session_state["usuario_logado"] = None
    st.query_params.clear()
    st.stop()

@st.dialog("🔑 Alterar Senha")
def modal_alterar_senha(user_id):
    st.write("Crie uma nova senha de acesso para sua conta.")
    with st.form("form_mudar_senha"):
        s_atual = st.text_input("Senha Atual:", type="password", placeholder="Sua senha atual")
        s_nova = st.text_input("Nova Senha:", type="password", placeholder="No mínimo 8 caracteres")
        s_conf = st.text_input("Confirme a Nova Senha:", type="password", placeholder="Repita a nova senha")
        
        btn_salvar_senha = st.form_submit_button("💾 Atualizar Senha", type="primary", use_container_width=True)

        if btn_salvar_senha:
            if not s_atual or not s_nova or not s_conf:
                st.error("Preencha todos os campos.")
            elif len(s_nova) < 8:
                st.error("A nova senha deve ter pelo menos 8 caracteres.")
            elif s_nova != s_conf:
                st.error("A confirmação não coincide com a nova senha.")
            else:
                ok, msg = atualizar_senha_usuario(user_id, s_atual, s_nova)
                if ok:
                    st.session_state["msg_sucesso"] = "Senha atualizada com sucesso!"
                    st.rerun()
                else:
                    st.error(msg)

# Barra Superior
c_titulo, c_senha, c_todos, c_sair = st.columns([4.2, 1.3, 1.9, 0.9])
with c_titulo:
    st.title("🚗 Saber Uber99")
    st.caption(f"👤 Conectado como: **{NOME_EXIBICAO}**")
with c_senha:
    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
    if st.button("🔑 Alterar Senha", use_container_width=True):
        modal_alterar_senha(USUARIO_ID)
with c_todos:
    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
    if st.button("🔒 Sair de todos os aparelhos", use_container_width=True):
        # Item 43: cancela TODOS os bilhetes do usuário no banco (todos
        # os navegadores param de entrar sozinhos), apaga o cookie
        # deste navegador e desloga. A próxima entrada, em qualquer
        # aparelho, volta a pedir e-mail e senha.
        revogar_todas_sessoes_lembrete(USUARIO_ID)
        _apagar_cookie_sessao()
        st.session_state["usuario_logado"] = None
        st.session_state["tela_atual"] = "inicio"
        st.session_state.pop("confirmar_fechar_turno_anterior", None)
        st.session_state.pop("_sessao_lembrete_id", None)
        st.rerun()
with c_sair:
    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
    if st.button("🚪 Sair", use_container_width=True):
        # Item 43: sair também cancela o bilhete DESTE navegador —
        # revoga a sessão no banco e apaga o cookie. (Antes, o "Sair"
        # não invalidava a chave do link; agora invalida.)
        revogar_sessao_lembrete(st.session_state.get("_sessao_lembrete_id"))
        _apagar_cookie_sessao()
        st.session_state["usuario_logado"] = None
        st.session_state["tela_atual"] = "inicio"
        st.session_state.pop("confirmar_fechar_turno_anterior", None)
        st.session_state.pop("_sessao_lembrete_id", None)
        st.rerun()

# Nomenclaturas
OPCOES_RECEITA_FIXAS = ["Uber sem pedágios", "99 com pedágios", "Pedágio Uber", "Particular"]
OPCOES_DESPESA_FIXAS = ["Combustível", "Lavagem", "SemParar do dia"]

OPCOES_RECEITA_FORM = OPCOES_RECEITA_FIXAS + ["Outro"]
OPCOES_DESPESA_FORM = OPCOES_DESPESA_FIXAS + ["Outro"]

DIAS_SEMANA_PT = {
    0: "Segunda-feira",
    1: "Terça-feira",
    2: "Quarta-feira",
    3: "Quinta-feira",
    4: "Sexta-feira",
    5: "Sábado",
    6: "Domingo"
}

def formata_real(valor):
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def formata_km(valor):
    if pd.isnull(valor) or valor is None:
        return "0 km"
    return f"{int(round(valor)):,}".replace(",", ".") + " km"

def converter_valor(texto):
    if not texto:
        return 0.0
    texto_limpo = str(texto).strip().replace("R$", "").replace("r$", "").strip()
    if not texto_limpo:
        return 0.0
    if "," in texto_limpo and "." in texto_limpo:
        texto_limpo = texto_limpo.replace(".", "").replace(",", ".")
    elif "," in texto_limpo:
        texto_limpo = texto_limpo.replace(",", ".")
    elif "." in texto_limpo:
        # Sem vírgula, o ponto pode ser separador de milhar ("1.234" = 1234,
        # "1.234.567" = 1234567) ou ponto decimal com 1–2 casas ("1234.56").
        # Grupos de exatamente 3 dígitos depois do ponto = milhar.
        partes = texto_limpo.split(".")
        if len(partes) >= 2 and partes[0].isdigit() and all(p.isdigit() and len(p) == 3 for p in partes[1:]):
            texto_limpo = texto_limpo.replace(".", "")
    try:
        val = float(texto_limpo)
        return val if val >= 0 else 0.0
    except ValueError:
        return -1.0

def converter_hora(texto):
    # Hora opcional do turno (auditoria 2, item N9): "7:30" ou "07:30" viram
    # objeto time; campo vazio ou inválido devolve None (sem hora, sem cálculo).
    if not texto:
        return None
    texto_limpo = str(texto).strip()
    if not texto_limpo:
        return None
    for fmt_hora in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(texto_limpo, fmt_hora).time()
        except ValueError:
            continue
    return None

def formata_hora(hora_val):
    if hora_val is None:
        return ""
    try:
        if pd.isnull(hora_val):
            return ""
    except Exception:
        pass
    try:
        return hora_val.strftime("%H:%M")
    except Exception:
        return str(hora_val)[:5]

def calcular_horas_turnos(df_turnos):
    # Soma as horas dos turnos que têm hora inicial E final lançadas (item N9).
    # Turno que cruza a meia-noite conta as horas do dia seguinte. Turno sem
    # hora simplesmente não entra — a métrica só existe onde há hora lançada.
    if df_turnos is None or df_turnos.empty:
        return 0.0
    if "hora_inicial" not in df_turnos.columns or "hora_final" not in df_turnos.columns:
        return 0.0
    total_seg = 0.0
    for _, t in df_turnos.iterrows():
        h_ini = t["hora_inicial"]
        h_fim = t["hora_final"]
        if h_ini is None or h_fim is None:
            continue
        try:
            if pd.isnull(h_ini) or pd.isnull(h_fim):
                continue
            ini_seg = h_ini.hour * 3600 + h_ini.minute * 60 + getattr(h_ini, "second", 0)
            fim_seg = h_fim.hour * 3600 + h_fim.minute * 60 + getattr(h_fim, "second", 0)
        except Exception:
            continue
        if fim_seg < ini_seg:
            fim_seg += 24 * 3600
        total_seg += (fim_seg - ini_seg)
    return total_seg / 3600.0

def converter_km_inteiro(texto):
    if not texto:
        return None
    texto_limpo = str(texto).strip().replace(".", "").replace(",", "").replace("km", "").replace("KM", "").strip()
    try:
        val = int(texto_limpo)
        return val if val >= 0 else None
    except ValueError:
        return None

# Funções de Banco de Dados
@st.cache_data(ttl=600)
def carregar_dados(user_id, data_ini=None, data_fim=None):
    # Sem período: histórico completo (usado só pela busca da aba Histórico).
    # Com período: o banco devolve só os dias pedidos (telas do dia e Indicadores).
    if data_ini is not None and data_fim is not None:
        consulta_sql = text("SELECT * FROM lancamentos WHERE usuario_id = :uid AND data >= :dini AND data <= :dfim ORDER BY data DESC, id DESC")
        params_sql = {"uid": user_id, "dini": data_ini, "dfim": data_fim}
    else:
        consulta_sql = text("SELECT * FROM lancamentos WHERE usuario_id = :uid ORDER BY data DESC, id DESC")
        params_sql = {"uid": user_id}
    with engine.connect() as conn:
        df = pd.read_sql_query(
            consulta_sql, 
            conn, 
            params=params_sql
        )
    if not df.empty:
        df["data"] = pd.to_datetime(df["data"])
        df["valor"] = df["valor"].astype(float)
        df["categoria"] = df["categoria"].replace({
            "Uber": "Uber sem pedágios",
            "99": "99 com pedágios"
        })
    else:
        df = pd.DataFrame(columns=["id", "data", "tipo", "categoria", "descricao", "valor", "usuario_id"])
        df["data"] = pd.to_datetime(df["data"])
        df["valor"] = df["valor"].astype(float)
    return df

@st.cache_data(ttl=600)
def carregar_turnos_km(user_id, data_ini=None, data_fim=None):
    # Mesmo esquema de carregar_dados: com período, busca só os dias pedidos.
    if data_ini is not None and data_fim is not None:
        consulta_sql = text("SELECT * FROM turnos_km WHERE usuario_id = :uid AND data >= :dini AND data <= :dfim ORDER BY data DESC, id ASC")
        params_sql = {"uid": user_id, "dini": data_ini, "dfim": data_fim}
    else:
        consulta_sql = text("SELECT * FROM turnos_km WHERE usuario_id = :uid ORDER BY data DESC, id ASC")
        params_sql = {"uid": user_id}
    with engine.connect() as conn:
        df_km = pd.read_sql_query(
            consulta_sql, 
            conn, 
            params=params_sql
        )
    if not df_km.empty:
        df_km["data"] = pd.to_datetime(df_km["data"])
        df_km["km_inicial"] = pd.to_numeric(df_km["km_inicial"], errors="coerce")
        df_km["km_final"] = pd.to_numeric(df_km["km_final"], errors="coerce")
        df_km["km_rodado"] = pd.to_numeric(df_km["km_rodado"], errors="coerce")
        # Colunas de hora do turno (item N9): enquanto o banco não as tiver,
        # a tabela ganha as colunas vazias para o resto do código não quebrar.
        for _col_hora in ("hora_inicial", "hora_final"):
            if _col_hora not in df_km.columns:
                df_km[_col_hora] = None
    else:
        df_km = pd.DataFrame(columns=["id", "data", "km_inicial", "km_final", "km_rodado", "usuario_id", "hora_inicial", "hora_final"])
        df_km["data"] = pd.to_datetime(df_km["data"])
    return df_km

@st.cache_data(ttl=600)
def obter_intervalo_dados(user_id):
    # Menor e maior data com lançamento do usuário, numa consulta leve
    # (só duas datas, sem trazer lançamento nenhum). Usada pela tela de
    # Indicadores nos períodos "Tudo" e "Personalizado".
    with engine.connect() as conn:
        res = conn.execute(
            text("SELECT MIN(data), MAX(data) FROM lancamentos WHERE usuario_id = :uid"),
            {"uid": user_id}
        ).fetchone()
    if res and res[0] is not None and res[1] is not None:
        d_min = res[0].date() if hasattr(res[0], "date") else res[0]
        d_max = res[1].date() if hasattr(res[1], "date") else res[1]
        return d_min, d_max
    return None, None

def _garantir_colunas_hora_turnos():
    # Colunas de hora do turno (auditoria 2, item N9) — PASSO DE BANCO:
    # hora_inicial e hora_final são criadas na tabela turnos_km com
    # "IF NOT EXISTS" na primeira gravação com hora. Se o banco não aceitar,
    # quem chamou cai para a gravação sem hora, como era antes.
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE turnos_km ADD COLUMN IF NOT EXISTS hora_inicial TIME"))
            conn.execute(text("ALTER TABLE turnos_km ADD COLUMN IF NOT EXISTS hora_final TIME"))
    except Exception:
        pass

def categorias_livres_usuario(user_id, tipo):
    # Categorias livres que o próprio usuário já criou (auditoria 2, item N7):
    # tudo que ele lançou naquele tipo e não é categoria fixa nem o "Outro"
    # genérico. Serve de sugestão para reaproveitar a grafia em vez de redigitar.
    fixas = OPCOES_RECEITA_FIXAS if tipo == "Receita" else OPCOES_DESPESA_FIXAS
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT DISTINCT categoria FROM lancamentos
                WHERE usuario_id = :uid AND tipo = :tipo
                ORDER BY categoria;
            """), {"uid": user_id, "tipo": tipo}).fetchall()
        return [r[0] for r in rows if r[0] and r[0] not in fixas and r[0] != "Outro"]
    except Exception:
        return []

def aviso_lancamento_estranho(data_reg, tipo, categoria, valor, user_id):
    # Proteção ao lançar (auditoria 2, item N6): devolve um texto de aviso se
    # (a) já existir lançamento igual no mesmo dia (mesmo tipo, categoria e
    # valor — provável toque repetido) ou (b) o valor for 5x ou mais a média
    # daquela categoria no histórico do usuário (provável zero a mais).
    # É só um aviso: quem lança pode confirmar e gravar mesmo assim.
    try:
        df_hist = carregar_dados(user_id)
        if df_hist.empty:
            return None
        mesmo_dia = df_hist[
            (df_hist["data"].dt.date == data_reg)
            & (df_hist["tipo"] == tipo)
            & (df_hist["categoria"] == categoria)
        ]
        if not mesmo_dia.empty and (mesmo_dia["valor"] == valor).any():
            return (
                f"Já existe um lançamento igual hoje: **{categoria}** de **{formata_real(valor)}**. "
                "Se foi toque repetido ou dúvida se já salvou, cancele. Se é outro lançamento mesmo, confirme."
            )
        hist_cat = df_hist[(df_hist["tipo"] == tipo) & (df_hist["categoria"] == categoria)]["valor"]
        if len(hist_cat) >= 3:
            media_cat = float(hist_cat.mean())
            if media_cat > 0 and valor >= 5 * media_cat:
                return (
                    f"O valor **{formata_real(valor)}** é bem maior que o comum de **{categoria}** "
                    f"(média de {formata_real(media_cat)}). Confira se não foi um zero a mais antes de gravar."
                )
    except Exception:
        return None
    return None

# Meta mensal de lucro (auditoria 2, item N8) — PASSO DE BANCO: a tabela
# metas_usuario (um valor por usuário) é criada com "IF NOT EXISTS" no
# primeiro uso. Se o banco não aceitar, a meta simplesmente não aparece.
def _garantir_tabela_metas():
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS metas_usuario (
                    usuario_id INTEGER PRIMARY KEY,
                    meta_lucro_mensal NUMERIC
                );
            """))
    except Exception:
        pass

def obter_meta_lucro_mensal(user_id):
    try:
        _garantir_tabela_metas()
        with engine.connect() as conn:
            res = conn.execute(
                text("SELECT meta_lucro_mensal FROM metas_usuario WHERE usuario_id = :uid"),
                {"uid": user_id}
            ).fetchone()
            return float(res[0]) if res and res[0] is not None else 0.0
    except Exception:
        return 0.0

def salvar_meta_lucro_mensal(user_id, valor_meta):
    try:
        _garantir_tabela_metas()
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO metas_usuario (usuario_id, meta_lucro_mensal)
                VALUES (:uid, :v)
                ON CONFLICT (usuario_id) DO UPDATE SET meta_lucro_mensal = :v;
            """), {"uid": user_id, "v": valor_meta})
        return True
    except Exception:
        return False

def abrir_novo_turno(data_reg, km_ini, user_id, hora_ini=None):
    if hora_ini is not None:
        try:
            _garantir_colunas_hora_turnos()
            with engine.begin() as conn:
                conn.execute(text('''
                    INSERT INTO turnos_km (data, km_inicial, usuario_id, hora_inicial)
                    VALUES (:data, :km_inicial, :uid, :h_ini);
                '''), {"data": data_reg, "km_inicial": km_ini, "uid": user_id, "h_ini": hora_ini})
            carregar_turnos_km.clear()
            return
        except Exception:
            pass
    with engine.begin() as conn:
        conn.execute(text('''
            INSERT INTO turnos_km (data, km_inicial, usuario_id)
            VALUES (:data, :km_inicial, :uid);
        '''), {"data": data_reg, "km_inicial": km_ini, "uid": user_id})
    carregar_turnos_km.clear()

def fechar_turno(turno_id, km_fim, km_rodado, user_id, hora_fim=None):
    if hora_fim is not None:
        try:
            _garantir_colunas_hora_turnos()
            with engine.begin() as conn:
                conn.execute(text('''
                    UPDATE turnos_km
                    SET km_final = :km_fim, km_rodado = :km_rodado, hora_final = :h_fim
                    WHERE id = :id AND usuario_id = :uid;
                '''), {"km_fim": km_fim, "km_rodado": km_rodado, "h_fim": hora_fim, "id": turno_id, "uid": user_id})
            carregar_turnos_km.clear()
            return
        except Exception:
            pass
    with engine.begin() as conn:
        conn.execute(text('''
            UPDATE turnos_km
            SET km_final = :km_fim, km_rodado = :km_rodado
            WHERE id = :id AND usuario_id = :uid;
        '''), {"km_fim": km_fim, "km_rodado": km_rodado, "id": turno_id, "uid": user_id})
    carregar_turnos_km.clear()

def editar_turno_banco(turno_id, km_ini, km_fim, user_id, hora_ini=None, hora_fim=None):
    km_rod = (km_fim - km_ini) if (km_fim is not None and km_fim >= km_ini) else None
    if hora_ini is not None or hora_fim is not None:
        try:
            _garantir_colunas_hora_turnos()
            with engine.begin() as conn:
                conn.execute(text('''
                    UPDATE turnos_km
                    SET km_inicial = :km_ini, km_final = :km_fim, km_rodado = :km_rod,
                        hora_inicial = :h_ini, hora_final = :h_fim
                    WHERE id = :id AND usuario_id = :uid;
                '''), {"km_ini": km_ini, "km_fim": km_fim, "km_rod": km_rod, "h_ini": hora_ini, "h_fim": hora_fim, "id": turno_id, "uid": user_id})
            carregar_turnos_km.clear()
            return
        except Exception:
            pass
    with engine.begin() as conn:
        conn.execute(text('''
            UPDATE turnos_km
            SET km_inicial = :km_ini, km_final = :km_fim, km_rodado = :km_rod
            WHERE id = :id AND usuario_id = :uid;
        '''), {"km_ini": km_ini, "km_fim": km_fim, "km_rod": km_rod, "id": turno_id, "uid": user_id})
    carregar_turnos_km.clear()

def deletar_turno_banco(turno_id, user_id):
    with engine.begin() as conn:
        conn.execute(text('DELETE FROM turnos_km WHERE id = :id AND usuario_id = :uid'), {"id": turno_id, "uid": user_id})
    carregar_turnos_km.clear()

def inserir_registro_avulso(data_reg, tipo, categoria, descricao, valor, user_id):
    with engine.begin() as conn:
        conn.execute(text('''
            INSERT INTO lancamentos (data, tipo, categoria, descricao, valor, usuario_id)
            VALUES (:data, :tipo, :categoria, :descricao, :valor, :uid)
        '''), {"data": data_reg, "tipo": tipo, "categoria": categoria, "descricao": descricao, "valor": valor, "uid": user_id})
    carregar_dados.clear()

def salvar_fechamento_em_lote(data_reg, lista_lancamentos, user_id):
    with engine.begin() as conn:
        for item in lista_lancamentos:
            conn.execute(text('''
                INSERT INTO lancamentos (data, tipo, categoria, descricao, valor, usuario_id)
                VALUES (:data, :tipo, :categoria, :descricao, :valor, :uid)
            '''), {
                "data": data_reg,
                "tipo": item["tipo"],
                "categoria": item["categoria"],
                "descricao": item["descricao"],
                "valor": item["valor"],
                "uid": user_id
            })
    carregar_dados.clear()

def atualizar_registro(id_reg, data_reg, tipo, categoria, descricao, valor, user_id):
    with engine.begin() as conn:
        conn.execute(text('''
            UPDATE lancamentos
            SET data = :data, tipo = :tipo, categoria = :categoria, descricao = :descricao, valor = :valor
            WHERE id = :id AND usuario_id = :uid
        '''), {"data": data_reg, "tipo": tipo, "categoria": categoria, "descricao": descricao, "valor": valor, "id": id_reg, "uid": user_id})
    carregar_dados.clear()

def deletar_registro(id_reg, user_id):
    with engine.begin() as conn:
        conn.execute(text('DELETE FROM lancamentos WHERE id = :id AND usuario_id = :uid'), {"id": id_reg, "uid": user_id})
    carregar_dados.clear()

# Persistência de Dia Fechado
@st.cache_data(ttl=300)
def verificar_dia_fechado_banco(data_reg, user_id):
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT fechado 
                FROM dias_fechados 
                WHERE data = :data AND usuario_id = :uid 
                LIMIT 1;
            """)
            res = conn.execute(query, {"data": data_reg, "uid": user_id}).fetchone()
            return bool(res[0]) if res else False
    except Exception:
        # Segurança M2: erro de banco NÃO abre a trava do dia concluído.
        # Sem conseguir conferir, o dia é tratado como FECHADO (o lado
        # seguro) e o erro fica registrado no log do servidor. Atenção:
        # esta função tem cache de 5 minutos, então a resposta "fechado"
        # pode durar até 5 minutos depois que o banco voltar ao normal.
        logger.exception("Falha ao conferir dia fechado (%s); tratando como fechado.", data_reg)
        return True

def marcar_dia_fechado_banco(data_reg, user_id):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO dias_fechados (data, usuario_id, fechado)
            VALUES (:data, :uid, TRUE)
            ON CONFLICT (usuario_id, data) 
            DO UPDATE SET fechado = TRUE;
        """), {"data": data_reg, "uid": user_id})
    verificar_dia_fechado_banco.clear()
    _registrar_conclusao_dia(data_reg, user_id)
    obter_rastro_dia_fechado.clear()

def reabrir_dia_fechado_banco(data_reg, user_id):
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE dias_fechados 
            SET fechado = FALSE 
            WHERE data = :data AND usuario_id = :uid;
        """), {"data": data_reg, "uid": user_id})
    verificar_dia_fechado_banco.clear()
    _registrar_reabertura_dia(data_reg, user_id)
    obter_rastro_dia_fechado.clear()

# Rastro de conclusão/reabertura do dia (auditoria 2, item C2):
# guarda QUANDO o dia foi concluído, quando foi reaberto e quantas vezes.
# As colunas são criadas com "IF NOT EXISTS" na primeira gravação e toda a
# parte do rastro é "melhor esforço": se o banco não aceitar, concluir e
# reabrir o dia continuam funcionando como antes, só sem o registro.
def _garantir_colunas_rastro_dias_fechados():
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE dias_fechados ADD COLUMN IF NOT EXISTS concluido_em TIMESTAMP"))
            conn.execute(text("ALTER TABLE dias_fechados ADD COLUMN IF NOT EXISTS reaberto_em TIMESTAMP"))
            conn.execute(text("ALTER TABLE dias_fechados ADD COLUMN IF NOT EXISTS qtd_reaberturas INTEGER DEFAULT 0"))
    except Exception:
        pass

def _registrar_conclusao_dia(data_reg, user_id):
    try:
        _garantir_colunas_rastro_dias_fechados()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE dias_fechados
                SET concluido_em = :agora
                WHERE data = :data AND usuario_id = :uid;
            """), {"agora": datetime.now(FUSO_SP).replace(tzinfo=None), "data": data_reg, "uid": user_id})
    except Exception:
        pass

def _registrar_reabertura_dia(data_reg, user_id):
    try:
        _garantir_colunas_rastro_dias_fechados()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE dias_fechados
                SET reaberto_em = :agora,
                    qtd_reaberturas = COALESCE(qtd_reaberturas, 0) + 1
                WHERE data = :data AND usuario_id = :uid;
            """), {"agora": datetime.now(FUSO_SP).replace(tzinfo=None), "data": data_reg, "uid": user_id})
    except Exception:
        pass

@st.cache_data(ttl=300)
def obter_rastro_dia_fechado(data_reg, user_id):
    try:
        with engine.connect() as conn:
            res = conn.execute(text("""
                SELECT concluido_em, reaberto_em, qtd_reaberturas
                FROM dias_fechados
                WHERE data = :data AND usuario_id = :uid
                LIMIT 1;
            """), {"data": data_reg, "uid": user_id}).fetchone()
            if not res:
                return None
            return {
                "concluido_em": res[0],
                "reaberto_em": res[1],
                "qtd_reaberturas": res[2] if res[2] is not None else 0
            }
    except Exception:
        return None

# Canvas com Numeração de Páginas para PDF
class NumeracaoCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pages = []

    def showPage(self):
        self.pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_paginas = len(self.pages)
        for page in self.pages:
            self.__dict__.update(page)
            self.draw_footer(num_paginas)
            super().showPage()
        super().save()

    def draw_footer(self, total_paginas):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#718096"))
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(1.5 * cm, 1.2 * cm, 19.5 * cm, 1.2 * cm)
        texto_rodape = f"Saber Uber99 — Relatório Operacional Financeiro | Página {self._pageNumber} de {total_paginas}"
        self.drawRightString(19.5 * cm, 0.8 * cm, texto_rodape)
        self.drawString(1.5 * cm, 0.8 * cm, "Documento confidencial gerado eletronicamente")
        self.restoreState()

# Gerador Executivo de PDF
def gerar_relatorio_pdf(df_periodo, df_km_periodo, d_ini, d_end, nome_motorista):
    # Segurança/correção M3: todo texto digitado pela pessoa (nome,
    # categoria, tipo e observação) passa por xml_escape antes de entrar
    # num Paragraph — o ReportLab interpreta "<", ">" e "&" como
    # marcação, e uma observação comum ("pão < queijo", "A & B")
    # quebrava a emissão do relatório.
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.8 * cm
    )

    styles = getSampleStyleSheet()
    style_titulo = ParagraphStyle("DocTitle", parent=styles["Heading1"], fontSize=18, leading=22, textColor=colors.HexColor("#1A365D"), fontName="Helvetica-Bold")
    style_sub = ParagraphStyle("DocSub", parent=styles["Normal"], fontSize=9, leading=13, textColor=colors.HexColor("#4A5568"))
    style_h2 = ParagraphStyle("DocH2", parent=styles["Heading2"], fontSize=12, leading=16, textColor=colors.HexColor("#2B6CB0"), fontName="Helvetica-Bold", spaceBefore=10, spaceAfter=6)
    style_card_title = ParagraphStyle("CardT", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#718096"), alignment=1)
    style_card_val = ParagraphStyle("CardV", parent=styles["Normal"], fontSize=11, leading=14, textColor=colors.HexColor("#1A202C"), fontName="Helvetica-Bold", alignment=1)
    style_cell = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#2D3748"))
    style_cell_bold = ParagraphStyle("CellB", parent=style_cell, fontName="Helvetica-Bold")

    tot_rec = df_periodo[df_periodo["tipo"] == "Receita"]["valor"].sum() if not df_periodo.empty else 0.0
    tot_desp = df_periodo[df_periodo["tipo"] == "Despesa"]["valor"].sum() if not df_periodo.empty else 0.0
    lucro = tot_rec - tot_desp
    margem = (lucro / tot_rec * 100) if tot_rec > 0 else 0.0

    tot_km = int(round(df_km_periodo["km_rodado"].dropna().sum())) if not df_km_periodo.empty else 0
    rec_km = (tot_rec / tot_km) if tot_km > 0 else 0.0
    custo_km = (tot_desp / tot_km) if tot_km > 0 else 0.0
    lucro_km = (lucro / tot_km) if tot_km > 0 else 0.0

    # Dias trabalhados = união dos dias com lançamento E dos dias com turno/km
    # (auditoria 2, item C10). Antes, havendo qualquer lançamento, os dias só
    # com km ficavam fora e as médias por dia saíam maiores que o real.
    _dias_lanc_pdf = set(df_periodo["data"].dt.date.unique()) if not df_periodo.empty else set()
    _dias_km_pdf = set(df_km_periodo["data"].dt.date.unique()) if not df_km_periodo.empty else set()
    dias_trab = len(_dias_lanc_pdf | _dias_km_pdf)

    story = []

    # Cabeçalho
    header_data = [
        [
            Paragraph("🚗 Saber Uber99", style_titulo),
            Paragraph(f"<b>Período:</b> {d_ini.strftime('%d/%m/%Y')} até {d_end.strftime('%d/%m/%Y')}<br/><b>Motorista:</b> {xml_escape(str(nome_motorista))}<br/><b>Emissão:</b> {datetime.now(FUSO_SP).strftime('%d/%m/%Y %H:%M')}", style_sub)
        ]
    ]
    t_header = Table(header_data, colWidths=[8.5 * cm, 9.5 * cm])
    t_header.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
    ]))
    story.append(t_header)
    story.append(Spacer(1, 0.4 * cm))

    # Indicadores Financeiros
    story.append(Paragraph("1. Resumo Financeiro Consolidado", style_h2))
    cards_fin = [
        [Paragraph("FATURAMENTO BRUTO", style_card_title), Paragraph("DESPESAS TOTAIS", style_card_title), Paragraph("LUCRO LÍQUIDO", style_card_title), Paragraph("MARGEM LÍQUIDA", style_card_title)],
        [Paragraph(formata_real(tot_rec), style_card_val), Paragraph(formata_real(tot_desp), style_card_val), Paragraph(formata_real(lucro), style_card_val), Paragraph(f"{margem:.1f}%", style_card_val)]
    ]
    t_cards_fin = Table(cards_fin, colWidths=[4.5 * cm] * 4)
    t_cards_fin.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#F7FAFC")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#E2E8F0")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(t_cards_fin)
    story.append(Spacer(1, 0.3 * cm))

    # Indicadores Operacionais de Quilometragem
    story.append(Paragraph("2. Performance Operacional por Quilômetro", style_h2))
    # Sem km no período, os valores por km mostram "—" em vez de R$ 0,00
    # (auditoria 2, item C13): zero aqui não é resultado, é falta de dado.
    txt_rec_km_pdf = formata_real(rec_km) if tot_km > 0 else "—"
    txt_custo_km_pdf = formata_real(custo_km) if tot_km > 0 else "—"
    txt_lucro_km_pdf = formata_real(lucro_km) if tot_km > 0 else "—"
    cards_km = [
        [Paragraph("KM TRABALHADOS", style_card_title), Paragraph("R$ / KM FATURADO", style_card_title), Paragraph("CUSTO / KM RODADO", style_card_title), Paragraph("LUCRO REAL / KM", style_card_title)],
        [Paragraph(formata_km(tot_km), style_card_val), Paragraph(txt_rec_km_pdf, style_card_val), Paragraph(txt_custo_km_pdf, style_card_val), Paragraph(txt_lucro_km_pdf, style_card_val)]
    ]
    t_cards_km = Table(cards_km, colWidths=[4.5 * cm] * 4)
    t_cards_km.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#F7FAFC")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#E2E8F0")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor("#E2E8F0")),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(t_cards_km)
    story.append(Spacer(1, 0.4 * cm))

    # Resumo por categoria (auditoria 2, item N3): as mesmas somas que o
    # Dossiê para IA já fazia — de onde veio e para onde foi o dinheiro.
    if not df_periodo.empty:
        story.append(Paragraph("3. Resumo por Categoria", style_h2))
        for titulo_cat, tipo_cat, total_cat in (
            ("De onde veio o dinheiro (receitas por categoria)", "Receita", tot_rec),
            ("Para onde foi o dinheiro (despesas por categoria)", "Despesa", tot_desp),
        ):
            story.append(Paragraph(titulo_cat, style_cell_bold))
            df_cat_tipo = df_periodo[df_periodo["tipo"] == tipo_cat]
            if df_cat_tipo.empty:
                story.append(Paragraph("Nenhum lançamento deste tipo no período.", style_cell))
                story.append(Spacer(1, 0.2 * cm))
                continue
            linhas_cat = [[
                Paragraph("<b>Categoria</b>", style_cell_bold),
                Paragraph("<b>Valor</b>", style_cell_bold),
                Paragraph("<b>% do total</b>", style_cell_bold),
            ]]
            for cat_nome, cat_val in df_cat_tipo.groupby("categoria")["valor"].sum().sort_values(ascending=False).items():
                pct_cat = (float(cat_val) / total_cat * 100) if total_cat > 0 else 0.0
                linhas_cat.append([
                    Paragraph(xml_escape(str(cat_nome)), style_cell),
                    Paragraph(formata_real(float(cat_val)), style_cell),
                    Paragraph(f"{pct_cat:.1f}%", style_cell),
                ])
            t_cat = Table(linhas_cat, colWidths=[8.0 * cm, 5.0 * cm, 5.0 * cm])
            t_cat.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDF2F7")),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t_cat)
            story.append(Spacer(1, 0.25 * cm))
        story.append(Spacer(1, 0.2 * cm))

    # Tabela Detalhada de Lançamentos
    story.append(Paragraph(f"4. Lançamentos Detalhados do Período ({len(df_periodo)} registros | {dias_trab} dia(s) trabalhados)", style_h2))

    if not df_periodo.empty:
        col_widths = [2.2 * cm, 2.0 * cm, 4.3 * cm, 2.5 * cm, 7.0 * cm]
        table_rows = [
            [
                Paragraph("<b>Data</b>", style_cell_bold),
                Paragraph("<b>Tipo</b>", style_cell_bold),
                Paragraph("<b>Categoria</b>", style_cell_bold),
                Paragraph("<b>Valor</b>", style_cell_bold),
                Paragraph("<b>Observação</b>", style_cell_bold)
            ]
        ]

        df_sorted = df_periodo.sort_values(by=["data", "id"], ascending=[True, True])
        for _, r in df_sorted.iterrows():
            t_cor = "#22543D" if r["tipo"] == "Receita" else "#742A2A"
            style_t_tipo = ParagraphStyle("TTipo", parent=style_cell_bold, textColor=colors.HexColor(t_cor))
            
            table_rows.append([
                Paragraph(r["data"].strftime("%d/%m/%Y"), style_cell),
                Paragraph(xml_escape(str(r["tipo"])), style_t_tipo),
                Paragraph(xml_escape(str(r["categoria"])), style_cell),
                Paragraph(formata_real(r["valor"]), style_cell_bold),
                Paragraph(xml_escape(str(r["descricao"])) if r["descricao"] else "-", style_cell)
            ])

        t_lanc = Table(table_rows, colWidths=col_widths, repeatRows=1)
        t_lanc.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDF2F7")),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
            ('TOPPADDING', (0, 0), (-1, 0), 5),
            ('ALIGN', (3, 0), (3, -1), 'RIGHT'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 1), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
        ]))
        story.append(t_lanc)
    else:
        story.append(Paragraph("Nenhum lançamento financeiro registrado neste período.", style_cell))

    doc.build(story, canvasmaker=NumeracaoCanvas)
    buffer.seek(0)
    return buffer.getvalue()

# Gerador de Dossiê para IA
def gerar_dossie_ia(df_periodo, df_km_periodo, d_ini, d_end):
    if df_periodo.empty and df_km_periodo.empty:
        return "Nenhum dado encontrado para o período."

    df_local = df_periodo.copy()
    if not df_local.empty:
        df_local["dia_semana"] = df_local["data"].dt.dayofweek.map(DIAS_SEMANA_PT)
        tot_rec = df_local[df_local["tipo"] == "Receita"]["valor"].sum()
        tot_desp = df_local[df_local["tipo"] == "Despesa"]["valor"].sum()
    else:
        tot_rec, tot_desp = 0.0, 0.0

    lucro = tot_rec - tot_desp
    margem = (lucro / tot_rec * 100) if tot_rec > 0 else 0.0

    tot_km = int(round(df_km_periodo["km_rodado"].dropna().sum())) if not df_km_periodo.empty else 0
    rec_por_km = (tot_rec / tot_km) if tot_km > 0 else 0.0
    custo_por_km = (tot_desp / tot_km) if tot_km > 0 else 0.0
    lucro_por_km = (lucro / tot_km) if tot_km > 0 else 0.0

    # Dias trabalhados = união dos dias com lançamento E dos dias com turno/km
    # (auditoria 2, item C10) — mesma conta do PDF.
    _dias_lanc_dossie = set(df_local["data"].dt.date.unique()) if not df_local.empty else set()
    _dias_km_dossie = set(df_km_periodo["data"].dt.date.unique()) if not df_km_periodo.empty else set()
    dias_trabalhados = len(_dias_lanc_dossie | _dias_km_dossie)
    media_lucro_dia = (lucro / dias_trabalhados) if dias_trabalhados > 0 else 0.0
    media_km_dia = (tot_km / dias_trabalhados) if dias_trabalhados > 0 else 0

    rec_por_cat = df_local[df_local["tipo"] == "Receita"].groupby("categoria")["valor"].sum().to_dict() if not df_local.empty else {}
    desp_por_cat = df_local[df_local["tipo"] == "Despesa"].groupby("categoria")["valor"].sum().to_dict() if not df_local.empty else {}

    prompt_linhas = [
        "# RELATÓRIO OPERACIONAL E FINANCEIRO — MOTORISTA DE APLICATIVO",
        "",
        "## INSTRUÇÕES PARA A INTELIGÊNCIA ARTIFICIAL",
        "Você é um consultor financeiro e de estratégia operacional para motoristas de aplicativo.",
        "Analise os dados financeiros e MÉTRICAS DE QUILOMETRAGEM (R$/km, Custo/km e Lucro/km) para apontar como aumentar o lucro.",
        "Nota: O motorista registra múltiplos turnos por dia, descartando KMs de uso particular entre as pausas.",
        "",
        "### REGRAS CONTÁBEIS IMPORTANTES:",
        "- **99 com pedágios:** Já embute o reembolso dos pedágios.",
        "- **Uber sem pedágios:** Não inclui pedágios (estes estão sob 'Pedágio Uber').",
        "- **SemParar do dia / Pedágios:** Custo real pago pelo motorista. Não deduza pedágios duas vezes.",
        "",
        "---",
        "## 1. RESUMO EXECUTIVO DO PERÍODO",
        f"- **Período:** {d_ini.strftime('%d/%m/%Y')} até {d_end.strftime('%d/%m/%Y')}",
        f"- **Dias Trabalhados:** {dias_trabalhados} dia(s)",
        f"- **Quilometragem Total Trabalhada:** {formata_km(tot_km)} (Média: {formata_km(media_km_dia)}/dia)",
        f"- **Faturamento Bruto:** {formata_real(tot_rec)}",
        f"- **Despesas Totais:** {formata_real(tot_desp)}",
        f"- **Lucro Líquido:** {formata_real(lucro)}",
        f"- **Margem Líquida:** {margem:.1f}%",
        f"- **Retorno Bruto por KM (R$/km):** {formata_real(rec_por_km) + ' / km' if tot_km > 0 else '— (sem km registrado no período)'}",
        f"- **Custo por KM Rodado:** {formata_real(custo_por_km) + ' / km' if tot_km > 0 else '— (sem km registrado no período)'}",
        f"- **Lucro Líquido Real por KM:** {formata_real(lucro_por_km) + ' / km' if tot_km > 0 else '— (sem km registrado no período)'}",
        f"- **Média de Lucro Líquido por Dia:** {formata_real(media_lucro_dia)} / dia",
        "",
        "---",
        "## 2. ORIGEM DAS RECEITAS"
    ]

    for cat, val in rec_por_cat.items():
        pct = (val / tot_rec * 100) if tot_rec > 0 else 0
        prompt_linhas.append(f"- **{cat}:** {formata_real(val)} ({pct:.1f}%)")

    prompt_linhas.extend(["", "---", "## 3. COMPOSIÇÃO DOS CUSTOS"])
    for cat, val in desp_por_cat.items():
        pct_rec = (val / tot_rec * 100) if tot_rec > 0 else 0
        prompt_linhas.append(f"- **{cat}:** {formata_real(val)} (consome {pct_rec:.1f}% da receita)")

    # Série dia a dia (auditoria 2, item N4): uma linha por dia do período,
    # com o dia da semana (a coluna dia_semana já era calculada e nunca usada).
    # A IA passa a enxergar padrões por dia, e não só os totais do período.
    prompt_linhas.extend(["", "---", "## 4. SÉRIE DIA A DIA DO PERÍODO"])
    datas_periodo = {}
    if not df_local.empty:
        for d_data, grupo_dia in df_local.groupby(df_local["data"].dt.date):
            datas_periodo[d_data] = {
                "rec": float(grupo_dia[grupo_dia["tipo"] == "Receita"]["valor"].sum()),
                "desp": float(grupo_dia[grupo_dia["tipo"] == "Despesa"]["valor"].sum()),
                "km": 0,
            }
    if not df_km_periodo.empty:
        for d_data, grupo_km in df_km_periodo.groupby(df_km_periodo["data"].dt.date):
            km_dia_val = int(round(grupo_km["km_rodado"].dropna().sum()))
            if d_data in datas_periodo:
                datas_periodo[d_data]["km"] = km_dia_val
            elif km_dia_val > 0:
                datas_periodo[d_data] = {"rec": 0.0, "desp": 0.0, "km": km_dia_val}
    if datas_periodo:
        for d_data in sorted(datas_periodo.keys()):
            vals_dia = datas_periodo[d_data]
            nome_dia = DIAS_SEMANA_PT[d_data.weekday()]
            prompt_linhas.append(
                f"- **{d_data.strftime('%d/%m/%Y')} ({nome_dia}):** Receitas {formata_real(vals_dia['rec'])} · "
                f"Despesas {formata_real(vals_dia['desp'])} · Lucro {formata_real(vals_dia['rec'] - vals_dia['desp'])} · KM {formata_km(vals_dia['km'])}"
            )
    else:
        prompt_linhas.append("- Sem dias com movimento no período.")

    return "\n".join(prompt_linhas)

# Carregamento sob demanda, sempre filtrado pelo usuário logado:
# cada tela busca no banco só o período que exibe (as telas do dia usam
# obter_contexto_dia; Indicadores busca o período escolhido; a aba
# Histórico carrega o histórico completo porque a busca dela cobre tudo).
# Antes, TODO o histórico era carregado a cada abertura, em qualquer tela.

if "msg_sucesso" in st.session_state:
    st.success(st.session_state.pop("msg_sucesso"))

if "data_operacao" not in st.session_state:
    st.session_state["data_operacao"] = obter_data_hoje()

if "date_ver" not in st.session_state:
    st.session_state["date_ver"] = 0

if "form_seq" not in st.session_state:
    st.session_state["form_seq"] = 0

if "tela_atual" not in st.session_state:
    st.session_state["tela_atual"] = "inicio"

if "reset_scroll" not in st.session_state:
    st.session_state["reset_scroll"] = False

@st.dialog("⚠️ Confira antes de gravar")
def modal_confirmar_lancamento_estranho(mensagem, dados):
    # Confirmação do item N6: o lançamento pareceu duplicado ou com valor
    # estranho. Nada é bloqueado — a pessoa confirma e grava, ou cancela.
    st.warning(mensagem)
    col1, col2 = st.columns(2)
    with col1:
        if st.button("✔️ É isso mesmo, gravar", type="primary", use_container_width=True):
            inserir_registro_avulso(dados["data"], dados["tipo"], dados["categoria"], dados["descricao"], dados["valor"], USUARIO_ID)
            st.session_state["msg_sucesso"] = f"{dados['tipo']} de {formata_real(dados['valor'])} gravada com sucesso!"
            st.session_state["form_seq"] += 1
            st.rerun()
    with col2:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.rerun()

# Modal de Edição de Turno
@st.dialog("✏️ Editar Turno de KM")
def modal_editar_turno(turno_id, km_ini_atual, km_fim_atual, hora_ini_atual=None, hora_fim_atual=None):
    st.write(f"Editar Odômetros do **Turno #{turno_id}**:")
    txt_ini = st.text_input("KM Inicial:", value=str(int(km_ini_atual)) if km_ini_atual else "")
    txt_fim = st.text_input("KM Final (opcional):", value=str(int(km_fim_atual)) if km_fim_atual else "")
    # Horas do turno (item N9): opcionais — servem ao ganho por hora.
    col_h1, col_h2 = st.columns(2)
    with col_h1:
        txt_h_ini = st.text_input("Hora de início (opcional):", value=formata_hora(hora_ini_atual), placeholder="Ex: 07:30")
    with col_h2:
        txt_h_fim = st.text_input("Hora de término (opcional):", value=formata_hora(hora_fim_atual), placeholder="Ex: 18:45")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("💾 Salvar Turno", type="primary", use_container_width=True):
            p_ini = converter_km_inteiro(txt_ini)
            p_fim = converter_km_inteiro(txt_fim)
            if p_ini is None or p_ini <= 0:
                st.error("Informe um KM inicial válido.")
            elif p_fim is not None and p_fim < p_ini:
                st.error("O KM final não pode ser menor que o inicial.")
            elif km_fim_atual is not None and p_fim is None and not st.session_state.pop("conf_reabrir_turno", False):
                # Apagar o KM Final REABRE o turno (auditoria 2, item C9):
                # antes isso acontecia em silêncio; agora avisa e pede um
                # segundo clique para confirmar.
                st.session_state["conf_reabrir_turno"] = True
                st.warning("⚠️ Você apagou o KM Final: salvar assim **reabre o turno** e o km dele sai dos totais até fechar de novo. Clique em **Salvar Turno** outra vez para confirmar.")
            else:
                editar_turno_banco(turno_id, p_ini, p_fim, USUARIO_ID, converter_hora(txt_h_ini), converter_hora(txt_h_fim))
                st.session_state["msg_sucesso"] = "Turno atualizado com sucesso!"
                st.rerun()
    with col2:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.rerun()

# Modal Dinâmico de Edição de Lançamento
@st.dialog("✏️ Editar Lançamento")
def modal_editar_lancamento_dia(data_ref, lancamentos_dia_df):
    if lancamentos_dia_df.empty:
        st.info("Nenhum lançamento registrado nesta data.")
        return
    mapa_itens = {}
    lista_rotulos = []
    for _, r in lancamentos_dia_df.iterrows():
        rid = int(r["id"])
        badge_item = "🟢" if r["tipo"] == "Receita" else "🔴"
        rotulo = f"{badge_item} #{rid} - {r['categoria']} ({formata_real(r['valor'])})"
        mapa_itens[rotulo] = {
            "id": rid,
            "tipo": r["tipo"],
            "categoria": r["categoria"],
            "valor": float(r["valor"]),
            "descricao": r["descricao"] if r["descricao"] else ""
        }
        lista_rotulos.append(rotulo)

    rotulo_selecionado = st.selectbox("Selecione o registro para editar:", lista_rotulos)
    item_ativo = mapa_itens[rotulo_selecionado]
    item_id = item_ativo["id"]
    badge = "🟢" if item_ativo["tipo"] == "Receita" else "🔴"
    st.markdown(f"**Tipo:** {badge} **{item_ativo['tipo']}** | **Categoria:** `{item_ativo['categoria']}`")

    with st.form(f"form_ed_dinamico_{item_id}"):
        novo_val_str = st.text_input("Valor (R$):", value=f"{item_ativo['valor']:.2f}".replace(".", ","), key=f"val_ed_{item_id}")
        nova_desc = st.text_input("Observação:", value=item_ativo["descricao"], key=f"desc_ed_{item_id}")
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            btn_salvar = st.form_submit_button("💾 Salvar", type="primary", use_container_width=True)
        with col_b2:
            btn_excluir = st.form_submit_button("🗑️️ Excluir", use_container_width=True)

        if btn_salvar:
            v_num = converter_valor(novo_val_str)
            if v_num <= 0:
                st.error("Informe um valor maior que zero.")
            else:
                atualizar_registro(item_id, data_ref, item_ativo["tipo"], item_ativo["categoria"], nova_desc.strip(), v_num, USUARIO_ID)
                st.session_state["msg_sucesso"] = f"Lançamento #{item_id} atualizado!"
                st.rerun()

        if btn_excluir:
            st.session_state["confirmar_excluir_id"] = item_id
            st.session_state["confirmar_excluir_cat"] = item_ativo["categoria"]
            st.session_state["confirmar_excluir_val"] = formata_real(item_ativo["valor"])
            st.rerun()

# Modal Lançamentos do Dia
@st.dialog("📝 Lançamentos do Dia")
def modal_tela_lancamentos(data_ref, df_lanc_hoje):
    st.caption(f"🗓️ Data ativa: **{data_ref.strftime('%d/%m/%Y')}**")
    
    subtab_novo, subtab_revisao = st.tabs(["➕ Novo Lançamento", f"📋 Lançamentos do Dia ({len(df_lanc_hoje)})"])
    
    with subtab_novo:
        seq = st.session_state.get("form_seq", 0)
        col_tipo, col_cat = st.columns(2)
        with col_tipo:
            tipo_sel = st.radio("Tipo:", ["Despesa (Custos)", "Receita (Ganhos)"], horizontal=True, key=f"modal_rad_tipo_{seq}")
        
        eh_rec = tipo_sel == "Receita (Ganhos)"
        opcoes_atuais = OPCOES_RECEITA_FORM if eh_rec else OPCOES_DESPESA_FORM

        with col_cat:
            cat_sel = st.selectbox("Categoria:", opcoes_atuais, key=f"modal_cat_{seq}")

        cat_final = cat_sel
        if cat_sel == "Outro":
            placeholder_espec = "Ex: Corrida particular avulsa, Gorjeta..." if eh_rec else "Ex: Estacionamento, Lanche..."
            cat_espec = st.text_input("Especifique a categoria *", placeholder=placeholder_espec, key=f"modal_outro_{seq}")
            cat_final = cat_espec.strip()
            # Categorias livres já usadas aparecem como sugestão (item N7):
            # tocar e reaproveitar evita a mesma categoria com grafias
            # diferentes ("Estacionamento" × "estacionamento").
            livres_modal = categorias_livres_usuario(USUARIO_ID, "Receita" if eh_rec else "Despesa")
            if livres_modal:
                sug_modal = st.selectbox("Ou reaproveite uma categoria que você já usou:", ["(digitar uma nova)"] + livres_modal, key=f"modal_sug_{seq}")
                if sug_modal != "(digitar uma nova)":
                    cat_final = sug_modal

        col_v, col_o = st.columns([1.2, 2])
        with col_v:
            val_txt = st.text_input("Valor (R$):", placeholder="Ex: 50,00 ou 15,50", key=f"modal_val_{seq}")
        with col_o:
            obs_txt = st.text_input("Observação (Opcional):", placeholder="Ex: Posto Shell, Lavagem...", key=f"modal_obs_{seq}")

        if st.button("💾 Gravar Lançamento", type="primary", use_container_width=True, key=f"modal_btn_salvar_{seq}"):
            v_calc = converter_valor(val_txt)
            if v_calc <= 0:
                st.error("Informe um valor maior que zero.")
            elif cat_sel == "Outro" and not cat_final:
                st.error("Informe o nome da categoria 'Outro'.")
            else:
                tipo_bd = "Receita" if eh_rec else "Despesa"
                # Proteção contra duplicado/valor estranho (item N6): se
                # parecer repetido ou fora do padrão, pede confirmação antes.
                aviso_est_modal = aviso_lancamento_estranho(data_ref, tipo_bd, cat_final, v_calc, USUARIO_ID)
                if aviso_est_modal:
                    st.session_state["confirmar_lancamento_estranho"] = {
                        "mensagem": aviso_est_modal,
                        "dados": {"data": data_ref, "tipo": tipo_bd, "categoria": cat_final, "descricao": obs_txt.strip(), "valor": v_calc},
                    }
                else:
                    inserir_registro_avulso(data_ref, tipo_bd, cat_final, obs_txt.strip(), v_calc, USUARIO_ID)
                    st.session_state["msg_sucesso"] = f"{tipo_bd} de {formata_real(v_calc)} gravada com sucesso!"
                    st.session_state["form_seq"] += 1
                st.rerun()

    with subtab_revisao:
        if df_lanc_hoje.empty:
            st.info("Nenhum lançamento registrado nesta data.")
        else:
            tot_rec_h = df_lanc_hoje[df_lanc_hoje["tipo"] == "Receita"]["valor"].sum()
            tot_desp_h = df_lanc_hoje[df_lanc_hoje["tipo"] == "Despesa"]["valor"].sum()
            
            c_r1, c_r2 = st.columns(2)
            c_r1.metric("🟢 Total Receitas", formata_real(tot_rec_h))
            c_r2.metric("🔴 Total Despesas", formata_real(tot_desp_h))
            st.markdown("---")
            
            for _, r in df_lanc_hoje.iterrows():
                badge = "🟢" if r["tipo"] == "Receita" else "🔴"
                obs_mostra = f" — *{r['descricao']}*" if r["descricao"] else ""
                col_txt, col_del = st.columns([5, 1])
                with col_txt:
                    st.markdown(f"{badge} **{r['categoria']}**: **{formata_real(r['valor'])}**{obs_mostra}")
                with col_del:
                    if st.button("🗑️", key=f"btn_del_mod_{r['id']}", use_container_width=True):
                        st.session_state["confirmar_excluir_id"] = int(r["id"])
                        st.session_state["confirmar_excluir_cat"] = r["categoria"]
                        st.session_state["confirmar_excluir_val"] = formata_real(r["valor"])
                        st.rerun()

# Modal Padrão de Edição
@st.dialog("✏️ Editar Lançamento")
def modal_editar_registro(item_id, item_data, item_tipo, item_cat, item_desc, item_val):
    badge = "🟢" if item_tipo == "Receita" else "🔴"
    st.markdown(f"**Tipo:** {badge} **{item_tipo}**")
    with st.form(f"form_ed_{item_id}"):
        novo_val_str = st.text_input("Valor (R$):", value=f"{float(item_val):.2f}".replace(".", ","))
        opcoes_lista = OPCOES_RECEITA_FORM if item_tipo == "Receita" else OPCOES_DESPESA_FORM
        idx = opcoes_lista.index(item_cat) if item_cat in opcoes_lista else opcoes_lista.index("Outro")
        cat_sel = st.selectbox("Categoria:", opcoes_lista, index=idx)
        cat_final = st.text_input("Especifique a categoria *", value=item_cat if cat_sel == "Outro" else "").strip() if cat_sel == "Outro" else cat_sel
        if cat_sel == "Outro":
            # Sugestão de categorias livres já usadas (item N7), igual ao
            # lançamento novo: reaproveitar a grafia em vez de redigitar.
            livres_ed = categorias_livres_usuario(USUARIO_ID, item_tipo)
            if livres_ed:
                sug_ed = st.selectbox("Ou reaproveite uma categoria que você já usou:", ["(usar o nome digitado)"] + livres_ed)
                if sug_ed != "(usar o nome digitado)":
                    cat_final = sug_ed
        nova_desc = st.text_input("Observação:", value=item_desc if item_desc else "").strip()

        if st.form_submit_button("💾 Salvar Alterações", type="primary", use_container_width=True):
            v_num = converter_valor(novo_val_str)
            if v_num <= 0:
                st.error("Informe um valor maior que zero.")
            else:
                atualizar_registro(item_id, item_data, item_tipo, cat_final, nova_desc, v_num, USUARIO_ID)
                st.session_state["msg_sucesso"] = f"Lançamento #{item_id} atualizado!"
                st.rerun()

@st.dialog("🗑️ Confirmar Exclusão")
def modal_excluir_registro(item_id, item_cat, item_val_formatado):
    st.write(f"Deseja excluir o lançamento **#{item_id}**?")
    st.markdown(f"**{item_cat}** — **{item_val_formatado}**")
    st.caption("Esta ação não pode ser desfeita.")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("✔️ Sim, excluir", type="primary", use_container_width=True):
            deletar_registro(item_id, USUARIO_ID)
            st.session_state["msg_sucesso"] = "Lançamento excluído com sucesso!"
            st.rerun()
    with col2:
        if st.button("✖️️ Cancelar", use_container_width=True):
            st.rerun()

@st.dialog("🗑️ Confirmar exclusão do turno")
def modal_excluir_turno(turno_id, km_ini, km_fim):
    st.write(f"Deseja excluir o **Turno #{turno_id}**?")
    if km_fim is not None:
        st.markdown(f"**{km_ini:,} km → {km_fim:,} km**".replace(",", "."))
    else:
        st.markdown(f"**Aberto em {km_ini:,} km** (ainda em curso)".replace(",", "."))
    st.caption("Esta ação não pode ser desfeita.")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("✔️ Sim, excluir turno", type="primary", use_container_width=True):
            deletar_turno_banco(turno_id, USUARIO_ID)
            st.session_state["msg_sucesso"] = f"Turno #{turno_id} removido."
            st.rerun()
    with col2:
        if st.button("✖️ Cancelar", use_container_width=True):
            st.rerun()

def buscar_ultimo_turno_anterior_aberto(data_atual):
    # Procura o turno aberto mais recente em QUALQUER dia anterior, até 90 dias
    # atrás (auditoria 2, item C3). Antes olhava só o dia anterior: turno
    # esquecido de 2+ dias sumia de vista e nunca era cobrado.
    data_limite = data_atual - timedelta(days=90)
    df_turnos_ant = carregar_turnos_km(USUARIO_ID, data_limite, data_atual - timedelta(days=1))
    if df_turnos_ant.empty:
        return None
    abertos = df_turnos_ant[df_turnos_ant["km_final"].isnull()].sort_values(["data", "id"])
    if abertos.empty:
        return None
    ultimo_turno = abertos.iloc[-1]
    return {
        "id": int(ultimo_turno["id"]),
        "data": ultimo_turno["data"].date(),
        "km_inicial": int(ultimo_turno["km_inicial"]),
    }

def buscar_ultimo_km_final_antes(data_ref, user_id):
    # Último KM final já registrado até o dia exibido, em qualquer turno
    # fechado (auditoria 2, item C9). Serve para conferir o odômetro ao abrir
    # um turno novo: km inicial menor que esse número é sinal de digitação
    # errada (ou de odômetro que voltou — por isso é aviso, não trava).
    try:
        df_ant = carregar_turnos_km(user_id, data_ref - timedelta(days=90), data_ref)
        if df_ant.empty:
            return None
        fechados = df_ant[df_ant["km_final"].notnull()].sort_values(["data", "id"])
        if fechados.empty:
            return None
        return int(fechados.iloc[-1]["km_final"])
    except Exception:
        return None

def buscar_pendencias_usuario():
    # Pendências mostradas ao entrar no sistema (auditoria 2, itens C3 + N2):
    # turno aberto esquecido e dias passados com movimento sem concluir.
    # É só um aviso — nunca trava o uso. Se algo falhar, devolve "sem pendências".
    hoje = obter_data_hoje()
    pendencias = {"turno_aberto": None, "dias_sem_concluir": []}
    try:
        data_limite = hoje - timedelta(days=90)
        df_turnos_ant = carregar_turnos_km(USUARIO_ID, data_limite, hoje - timedelta(days=1))
        if not df_turnos_ant.empty:
            abertos = df_turnos_ant[df_turnos_ant["km_final"].isnull()].sort_values(["data", "id"])
            if not abertos.empty:
                ult = abertos.iloc[-1]
                pendencias["turno_aberto"] = {
                    "id": int(ult["id"]),
                    "data": ult["data"].date(),
                    "km_inicial": int(ult["km_inicial"]),
                }
        df_lanc_ant = carregar_dados(USUARIO_ID, data_limite, hoje - timedelta(days=1))
        if not df_lanc_ant.empty:
            for d_mov in sorted(df_lanc_ant["data"].dt.date.unique()):
                if not verificar_dia_fechado_banco(d_mov, USUARIO_ID):
                    pendencias["dias_sem_concluir"].append(d_mov)
    except Exception:
        return {"turno_aberto": None, "dias_sem_concluir": []}
    return pendencias

@st.dialog("⏳ Turno anterior em aberto")
def modal_confirmar_fechar_turno_anterior(dados):
    data_ant = dados["data_anterior"]
    data_novo = dados["data_novo_turno"]
    t_ant_id = dados["turno_ant_id"]
    km_ant_ini = dados["turno_ant_km_ini"]
    km_novo = dados["km_novo_turno"]

    st.write(
        f"O último turno anterior (**{data_ant.strftime('%d/%m/%Y')}**, Turno #{t_ant_id}) "
        f"ainda está aberto, iniciado em **{km_ant_ini:,} km**.".replace(",", ".")
    )

    if km_novo < km_ant_ini:
        st.warning(
            f"⚠️ O odômetro informado (**{km_novo:,} km**) é menor que o KM inicial do turno anterior "
            f"(**{km_ant_ini:,} km**), por isso não é possível fechá-lo com esta quilometragem.".replace(",", ".")
        )
        col1, col2 = st.columns(2)
        with col1:
            if st.button("🟢 Apenas iniciar novo turno", type="primary", use_container_width=True):
                abrir_novo_turno(data_novo, km_novo, USUARIO_ID)
                st.session_state["msg_sucesso"] = f"Turno iniciado em {km_novo:,} km!".replace(",", ".")
                st.rerun()
        with col2:
            if st.button("✖️ Cancelar", use_container_width=True):
                st.rerun()
    else:
        km_rodado_ant = km_novo - km_ant_ini
        st.info(
            f"Deseja fechar o último turno de **{data_ant.strftime('%d/%m/%Y')}** com "
            f"**{km_novo:,} km** (**+{km_rodado_ant:,} km rodados**) e iniciar o turno de "
            f"**{data_novo.strftime('%d/%m/%Y')}** com esta mesma quilometragem?".replace(",", ".")
        )
        if st.button(
            f"✔️ Sim, fechar turno anterior ({km_novo:,} km) e iniciar novo turno".replace(",", "."),
            type="primary",
            use_container_width=True
        ):
            fechar_turno(t_ant_id, km_novo, km_rodado_ant, USUARIO_ID)
            abrir_novo_turno(data_novo, km_novo, USUARIO_ID)
            st.session_state["msg_sucesso"] = (
                f"Turno de {data_ant.strftime('%d/%m/%Y')} fechado (+{km_rodado_ant:,} km) "
                f"e novo turno iniciado em {km_novo:,} km!".replace(",", ".")
            )
            st.rerun()

        col1, col2 = st.columns(2)
        with col1:
            if st.button("🟢 Não, apenas iniciar novo turno", use_container_width=True):
                abrir_novo_turno(data_novo, km_novo, USUARIO_ID)
                st.session_state["msg_sucesso"] = f"Turno iniciado em {km_novo:,} km!".replace(",", ".")
                st.rerun()
        with col2:
            if st.button("✖️ Cancelar", use_container_width=True):
                st.rerun()

if st.session_state.get("confirmar_lancamento_estranho"):
    _estranho = st.session_state.pop("confirmar_lancamento_estranho")
    modal_confirmar_lancamento_estranho(_estranho["mensagem"], _estranho["dados"])

if st.session_state.get("confirmar_excluir_id"):
    _eid = st.session_state.pop("confirmar_excluir_id")
    _ecat = st.session_state.pop("confirmar_excluir_cat", "")
    _eval = st.session_state.pop("confirmar_excluir_val", "")
    modal_excluir_registro(_eid, _ecat, _eval)
elif st.session_state.get("confirmar_fechar_turno_anterior"):
    _dados_turno_ant = st.session_state.pop("confirmar_fechar_turno_anterior")
    modal_confirmar_fechar_turno_anterior(_dados_turno_ant)



# ==============================================================
# NAVEGAÇÃO E FUNÇÕES AUXILIARES DE TELA
# ==============================================================
def ir_para_tela(destino):
    st.session_state["tela_atual"] = destino
    st.session_state["reset_scroll"] = True
    st.rerun()

def renderizar_topo_tela(titulo_tela):
    c_voltar, c_espaco = st.columns([2.2, 5.8])
    with c_voltar:
        if st.button("⬅️ Voltar ao início", key=f"btn_voltar_{st.session_state['tela_atual']}", use_container_width=True):
            ir_para_tela("inicio")
    st.markdown(f"### {titulo_tela}")
    st.markdown("---")

def renderizar_seletor_data(prefixo_key):
    st.markdown("**Data de Trabalho:**")
    c_h, c_o, c_d = st.columns([1, 1, 2])
    with c_h:
        if st.button("📅 Hoje", key=f"btn_hoje_{prefixo_key}", use_container_width=True):
            st.session_state["data_operacao"] = obter_data_hoje()
            st.session_state["date_ver"] += 1
            st.rerun()
    with c_o:
        if st.button("📅 Ontem", key=f"btn_ontem_{prefixo_key}", use_container_width=True):
            st.session_state["data_operacao"] = obter_data_hoje() - timedelta(days=1)
            st.session_state["date_ver"] += 1
            st.rerun()
    with c_d:
        # Calendário só até hoje (auditoria 2, item C8): não dá mais para
        # lançar nem concluir um dia que ainda não aconteceu.
        if st.session_state["data_operacao"] > obter_data_hoje():
            st.session_state["data_operacao"] = obter_data_hoje()
        dt_sel = st.date_input(
            "Data",
            value=st.session_state["data_operacao"],
            max_value=obter_data_hoje(),
            key=f"data_sel_{prefixo_key}_{st.session_state['date_ver']}",
            label_visibility="collapsed"
        )
        st.session_state["data_operacao"] = dt_sel

    data_atual = st.session_state["data_operacao"]
    data_str_chave = data_atual.strftime("%Y-%m-%d")
    st.caption(f"🗓️ Dia selecionado: **{data_atual.strftime('%d/%m/%Y')}** ({DIAS_SEMANA_PT[data_atual.weekday()]})")
    return data_atual, data_str_chave

def obter_contexto_dia(data_atual, data_str_chave):
    # Busca no banco só o dia exibido (antes filtrava o histórico inteiro em memória).
    df_km_dia = carregar_turnos_km(USUARIO_ID, data_atual, data_atual)
    df_dia = carregar_dados(USUARIO_ID, data_atual, data_atual)
    turnos_do_dia = df_km_dia.sort_values("id") if not df_km_dia.empty else pd.DataFrame()
    turno_aberto = turnos_do_dia[turnos_do_dia["km_final"].isnull()] if not turnos_do_dia.empty else pd.DataFrame()
    tem_turno_aberto = not turno_aberto.empty
    total_km_dia = int(round(turnos_do_dia["km_rodado"].dropna().sum())) if not turnos_do_dia.empty else 0

    lancamentos_hoje = df_dia
    receitas_hoje = lancamentos_hoje[lancamentos_hoje["tipo"] == "Receita"] if not lancamentos_hoje.empty else pd.DataFrame()
    despesas_hoje = lancamentos_hoje[lancamentos_hoje["tipo"] == "Despesa"] if not lancamentos_hoje.empty else pd.DataFrame()

    tot_rec_dia = float(receitas_hoje["valor"].sum()) if not receitas_hoje.empty else 0.0
    tot_desp_dia = float(despesas_hoje["valor"].sum()) if not despesas_hoje.empty else 0.0
    lucro_dia = tot_rec_dia - tot_desp_dia
    # Horas trabalhadas do dia (item N9): só conta turno com hora inicial E
    # final lançadas; sem hora em nenhum turno, fica 0 e nada é exibido.
    horas_trabalhadas_dia = calcular_horas_turnos(turnos_do_dia)
    qtd_turnos = len(turnos_do_dia)
    qtd_turnos_fechados = int((~turnos_do_dia["km_final"].isnull()).sum()) if not turnos_do_dia.empty else 0

    dia_fechado_banco = verificar_dia_fechado_banco(data_atual, USUARIO_ID)
    em_modo_edicao = st.session_state.get(f"modo_edicao_{data_str_chave}", False)
    dia_esta_travado = dia_fechado_banco and not em_modo_edicao

    return {
        "data_atual": data_atual,
        "data_str_chave": data_str_chave,
        "turnos_do_dia": turnos_do_dia,
        "turno_aberto": turno_aberto,
        "tem_turno_aberto": tem_turno_aberto,
        "total_km_dia": total_km_dia,
        "lancamentos_hoje": lancamentos_hoje,
        "receitas_hoje": receitas_hoje,
        "despesas_hoje": despesas_hoje,
        "tot_rec_dia": tot_rec_dia,
        "tot_desp_dia": tot_desp_dia,
        "lucro_dia": lucro_dia,
        "horas_trabalhadas_dia": horas_trabalhadas_dia,
        "qtd_turnos": qtd_turnos,
        "qtd_turnos_fechados": qtd_turnos_fechados,
        "dia_fechado_banco": dia_fechado_banco,
        "em_modo_edicao": em_modo_edicao,
        "dia_esta_travado": dia_esta_travado,
    }

def renderizar_resumo_dia(ctx):
    data_atual = ctx["data_atual"]
    with st.container(border=True):
        st.markdown(f"##### 📋 Resumo do dia — {data_atual.strftime('%d/%m/%Y')}")
        r1, r2, r3, r4 = st.columns(4)
        r1.metric("🟢 Receitas", formata_real(ctx["tot_rec_dia"]))
        r2.metric("🔴 Despesas", formata_real(ctx["tot_desp_dia"]))
        r3.metric("💰 Lucro", formata_real(ctx["lucro_dia"]))
        r4.metric("🚗 KM", formata_km(ctx["total_km_dia"]))

        # Ganho por hora do dia (item N9): só aparece quando há turno com
        # hora inicial e final lançadas — campo vazio, métrica não existe.
        horas_dia = ctx.get("horas_trabalhadas_dia", 0.0)
        if horas_dia > 0:
            txt_horas_dia = f"{horas_dia:.1f}".replace(".", ",")
            st.caption(f"🕒 **Horas trabalhadas:** {txt_horas_dia} h · **Lucro por hora:** {formata_real(ctx['lucro_dia'] / horas_dia)}")

        if ctx["tem_turno_aberto"]:
            t_ativo_resumo = ctx["turno_aberto"].iloc[0]
            km_ini_res = int(t_ativo_resumo["km_inicial"])
            st.warning(
                f"⏳ **Turno em aberto** — iniciado em **{km_ini_res:,} km**. "
                f"Feche o turno antes de concluir o dia.".replace(",", ".")
            )
        elif ctx["qtd_turnos"] == 0:
            st.info("Nenhum turno de KM registrado neste dia.")
        else:
            st.success(f"✔️ **Todos os turnos fechados** ({ctx['qtd_turnos_fechados']} turno(s) · {formata_km(ctx['total_km_dia'])})")

        if ctx["dia_esta_travado"]:
            st.caption("🔒 Dia concluído (salvo). Para alterar, abra **Concluir o dia** e clique em **Corrigir o dia**.")

# ==============================================================
# ROTEAMENTO DAS TELAS DO PROGRAMA
# ==============================================================
tela_atual = st.session_state.get("tela_atual", "inicio")

# --------------------------------------------------------------
# TELA INICIAL (MENU COM OS 5 BOTÕES + HISTÓRICO FINANCEIRO)
# --------------------------------------------------------------
if tela_atual == "inicio":
    tab_operacao, tab_gerenciar = st.tabs(["⚡ Operação do Dia", "⚙️ Histórico Financeiro"])

    # Aviso de pendências ao entrar (auditoria 2, item N2): aparece só quando
    # há algo pendente e não trava nada — é um lembrete com atalho.
    pendencias_ini = buscar_pendencias_usuario()
    turno_pend_ini = pendencias_ini["turno_aberto"]
    if turno_pend_ini or pendencias_ini["dias_sem_concluir"]:
        partes_pend = []
        qtd_dias_pend = len(pendencias_ini["dias_sem_concluir"])
        if qtd_dias_pend:
            partes_pend.append(f"**{qtd_dias_pend} dia(s)** com movimento sem concluir")
        if turno_pend_ini:
            partes_pend.append(
                f"**1 turno em aberto** de {turno_pend_ini['data'].strftime('%d/%m/%Y')} "
                f"(iniciado em {turno_pend_ini['km_inicial']:,} km)".replace(",", ".")
            )
        st.warning("⏰ **Pendências:** você tem " + " e ".join(partes_pend) + ".")
        if turno_pend_ini:
            if st.button("🚗 Ir para Turnos de trabalho", key="ini_ir_turnos_pend"):
                ir_para_tela("turnos")

    with tab_operacao:
        data_atual, data_str_chave = renderizar_seletor_data("inicio")
        ctx = obter_contexto_dia(data_atual, data_str_chave)

        st.markdown("---")
        renderizar_resumo_dia(ctx)

        st.markdown("---")
        st.markdown("#### 📌 Menu Principal")
        st.caption("Selecione uma das opções abaixo para abrir a tela correspondente:")

        col_m1, col_m2 = st.columns(2)
        with col_m1:
            if st.button("🚗 Turnos de trabalho (quilometragem)", key="menu_btn_turnos", type="primary", use_container_width=True):
                ir_para_tela("turnos")
        with col_m2:
            if st.button("💵 Ganhos e custos do dia", key="menu_btn_ganhos", type="primary", use_container_width=True):
                ir_para_tela("ganhos_custos")

        col_m3, col_m4 = st.columns(2)
        with col_m3:
            if st.button("🏁 Concluir o dia", key="menu_btn_concluir", type="primary", use_container_width=True):
                ir_para_tela("concluir")
        with col_m4:
            if st.button("🔴 Despesas do dia", key="menu_btn_despesas", type="primary", use_container_width=True):
                ir_para_tela("despesas")

        if st.button("📊 Indicadores de Performance Operacional", key="menu_btn_indicadores", use_container_width=True):
            ir_para_tela("indicadores")

    with tab_gerenciar:
        # A busca desta aba cobre todo o histórico, por isso ela carrega tudo —
        # mas só aqui, e não mais a cada abertura de qualquer tela.
        df_completo = carregar_dados(USUARIO_ID)
        if df_completo.empty:
            st.info("Nenhum lançamento financeiro registrado.")
        else:
            busca = st.text_input("🔍 Pesquisar lançamentos:", placeholder="Filtre por categoria ou observação...").lower().strip()
            df_lista = df_completo.copy()
            if busca:
                df_lista = df_lista[
                    df_lista["categoria"].str.lower().str.contains(busca, na=False) |
                    df_lista["descricao"].str.lower().str.contains(busca, na=False)
                ]
            # "Mostrar mais" de 40 em 40 (auditoria 2, item C11): antes a
            # lista cortava em 40 e o restante do histórico ficava inalcançável.
            hist_mostrar = st.session_state.get("hist_mostrar", 40)
            st.caption(f"Exibindo {min(len(df_lista), hist_mostrar)} de {len(df_lista)} lançamentos")
            for _, row in df_lista.head(hist_mostrar).iterrows():
                item_id = int(row["id"])
                item_data = row["data"].date()
                val_formatado = formata_real(row["valor"])
                tipo_icon = "🟢" if row["tipo"] == "Receita" else "🔴"
                obs = f" - *{row['descricao']}*" if row["descricao"] else ""
                # Trava do dia concluído também vale aqui (auditoria 2, item C1):
                # lançamento de dia já fechado não edita nem exclui pelo Histórico —
                # é preciso reabrir o dia antes, pelo botão "Corrigir o dia".
                item_dia_fechado = verificar_dia_fechado_banco(item_data, USUARIO_ID)
                col_info, col_b1, col_b2 = st.columns([5, 1.2, 1.2])
                with col_info:
                    st.markdown(f"{tipo_icon} **{item_data.strftime('%d/%m/%Y')}** | **{row['categoria']}** | **{val_formatado}**{obs} `(ID: {item_id})`")
                with col_b1:
                    if item_dia_fechado:
                        st.caption("🔒 Dia concluído")
                    elif st.button("✏", key=f"btn_edit_{item_id}", use_container_width=True):
                        modal_editar_registro(item_id, item_data, row["tipo"], row["categoria"], row["descricao"], row["valor"])
                with col_b2:
                    if not item_dia_fechado:
                        if st.button("🗑️", key=f"btn_del_{item_id}", use_container_width=True):
                            modal_excluir_registro(item_id, row["categoria"], val_formatado)
            if len(df_lista) > hist_mostrar:
                if st.button("⬇️ Mostrar mais lançamentos", key="btn_hist_mais", use_container_width=True):
                    st.session_state["hist_mostrar"] = hist_mostrar + 40
                    st.rerun()

        # Cópia completa dos dados em um clique (auditoria 2, item N10):
        # baixa TODOS os lançamentos, turnos/km e dias fechados do próprio
        # usuário num arquivo JSON único — o histórico deixa de morar só
        # dentro do sistema.
        st.markdown("---")
        st.markdown("#### 💾 Cópia completa dos seus dados (backup)")
        st.caption("Um arquivo único (JSON) com todos os seus lançamentos, turnos de KM e dias concluídos, de todos os períodos. Guarde onde quiser.")
        if st.button("💾 Preparar cópia completa", key="btn_preparar_backup", use_container_width=True):
            df_bkp_lanc = carregar_dados(USUARIO_ID)
            df_bkp_km = carregar_turnos_km(USUARIO_ID)

            def _registros_backup(df_in):
                if df_in.empty:
                    return []
                df_c = df_in.copy()
                for col_dt in df_c.columns:
                    if str(df_c[col_dt].dtype).startswith("datetime"):
                        df_c[col_dt] = df_c[col_dt].dt.strftime("%Y-%m-%d")
                return df_c.where(pd.notnull(df_c), None).to_dict("records")

            dias_bkp = []
            try:
                with engine.connect() as conn:
                    rows_dias = conn.execute(
                        text("SELECT data, fechado FROM dias_fechados WHERE usuario_id = :uid ORDER BY data"),
                        {"uid": USUARIO_ID}
                    ).fetchall()
                    dias_bkp = [{"data": str(r[0]), "fechado": bool(r[1])} for r in rows_dias]
            except Exception:
                dias_bkp = []

            payload_backup = {
                "sistema": "Saber Uber99",
                "gerado_em": datetime.now(FUSO_SP).strftime("%d/%m/%Y %H:%M"),
                "usuario": NOME_EXIBICAO,
                "lancamentos": _registros_backup(df_bkp_lanc),
                "turnos_km": _registros_backup(df_bkp_km),
                "dias_fechados": dias_bkp,
            }
            st.session_state["backup_json"] = json.dumps(payload_backup, ensure_ascii=False, indent=2, default=str)
            st.rerun()
        if st.session_state.get("backup_json"):
            st.download_button(
                label="📥 Baixar cópia completa (JSON)",
                data=st.session_state["backup_json"].encode("utf-8"),
                file_name=f"backup_saber_uber99_{obter_data_hoje().strftime('%Y%m%d')}.json",
                mime="application/json",
                use_container_width=True,
            )

# --------------------------------------------------------------
# TELA 1: TURNOS DE TRABALHO (QUILOMETRAGEM)
# --------------------------------------------------------------
elif tela_atual == "turnos":
    renderizar_topo_tela("🚗 Turnos de trabalho (quilometragem)")
    data_atual, data_str_chave = renderizar_seletor_data("turnos")
    ctx = obter_contexto_dia(data_atual, data_str_chave)

    turnos_do_dia = ctx["turnos_do_dia"]
    turno_aberto = ctx["turno_aberto"]
    tem_turno_aberto = ctx["tem_turno_aberto"]
    total_km_dia = ctx["total_km_dia"]
    dia_esta_travado = ctx["dia_esta_travado"]

    st.markdown("---")
    if dia_esta_travado:
        st.caption("Dia concluído — turnos somente leitura. Use **Corrigir o dia** na tela **Concluir o dia** para alterar.")
        if st.button("🏁 Ir para Concluir o dia", key="turnos_ir_concluir", use_container_width=False):
            ir_para_tela("concluir")
        if not turnos_do_dia.empty:
            st.markdown(f"**Turnos do dia** · Total: **{formata_km(total_km_dia)}**")
            idx_t = 1
            for _, t in turnos_do_dia.iterrows():
                k_ini = int(t["km_inicial"])
                k_fim = int(t["km_final"]) if pd.notnull(t["km_final"]) else None
                k_rod = int(t["km_rodado"]) if pd.notnull(t["km_rodado"]) else None
                if k_fim is not None:
                    st.markdown(f"✅ **Turno {idx_t}:** {k_ini:,} km ➔ {k_fim:,} km | **+{k_rod} km rodados**".replace(",", "."))
                else:
                    st.markdown(f"⏳ **Turno {idx_t} (EM CURSO):** Aberto em **{k_ini:,} km**".replace(",", "."))
                idx_t += 1
        else:
            st.info("Nenhum turno de KM neste dia.")
    else:
        if not turnos_do_dia.empty:
            st.markdown(f"**Turnos do dia** · Total: **{formata_km(total_km_dia)}**")
            idx_t = 1
            for _, t in turnos_do_dia.iterrows():
                t_id = int(t["id"])
                k_ini = int(t["km_inicial"])
                k_fim = int(t["km_final"]) if pd.notnull(t["km_final"]) else None
                k_rod = int(t["km_rodado"]) if pd.notnull(t["km_rodado"]) else None
                col_t_info, col_t_edit, col_t_del = st.columns([5, 1, 1])
                with col_t_info:
                    if k_fim is not None:
                        st.markdown(f"✅ **Turno {idx_t}:** {k_ini:,} km ➔ {k_fim:,} km | **+{k_rod} km rodados**".replace(",", "."))
                    else:
                        st.markdown(f"⏳ **Turno {idx_t} (EM CURSO):** Aberto em **{k_ini:,} km**".replace(",", "."))
                with col_t_edit:
                    if st.button("✏️", key=f"btn_ed_turno_{t_id}", use_container_width=True):
                        modal_editar_turno(t_id, k_ini, k_fim, t.get("hora_inicial"), t.get("hora_final"))
                with col_t_del:
                    if st.button("🗑️", key=f"btn_del_turno_{t_id}", use_container_width=True):
                        modal_excluir_turno(t_id, k_ini, k_fim)
                idx_t += 1

        if tem_turno_aberto:
            t_ativo = turno_aberto.iloc[0]
            id_aberto = int(t_ativo["id"])
            km_ini_ativo = int(t_ativo["km_inicial"])
            st.warning(f"🔔 **Turno em aberto:** iniciado em **{km_ini_ativo:,} km**.".replace(",", "."))
            with st.form("form_fechar_turno"):
                c_kf, c_btnf = st.columns([2, 1])
                with c_kf:
                    input_km_fim = st.text_input("Odômetro ao encerrar este turno:", placeholder=f"Ex: {km_ini_ativo + 80}")
                with c_btnf:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    btn_fechar_t = st.form_submit_button("🏁 Pausar / Fechar turno", type="primary", use_container_width=True)
                # Hora de término opcional (item N9): alimenta o ganho por hora.
                input_hora_fim = st.text_input("Hora de término (opcional):", placeholder="Ex: 18:45", key="hora_fim_turno")

                if btn_fechar_t:
                    val_kf = converter_km_inteiro(input_km_fim)
                    if val_kf is None or val_kf <= 0:
                        st.error("Informe uma quilometragem final válida (número inteiro).")
                    elif val_kf < km_ini_ativo:
                        st.error(f"O KM final não pode ser menor que o inicial ({km_ini_ativo:,} km).".replace(",", "."))
                    else:
                        km_rodado_calc = val_kf - km_ini_ativo
                        fechar_turno(id_aberto, val_kf, km_rodado_calc, USUARIO_ID, converter_hora(input_hora_fim))
                        st.session_state["msg_sucesso"] = f"Turno finalizado! +{km_rodado_calc} km computados."
                        st.rerun()
        else:
            with st.form("form_abrir_turno"):
                c_ki, c_btni = st.columns([2, 1])
                with c_ki:
                    ultimo_km = int(turnos_do_dia["km_final"].dropna().iloc[-1]) if not turnos_do_dia.empty and not turnos_do_dia["km_final"].dropna().empty else ""
                    placeholder_sug = f"Ex: {ultimo_km}" if ultimo_km else "Ex: 85420"
                    input_km_ini = st.text_input("Odômetro ao começar este turno:", value=str(ultimo_km) if ultimo_km else "", placeholder=placeholder_sug)
                with c_btni:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    btn_abrir_t = st.form_submit_button("🟢 Iniciar novo turno", type="primary", use_container_width=True)
                # Hora de início opcional (item N9): alimenta o ganho por hora.
                input_hora_ini = st.text_input("Hora de início (opcional):", placeholder="Ex: 07:30", key="hora_ini_turno")

                if btn_abrir_t:
                    val_ki = converter_km_inteiro(input_km_ini)
                    if val_ki is None or val_ki <= 0:
                        st.error("Informe uma quilometragem inicial válida (número inteiro).")
                    else:
                        # Conferência do odômetro entre dias (auditoria 2, item
                        # C9): km inicial menor que o último KM final registrado
                        # mostra um aviso e pede um segundo clique para
                        # confirmar — avisa, mas não trava (o odômetro pode ter
                        # voltado de verdade, ex.: troca de painel).
                        ultimo_km_final = buscar_ultimo_km_final_antes(data_atual, USUARIO_ID)
                        chave_conf_odo = f"conf_odo_{data_str_chave}_{val_ki}"
                        if (
                            ultimo_km_final is not None
                            and val_ki < ultimo_km_final
                            and not st.session_state.pop(chave_conf_odo, False)
                        ):
                            st.session_state[chave_conf_odo] = True
                            st.warning(
                                f"⚠️ O odômetro inicial (**{val_ki:,} km**) é MENOR que o último KM final registrado "
                                f"(**{ultimo_km_final:,} km**). Se foi engano de digitação, corrija o campo. "
                                "Se o odômetro voltou mesmo, clique em **Iniciar novo turno** de novo para confirmar.".replace(",", ".")
                            )
                        else:
                            # A procura por turno esquecido roda sempre ao abrir um turno
                            # novo (antes só rodava se o dia ainda não tivesse turno nenhum).
                            turno_ant_aberto = buscar_ultimo_turno_anterior_aberto(data_atual)
                            if turno_ant_aberto is not None:
                                st.session_state["confirmar_fechar_turno_anterior"] = {
                                    "data_novo_turno": data_atual,
                                    "km_novo_turno": val_ki,
                                    "data_anterior": turno_ant_aberto["data"],
                                    "turno_ant_id": turno_ant_aberto["id"],
                                    "turno_ant_km_ini": turno_ant_aberto["km_inicial"],
                                }
                                st.rerun()
                            else:
                                abrir_novo_turno(data_atual, val_ki, USUARIO_ID, converter_hora(input_hora_ini))
                                st.session_state["msg_sucesso"] = f"Turno iniciado em {val_ki:,} km!".replace(",", ".")
                                st.rerun()

# --------------------------------------------------------------
# TELA 2: GANHOS E CUSTOS DO DIA
# --------------------------------------------------------------
elif tela_atual == "ganhos_custos":
    renderizar_topo_tela("💵 Ganhos e custos do dia")
    data_atual, data_str_chave = renderizar_seletor_data("ganhos_custos")
    ctx = obter_contexto_dia(data_atual, data_str_chave)

    lancamentos_hoje = ctx["lancamentos_hoje"]
    dia_esta_travado = ctx["dia_esta_travado"]

    st.markdown("---")
    g1, g2, g3 = st.columns(3)
    g1.metric("🟢 Receitas do dia", formata_real(ctx["tot_rec_dia"]))
    g2.metric("🔴 Despesas do dia", formata_real(ctx["tot_desp_dia"]))
    g3.metric("💰 Lucro do dia", formata_real(ctx["lucro_dia"]))
    st.markdown("---")

    if dia_esta_travado:
        st.caption("Dia concluído — lançamentos somente leitura. Use **Corrigir o dia** na tela **Concluir o dia** para alterar.")
        if st.button("🏁 Ir para Concluir o dia", key="ganhos_ir_concluir", use_container_width=False):
            ir_para_tela("concluir")
        if not lancamentos_hoje.empty:
            st.markdown(f"**Itens do dia ({len(lancamentos_hoje)}):**")
            for _, row in lancamentos_hoje.iterrows():
                t_icon = "🟢" if row["tipo"] == "Receita" else "🔴"
                obs_txt = f" - *{row['descricao']}*" if row["descricao"] else ""
                st.markdown(f"{t_icon} **{row['categoria']}**: **{formata_real(row['valor'])}**{obs_txt}")
        else:
            st.info("Nenhum lançamento neste dia.")
    else:
        st.caption("Registre tudo do dia aqui — parciais ou no fim do expediente. O resumo atualiza na hora.")

        col_btn_lanc, col_info_lanc = st.columns([2.5, 2.5])
        with col_btn_lanc:
            if st.button("📝 Adicionar / revisar lançamentos", type="primary", use_container_width=True):
                modal_tela_lancamentos(data_atual, lancamentos_hoje)
        with col_info_lanc:
            qtd_itens_hoje = len(lancamentos_hoje)
            if qtd_itens_hoje > 0:
                st.info(f"✔️ {qtd_itens_hoje} lançamento(s) neste dia.")
            else:
                st.caption("Nenhum lançamento ainda neste dia.")

        if not lancamentos_hoje.empty:
            col_cab_hoje, col_btn_ed_hoje = st.columns([4, 1.5])
            with col_cab_hoje:
                st.markdown(f"**Itens do dia ({len(lancamentos_hoje)}):**")
            with col_btn_ed_hoje:
                if st.button("✏️ Editar item", key="btn_abrir_modal_dia", use_container_width=True):
                    modal_editar_lancamento_dia(data_atual, lancamentos_hoje)

            for _, row in lancamentos_hoje.iterrows():
                t_icon = "🟢" if row["tipo"] == "Receita" else "🔴"
                obs_txt = f" - *{row['descricao']}*" if row["descricao"] else ""
                col_item, col_item_del = st.columns([5.5, 1])
                with col_item:
                    st.markdown(f"{t_icon} **{row['categoria']}**: **{formata_real(row['valor'])}**{obs_txt}")
                with col_item_del:
                    if st.button("🗑️", key=f"btn_del_lista_{int(row['id'])}", use_container_width=True):
                        st.session_state["confirmar_excluir_id"] = int(row["id"])
                        st.session_state["confirmar_excluir_cat"] = row["categoria"]
                        st.session_state["confirmar_excluir_val"] = formata_real(row["valor"])
                        st.rerun()

# --------------------------------------------------------------
# TELA 3: CONCLUIR O DIA
# --------------------------------------------------------------
elif tela_atual == "concluir":
    renderizar_topo_tela("🏁 Concluir o dia")
    data_atual, data_str_chave = renderizar_seletor_data("concluir")
    ctx = obter_contexto_dia(data_atual, data_str_chave)

    lancamentos_hoje = ctx["lancamentos_hoje"]
    despesas_hoje = ctx["despesas_hoje"]
    tem_turno_aberto = ctx["tem_turno_aberto"]
    total_km_dia = ctx["total_km_dia"]
    tot_rec_dia = ctx["tot_rec_dia"]
    tot_desp_dia = ctx["tot_desp_dia"]
    lucro_dia = ctx["lucro_dia"]
    dia_esta_travado = ctx["dia_esta_travado"]
    em_modo_edicao = ctx["em_modo_edicao"]

    pode_concluir = not tem_turno_aberto

    st.markdown("---")
    if dia_esta_travado:
        with st.container(border=True):
            st.success(f"🔒 **Dia {data_atual.strftime('%d/%m/%Y')} concluído e salvo!**")
            rastro_dia = obter_rastro_dia_fechado(data_atual, USUARIO_ID)
            if rastro_dia and rastro_dia["concluido_em"]:
                st.caption(f"🕒 Concluído em {rastro_dia['concluido_em'].strftime('%d/%m/%Y às %H:%M')}.")
            c_f1, c_f2, c_f3, c_f4 = st.columns(4)
            c_f1.metric("Faturamento", formata_real(tot_rec_dia))
            c_f2.metric("Despesas", formata_real(tot_desp_dia))
            c_f3.metric("Lucro líquido", formata_real(lucro_dia))
            c_f4.metric("KM trabalhados", formata_km(total_km_dia))
            c_bedit, _ = st.columns([2.2, 2.8])
            with c_bedit:
                if st.button("✏️ Corrigir o dia", use_container_width=True):
                    reabrir_dia_fechado_banco(data_atual, USUARIO_ID)
                    st.session_state[f"modo_edicao_{data_str_chave}"] = True
                    st.rerun()
    else:
        if em_modo_edicao:
            rastro_dia = obter_rastro_dia_fechado(data_atual, USUARIO_ID)
            if rastro_dia and rastro_dia["concluido_em"]:
                st.info(
                    f"✏️ Este dia já foi concluído em {rastro_dia['concluido_em'].strftime('%d/%m/%Y às %H:%M')} "
                    f"e está reaberto para correção (reaberto {rastro_dia['qtd_reaberturas']} vez(es)). "
                    "Ao concluir de novo, o novo horário fica registrado."
                )
        if not pode_concluir:
            st.error("⚠️ Feche todos os turnos de KM antes de concluir o dia. O botão só fica disponível com turnos fechados.")
            st.caption("Use a tela **Turnos de trabalho (quilometragem)** para informar o odômetro final e pausar/fechar o turno em curso.")
            if st.button("🚗 Ir para Turnos de trabalho (quilometragem)", type="primary"):
                ir_para_tela("turnos")
        else:
            renderizar_resumo_dia(ctx)
            st.markdown("---")
            st.caption("Opcional: complete os ganhos e os custos que ainda faltam e confirme o dia. Categorias já lançadas aparecem bloqueadas.")

            # Mapa de categorias já lançadas SOMANDO lançamentos repetidos da
            # mesma categoria (auditoria 2, item C4) — igual ao mapa de despesas
            # logo abaixo e à tela Despesas do dia. Antes ficava só o último
            # valor de cada categoria e o campo bloqueado mostrava errado.
            categorias_lancadas_hoje = {}
            if not lancamentos_hoje.empty:
                for _, row in lancamentos_hoje.iterrows():
                    cat_nome_fech = row["categoria"]
                    if cat_nome_fech in categorias_lancadas_hoje:
                        categorias_lancadas_hoje[cat_nome_fech]["valor"] += float(row["valor"])
                        if row["descricao"]:
                            prev_desc_fech = categorias_lancadas_hoje[cat_nome_fech]["descricao"]
                            categorias_lancadas_hoje[cat_nome_fech]["descricao"] = f"{prev_desc_fech}; {row['descricao']}" if prev_desc_fech else row["descricao"]
                    else:
                        categorias_lancadas_hoje[cat_nome_fech] = {
                            "id": int(row["id"]),
                            "tipo": row["tipo"],
                            "valor": float(row["valor"]),
                            "descricao": row["descricao"] if row["descricao"] else ""
                        }

            # Mesmo mapa de despesas já lançadas usado na tela Despesas do dia
            # (soma valores repetidos da mesma categoria e junta as descrições),
            # para a seção de custos do formulário de conclusão mostrar igual.
            despesas_lancadas_map = {}
            if not despesas_hoje.empty:
                for _, row in despesas_hoje.iterrows():
                    cat_nome = row["categoria"]
                    if cat_nome in despesas_lancadas_map:
                        despesas_lancadas_map[cat_nome]["valor"] += float(row["valor"])
                        if row["descricao"]:
                            prev_desc = despesas_lancadas_map[cat_nome]["descricao"]
                            despesas_lancadas_map[cat_nome]["descricao"] = f"{prev_desc}; {row['descricao']}" if prev_desc else row["descricao"]
                    else:
                        despesas_lancadas_map[cat_nome] = {
                            "id": int(row["id"]),
                            "valor": float(row["valor"]),
                            "descricao": row["descricao"] if row["descricao"] else ""
                        }

            seq_fech = st.session_state.get("form_seq", 0)
            with st.form(f"form_fechamento_geral_dia_{data_str_chave}_{seq_fech}"):
                st.markdown("##### 🟢 Ganhos (receitas do dia):")
                campos_pendentes_rec = {}
                for cat in OPCOES_RECEITA_FIXAS:
                    if cat in categorias_lancadas_hoje and categorias_lancadas_hoje[cat]["tipo"] == "Receita":
                        dados_cat = categorias_lancadas_hoje[cat]
                        st.text_input(
                            f"✔️ {cat} (já registrado):",
                            value=f"{formata_real(dados_cat['valor'])} - {dados_cat['descricao']}" if dados_cat['descricao'] else formata_real(dados_cat['valor']),
                            disabled=True,
                            key=f"lock_rec_{data_str_chave}_{cat}"
                        )
                    else:
                        campos_pendentes_rec[cat] = st.text_input(
                            f"{cat} (R$):",
                            placeholder="Deixe em branco se não realizou",
                            key=f"pend_rec_{data_str_chave}_{seq_fech}_{cat}"
                        )

                col_or1, col_or2 = st.columns([1.2, 2])
                with col_or1:
                    val_outra_rec = st.text_input(
                        "Outra receita (R$):",
                        placeholder="Deixe em branco se não realizou",
                        key=f"fech_outra_rec_val_{data_str_chave}_{seq_fech}"
                    )
                with col_or2:
                    obs_outra_rec = st.text_input(
                        "Especifique a outra receita:",
                        placeholder="Ex: Gorjeta fora do app, Entrega particular...",
                        key=f"fech_outra_rec_obs_{data_str_chave}_{seq_fech}"
                    )

                st.markdown("---")
                st.markdown("##### 🔴 Despesas (custos do dia):")
                campos_pendentes_desp_fech = {}
                for cat in OPCOES_DESPESA_FIXAS:
                    if cat in despesas_lancadas_map:
                        dados_cat_d = despesas_lancadas_map[cat]
                        st.text_input(
                            f"✔️ {cat} (já registrado):",
                            value=f"{formata_real(dados_cat_d['valor'])} - {dados_cat_d['descricao']}" if dados_cat_d['descricao'] else formata_real(dados_cat_d['valor']),
                            disabled=True,
                            key=f"lock_desp_fech_{data_str_chave}_{cat}"
                        )
                    else:
                        campos_pendentes_desp_fech[cat] = st.text_input(
                            f"{cat} (R$):",
                            placeholder="Deixe em branco se não gastou",
                            key=f"pend_desp_fech_{data_str_chave}_{seq_fech}_{cat}"
                        )

                col_odf1, col_odf2 = st.columns([1.2, 2])
                with col_odf1:
                    val_outro_desp_fech = st.text_input(
                        "Outro custo (R$):",
                        placeholder="Deixe em branco se não gastou",
                        key=f"fech_outro_desp_val_{data_str_chave}_{seq_fech}"
                    )
                with col_odf2:
                    obs_outro_desp_fech = st.text_input(
                        "Especifique o outro custo:",
                        placeholder="Ex: Troca de lâmpada, café, estacionamento...",
                        key=f"fech_outro_desp_obs_{data_str_chave}_{seq_fech}"
                    )

                btn_concluir_dia = st.form_submit_button("✅ Concluir o dia", type="primary", use_container_width=True)
                if btn_concluir_dia:
                    if tem_turno_aberto:
                        st.error("Feche todos os turnos de KM antes de concluir o dia.")
                    else:
                        erros_valor = []
                        novos_itens = []
                        for cat, campo_val in campos_pendentes_rec.items():
                            v = converter_valor(campo_val)
                            if v < 0:
                                erros_valor.append(f"Valor inválido em «{cat}». Use números como 45,50.")
                            elif v > 0:
                                novos_itens.append({"tipo": "Receita", "categoria": cat, "descricao": "", "valor": v})
                        v_outra_rec_num = converter_valor(val_outra_rec)
                        if v_outra_rec_num < 0:
                            erros_valor.append("Valor inválido em «Outra receita». Use números como 45,50.")
                        elif v_outra_rec_num > 0:
                            # O nome escrito vira a categoria (auditoria 2, item C5),
                            # igual ao lançamento avulso — antes salvava a categoria
                            # literal "Outro" e o nome se perdia nos relatórios.
                            nome_outra_rec = obs_outra_rec.strip()
                            if not nome_outra_rec:
                                erros_valor.append("Informe o nome da outra receita em «Especifique a outra receita».")
                            else:
                                novos_itens.append({"tipo": "Receita", "categoria": nome_outra_rec, "descricao": "", "valor": v_outra_rec_num})

                        # Despesas pendentes da mesma tela entram na mesma lista e
                        # são gravadas pela mesma chamada a salvar_fechamento_em_lote,
                        # com a mesma validação usada na tela Despesas do dia.
                        for cat, campo_val in campos_pendentes_desp_fech.items():
                            v = converter_valor(campo_val)
                            if v < 0:
                                erros_valor.append(f"Valor inválido em «{cat}». Use números como 45,50.")
                            elif v > 0:
                                novos_itens.append({"tipo": "Despesa", "categoria": cat, "descricao": "", "valor": v})
                        v_outro_desp_num = converter_valor(val_outro_desp_fech)
                        if v_outro_desp_num < 0:
                            erros_valor.append("Valor inválido em «Outro custo». Use números como 45,50.")
                        elif v_outro_desp_num > 0:
                            # Mesmo ajuste do item C5, no custo: o nome escrito
                            # vira a categoria, igual à despesa avulsa.
                            nome_outro_desp_fech = obs_outro_desp_fech.strip()
                            if not nome_outro_desp_fech:
                                erros_valor.append("Informe o nome do outro custo em «Especifique o outro custo».")
                            else:
                                novos_itens.append({"tipo": "Despesa", "categoria": nome_outro_desp_fech, "descricao": "", "valor": v_outro_desp_num})

                        # Proteção contra duplicado nos lançamentos em lote
                        # (item N6): item idêntico a um que já existe hoje
                        # (mesmo tipo, categoria e valor) é barrado aqui, com
                        # o caminho apontado — a confirmação "é isso mesmo?"
                        # existe no lançamento avulso.
                        if novos_itens and not lancamentos_hoje.empty:
                            existentes_fech = {(r["tipo"], r["categoria"], float(r["valor"])) for _, r in lancamentos_hoje.iterrows()}
                            for item_novo in novos_itens:
                                if (item_novo["tipo"], item_novo["categoria"], float(item_novo["valor"])) in existentes_fech:
                                    erros_valor.append(
                                        f"Possível lançamento duplicado: «{item_novo['categoria']}» de {formata_real(item_novo['valor'])} já existe hoje. "
                                        "Se for outro lançamento mesmo, conclua sem ele e lance pela tela de Ganhos e custos do dia."
                                    )

                        if erros_valor:
                            for msg_err in erros_valor:
                                st.error(msg_err)
                        elif not novos_itens and not categorias_lancadas_hoje and total_km_dia == 0:
                            st.warning("Registre pelo menos um lançamento ou um turno de KM antes de concluir o dia.")
                        else:
                            if novos_itens:
                                salvar_fechamento_em_lote(data_atual, novos_itens, USUARIO_ID)
                            marcar_dia_fechado_banco(data_atual, USUARIO_ID)
                            st.session_state[f"modo_edicao_{data_str_chave}"] = False
                            st.session_state["form_seq"] += 1
                            st.session_state["msg_sucesso"] = f"Dia {data_atual.strftime('%d/%m/%Y')} concluído com sucesso!"
                            st.rerun()

            if st.button("🔴 Ir para Despesas do dia", key="concluir_ir_despesas", use_container_width=True):
                ir_para_tela("despesas")

# --------------------------------------------------------------
# TELA 4: DESPESAS DO DIA
# --------------------------------------------------------------
elif tela_atual == "despesas":
    renderizar_topo_tela("🔴 Despesas do dia")
    data_atual, data_str_chave = renderizar_seletor_data("despesas")
    ctx = obter_contexto_dia(data_atual, data_str_chave)

    despesas_hoje = ctx["despesas_hoje"]
    lancamentos_hoje = ctx["lancamentos_hoje"]
    tot_desp_dia = ctx["tot_desp_dia"]
    dia_esta_travado = ctx["dia_esta_travado"]

    st.markdown("---")
    d_m1, d_m2 = st.columns(2)
    d_m1.metric("🔴 Total de despesas do dia", formata_real(tot_desp_dia))
    d_m2.metric("🧾 Quantidade de despesas", f"{len(despesas_hoje)} item(ns)")
    st.markdown("---")

    if dia_esta_travado:
        st.caption("Dia concluído — despesas somente leitura. Use **Corrigir o dia** na tela **Concluir o dia** para alterar.")
        if st.button("🏁 Ir para Concluir o dia", key="despesas_ir_concluir", use_container_width=False):
            ir_para_tela("concluir")
        if not despesas_hoje.empty:
            st.markdown(f"**Despesas registradas ({len(despesas_hoje)}):**")
            for _, row in despesas_hoje.iterrows():
                obs_txt = f" - *{row['descricao']}*" if row["descricao"] else ""
                st.markdown(f"🔴 **{row['categoria']}**: **{formata_real(row['valor'])}**{obs_txt}")
        else:
            st.info("Nenhuma despesa registrada neste dia.")
    else:
        st.caption("Informe as despesas realizadas neste dia. Categorias já lançadas aparecem sinalizadas abaixo e podem ser editadas na lista.")

        despesas_lancadas_map = {}
        if not despesas_hoje.empty:
            for _, row in despesas_hoje.iterrows():
                cat_nome = row["categoria"]
                if cat_nome in despesas_lancadas_map:
                    despesas_lancadas_map[cat_nome]["valor"] += float(row["valor"])
                    if row["descricao"]:
                        prev_desc = despesas_lancadas_map[cat_nome]["descricao"]
                        despesas_lancadas_map[cat_nome]["descricao"] = f"{prev_desc}; {row['descricao']}" if prev_desc else row["descricao"]
                else:
                    despesas_lancadas_map[cat_nome] = {
                        "id": int(row["id"]),
                        "valor": float(row["valor"]),
                        "descricao": row["descricao"] if row["descricao"] else ""
                    }

        seq_desp = st.session_state.get("form_seq", 0)
        with st.form(f"form_despesas_dia_{data_str_chave}_{seq_desp}"):
            st.markdown("##### 🔴 Lançamento rápido de despesas do dia:")
            campos_pendentes_desp = {}
            for cat in OPCOES_DESPESA_FIXAS:
                if cat in despesas_lancadas_map:
                    dados_cat = despesas_lancadas_map[cat]
                    st.text_input(
                        f"✔️ {cat} (já registrado):",
                        value=f"{formata_real(dados_cat['valor'])} - {dados_cat['descricao']}" if dados_cat['descricao'] else formata_real(dados_cat['valor']),
                        disabled=True,
                        key=f"lock_desp_{data_str_chave}_{seq_desp}_{cat}"
                    )
                else:
                    campos_pendentes_desp[cat] = st.text_input(
                        f"{cat} (R$):",
                        placeholder="Deixe em branco se não gastou",
                        key=f"pend_desp_{data_str_chave}_{seq_desp}_{cat}"
                    )

            col_od1, col_od2 = st.columns([1.2, 2])
            with col_od1:
                val_outro_desp = st.text_input(
                    "Outro custo (R$):",
                    placeholder="Deixe em branco se não gastou",
                    key=f"desp_outro_val_{data_str_chave}_{seq_desp}"
                )
            with col_od2:
                obs_outro_desp = st.text_input(
                    "Especifique o outro custo:",
                    placeholder="Ex: Troca de lâmpada, café, estacionamento...",
                    key=f"desp_outro_obs_{data_str_chave}_{seq_desp}"
                )

            btn_salvar_desp = st.form_submit_button("💾 Salvar despesas do dia", type="primary", use_container_width=True)
            if btn_salvar_desp:
                erros_valor = []
                novas_despesas = []
                for cat, campo_val in campos_pendentes_desp.items():
                    v = converter_valor(campo_val)
                    if v < 0:
                        erros_valor.append(f"Valor inválido em «{cat}». Use números como 45,50.")
                    elif v > 0:
                        novas_despesas.append({"tipo": "Despesa", "categoria": cat, "descricao": "", "valor": v})

                v_outro_num = converter_valor(val_outro_desp)
                if v_outro_num < 0:
                    erros_valor.append("Valor inválido em «Outro custo». Use números como 45,50.")
                elif v_outro_num > 0:
                    novas_despesas.append({"tipo": "Despesa", "categoria": "Outro", "descricao": obs_outro_desp.strip(), "valor": v_outro_num})

                # Proteção contra duplicado em lote (item N6), igual à do
                # fechamento: item idêntico a um já lançado hoje é barrado.
                if novas_despesas and not despesas_hoje.empty:
                    existentes_desp = {(r["categoria"], float(r["valor"])) for _, r in despesas_hoje.iterrows()}
                    for item_novo in novas_despesas:
                        if (item_novo["categoria"], float(item_novo["valor"])) in existentes_desp:
                            erros_valor.append(
                                f"Possível lançamento duplicado: «{item_novo['categoria']}» de {formata_real(item_novo['valor'])} já existe hoje. "
                                "Se for outra despesa mesmo, lance pela despesa avulsa abaixo."
                            )

                if erros_valor:
                    for msg_err in erros_valor:
                        st.error(msg_err)
                elif not novas_despesas:
                    st.warning("Informe pelo menos uma despesa para salvar.")
                else:
                    salvar_fechamento_em_lote(data_atual, novas_despesas, USUARIO_ID)
                    st.session_state["form_seq"] += 1
                    st.session_state["msg_sucesso"] = f"{len(novas_despesas)} despesa(s) salva(s) com sucesso!"
                    st.rerun()

        with st.expander("➕ Lançar nova despesa avulsa (inclusive em categoria já registrada)"):
            with st.form(f"form_desp_avulsa_{data_str_chave}_{seq_desp}"):
                col_da1, col_da2 = st.columns(2)
                with col_da1:
                    cat_avulsa = st.selectbox("Categoria:", OPCOES_DESPESA_FORM, key=f"cat_avulsa_desp_{data_str_chave}_{seq_desp}")
                with col_da2:
                    val_avulsa = st.text_input("Valor (R$):", placeholder="Ex: 50,00", key=f"val_avulsa_desp_{data_str_chave}_{seq_desp}")
                cat_avulsa_outro = st.text_input("Se escolheu 'Outro', especifique a categoria:", placeholder="Ex: Estacionamento, Lanche...", key=f"outro_avulsa_desp_{data_str_chave}_{seq_desp}")
                obs_avulsa = st.text_input("Observação (opcional):", placeholder="Ex: Posto Shell, 2º abastecimento...", key=f"obs_avulsa_desp_{data_str_chave}_{seq_desp}")
                # Sugestão de categorias livres já usadas (item N7).
                sug_desp_av = "(usar o nome digitado)"
                livres_desp_av = categorias_livres_usuario(USUARIO_ID, "Despesa")
                if livres_desp_av:
                    sug_desp_av = st.selectbox("Ou reaproveite uma categoria que você já usou:", ["(usar o nome digitado)"] + livres_desp_av, key=f"sug_avulsa_desp_{data_str_chave}_{seq_desp}")
                if st.form_submit_button("💾 Gravar despesa avulsa", use_container_width=True):
                    v_av = converter_valor(val_avulsa)
                    cat_final_av = cat_avulsa_outro.strip() if cat_avulsa == "Outro" else cat_avulsa
                    if cat_avulsa == "Outro" and sug_desp_av != "(usar o nome digitado)":
                        cat_final_av = sug_desp_av
                    if v_av <= 0:
                        st.error("Informe um valor maior que zero.")
                    elif cat_avulsa == "Outro" and not cat_final_av:
                        st.error("Informe o nome da categoria 'Outro'.")
                    else:
                        # Proteção contra duplicado/valor estranho (item N6).
                        aviso_est_av = aviso_lancamento_estranho(data_atual, "Despesa", cat_final_av, v_av, USUARIO_ID)
                        if aviso_est_av:
                            st.session_state["confirmar_lancamento_estranho"] = {
                                "mensagem": aviso_est_av,
                                "dados": {"data": data_atual, "tipo": "Despesa", "categoria": cat_final_av, "descricao": obs_avulsa.strip(), "valor": v_av},
                            }
                        else:
                            inserir_registro_avulso(data_atual, "Despesa", cat_final_av, obs_avulsa.strip(), v_av, USUARIO_ID)
                            st.session_state["form_seq"] += 1
                            st.session_state["msg_sucesso"] = f"Despesa de {formata_real(v_av)} gravada com sucesso!"
                        st.rerun()

        if not despesas_hoje.empty:
            st.markdown("---")
            col_cab_desp, col_btn_ed_desp = st.columns([4, 1.5])
            with col_cab_desp:
                st.markdown(f"**Despesas registradas no dia ({len(despesas_hoje)}):**")
            with col_btn_ed_desp:
                if st.button("✏️ Editar lançamento do dia", key="btn_abrir_modal_desp_dia", use_container_width=True):
                    modal_editar_lancamento_dia(data_atual, lancamentos_hoje)

            for _, row in despesas_hoje.iterrows():
                obs_txt = f" - *{row['descricao']}*" if row["descricao"] else ""
                col_item, col_item_del = st.columns([5.5, 1])
                with col_item:
                    st.markdown(f"🔴 **{row['categoria']}**: **{formata_real(row['valor'])}**{obs_txt}")
                with col_item_del:
                    if st.button("🗑️", key=f"btn_del_desp_{int(row['id'])}", use_container_width=True):
                        st.session_state["confirmar_excluir_id"] = int(row["id"])
                        st.session_state["confirmar_excluir_cat"] = row["categoria"]
                        st.session_state["confirmar_excluir_val"] = formata_real(row["valor"])
                        st.rerun()
        elif not lancamentos_hoje.empty:
            st.markdown("---")
            st.caption("Sem despesas neste dia. Os ganhos do dia podem ser editados pelo botão abaixo — a edição é a mesma para ganhos e custos.")
            if st.button("✏️ Editar lançamento do dia", key="btn_abrir_modal_desp_dia", use_container_width=True):
                modal_editar_lancamento_dia(data_atual, lancamentos_hoje)

# --------------------------------------------------------------
# TELA 5: INDICADORES DE PERFORMANCE OPERACIONAL
# --------------------------------------------------------------
elif tela_atual == "indicadores":
    renderizar_topo_tela("📊 Indicadores de Performance Operacional")

    opcoes_periodo = ["Hoje", "Ontem", "Últimos 7 dias", "Últimos 30 dias", "Semanal", "Mensal", "Anual", "Tudo", "Personalizado"]
    if hasattr(st, "pills"):
        periodo_selecionado = st.pills("Período:", opcoes_periodo, default="Hoje")
        if not periodo_selecionado:
            periodo_selecionado = "Hoje"
    else:
        periodo_selecionado = st.radio("Período:", opcoes_periodo, horizontal=True)

    hoje = obter_data_hoje()
    if periodo_selecionado == "Hoje":
        d_inicio = hoje
        d_fim = hoje
    elif periodo_selecionado == "Ontem":
        d_inicio = hoje - timedelta(days=1)
        d_fim = hoje - timedelta(days=1)
    elif periodo_selecionado == "Últimos 7 dias":
        d_inicio = hoje - timedelta(days=6)
        d_fim = hoje
    elif periodo_selecionado == "Últimos 30 dias":
        d_inicio = hoje - timedelta(days=29)
        d_fim = hoje
    elif periodo_selecionado == "Semanal":
        d_inicio = hoje - timedelta(days=hoje.weekday())
        d_fim = d_inicio + timedelta(days=6)
    elif periodo_selecionado == "Mensal":
        d_inicio = date(hoje.year, hoje.month, 1)
        proximo_mes = date(hoje.year + 1, 1, 1) if hoje.month == 12 else date(hoje.year, hoje.month + 1, 1)
        d_fim = proximo_mes - timedelta(days=1)
    elif periodo_selecionado == "Anual":
        d_inicio = date(hoje.year, 1, 1)
        d_fim = date(hoje.year, 12, 31)
    elif periodo_selecionado == "Tudo":
        min_total, max_total = obter_intervalo_dados(USUARIO_ID)
        d_inicio = min_total if min_total else hoje
        d_fim = max_total if max_total else hoje
    else:
        min_total, max_total = obter_intervalo_dados(USUARIO_ID)
        min_base = min_total if min_total else hoje
        max_base = max_total if max_total else hoje
        # Calendário do período personalizado também para em hoje (item C8).
        intervalo = st.date_input("Datas:", value=(min_base, max_base), max_value=max(hoje, max_base))
        if isinstance(intervalo, (list, tuple)) and len(intervalo) == 2:
            d_inicio, d_fim = intervalo
        else:
            d_inicio, d_fim = min_base, max_base

    if d_inicio > d_fim:
        # Datas invertidas no período personalizado (item C8): avisa e corrige
        # a ordem, em vez de só mostrar "nenhum lançamento" sem explicação.
        st.warning("⚠️ A data inicial está depois da data final — a ordem foi ajustada para mostrar o período.")
        d_inicio, d_fim = d_fim, d_inicio

    # Busca no banco só o período escolhido (antes carregava todo o histórico
    # e filtrava em memória). Sem lançamentos, as funções devolvem tabelas
    # vazias já no formato certo.
    df_f = carregar_dados(USUARIO_ID, d_inicio, d_fim)
    df_km_f = carregar_turnos_km(USUARIO_ID, d_inicio, d_fim)

    # Filtro de categorias (auditoria 2, item C6): o filtro aparece ANTES dos
    # cartões e vale para TUDO desta tela — cartões, gráfico, tabela, CSV, PDF
    # e Dossiê usam a mesma base filtrada (df_tab). Antes ele só valia para
    # tabela/CSV/PDF, e os cartões e o Dossiê mostravam o período sem filtro:
    # dois documentos do mesmo período que não batiam entre si, sem aviso.
    cats_ativas = None
    if not df_f.empty:
        outras_rec = df_f[(df_f["tipo"] == "Receita") & (~df_f["categoria"].isin(OPCOES_RECEITA_FIXAS))]["categoria"].unique().tolist()
        outras_desp = df_f[(df_f["tipo"] == "Despesa") & (~df_f["categoria"].isin(OPCOES_DESPESA_FIXAS))]["categoria"].unique().tolist()
        opcoes_filtro = [c for c in OPCOES_RECEITA_FIXAS if c in df_f["categoria"].values]
        if outras_rec:
            opcoes_filtro.append("Outras receitas")
        opcoes_filtro += [c for c in OPCOES_DESPESA_FIXAS if c in df_f["categoria"].values]
        if outras_desp:
            opcoes_filtro.append("Outras despesas")

        cats_selecionadas = st.multiselect("Filtrar por Categoria (vale para toda a tela):", options=opcoes_filtro, default=opcoes_filtro)
        cats_ativas = []
        for s in cats_selecionadas:
            if s == "Outras receitas":
                cats_ativas.extend(outras_rec)
            elif s == "Outras despesas":
                cats_ativas.extend(outras_desp)
            else:
                cats_ativas.append(s)
        df_tab = df_f[df_f["categoria"].isin(set(cats_ativas))].copy()
    else:
        df_tab = df_f.copy()

    tot_rec = df_tab[df_tab["tipo"] == "Receita"]["valor"].sum() if not df_tab.empty else 0.0
    tot_desp = df_tab[df_tab["tipo"] == "Despesa"]["valor"].sum() if not df_tab.empty else 0.0
    lucro = tot_rec - tot_desp
    margem = (lucro / tot_rec * 100) if tot_rec > 0 else 0.0
    tot_km = int(round(df_km_f["km_rodado"].dropna().sum())) if not df_km_f.empty else 0
    rec_km = (tot_rec / tot_km) if tot_km > 0 else 0.0
    custo_km = (tot_desp / tot_km) if tot_km > 0 else 0.0
    lucro_km = (lucro / tot_km) if tot_km > 0 else 0.0

    # Comparativo com o período anterior (auditoria 2, item N1): mesmo número
    # de dias, terminando no dia anterior ao início do período atual. Usa só
    # os dados que já existem, buscados com as mesmas funções de sempre.
    qtd_dias_periodo = (d_fim - d_inicio).days + 1
    d_fim_ant = d_inicio - timedelta(days=1)
    d_inicio_ant = d_fim_ant - timedelta(days=qtd_dias_periodo - 1)
    df_f_ant = carregar_dados(USUARIO_ID, d_inicio_ant, d_fim_ant)
    if cats_ativas is not None and not df_f_ant.empty:
        # O comparativo usa o mesmo filtro de categorias do período atual (C6).
        df_f_ant = df_f_ant[df_f_ant["categoria"].isin(set(cats_ativas))]
    df_km_f_ant = carregar_turnos_km(USUARIO_ID, d_inicio_ant, d_fim_ant)
    tot_rec_ant = df_f_ant[df_f_ant["tipo"] == "Receita"]["valor"].sum() if not df_f_ant.empty else 0.0
    tot_desp_ant = df_f_ant[df_f_ant["tipo"] == "Despesa"]["valor"].sum() if not df_f_ant.empty else 0.0
    lucro_ant = tot_rec_ant - tot_desp_ant
    tot_km_ant = int(round(df_km_f_ant["km_rodado"].dropna().sum())) if not df_km_f_ant.empty else 0
    rec_km_ant = (tot_rec_ant / tot_km_ant) if tot_km_ant > 0 else 0.0
    custo_km_ant = (tot_desp_ant / tot_km_ant) if tot_km_ant > 0 else 0.0
    lucro_km_ant = (lucro_ant / tot_km_ant) if tot_km_ant > 0 else 0.0

    def _delta_pct(atual, anterior):
        # Variação % contra o período anterior; sem base de comparação
        # (anterior zerado), devolve None e o cartão fica sem a seta.
        if anterior:
            return f"{(atual - anterior) / abs(anterior) * 100:+.0f}%"
        return None

    k1, k2, k3 = st.columns(3)
    k1.metric("Faturamento Bruto", formata_real(tot_rec), delta=_delta_pct(tot_rec, tot_rec_ant))
    k2.metric("Despesas Totais", formata_real(tot_desp), delta=_delta_pct(tot_desp, tot_desp_ant), delta_color="inverse")
    k3.metric("Lucro Líquido", formata_real(lucro), delta=_delta_pct(lucro, lucro_ant))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🚗 KM Trabalhados", formata_km(tot_km), delta=_delta_pct(tot_km, tot_km_ant))
    # Sem km no período, os cartões por km mostram "—" (auditoria 2, item
    # C13): R$ 0,00 se leria como resultado, quando é falta de dado.
    m2.metric("💰 R$/KM Faturado", formata_real(rec_km) if tot_km > 0 else "—", delta=_delta_pct(rec_km, rec_km_ant) if tot_km > 0 and tot_km_ant > 0 else None)
    m3.metric("⛽ Custo/KM", formata_real(custo_km) if tot_km > 0 else "—", delta=_delta_pct(custo_km, custo_km_ant) if tot_km > 0 and tot_km_ant > 0 else None, delta_color="inverse")
    m4.metric("📈 Lucro Líquido/KM", formata_real(lucro_km) if tot_km > 0 else "—", delta=_delta_pct(lucro_km, lucro_km_ant) if tot_km > 0 and tot_km_ant > 0 else None)

    st.caption(
        f"Setas: variação contra o período anterior ({d_inicio_ant.strftime('%d/%m/%Y')} a {d_fim_ant.strftime('%d/%m/%Y')}). "
        f"Margem do período atual: {margem:.1f}%."
    )

    if tot_km == 0 and not df_tab.empty:
        st.warning("⚠️ Sem km registrado neste período: os valores por km (R$/KM, Custo/KM e Lucro/KM) não podem ser calculados.")

    # Combustível por km e peso de cada custo (auditoria 2, item N5): o
    # combustível separado do custo total, e cada despesa como % da receita.
    if tot_km > 0:
        comb_total = float(df_tab[df_tab["categoria"] == "Combustível"]["valor"].sum()) if not df_tab.empty else 0.0
        st.metric("⛽ Combustível/KM", formata_real(comb_total / tot_km))
    if tot_rec > 0 and not df_tab.empty:
        pesos_custos = df_tab[df_tab["tipo"] == "Despesa"].groupby("categoria")["valor"].sum().sort_values(ascending=False)
        if not pesos_custos.empty:
            st.caption("**Peso de cada custo sobre a receita do período:**")
            st.markdown(" · ".join(f"**{cat}**: {float(val) / tot_rec * 100:.1f}%" for cat, val in pesos_custos.items()))

    # Ganho por hora no período (item N9): só com turno que tenha hora
    # inicial e final lançadas; sem hora, a métrica não aparece.
    horas_periodo = calcular_horas_turnos(df_km_f)
    if horas_periodo > 0:
        h1, h2 = st.columns(2)
        h1.metric("🕒 Horas trabalhadas", f"{horas_periodo:.1f}".replace(".", ",") + " h")
        h2.metric("💵 Lucro por hora", formata_real(lucro / horas_periodo))

    # Meta mensal de lucro com barra de progresso (auditoria 2, item N8).
    meta_lucro = obter_meta_lucro_mensal(USUARIO_ID)
    with st.expander("🎯 Minha meta mensal de lucro"):
        with st.form("form_meta_lucro"):
            txt_meta = st.text_input("Meta de lucro no mês (R$):", value=f"{meta_lucro:.2f}".replace(".", ",") if meta_lucro > 0 else "", placeholder="Ex: 6000,00")
            if st.form_submit_button("💾 Salvar meta", use_container_width=True):
                v_meta = converter_valor(txt_meta)
                if v_meta < 0:
                    st.error("Informe um valor válido para a meta.")
                elif salvar_meta_lucro_mensal(USUARIO_ID, v_meta):
                    st.session_state["msg_sucesso"] = "Meta salva!" if v_meta > 0 else "Meta removida."
                    st.rerun()
                else:
                    st.error("Não foi possível salvar a meta agora.")
    if meta_lucro > 0:
        prim_dia_mes = date(hoje.year, hoje.month, 1)
        prox_mes = date(hoje.year + 1, 1, 1) if hoje.month == 12 else date(hoje.year, hoje.month + 1, 1)
        df_mes_meta = carregar_dados(USUARIO_ID, prim_dia_mes, prox_mes - timedelta(days=1))
        if cats_ativas is not None and not df_mes_meta.empty:
            df_mes_meta = df_mes_meta[df_mes_meta["categoria"].isin(set(cats_ativas))]
        lucro_mes_meta = 0.0
        if not df_mes_meta.empty:
            lucro_mes_meta = float(df_mes_meta[df_mes_meta["tipo"] == "Receita"]["valor"].sum()) - float(df_mes_meta[df_mes_meta["tipo"] == "Despesa"]["valor"].sum())
        pct_meta = (lucro_mes_meta / meta_lucro * 100) if meta_lucro > 0 else 0.0
        st.markdown(f"🎯 **Meta do mês:** {formata_real(lucro_mes_meta)} de {formata_real(meta_lucro)} ({pct_meta:.0f}%)")
        st.progress(min(max(lucro_mes_meta / meta_lucro, 0.0), 1.0))

    if not df_tab.empty:
        st.markdown("#### 📈 Evolução no período")
        df_ev = df_tab.copy()
        df_ev["dia"] = df_ev["data"].dt.date
        rec_por_dia = df_ev[df_ev["tipo"] == "Receita"].groupby("dia")["valor"].sum()
        desp_por_dia = df_ev[df_ev["tipo"] == "Despesa"].groupby("dia")["valor"].sum()
        df_graf = pd.DataFrame({"Receitas": rec_por_dia, "Despesas": desp_por_dia}).fillna(0.0)
        df_graf.index = pd.to_datetime(df_graf.index)
        if (d_fim - d_inicio).days > 62:
            # Período longo: resume por semana para o gráfico não ficar poluído.
            df_graf = df_graf.resample("W").sum()
        df_graf_long = df_graf.reset_index().melt(id_vars="dia", var_name="Tipo", value_name="Valor (R$)")
        fig_ev = px.bar(
            df_graf_long, x="dia", y="Valor (R$)", color="Tipo", barmode="group",
            color_discrete_map={"Receitas": "#38A169", "Despesas": "#E53E3E"},
            labels={"dia": "Dia"}
        )
        fig_ev.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=300, legend_title_text="")
        st.plotly_chart(fig_ev, use_container_width=True)

    st.markdown("---")
    st.markdown("#### 📋 Lançamentos Detalhados")
    if not df_f.empty:
        # O filtro de categorias foi montado no início da tela (item C6) e
        # df_tab já é a base filtrada — a mesma dos cartões e das exportações.
        if not df_tab.empty:
            df_tab["data_formatada"] = df_tab["data"].dt.strftime("%d/%m/%Y")
            df_tab["valor_formatado"] = df_tab["valor"].apply(lambda v: formata_real(v))
            st.dataframe(
                df_tab[["id", "data_formatada", "tipo", "categoria", "valor_formatado", "descricao"]],
                column_config={
                    "id": st.column_config.NumberColumn("ID", width="small"),
                    "data_formatada": st.column_config.TextColumn("Data", width="small"),
                    "tipo": st.column_config.TextColumn("Tipo", width="small"),
                    "categoria": st.column_config.TextColumn("Categoria", width="medium"),
                    "valor_formatado": st.column_config.TextColumn("Valor", width="small"),
                    "descricao": st.column_config.TextColumn("Observação", width="large")
                },
                use_container_width=True,
                hide_index=True
            )

            # Três botões de exportação integrados
            col_exp1, col_exp2, col_exp3 = st.columns(3)
            with col_exp1:
                csv_data = df_tab[["id", "data", "tipo", "categoria", "valor", "descricao"]].to_csv(index=False).encode('utf-8')
                st.download_button(label="📥 Baixar Dados (CSV)", data=csv_data, file_name="financeiro.csv", mime="text/csv", use_container_width=True)
            with col_exp2:
                # PDF sob demanda (auditoria 2, item C7): o relatório só é
                # montado quando a pessoa clica em gerar — antes, ele era
                # refeito inteiro a cada toque nesta tela. A assinatura
                # (período + conteúdo) evita baixar um PDF de outro recorte.
                sig_pdf = f"{d_inicio}_{d_fim}_{len(df_tab)}_{float(df_tab['valor'].sum()):.2f}"
                if st.button("📄 Gerar Relatório (PDF)", use_container_width=True):
                    st.session_state["pdf_ind_bytes"] = gerar_relatorio_pdf(df_tab, df_km_f, d_inicio, d_fim, NOME_EXIBICAO)
                    st.session_state["pdf_ind_sig"] = sig_pdf
                if st.session_state.get("pdf_ind_bytes") and st.session_state.get("pdf_ind_sig") == sig_pdf:
                    st.download_button(label="📥 Baixar o PDF gerado", data=st.session_state["pdf_ind_bytes"], file_name=f"relatorio_saber_{d_inicio.strftime('%Y%m%d')}_{d_fim.strftime('%Y%m%d')}.pdf", mime="application/pdf", use_container_width=True)
            with col_exp3:
                # Dossiê com o mesmo filtro dos cartões e do PDF (item C6).
                dossie_txt = gerar_dossie_ia(df_tab, df_km_f, d_inicio, d_fim)
                st.download_button(label="🤖 Baixar Dossiê para IA (.md)", data=dossie_txt.encode('utf-8'), file_name="dossie_ia.md", mime="text/markdown", type="primary", use_container_width=True)
    else:
        st.info("Nenhum lançamento no período.")

else:
    ir_para_tela("inicio")

deve_resetar_scroll = st.session_state.pop("reset_scroll", False)
js_scroll_init = """
    sessionStorage.removeItem('scroll_pos_saber');
    parentWin.scrollTo(0, 0);
    setTimeout(() => parentWin.scrollTo(0, 0), 100);
""" if deve_resetar_scroll else """
    function restaurarScroll() {
        const savedPos = sessionStorage.getItem('scroll_pos_saber');
        if (savedPos !== null) {
            parentWin.scrollTo(0, parseInt(savedPos, 10));
        }
    }
    restaurarScroll();
    setTimeout(restaurarScroll, 100);
"""

components.html(f"""
<script>
    const parentDoc = window.parent.document;
    const parentWin = window.parent;

    {js_scroll_init}

    if (!parentWin.__saberScrollBound) {{
        parentWin.__saberScrollBound = true;
        parentWin.addEventListener('scroll', function() {{
            sessionStorage.setItem('scroll_pos_saber', parentWin.scrollY || parentDoc.documentElement.scrollTop);
        }}, {{ passive: true }});
    }}

    function travarTecladoData() {{
        const inputs = parentDoc.querySelectorAll('div[data-testid="stDateInput"] input');
        inputs.forEach(input => {{
            input.setAttribute('inputmode', 'none');
            input.setAttribute('readonly', 'true');
            input.onfocus = function() {{ input.blur(); }};
        }});
    }}
    travarTecladoData();
    const obs = new MutationObserver(travarTecladoData);
    obs.observe(parentDoc.body, {{ childList: true, subtree: true }});
</script>
""", height=0, width=0)
