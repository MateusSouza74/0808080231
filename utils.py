"""
utils.py - Utilitários e Gerenciamento de Estado (SQLite)
"""

import urllib.parse
from typing import Optional
import aiosqlite
import logging

log = logging.getLogger(__name__)

DB_PATH = "historico_duplicatas.db"

async def init_db() -> None:
    """Inicializa o banco de dados e cria as tabelas se não existirem."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Tabela 1: Controle de Duplicatas Recentes (Anti-Spam)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS duplicates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_hash TEXT UNIQUE,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_price REAL
            )
        ''')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_product_hash ON duplicates(product_hash)')
        
        # Tabela 2: Histórico de Preços Longo Prazo (Para tracking de Queda/Alta)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS prices (
                product_hash TEXT PRIMARY KEY,
                last_price REAL
            )
        ''')
        await db.commit()
    log.info("[DB] SQLite inicializado com sucesso.")

def normalizar_link_id(url: str) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".strip('/')

async def ja_foi_postado(product_hash: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM duplicates WHERE product_hash = ?", (product_hash,)) as cursor:
            row = await cursor.fetchone()
            return bool(row)

async def registrar_postagem(product_hash: str, preco: float = 0.0) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute(
                "INSERT INTO duplicates (product_hash, last_price) VALUES (?, ?)",
                (product_hash, preco)
            )
            await db.commit()
        except aiosqlite.IntegrityError:
            log.warning(f"[DB] Race Condition evitada: {product_hash} já inserido.")

async def registrar_preco(product_hash: str, preco_novo: float) -> Optional[float]:
    """Salva o preço atual na tabela de histórico e retorna o preço antigo, se houver."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Pega o preço antigo
        async with db.execute("SELECT last_price FROM prices WHERE product_hash = ?", (product_hash,)) as cursor:
            row = await cursor.fetchone()
            preco_anterior = row[0] if row else None
            
        # Atualiza ou insere o preço novo
        await db.execute(
            "INSERT INTO prices (product_hash, last_price) VALUES (?, ?) ON CONFLICT(product_hash) DO UPDATE SET last_price = ?",
            (product_hash, preco_novo, preco_novo)
        )
        await db.commit()
        return preco_anterior

async def limpar_duplicatas_expiradas(horas: int = 24) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM duplicates WHERE first_seen <= datetime('now', ?)",
            (f"-{horas} hours",)
        )
        await db.commit()
        await db.execute("VACUUM")