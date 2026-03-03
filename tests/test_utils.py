"""
tests/test_utils.py - Testes para o sistema de deduplicação e utilitários.
"""

import sys
import os
import json
import tempfile
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


# ==============================================================================
# 🔗 NORMALIZAR LINK ID
# ==============================================================================

class TestNormalizarLinkId:
    def test_remove_query_params(self):
        from utils import normalizar_link_id
        url = "https://amazon.com.br/dp/B08?tag=x&ref=sr"
        assert normalizar_link_id(url) == "https://amazon.com.br/dp/B08"

    def test_remove_fragmento(self):
        from utils import normalizar_link_id
        url = "https://site.com/produto#secao"
        assert normalizar_link_id(url) == "https://site.com/produto"

    def test_remove_barra_final(self):
        from utils import normalizar_link_id
        url = "https://site.com/produto/"
        assert normalizar_link_id(url) == "https://site.com/produto"

    def test_url_limpa_nao_muda(self):
        from utils import normalizar_link_id
        url = "https://site.com/produto/123"
        assert normalizar_link_id(url) == url


# ==============================================================================
# 🚫 SISTEMA DE DEDUPLICAÇÃO
# ==============================================================================

class TestDeduplicacao:
    """
    Testa o sistema de histórico de duplicatas usando arquivos temporários.
    """

    def setup_method(self):
        """Cria um diretório temporário para os testes de arquivo."""
        self.temp_dir = tempfile.mkdtemp()
        self.historico_file = os.path.join(self.temp_dir, "historico_test.json")

        # Inicializa arquivo vazio
        with open(self.historico_file, "w") as f:
            json.dump({}, f)

    def test_link_novo_nao_e_duplicata(self):
        from utils import _carregar_json, _salvar_json

        dados = _carregar_json(self.historico_file)
        link = "https://amazon.com.br/dp/NOVO123"

        assert link not in dados

    def test_link_registrado_e_duplicata(self):
        with open(self.historico_file, "w") as f:
            json.dump({"https://amazon.com.br/dp/ANTIGO": datetime.now().isoformat()}, f)

        from utils import _carregar_json
        dados = _carregar_json(self.historico_file)
        assert "https://amazon.com.br/dp/ANTIGO" in dados

    def test_limpar_duplicatas_expiradas(self):
        from utils import _limpar_duplicatas_expiradas

        agora = datetime.now()
        expirado = (agora - timedelta(hours=30)).isoformat()
        valido = agora.isoformat()

        dados = {
            "link_expirado": expirado,
            "link_valido": valido,
        }

        # Simula TTL de 24h
        with patch("utils.Config") as mock_cfg:
            mock_cfg.DUPLICATA_TTL_HORAS = 24
            result = _limpar_duplicatas_expiradas(dados)

        assert "link_expirado" not in result
        assert "link_valido" in result

    def test_timestamp_invalido_ignorado(self):
        from utils import _limpar_duplicatas_expiradas

        dados = {
            "link_com_ts_invalido": "data_invalida_xyz",
            "link_valido": datetime.now().isoformat(),
        }

        with patch("utils.Config") as mock_cfg:
            mock_cfg.DUPLICATA_TTL_HORAS = 24
            result = _limpar_duplicatas_expiradas(dados)

        # Link com timestamp inválido deve ser removido
        assert "link_com_ts_invalido" not in result


# ==============================================================================
# 📊 HISTÓRICO DE PREÇOS
# ==============================================================================

class TestHistoricoPrecos:
    def test_registrar_preco_primeiro_registro(self):
        from utils import registrar_preco
        from config import Config

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({}, f)
            temp_path = f.name

        with patch("utils.Config") as mock_cfg:
            mock_cfg.PRICE_HISTORY_FILE = temp_path

            preco_anterior = registrar_preco("link_teste", 299.99)

        # Primeiro registro não tem preço anterior
        assert preco_anterior is None

        os.unlink(temp_path)

    def test_registrar_preco_segundo_registro(self):
        from utils import registrar_preco

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            # Já tem um registro anterior
            json.dump({
                "link_teste": {
                    "preco_atual": 350.00,
                    "preco_anterior": None,
                    "ultima_atualizacao": datetime.now().isoformat(),
                }
            }, f)
            temp_path = f.name

        with patch("utils.Config") as mock_cfg:
            mock_cfg.PRICE_HISTORY_FILE = temp_path

            preco_anterior = registrar_preco("link_teste", 299.99)

        assert preco_anterior == 350.00

        os.unlink(temp_path)
