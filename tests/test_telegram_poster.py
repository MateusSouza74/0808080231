"""
tests/test_telegram_poster.py - Testes para o poster do Telegram.

Todos os requests HTTP são mockados — nenhuma chamada real é feita.
"""

import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


class TestTelegramPoster:

    def setup_method(self):
        from config import Config
        Config.BOT_TOKEN = "123456:FAKE_TOKEN"
        Config.CANAL_DESTINO = "-1001234567890"

        from telegram_poster import TelegramPoster
        self.poster = TelegramPoster()

    @patch("telegram_poster.requests.post")
    def test_enviar_texto_sucesso(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"ok": True, "result": {"message_id": 42}}
        mock_post.return_value = mock_resp

        resultado = self.poster.enviar_texto("Mensagem de teste")

        assert resultado is True
        mock_post.assert_called_once()

    @patch("telegram_poster.requests.post")
    def test_enviar_texto_falha_api(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 400
        mock_resp.json.return_value = {"ok": False, "description": "Bad Request"}
        mock_post.return_value = mock_resp

        resultado = self.poster.enviar_texto("Mensagem inválida")

        assert resultado is False

    @patch("telegram_poster.requests.post")
    def test_retry_em_rate_limit(self, mock_post):
        # Primeira chamada retorna rate limit, segunda sucesso
        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.json.return_value = {
            "ok": False,
            "parameters": {"retry_after": 1},
            "description": "Too Many Requests",
        }

        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.json.return_value = {"ok": True, "result": {"message_id": 99}}

        mock_post.side_effect = [resp_429, resp_200]

        resultado = self.poster.enviar_texto("Texto com retry")

        assert resultado is True
        assert mock_post.call_count == 2

    def test_sem_canal_destino(self):
        from config import Config
        Config.CANAL_DESTINO = ""

        from telegram_poster import TelegramPoster
        poster = TelegramPoster()

        resultado = poster.enviar("Texto qualquer")
        assert resultado is False

    @patch("telegram_poster.requests.get")
    def test_testar_conexao_sucesso(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "ok": True,
            "result": {"username": "meu_bot", "id": 123},
        }
        mock_get.return_value = mock_resp

        resultado = self.poster.testar_conexao()
        assert resultado is True

    @patch("telegram_poster.requests.get")
    def test_testar_conexao_falha(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.json.return_value = {"ok": False, "description": "Unauthorized"}
        mock_get.return_value = mock_resp

        resultado = self.poster.testar_conexao()
        assert resultado is False
