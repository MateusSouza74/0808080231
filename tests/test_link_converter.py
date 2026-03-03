"""
tests/test_link_converter.py - Testes unitários para link_converter.py

Testa a injeção de tags de afiliado por marketplace.
As funções que dependem de Selenium são testadas com mock.
"""

import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


# ==============================================================================
# 🛒 AMAZON CONVERTER
# ==============================================================================

class TestAmazonConverter:
    """Testa a injeção de tag Amazon sem dependências externas."""

    def setup_method(self):
        from link_converter import AmazonConverter
        self.converter = AmazonConverter()

    def test_suporta_amazon_com_br(self):
        assert self.converter.suporta("amazon.com.br")

    def test_suporta_amzn_to(self):
        assert self.converter.suporta("amzn.to")

    def test_nao_suporta_shopee(self):
        assert not self.converter.suporta("shopee.com.br")

    def test_injeta_tag_em_url_sem_tag(self):
        from config import Config
        Config.AMAZON_TAG = "MinhaTag-20"

        url = "https://www.amazon.com.br/dp/B08N5KWB9H"
        resultado = self.converter.converter(url)

        assert "tag=MinhaTag-20" in resultado

    def test_substitui_tag_existente(self):
        from config import Config
        Config.AMAZON_TAG = "MinhaTag-20"

        url = "https://www.amazon.com.br/dp/B08N5KWB9H?tag=outro-20&ref=sr"
        resultado = self.converter.converter(url)

        assert "tag=MinhaTag-20" in resultado
        assert "tag=outro-20" not in resultado

    def test_sem_tag_configurada(self):
        from config import Config
        original = Config.AMAZON_TAG
        Config.AMAZON_TAG = ""

        url = "https://www.amazon.com.br/dp/B08N5KWB9H"
        resultado = self.converter.converter(url)

        # Deve retornar original sem modificação
        assert resultado == url

        Config.AMAZON_TAG = original

    def test_url_com_outros_parametros_preservados(self):
        from config import Config
        Config.AMAZON_TAG = "MinhaTag-20"

        url = "https://www.amazon.com.br/dp/B08?th=1&psc=1"
        resultado = self.converter.converter(url)

        assert "th=1" in resultado
        assert "psc=1" in resultado
        assert "tag=MinhaTag-20" in resultado


# ==============================================================================
# 🛍️ LOMADEE CONVERTER
# ==============================================================================

class TestLomadeeConverter:
    def setup_method(self):
        from link_converter import LomadeeConverter
        self.converter = LomadeeConverter()

    def test_suporta_kabum(self):
        assert self.converter.suporta("kabum.com.br")

    def test_suporta_casasbahia(self):
        assert self.converter.suporta("casasbahia.com.br")

    def test_nao_suporta_amazon(self):
        assert not self.converter.suporta("amazon.com.br")

    def test_gera_link_lomadee(self):
        from config import Config
        Config.LOMADEE_SOURCE_ID = "meu-source-123"

        url = "https://www.kabum.com.br/produto/123456"
        resultado = self.converter.converter(url)

        assert "redirect.lomadee.com" in resultado
        assert "meu-source-123" in resultado
        assert "kabum.com.br" in resultado  # URL encodada deve estar presente

    def test_sem_source_id(self):
        from config import Config
        original = Config.LOMADEE_SOURCE_ID
        Config.LOMADEE_SOURCE_ID = ""

        url = "https://www.kabum.com.br/produto/123456"
        resultado = self.converter.converter(url)

        # Retorna original
        assert resultado == url

        Config.LOMADEE_SOURCE_ID = original


# ==============================================================================
# 🛒 SHOPEE CONVERTER
# ==============================================================================

class TestShopeeConverter:
    def setup_method(self):
        from link_converter import ShopeeConverter
        self.converter = ShopeeConverter()

    def test_suporta_shopee(self):
        assert self.converter.suporta("shopee.com.br")

    def test_injeta_af_sub1(self):
        from config import Config
        Config.SHOPEE_AFFILIATE_ID = "meu-id-shopee"

        url = "https://shopee.com.br/produto-x.123456"
        resultado = self.converter.converter(url)

        assert "af_sub1=meu-id-shopee" in resultado

    def test_nao_suporta_amazon(self):
        assert not self.converter.suporta("amazon.com.br")


# ==============================================================================
# 🔄 MOTOR DE CONVERSÃO (converter_link_afiliado)
# ==============================================================================

class TestConverterLinkAfiliado:
    """Testa o dispatcher principal com mock do desencurtador."""

    @patch("link_converter.desencurtar_link")
    def test_usa_amazon_converter(self, mock_desencurtar):
        from config import Config
        Config.AMAZON_TAG = "MinhaTag-20"

        url = "https://www.amazon.com.br/dp/B08N5KWB9H"
        mock_desencurtar.return_value = url

        from link_converter import converter_link_afiliado
        resultado = converter_link_afiliado(url, "amazon.com.br")

        assert "tag=MinhaTag-20" in resultado

    @patch("link_converter.desencurtar_link")
    def test_link_sem_conversor_retorna_original(self, mock_desencurtar):
        url = "https://www.site-desconhecido.com.br/produto"
        mock_desencurtar.return_value = url

        from link_converter import converter_link_afiliado
        resultado = converter_link_afiliado(url, "site-desconhecido.com.br")

        assert resultado == url

    @patch("link_converter.desencurtar_link")
    def test_desencurta_antes_de_converter(self, mock_desencurtar):
        from config import Config
        Config.AMAZON_TAG = "MinhaTag-20"

        url_curta = "https://amzn.to/3xABC"
        url_real = "https://www.amazon.com.br/dp/B08N5KWB9H"
        mock_desencurtar.return_value = url_real

        from link_converter import converter_link_afiliado
        resultado = converter_link_afiliado(url_curta, "amzn.to")

        mock_desencurtar.assert_called_once_with(url_curta)
        assert "tag=MinhaTag-20" in resultado
