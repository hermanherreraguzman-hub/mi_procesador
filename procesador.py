import logging
import logging.handlers
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, Union

import pandas as pd
import yaml


# Configuración

def cargar_configuracion(ruta_config: str = "config.yaml") -> Dict[str, Any]:
    """Carga la configuración desde un archivo YAML."""
    with open(ruta_config, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config


CONFIG = cargar_configuracion()

# Constantes a partir de la configuración
INPUT_DIR = Path(CONFIG["directories"]["input"])
OUTPUT_DIR = Path(CONFIG["directories"]["output"])
PROCESSED_DIR = Path(CONFIG["directories"]["processed"])
EXTENSIONES_SOPORTADAS = tuple(CONFIG["supported_extensions"])
PROC_OPTS = CONFIG["processing"]
LOG_CFG = CONFIG["logging"]


# Logging con rotación

def setup_logging():
    """Configura el sistema de logging con rotación de archivos."""
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, LOG_CFG["level"]))

    # Handler para archivo con rotación
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_CFG["file"],
        maxBytes=LOG_CFG["max_bytes"],
        backupCount=LOG_CFG["backup_count"],
        encoding="utf-8"
    )
    file_formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    file_handler.setFormatter(file_formatter)

    # Handler para consola
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(file_formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)


setup_logging()
logger = logging.getLogger(__name__)


# Utilidades

def crear_directorios() -> None:
    """Crea los directorios necesarios si no existen."""
    for d in [INPUT_DIR, OUTPUT_DIR, PROCESSED_DIR]:
        d.mkdir(parents=True, exist_ok=True)
        logger.debug(f"Directorio asegurado: {d}")


def obtener_nombre_salida(archivo_original: Path) -> Path:
    """
    Genera un nombre de archivo de salida basado en el original y la configuración.
    """
    nombre_base = archivo_original.stem
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S") if PROC_OPTS["add_timestamp"] else ""
    sufijo = "_procesado"
    if timestamp:
        nombre_salida = f"{nombre_base}{sufijo}_{timestamp}"
    else:
        nombre_salida = f"{nombre_base}{sufijo}"

    # Extensión según configuración
    ext = PROC_OPTS["output_format"].lower()
    if ext == "csv":
        nombre_salida += ".csv"
    elif ext in ("xlsx", "excel"):
        nombre_salida += ".xlsx"
    elif ext == "json":
        nombre_salida += ".json"
    else:
        nombre_salida += ".csv"   # valor por defecto

    return OUTPUT_DIR / nombre_salida


# Lógica de procesamiento (puede extraerse a una clase o módulo)

def leer_archivo(ruta: Path) -> Optional[pd.DataFrame]:
    """
    Lee un archivo según su extensión y retorna un DataFrame.
    Lanza excepciones específicas para cada tipo de error.
    """
    ext = ruta.suffix.lower()
    try:
        if ext == ".csv":
            return pd.read_csv(ruta)
        elif ext in (".xlsx", ".xls"):
            return pd.read_excel(ruta)
        elif ext == ".json":
            return pd.read_json(ruta)
        elif ext == ".txt":
            # Asume separador pipe, sin cabecera
            return pd.read_csv(ruta, delimiter="|", header=None)
        else:
            raise ValueError(f"Extensión no soportada: {ext}")
    except pd.errors.EmptyDataError:
        logger.error(f"Archivo vacío: {ruta}")
        return None
    except pd.errors.ParserError as e:
        logger.error(f"Error de parseo en {ruta}: {e}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado al leer {ruta}: {e}")
        return None


def procesar_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Aplica las transformaciones configuradas al DataFrame.
    """
    if df is None or df.empty:
        return df

    # Eliminar duplicados si está configurado
    if PROC_OPTS.get("remove_duplicates", False):
        df = df.drop_duplicates()
        logger.debug("Duplicados eliminados")

    # Ordenar por primera columna si está configurado
    if PROC_OPTS.get("sort_by_first_column", False) and len(df.columns) > 0:
        df = df.sort_values(by=df.columns[0])
        logger.debug(f"Ordenado por columna: {df.columns[0]}")

    # Agregar columna con timestamp
    if PROC_OPTS.get("add_timestamp", False):
        col_name = PROC_OPTS.get("timestamp_column_name", "fecha_procesamiento")
        df[col_name] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logger.debug(f"Columna {col_name} añadida")
    return df


def guardar_dataframe(df: pd.DataFrame, ruta_salida: Path) -> None:
    """
    Guarda el DataFrame en el formato y ruta especificados.
    """
    if df is None or df.empty:
        logger.warning(f"No hay datos para guardar en {ruta_salida}")
        return

    try:
        ext = ruta_salida.suffix.lower()
        if ext == ".csv":
            df.to_csv(ruta_salida, index=False)
        elif ext in (".xlsx", ".excel"):
            df.to_excel(ruta_salida, index=False)
        elif ext == ".json":
            df.to_json(ruta_salida, orient="records", indent=2)
        else:
            # fallback a CSV
            df.to_csv(ruta_salida.with_suffix(".csv"), index=False)

        logger.info(f"Archivo guardado: {ruta_salida}")
    except Exception as e:
        logger.error(f"Error al guardar {ruta_salida}: {e}")


def mover_a_procesados(archivo_original: Path) -> None:
    """
    Mueve el archivo original a la carpeta de procesados.
    """
    try:
        destino = PROCESSED_DIR / archivo_original.name
        shutil.move(str(archivo_original), str(destino))
        logger.info(f"Archivo original movido a: {destino}")
    except Exception as e:
        logger.error(f"Error al mover {archivo_original}: {e}")


def procesar_archivo(ruta_archivo: Path) -> None:
    """
    Procesa un único archivo: lectura, transformación, guardado y archivado.
    """
    logger.info(f"Procesando archivo: {ruta_archivo}")
    df = leer_archivo(ruta_archivo)
    if df is None:
        return

    df_procesado = procesar_dataframe(df)
    if df_procesado is None or df_procesado.empty:
        logger.warning(f"DataFrame vacío después del procesamiento: {ruta_archivo}")
        return

    ruta_salida = obtener_nombre_salida(ruta_archivo)
    guardar_dataframe(df_procesado, ruta_salida)
    mover_a_procesados(ruta_archivo)


def procesar_todos_archivos() -> None:
    """
    Itera sobre todos los archivos en INPUT_DIR que tengan extensión soportada.
    """
    archivos = [f for f in INPUT_DIR.iterdir() if f.is_file() and f.suffix.lower() in EXTENSIONES_SOPORTADAS]
    if not archivos:
        logger.info("No se encontraron archivos para procesar.")
        return

    for archivo in archivos:
        procesar_archivo(archivo)

# Punto de entrada

def main():
    """Función principal."""
    crear_directorios()
    procesar_todos_archivos()
    logger.info("Procesamiento completado.")


if __name__ == "__main__":
    main()