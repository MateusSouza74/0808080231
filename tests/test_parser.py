"""
tests/test_parser.py - Testes unitários para o módulo parser.py

Para rodar:
    cd affiliate-bot
    python -m pytest tests/ -v

Ou para rodar só este arquivo:
    python -m pytest tests/test_parser.py -v
"""

import sys
import os

# Garante que o diretório raiz do projeto está no path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from parser import (
    MensagemParsed,
    extrair_cupom,
    extrair_parcelamento,
    extrair_preco,
    extrair_titulo,
    extrair_urls,
    formatar_mensagem,
    identificar_dominio,
    parsear_mensagem,
)


# ==============================================================================
# 🔍 EXTRAIR URLs
# ==============================================================================

class TestExtrairUrls:
    def test_url_simples(self):
        texto = "Confira: https://www.amazon.com.br/dp/B08N5KWB9H"
        assert "https://www.amazon.com.br/dp/B08N5KWB9H" in extrair_urls(texto)

    def test_url_encurtada(self):
        texto = "Oferta em https://amzn.to/3xABC!"
        # Remove o ! que pode ser capturado
        urls = extrair_urls(texto)
        assert any("amzn.to" in u for u in urls)

    def test_multiplas_urls(self):
        texto = "Link 1: https://amazon.com.br/x Link 2: https://shopee.com.br/y"
        urls = extrair_urls(texto)
        assert len(urls) == 2

    def test_sem_url(self):
        texto = "Mensagem sem nenhum link aqui"
        assert extrair_urls(texto) == []

    def test_texto_vazio(self):
        assert extrair_urls("") == []


# ==============================================================================
# 🌐 IDENTIFICAR DOMÍNIO
# ==============================================================================

class TestIdentificarDominio:
    def test_amazon(self):
        assert "amazon.com.br" in identificar_dominio("https://www.amazon.com.br/dp/X")

    def test_mercadolivre(self):
        assert "mercadolivre.com" in identificar_dominio("https://produto.mercadolivre.com.br/item")

    def test_shopee(self):
        assert "shopee.com.br" in identificar_dominio("https://shopee.com.br/produto")

    def test_remove_www(self):
        dominio = identificar_dominio("https://www.kabum.com.br/produto")
        assert not dominio.startswith("www.")

    def test_url_invalida(self):
        # Não deve explodir
        result = identificar_dominio("nao_eh_uma_url")
        assert isinstance(result, str)


# ==============================================================================
# 💵 EXTRAIR PREÇO
# ==============================================================================

class TestExtrairPreco:
    def test_preco_simples(self):
        texto = "Produto por R$ 299,99"
        assert extrair_preco(texto) == 299.99

    def test_preco_com_mil(self):
        texto = "Notebook R$ 3.499,00"
        assert extrair_preco(texto) == 3499.00

    def test_preco_sem_rs(self):
        texto = "Por apenas 149,90"
        assert extrair_preco(texto) == 149.90

    def test_sem_preco(self):
        texto = "Confira nossa oferta!"
        assert extrair_preco(texto) is None

    def test_ignora_valores_baixos(self):
        # Valores < R$ 10 são ignorados (provavelmente centavos ou frete)
        texto = "Frete R$ 9,99. Produto R$ 599,00"
        preco = extrair_preco(texto)
        assert preco == 599.00

    def test_escolhe_preco_promocional(self):
        # Quando há preço original + preço com desconto, pega o menor plausível
        texto = "De R$ 1.200,00 por R$ 899,99"
        preco = extrair_preco(texto)
        assert preco == 899.99


# ==============================================================================
# 💳 EXTRAIR PARCELAMENTO
# ==============================================================================

class TestExtrairParcelamento:
    def test_sem_juros(self):
        texto = "12x de R$ 99,90 sem juros"
        parc = extrair_parcelamento(texto)
        assert parc is not None
        assert "12x" in parc
        assert "sem juros" in parc

    def test_sem_parcelamento(self):
        texto = "Produto à vista R$ 299,99"
        assert extrair_parcelamento(texto) is None

    def test_com_x_maiusculo(self):
        texto = "10X de R$ 50,00 sem juros"
        parc = extrair_parcelamento(texto)
        assert parc is not None


# ==============================================================================
# 🎟️ EXTRAIR CUPOM
# ==============================================================================

