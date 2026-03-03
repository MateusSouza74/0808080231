"""
parser.py - Extração e análise inteligente de mensagens.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

from logger import get_logger

log = get_logger(__name__)

# ==============================================================================
# 🧠 REGRAS DE EXTRAÇÃO (REGEX AVANÇADO)
# ==============================================================================

URL_PATTERN = re.compile(r"https?://[^\s\)\]\">]+")

# Aceita preços COM cêntimos, com ou sem ponto (Ex: R$ 1.299,99 ou R$ 1299,99)
PRECO_PATTERN = re.compile(r"(?:R\$)?\s?((?:\d{1,3}(?:\.\d{3})*|\d+),\d{2})")

# Aceita preços INTEIROS explícitos com R$ (Ex: R$ 1299 ou R$ 1.299)
PRECO_INTEIRO_PATTERN = re.compile(r"R\$\s*((?:\d{1,3}(?:\.\d{3})*|\d+))(?!\d|,)")

# Aceita preços INTEIROS apoiados por contexto, mesmo sem "R$" (Ex: "Por 1099" ou "Apenas 1500")
PRECO_CONTEXTO_PATTERN = re.compile(r"(?:por|apenas)\s*(?:R\$)?\s*((?:\d{1,3}(?:\.\d{3})*|\d+))(?!\d|,)", re.IGNORECASE)

# Parcelamento agora aceita valores redondos sem vírgula (Ex: "10x de R$ 50")
PARCELAMENTO_PATTERN = re.compile(
    r"(\d{1,2})\s*[xX]\s*(?:de)?\s*R?\$?\s?((?:\d{1,3}(?:\.\d{3})*|\d+)(?:,\d{2})?)(.*?)(?:\n|$)",
    re.IGNORECASE,
)
PARCELAMENTO_ALT_PATTERN = re.compile(
    r"((?:\d{1,3}(?:\.\d{3})*|\d+)(?:,\d{2})?)\s+em\s+até\s+(\d{1,2})\s*[xX]"
    r"(?:\s+(sem\s+juros|s/\s*juros))?",
    re.IGNORECASE,
)

# Cupons agora aceitam letras minúsculas e contornam pontuações como aspas ou colchetes
CUPOM_PATTERN = re.compile(
    r"(?:cupom|cod(?:igo)?|c[oó]digo|use|promo)\s?[:\-]?\s?[\"\[\']?([A-Za-z0-9]{4,20})[\"\]\']?",
    re.IGNORECASE,
)

PALAVRAS_INVALIDAS = {"CUPOM", "CODIGO", "CODE", "USE", "PROMO", "DESCONTO", "EXTRA", "AQUI", "LINK"}

PRECO_ORIGINAL_PATTERN = re.compile(
    r"(?:de|era|antes|original|cheio)[:\s]+R?\$?\s?(\d{1,3}(?:\.\d{3})*,\d{2})",
    re.IGNORECASE,
)

DESCONTO_PCT_PATTERN = re.compile(
    r"(\d{1,3})\s*%\s*(?:off|de\s*desconto|desconto)"
    r"|(?:desconto|economize)\s+(?:de\s+)?(\d{1,3})\s*%",
    re.IGNORECASE,
)


# ==============================================================================
# 📦 DATACLASS DE RESULTADO
# ==============================================================================

@dataclass
class MensagemParsed:
    texto_original: str = ""
    urls_encontradas: list[str] = field(default_factory=list)
    url_principal: str = ""
    dominio: str = ""
    titulo: str = ""
    preco: Optional[float] = None
    preco_original: Optional[float] = None
    desconto_pct: Optional[int] = None
    parcelamento: Optional[str] = None
    cupom: Optional[str] = None
    tem_midia: bool = False

    @property
    def valida(self) -> bool:
        return bool(self.url_principal)


# ==============================================================================
# 🔍 FUNÇÕES DE EXTRAÇÃO
# ==============================================================================

def extrair_urls(texto: str) -> list[str]:
    return URL_PATTERN.findall(texto)

def identificar_dominio(url: str) -> str:
    try:
        sem_protocolo = re.sub(r"^https?://", "", url)
        host = sem_protocolo.split("/")[0].lower()
        return re.sub(r"^www\.", "", host)
    except Exception:
        return ""

def _converter_preco(valor_str: str) -> float:
    try:
        return float(valor_str.replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0

def extrair_preco(texto: str) -> Optional[float]:
    """
    Extração Segura: Mascara as parcelas antes de procurar o preço principal,
    evitando falsos positivos, e engloba preços de contexto (Por X).
    """
    if not texto:
        return None

    # 1. Substitui textos de parcela por um placeholder
    texto_seguro = re.sub(r'(?i)\b\d{1,2}\s*x\s*(?:de\s*)?(?:R\$)?\s*[\d.,]+', ' [PARCELA] ', texto)
    
    # 2. Une preços com vírgula, inteiros com R$ e inteiros contextuais (Por X)
    todos = (
        PRECO_PATTERN.findall(texto_seguro) + 
        PRECO_INTEIRO_PATTERN.findall(texto_seguro) + 
        PRECO_CONTEXTO_PATTERN.findall(texto_seguro)
    )
    
    numeros = [_converter_preco(v) for v in todos if _converter_preco(v) > 2.0] # Filtra lixo < R$2

    if not numeros:
        return None

    numeros.sort()
    max_val = max(numeros)

    # Candidatos: valores acima de 20% do maior valor
    candidatos = [n for n in numeros if n > (max_val * 0.20)]
    if not candidatos:
        candidatos = [max_val]

    return min(candidatos)

def extrair_parcelamento(texto: str) -> Optional[str]:
    match = PARCELAMENTO_PATTERN.search(texto)
    if match:
        parcelas, valor, resto = match.group(1), match.group(2), match.group(3).lower()
        if "sem" in resto or "s/" in resto:
            return f"{parcelas}x de R$ {valor} sem juros"
        return f"{parcelas}x de R$ {valor}"

    alt = PARCELAMENTO_ALT_PATTERN.search(texto)
    if alt:
        valor, parcelas, resto = alt.group(1), alt.group(2), (alt.group(3) or "").lower()
        if "sem" in resto or "s/" in resto:
            return f"{parcelas}x de R$ {valor} sem juros"
        return f"{parcelas}x de R$ {valor}"

    return None

def extrair_cupom(texto: str) -> Optional[str]:
    match = CUPOM_PATTERN.search(texto)
    if not match: return None
    
    # Remove pontuações acidentais que possam ter vindo coladas no cupom e padroniza para maiúsculas
    candidato = match.group(1).strip(" \"'[]{}*").upper()
    
    if candidato in PALAVRAS_INVALIDAS or len(candidato) < 4: return None
    return candidato

def extrair_preco_original(texto: str) -> Optional[float]:
    match = PRECO_ORIGINAL_PATTERN.search(texto)
    if not match: return None
    try:
        return float(match.group(1).replace(".", "").replace(",", "."))
    except (ValueError, AttributeError):
        return None

def extrair_desconto_pct(texto: str) -> Optional[int]:
    match = DESCONTO_PCT_PATTERN.search(texto)
    if not match: return None
    valor = match.group(1) or match.group(2)
    try:
        pct = int(valor)
        return pct if 1 <= pct <= 99 else None
    except (ValueError, TypeError):
        return None

def extrair_titulo(texto: str, url_principal: str = "") -> str:
    linhas = texto.split("\n")
    for linha in linhas:
        linha = linha.strip()
        if (
            len(linha) > 8
            and "http" not in linha
            and "R$" not in linha
            and not PRECO_PATTERN.search(linha)
            and not CUPOM_PATTERN.search(linha)
        ):
            titulo_limpo = re.sub(r"^[\U0001F300-\U0001FFFF\s⚡🔥💥✅❗]+", "", linha).strip()
            if len(titulo_limpo) > 5:
                return titulo_limpo
    return "🔥 Super Oferta Detectada"

def parsear_mensagem(texto: str, tem_midia: bool = False) -> MensagemParsed:
    resultado = MensagemParsed(texto_original=texto, tem_midia=tem_midia)
    if not texto: return resultado

    resultado.urls_encontradas = extrair_urls(texto)
    if not resultado.urls_encontradas: return resultado

    resultado.url_principal = resultado.urls_encontradas[0]
    resultado.dominio = identificar_dominio(resultado.url_principal)
    resultado.preco = extrair_preco(texto)
    resultado.preco_original = extrair_preco_original(texto)
    resultado.desconto_pct = extrair_desconto_pct(texto)
    resultado.parcelamento = extrair_parcelamento(texto)
    resultado.cupom = extrair_cupom(texto)
    resultado.titulo = extrair_titulo(texto, resultado.url_principal)

    return resultado

def formatar_mensagem(parsed: MensagemParsed, link_afiliado: str, variacao_info: Optional[dict] = None) -> str:
    from copy_engine import gerar_mensagem
    preco_anterior = variacao_info.get("preco_anterior") if variacao_info else None
    mensagem, _ = gerar_mensagem(
        titulo=parsed.titulo,
        preco=parsed.preco,
        preco_original=parsed.preco_original,
        desconto_pct=parsed.desconto_pct,
        parcelamento=parsed.parcelamento,
        cupom=parsed.cupom,
        link=link_afiliado,
        preco_anterior_historico=preco_anterior,
    )
    return mensagem