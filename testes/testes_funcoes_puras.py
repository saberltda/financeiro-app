# -*- coding: utf-8 -*-
"""
Testes básicos das funções PURAS do Saber Uber99 — item 77 do MUDANCAS.md
(limpeza do programa, B3 da primeira revisão).

"Funções puras" = as que não tocam banco de dados, tela nem sessão:
elas recebem valores e devolvem valores. São as funções de leitura de
dinheiro, de odômetro e de hora, e as somas em Decimal — justamente as
que já causaram os erros silenciosos mais caros do sistema (o "1.234"
lido como R$ 1,23 e o odômetro com vírgula lido dez vezes maior).

COMO FUNCIONA: em vez de importar o app.py inteiro (que abriria o
Streamlit, pediria os segredos do banco e mostraria a tela de login),
este arquivo lê o CÓDIGO-FONTE do app.py, recorta só as definições das
funções puras e compila esses trechos num espaço separado. Não precisa
de banco, de segredo nem de login para rodar.

COMO RODAR (no ambiente do projeto, com Python e pandas instalados):

    python -m pytest testes/testes_funcoes_puras.py
    # ou, sem pytest:
    python testes/testes_funcoes_puras.py

REGISTRO HONESTO: estes testes foram escritos como texto, junto com o
pacote de melhorias, e NÃO foram executados na etapa em que foram
criados (rodar código estava fora do combinado daquela etapa). A
primeira pessoa que rodar é quem confirma que todos passam; se algum
falhar, o nome do teste diz exatamente qual função e qual caso.
"""

import ast
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd

# ----------------------------------------------------------------------
# Carregamento das funções puras direto do app.py
# ----------------------------------------------------------------------

FUNCOES_PURAS = [
    "converter_valor",
    "converter_km_inteiro",
    "converter_hora",
    "formata_hora",
    "calcular_horas_turnos",
    "somar_dinheiro",
    "diferenca_dinheiro",
]


def _carregar_funcoes_puras():
    caminho_app = Path(__file__).resolve().parent.parent / "app.py"
    fonte = caminho_app.read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    espaco = {
        "pd": pd,
        "datetime": datetime,
        "date": date,
        "timedelta": timedelta,
        "Decimal": Decimal,
    }
    encontradas = set()
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef) and no.name in FUNCOES_PURAS:
            trecho = ast.Module(body=[no], type_ignores=[])
            exec(compile(trecho, str(caminho_app), "exec"), espaco)
            encontradas.add(no.name)
    faltando = [nome for nome in FUNCOES_PURAS if nome not in encontradas]
    if faltando:
        raise AssertionError(f"Funções puras não encontradas no app.py: {faltando}")
    return espaco


_F = _carregar_funcoes_puras()
converter_valor = _F["converter_valor"]
converter_km_inteiro = _F["converter_km_inteiro"]
converter_hora = _F["converter_hora"]
formata_hora = _F["formata_hora"]
calcular_horas_turnos = _F["calcular_horas_turnos"]
somar_dinheiro = _F["somar_dinheiro"]
diferenca_dinheiro = _F["diferenca_dinheiro"]


def _df_turnos(linhas):
    """Monta a tabelinha de turnos que calcular_horas_turnos espera."""
    return pd.DataFrame(linhas, columns=["hora_inicial", "hora_final"])


# ----------------------------------------------------------------------
# converter_valor — leitura de dinheiro digitado
# ----------------------------------------------------------------------

def test_valor_formatos_comuns():
    assert converter_valor("50,00") == 50.0
    assert converter_valor("1234,56") == 1234.56
    assert converter_valor("1234.56") == 1234.56
    assert converter_valor("R$ 75,90") == 75.90


def test_valor_ponto_e_milhar():
    # O caso do item 2 do MUDANCAS.md: "1.234" é milhar, não R$ 1,23.
    assert converter_valor("1.234") == 1234.0
    assert converter_valor("1.234.567") == 1234567.0
    assert converter_valor("1.234,56") == 1234.56
    # Ponto decimal com 1-2 casas continua decimal.
    assert converter_valor("250.50") == 250.50
    assert converter_valor("250.5") == 250.5


def test_valor_vazio_e_invalido():
    assert converter_valor("") == 0.0
    assert converter_valor(None) == 0.0
    assert converter_valor("abc") == -1.0  # -1 é o sinal de "valor inválido"
    assert converter_valor("-50") == 0.0  # negativo vira 0, como sempre foi