class TestExtrairCupom:
    def test_cupom_simples(self):
        texto = "Use o cupom TECH20 e ganhe desconto"
        assert extrair_cupom(texto) == "TECH20"

    def test_cupom_com_codigo(self):
        texto = "Código: PROMO50OFF"
        assert extrair_cupom(texto) == "PROMO50OFF"

    def test_sem_cupom(self):
        # Palavras comuns em português (minúsculas) não devem ser capturadas
        assert extrair_cupom("Oferta sem código especial") is None
        assert extrair_cupom("Tem cupom disponível") is None
        assert extrair_cupom("Use código correto") is None
        assert extrair_cupom("Promoção incrível hoje") is None

    def test_ignora_palavra_invalida(self):
        # Palavras da blacklist não são cupons válidos mesmo em maiúsculas
        assert extrair_cupom("Use o cupom CUPOM aqui") is None
        assert extrair_cupom("Código: EXTRA disponível") is None

    def test_cupom_alphanumerico(self):
        texto = "Use código APP123 no checkout"
        assert extrair_cupom(texto) == "APP123"


# ==============================================================================
# 📝 EXTRAIR TÍTULO
# ==============================================================================

class TestExtrairTitulo:
    def test_titulo_primeira_linha(self):
        texto = "Fone de Ouvido JBL Tune\nR$ 199,99\nhttps://amzn.to/abc"
        titulo = extrair_titulo(texto)
        assert "JBL" in titulo or "Fone" in titulo

    def test_ignora_linha_com_url(self):
        texto = "https://link.com\nSmart TV 4K Samsung"
        titulo = extrair_titulo(texto)
        assert "Smart TV" in titulo

    def test_ignora_linha_com_preco(self):
        texto = "R$ 599,99\nAir Fryer Mondial"
        titulo = extrair_titulo(texto)
        assert "Air Fryer" in titulo

    def test_fallback_sem_titulo(self):
        texto = "https://link.com R$ 99,99"
        titulo = extrair_titulo(texto)
        assert titulo == "Oferta Imperdível"


# ==============================================================================
# 🧠 PARSEAR MENSAGEM (integração)
# ==============================================================================

class TestParsearMensagem:
    MENSAGEM_AMAZON = (
        "🔥 Fone JBL Tune 510BT - Bluetooth\n"
        "💵 R$ 199,99 (12x de R$ 16,66 sem juros)\n"
        "🎟️ Cupom: TECH20\n"
        "https://www.amazon.com.br/dp/B09XYZ123?tag=outro-20"
    )

    def test_mensagem_valida(self):
        parsed = parsear_mensagem(self.MENSAGEM_AMAZON)
        assert parsed.valida
        assert "amazon.com.br" in parsed.dominio
        assert parsed.preco == 199.99
        assert parsed.cupom == "TECH20"

    def test_mensagem_sem_url(self):
        parsed = parsear_mensagem("Boa tarde! Sem links aqui.")
        assert not parsed.valida

    def test_mensagem_vazia(self):
        parsed = parsear_mensagem("")
        assert not parsed.valida

    def test_identifica_url_principal(self):
        parsed = parsear_mensagem(self.MENSAGEM_AMAZON)
        assert "amazon.com.br" in parsed.url_principal


# ==============================================================================
# ✉️ FORMATAR MENSAGEM
# ==============================================================================

class TestFormatarMensagem:
    def test_formato_com_todos_campos(self):
        parsed = MensagemParsed(
            titulo="Fone JBL",
            preco=199.99,
            parcelamento="12x de R$ 16,66 sem juros",
            cupom="TECH20",
            url_principal="https://amzn.to/abc",
        )
        msg = formatar_mensagem(parsed, "https://amazon.com.br/dp/X?tag=minha-20")

        assert "Fone JBL" in msg
        assert "TECH20" in msg
        assert "GARANTIR AGORA" in msg
        assert "https://amazon.com.br" in msg

    def test_formato_sem_campos_opcionais(self):
        parsed = MensagemParsed(
            titulo="Produto Genérico",
            url_principal="https://shopee.com.br/x",
        )
        msg = formatar_mensagem(parsed, "https://shopee.com.br/x?af=123")
        assert "Produto Genérico" in msg
        assert "GARANTIR AGORA" in msg

    def test_html_valido(self):
        parsed = MensagemParsed(
            titulo="Notebook",
            preco=3499.99,
            url_principal="https://kabum.com.br/produto/x",
        )
        msg = formatar_mensagem(parsed, "https://kabum.com.br/produto/x")
        # Verifica que tags HTML básicas estão presentes
        assert "<b>" in msg
        assert "</b>" in msg
        assert "<a href=" in msg
