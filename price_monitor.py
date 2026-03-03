"""
price_monitor.py - Monitoramento e rastreamento de preços.
"""

import re
from typing import Optional
import requests

from logger import get_logger
from utils import registrar_preco

log = get_logger(__name__)

HEADERS_SCRAPING = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

SCRAPING_TIMEOUT = 10
LIMIAR_QUEDA_PERCENTUAL = 5.0

def _scrape_amazon(url: str) -> Optional[float]:
    try:
        resp = requests.get(url, headers=HEADERS_SCRAPING, timeout=SCRAPING_TIMEOUT)
        html = resp.text
        padroes = [
            r'"priceAmount":\s*([\d.]+)',
            r'class="a-price-whole"[^>]*>([0-9.,]+)',
            r'"price":\s*"R\$\s*([\d.,]+)"',
        ]
        for padrao in padroes:
            match = re.search(padrao, html)
            if match:
                valor_str = match.group(1).replace(".", "").replace(",", ".")
                return float(valor_str)
    except Exception as e:
        log.debug(f"[PRICE/AMAZON] Falha no scraping: {e}")
    return None

def _scrape_mercadolivre(url: str) -> Optional[float]:
    try:
        resp = requests.get(url, headers=HEADERS_SCRAPING, timeout=SCRAPING_TIMEOUT)
        html = resp.text
        padroes = [
            r'"price":\s*([\d.]+)',
            r'class="andes-money-amount__fraction"[^>]*>([0-9.]+)',
            r'"amount":\s*([\d.]+)',
        ]
        for padrao in padroes:
            match = re.search(padrao, html)
            if match:
                valor_str = match.group(1).replace(".", "").replace(",", ".")
                return float(valor_str)
    except Exception as e:
        log.debug(f"[PRICE/ML] Falha no scraping: {e}")
    return None

_SCRAPERS = {
    "amazon.com": _scrape_amazon,
    "mercadolivre.com": _scrape_mercadolivre,
    "mercadolibre.com": _scrape_mercadolivre,
}

def consultar_preco_online(url: str, dominio: str) -> Optional[float]:
    for dominio_chave, scraper_fn in _SCRAPERS.items():
        if dominio_chave in dominio:
            preco = scraper_fn(url)
            if preco:
                log.info(f"[PRICE] Preço encontrado: R$ {preco:,.2f} em {dominio}")
            return preco
    return None

# ==============================================================================
# AGORA ASSÍNCRONO! (Pois fala com o SQLite)
# ==============================================================================
async def analisar_variacao_preco(link_id: str, preco_novo: float) -> dict:
    
    preco_anterior = await registrar_preco(link_id, preco_novo)

    resultado = {
        "preco_anterior": preco_anterior,
        "variacao_percentual": None,
        "houve_queda": False,
        "houve_alta": False,
        "texto_variacao": "",
    }

    if preco_anterior is None:
        resultado["texto_variacao"] = "📊 Primeiro registro de preço"
        return resultado

    if preco_anterior == 0:
        return resultado

    variacao = ((preco_novo - preco_anterior) / preco_anterior) * 100
    resultado["variacao_percentual"] = round(variacao, 2)

    if variacao <= -LIMIAR_QUEDA_PERCENTUAL:
        resultado["houve_queda"] = True
        resultado["texto_variacao"] = (
            f"📉 Preço CAIU {abs(variacao):.1f}% "
            f"(era R$ {preco_anterior:,.2f})".replace(",", "X").replace(".", ",").replace("X", ".")
        )
        log.info(f"[PRICE] Queda detectada: {variacao:.1f}% para {link_id[:50]}")

    elif variacao >= LIMIAR_QUEDA_PERCENTUAL:
        resultado["houve_alta"] = True
        resultado["texto_variacao"] = (
            f"📈 Preço SUBIU {variacao:.1f}% "
            f"(era R$ {preco_anterior:,.2f})".replace(",", "X").replace(".", ",").replace("X", ".")
        )
        log.info(f"[PRICE] Alta detectada: +{variacao:.1f}% para {link_id[:50]}")
    else:
        resultado["texto_variacao"] = f"↔️ Preço estável ({variacao:+.1f}%)"

    return resultado