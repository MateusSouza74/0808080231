"""
telegram_listener.py - Monitoramento de canais (Active Polling & Producer/Consumer)
"""

import asyncio
import os
import time
from typing import Optional

from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    ChatForbiddenError,
    FloodWaitError,
)

from config import Config
from link_converter import converter_link_afiliado
from logger import get_logger
from parser import MensagemParsed, formatar_mensagem, identificar_dominio, parsear_mensagem
from price_monitor import analisar_variacao_preco, consultar_preco_online
from telegram_poster import TelegramPoster

# Importações do novo motor de DB SQLite
from utils import init_db, ja_foi_postado, normalizar_link_id, registrar_postagem

log = get_logger(__name__)

# Configurações de Concorrência (Fallbacks caso não existam no config.py)
WORKER_CONCURRENCY = getattr(Config, 'WORKER_CONCURRENCY', 3)
QUEUE_MAXSIZE = getattr(Config, 'QUEUE_MAXSIZE', 100)

class AffiliateListener:
    def __init__(self) -> None:
        self.client: Optional[TelegramClient] = None
        self.poster = TelegramPoster()
        self._entidades_canal: dict = {}
        
        # Estruturas da Nova Arquitetura Producer/Consumer
        self.queue = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
        self._workers_tasks = []

    # ... [MANTENHA A FUNÇÃO verificar_login_ml() EXATAMENTE COMO ERA ANTES] ...

    # --------------------------------------------------------------------------
    # 🏭 CONSUMER WORKERS (Trabalhadores da Fila)
    # --------------------------------------------------------------------------

    async def _worker(self, worker_id: int) -> None:
        """
        Worker isolado que consome promoções da fila e processa.
        Limita o número de conexões HTTP e navegadores abertos simultaneamente.
        """
        log.info(f"[WORKER-{worker_id}] Iniciado e aguardando tarefas.")
        
        while True:
            try:
                task = await self.queue.get()
                texto, tem_midia, canal_nome, baixar_midia_fn, msg_id = task
                
                inicio_proc = time.time()
                log.info(f"[WORKER-{worker_id}] Processando msg {msg_id} de '{canal_nome}'. Tamanho da Fila: {self.queue.qsize()}")
                
                await self._processar_mensagem(texto, tem_midia, canal_nome, baixar_midia_fn)
                
                tempo_proc = time.time() - inicio_proc
                log.info(f"[WORKER-{worker_id}] Msg {msg_id} concluída em {tempo_proc:.2f}s")
                
            except asyncio.CancelledError:
                log.info(f"[WORKER-{worker_id}] Recebeu sinal de shutdown gracioso.")
                break
            except Exception as e:
                log.error(f"[WORKER-{worker_id}] Falha inesperada que não derrubou o worker: {e}", exc_info=True)
            finally:
                self.queue.task_done()

    # --------------------------------------------------------------------------
    # ⚙️ PIPELINE DE PROCESSAMENTO CORE
    # --------------------------------------------------------------------------

    async def _processar_mensagem(
        self,
        texto: str,
        tem_midia: bool,
        canal_nome: str,
        baixar_midia_fn,
    ) -> None:
        """Executa a extração, checagem no SQLite, Chrome Driver e Postagem."""
        loop = asyncio.get_running_loop()

        try:
            # 1. Parseia a mensagem
            parsed: MensagemParsed = await loop.run_in_executor(
                None, parsear_mensagem, texto, tem_midia
            )

            if not parsed.valida:
                return

            # 2. Deduplicação via SQLite (O(1) - Assíncrono Nativo)
            link_id = normalizar_link_id(parsed.url_principal)
            ja_postado = await ja_foi_postado(link_id)
            if ja_postado:
                log.debug(f"[PIPELINE] Ignorando duplicata mapeada no SQLite: {link_id}")
                return

            # 3. Conversão Selenium (Limitada pela concorrência dos Workers)
            link_afiliado = await loop.run_in_executor(
                None, converter_link_afiliado, parsed.url_principal, parsed.dominio
            )

            # 4. Scraper de Preços
            preco_online: Optional[float] = None
            variacao_info: Optional[dict] = None
            dominio_efetivo = identificar_dominio(link_afiliado) or parsed.dominio

            if dominio_efetivo:
                preco_online = await loop.run_in_executor(
                    None, consultar_preco_online, link_afiliado, dominio_efetivo
                )
                if preco_online:
                    if not parsed.preco:
                        parsed.preco = preco_online
                    variacao_info = await analisar_variacao_preco(link_id, preco_online)

            # 5. Formatação da MSG
            msg_formatada = await loop.run_in_executor(
                None, formatar_mensagem, parsed, link_afiliado, variacao_info
            )

            # 6. Mídia
            caminho_midia: Optional[str] = None
            if tem_midia:
                try:
                    # Envolve com timeout para evitar que o download trave o worker eternamente
                    caminho_midia = await asyncio.wait_for(baixar_midia_fn(), timeout=30.0)
                except Exception as e:
                    log.warning(f"[PIPELINE] Timeout/Falha mídia: {e}")

            # 7. Postagem
            sucesso = await loop.run_in_executor(
                None, self.poster.enviar, msg_formatada, caminho_midia
            )

            # 8. Registro SQlite
            if sucesso:
                # Agora armazenamos com o preço capturado!
                await registrar_postagem(link_id, parsed.preco if parsed.preco else 0.0)
                log.info(f"[PIPELINE] Sucesso! Banco atualizado. Domínio: {parsed.dominio}")

        finally:
            # 9. Limpeza de lixo temporário sem falhar
            if 'caminho_midia' in locals() and caminho_midia and os.path.exists(caminho_midia):
                def _remover():
                    try: os.remove(caminho_midia)
                    except OSError: pass
                await loop.run_in_executor(None, _remover)

    # --------------------------------------------------------------------------
    # 📡 PRODUCER (Polling)
    # --------------------------------------------------------------------------

    async def _monitor_ativo_canais(self) -> None:
        """Producer: Apenas detecta novas mensagens e EMPURRA para a Fila."""
        INTERVALO_POLLING = 10
        last_seen_ids = {}

        log.info("[POLLING] Mapeando referências Iniciais...")
        for canal_id, entity in self._entidades_canal.items():
            try:
                msgs = await self.client.get_messages(entity, limit=1)
                last_seen_ids[canal_id] = msgs[0].id if msgs else 0
            except Exception:
                last_seen_ids[canal_id] = 0

        while True:
            await asyncio.sleep(INTERVALO_POLLING)

            for canal_id, entity in list(self._entidades_canal.items()):
                try:
                    min_id = last_seen_ids.get(canal_id, 0)
                    msgs = await self.client.get_messages(entity, min_id=min_id, limit=20)

                    for msg in reversed(msgs):
                        if msg.message:
                            canal_nome = getattr(entity, "title", str(canal_id))
                            tem_midia = bool(msg.media)

                            async def baixar_midia_fn(m=msg):
                                return await self.client.download_media(m, file="temp_midia")

                            # BACKPRESSURE CONTROLADO:
                            if self.queue.full():
                                log.warning(f"[POLLING] Fila cheia ({QUEUE_MAXSIZE}). O Polling aguardará workers liberarem espaço. Nenhuma mensagem será perdida.")
                            
                            # put() é um awaitable que PAUSA O PRODUTOR se a fila estiver cheia
                            await self.queue.put((
                                msg.message, tem_midia, canal_nome, baixar_midia_fn, msg.id
                            ))

                        last_seen_ids[canal_id] = max(last_seen_ids.get(canal_id, 0), msg.id)

                except FloodWaitError as e:
                    await asyncio.sleep(e.seconds)
                except Exception:
                    pass

                await asyncio.sleep(1)

    # --------------------------------------------------------------------------
    # 🚀 INICIALIZAÇÃO & GRACEFUL SHUTDOWN
    # --------------------------------------------------------------------------

    async def iniciar(self) -> None:
        """Inicia tudo e lida com o desligamento limpo."""
        
        # 1. Prepara Banco de Dados antes de qualquer coisa
        await init_db()

        self.client = TelegramClient(Config.SESSION_NAME, Config.API_ID, Config.API_HASH)
        await self.client.start()
        
        log.info("[LISTENER] Sincronizando canais...")
        await self.client.get_dialogs(limit=None)
        
        for canal_id in Config.CANAIS_ORIGEM:
            try:
                entity = await self.client.get_entity(canal_id)
                self._entidades_canal[canal_id] = entity
            except Exception:
                pass

        # 2. Inicializa o pool de Workers Consumers
        log.info(f"[SISTEMA] Iniciando {WORKER_CONCURRENCY} workers para conversão...")
        self._workers_tasks = [
            asyncio.create_task(self._worker(i)) for i in range(WORKER_CONCURRENCY)
        ]

        # 3. Inicia o Polling Producer
        task_polling = asyncio.create_task(self._monitor_ativo_canais())

        try:
            await self.client.run_until_disconnected()
        finally:
            log.info("[SHUTDOWN] Iniciando encerramento seguro (Graceful Shutdown)...")
            task_polling.cancel()
            
            # Espera a fila secar processando as mensagens residuais
            log.info("[SHUTDOWN] Aguardando workers finalizarem a fila atual...")
            await self.queue.join()
            
            # Mata os workers que ficaram ociosos
            for w in self._workers_tasks:
                w.cancel()
            await asyncio.gather(*self._workers_tasks, return_exceptions=True)
            log.info("[SHUTDOWN] Encerrado com sucesso.")

    def run(self) -> None:
        asyncio.run(self.iniciar())