# ----------------------------------------------------------------------
# converter_km_inteiro — leitura do odômetro
# ----------------------------------------------------------------------

def test_km_formatos_comuns():
    assert converter_km_inteiro("85420") == 85420
    assert converter_km_inteiro("85.420") == 85420  # ponto = milhar
    assert converter_km_inteiro("85420 km") == 85420


def test_km_virgula_e_decimal_descartada():
    # O caso do item 44 do MUDANCAS.md (A3-01): a vírgula é separador
    # decimal e a parte decimal é descartada — NUNCA dez vezes maior.
    assert converter_km_inteiro("85420,5") == 85420
    assert converter_km_inteiro("85.420,5") == 85420


def test_km_vazio_e_invalido():
    assert converter_km_inteiro("") is None
    assert converter_km_inteiro(None) is None
    assert converter_km_inteiro("abc") is None
    assert converter_km_inteiro("-100") is None


# ----------------------------------------------------------------------
# converter_hora / formata_hora — leitura e exibição da hora do turno
# (converter_hora continua viva na ajudante hora_para_campo, do item 53)
# ----------------------------------------------------------------------

def test_hora_formatos_aceitos():
    assert converter_hora("7:30") == time(7, 30)
    assert converter_hora("07:30") == time(7, 30)
    assert converter_hora("18:45:00") == time(18, 45)


def test_hora_invalida_vira_sem_hora():
    assert converter_hora("") is None
    assert converter_hora(None) is None
    assert converter_hora("18h45") is None
    assert converter_hora("7.30") is None


def test_formata_hora():
    assert formata_hora(time(7, 30)) == "07:30"
    assert formata_hora(None) == ""


# ----------------------------------------------------------------------
# calcular_horas_turnos — soma das horas dos turnos com hora lançada
# ----------------------------------------------------------------------

def test_horas_turno_simples():
    df = _df_turnos([(time(8, 0), time(13, 0))])
    assert calcular_horas_turnos(df) == 5.0


def test_horas_dois_turnos():
    df = _df_turnos([(time(8, 0), time(13, 0)), (time(15, 0), time(20, 0))])
    assert calcular_horas_turnos(df) == 10.0


def test_horas_virada_de_meia_noite():
    df = _df_turnos([(time(22, 0), time(2, 0))])
    assert calcular_horas_turnos(df) == 4.0


def test_horas_turno_sem_hora_nao_entra():
    df = _df_turnos([(time(8, 0), time(13, 0)), (None, None)])
    assert calcular_horas_turnos(df) == 5.0


def test_horas_tabela_vazia():
    assert calcular_horas_turnos(pd.DataFrame()) == 0.0
    assert calcular_horas_turnos(None) == 0.0


# ----------------------------------------------------------------------
# somar_dinheiro / diferenca_dinheiro — Decimal do item 75
# ----------------------------------------------------------------------

def test_somar_dinheiro_sem_erro_de_centavos():
    # Em float puro, 0.1 + 0.2 = 0.30000000000000004. Em Decimal, 0.3.
    assert somar_dinheiro([0.1, 0.2]) == 0.3
    assert somar_dinheiro([10.10, 20.20, 30.30]) == 60.60


def test_somar_dinheiro_aceita_serie_e_vazios():
    assert somar_dinheiro(pd.Series([1.5, 2.5])) == 4.0
    assert somar_dinheiro([]) == 0.0
    assert somar_dinheiro([None, 10.0]) == 10.0


def test_diferenca_dinheiro():
    assert diferenca_dinheiro(0.3, 0.1) == 0.2
    assert diferenca_dinheiro(100.0, 250.5) == -150.5


# ----------------------------------------------------------------------
# Rodar sem pytest: python testes/testes_funcoes_puras.py
# ----------------------------------------------------------------------

if __name__ == "__main__":
    testes = [
        (nome, obj)
        for nome, obj in sorted(globals().items())
        if nome.startswith("test_") and callable(obj)
    ]
    falhas = 0
    for nome, funcao_teste in testes:
        try:
            funcao_teste()
            print(f"OK     {nome}")
        except AssertionError as erro:
            falhas += 1
            print(f"FALHOU {nome}: {erro}")
    print(f"\n{len(testes) - falhas} de {len(testes)} testes passaram.")
    raise SystemExit(1 if falhas else 0)
