"""
utils.py - Utilitários e Gerenciamento de Estado (SQLite Inteligente)
"""

import re
import urllib.parse
from typing import Optional
import aiosqlite
import logging

log = logging.getLogger(__name__)

DB_PATH = "historico_duplicatas.db"

async def init_db() -> None:
    """Inicializa o banco de dados e cria as tabelas se não existirem."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS duplicates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_hash TEXT UNIQUE,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_price REAL
            )
        ''')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_product_hash ON duplicates(product_hash)')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS prices (
                product_hash TEXT PRIMARY KEY,
                last_price REAL
            )
        ''')
        await db.commit()
    log.info("[DB] SQLite Inteligente inicializado com sucesso.")

def _extrair_id_marketplace(url: str) -> Optional[str]:
    """Tenta extrair IDs únicos (ASIN, MLB) da URL para deduplicação absoluta."""
    # Amazon ASIN (10 caracteres alfanuméricos)
    asin_match = re.search(r'/(?:dp|gp/product|exec/obidos/ASIN|o)/([A-Z0-9]{10})', url)
    if asin_match:
        return f"AMZN_{asin_match.group(1)}"
    
    # Mercado Livre MLB
    mlb_match = re.search(r'(MLB-?\d+)', url, re.IGNORECASE)
    if mlb_match:
        return mlb_match.group(1).replace("-", "").upper()
        
    return None

def normalizar_link_id(url: str) -> str:
    """
    [MELHORIA] Deduplicação Inteligente: Tenta pegar o ID real do produto. 
    Se falhar, faz o fallback para o link limpo sem parâmetros.
    """
    if not url:
        return ""
        
    produto_id = _extrair_id_marketplace(url)
    if produto_id:
        return produto_id
        
    parsed = urllib.parse.urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".strip('/')

async def ja_foi_postado(product_hash: str) -> bool:
    """
    [MELHORIA] Cooldown Inteligente: Permite repostar se a última postagem 
    desse produto tiver mais de 48 horas.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        query = """
            SELECT 1 FROM duplicates 
            WHERE product_hash = ? 
            AND first_seen > datetime('now', '-48 hours')
        """
        async with db.execute(query, (product_hash,)) as cursor:
            row = await cursor.fetchone()
            return bool(row)

async def registrar_postagem(product_hash: str, preco: float = 0.0) -> None:
    """
    Insere ou atualiza o registro. Como implementamos o Cooldown de 48h, 
    usamos UPSERT (ON CONFLICT) para renovar a data caso seja um repost válido.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        query = """
            INSERT INTO duplicates (product_hash, last_price, first_seen) 
            VALUES (?, ?, CURRENT_TIMESTAMP) 
            ON CONFLICT(product_hash) 
            DO UPDATE SET last_price = ?, first_seen = CURRENT_TIMESTAMP
        """
        await db.execute(query, (product_hash, preco, preco))
        await db.commit()

async def registrar_preco(product_hash: str, preco_novo: float) -> Optional[float]:
    """Salva o preço atual na tabela de histórico e retorna o preço antigo, se houver."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT last_price FROM prices WHERE product_hash = ?", (product_hash,)) as cursor:
            row = await cursor.fetchone()
            preco_anterior = row[0] if row else None
            
        await db.execute(
            "INSERT INTO prices (product_hash, last_price) VALUES (?, ?) ON CONFLICT(product_hash) DO UPDATE SET last_price = ?",
            (product_hash, preco_novo, preco_novo)
        )
        await db.commit()
        return preco_anterior

async def limpar_duplicatas_expiradas(horas: int = 168) -> None:
    """Limpeza pesada em background (Mantém 7 dias no banco para histórico leve)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM duplicates WHERE first_seen <= datetime('now', ?)",
            (f"-{horas} hours",)
        )
        await db.commit()
        await db.execute("VACUUM")