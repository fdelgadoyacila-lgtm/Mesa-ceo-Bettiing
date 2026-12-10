import unicodedata
from datetime import datetime


def normalizar(texto):
    """Elimina tildes y convierte el texto a minúsculas."""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = texto.encode("ascii", "ignore").decode()
    return texto.strip().lower()


def a_numero(valor):
    """Convierte una cuota a número."""
    if isinstance(valor, bool):
        return None

    if isinstance(valor, (int, float)):
        return float(valor)

    if isinstance(valor, str):
        try:
            return float(valor.strip().replace(",", "."))
        except ValueError:
            return None

    return None


def a_fecha(texto):
    """Acepta fechas AAAA-MM-DD o AAAA-MM-DD HH:MM."""
    for formato in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(texto).strip(), formato)
        except ValueError:
            pass

    return None
