#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
discsplit.py — Corta un disco/álbum completo en temas separados.

Detecta los silencios entre canciones con ffmpeg, corta SIN re-encodear
(cero pérdida de calidad) y, opcionalmente, identifica cada tema con
AcoustID/Chromaprint para renombrarlo y taggearlo (artista, título, álbum).

Requisitos base (solo para cortar):
  - Python 3.8+
  - ffmpeg y ffprobe en el PATH

Para identificar temas (opcional, --identificar):
  - pip install pyacoustid mutagen
  - Binario fpcalc (Chromaprint):  choco install chromaprint  (Windows)
  - API key gratuita: https://acoustid.org/new-application
    (pasala con --clave-api o en la variable de entorno ACOUSTID_API_KEY)

Ejemplos:
  python discsplit.py disco.mp3
  python discsplit.py disco.mp3 -o salida --umbral -40 --silencio-min 1.0
  python discsplit.py disco.flac --identificar --album "Clics Modernos"

Tips de ajuste:
  - Si corta de más (parte un tema al medio): subí --silencio-min (ej. 2.0)
    o bajá --umbral (ej. -45, más exigente para considerar algo silencio).
  - Si no detecta cortes (vinilo/cassette con ruido de fondo): subí
    --umbral (ej. -30) o bajá --silencio-min (ej. 1.0).
  - --tema-min evita falsos cortes: todo segmento más corto que eso se
    fusiona con el siguiente.

Nota didáctica: Python 3 permite tildes y ñ en los nombres de variables,
pero la convención es escribirlos sin acentos (duracion, no duración)
para evitar problemas de codificación y de tipeo.
"""

# ============================================================
# IMPORTS: módulos de la biblioteca estándar de Python
# ============================================================
import argparse      # lee y valida los argumentos de la línea de comandos
import json          # interpreta texto en formato JSON (la salida de ffprobe)
import os            # acceso al sistema: acá lo usamos para variables de entorno
import re            # expresiones regulares: buscar patrones dentro de un texto
import subprocess    # ejecutar programas externos (ffmpeg, ffprobe) desde Python
import sys           # interactuar con el intérprete: salir con error, por ej.
import time          # pausas (lo usamos para respetar el rate limit de la API)
from pathlib import Path  # rutas de archivo "inteligentes" y multiplataforma


# ============================================================
# FUNCIONES DE APOYO (utilidades chicas y reutilizables)
# ============================================================

def ejecutar(comando):
    """Corre un programa externo y devuelve (codigo, salida, errores).

    subprocess.run() lanza el proceso y ESPERA a que termine.
      - capture_output=True → guarda lo que el programa imprime,
        en vez de mostrarlo en pantalla.
      - text=True → devuelve strings normales en vez de bytes.
    El código de retorno es 0 si todo salió bien (convención universal
    de los sistemas operativos: 0 = éxito, cualquier otro número = error).
    """
    proceso = subprocess.run(comando, capture_output=True, text=True)
    return proceso.returncode, proceso.stdout, proceso.stderr


def verificar_programa(nombre):
    """Chequea que un programa externo (ffmpeg, ffprobe) esté instalado.

    shutil.which() busca el ejecutable en el PATH del sistema, igual que
    hace la terminal cuando escribís un comando. Si no lo encuentra,
    devuelve None y cortamos la ejecución con un mensaje claro.
    """
    from shutil import which
    if which(nombre) is None:
        sys.exit(f"ERROR: no encuentro '{nombre}' en el PATH. "
                 "Instalalo primero (ver instrucciones al inicio del archivo).")


def obtener_duracion(ruta: Path) -> float:
    """Devuelve la duración total del archivo en segundos, usando ffprobe.

    ffprobe es el "hermano" de ffmpeg: solo LEE información de archivos
    multimedia, no los modifica. Le pedimos la duración en formato JSON
    porque desde Python es muy fácil de interpretar con json.loads().
    """
    codigo, salida, errores = ejecutar([
        "ffprobe", "-v", "error",              # -v error: solo mostrar errores
        "-show_entries", "format=duration",    # qué dato queremos
        "-of", "json", str(ruta),              # -of json: formato de salida
    ])
    if codigo != 0:
        sys.exit(f"ERROR leyendo el archivo con ffprobe:\n{errores}")
    try:
        # json.loads convierte el texto JSON en diccionarios/listas de Python
        return float(json.loads(salida)["format"]["duration"])
    except (KeyError, ValueError):
        sys.exit("ERROR: no pude determinar la duración del archivo.")


def formatear_tiempo(segundos: float) -> str:
    """Convierte segundos a un texto legible: 754 → '12:34'.

    divmod(a, b) devuelve (a // b, a % b) en un solo paso: el cociente
    y el resto de la división entera. Ej: divmod(754, 60) → (12, 34).
    """
    segundos = int(round(segundos))
    horas, resto = divmod(segundos, 3600)
    minutos, seg = divmod(resto, 60)
    # f-string con formato: {minutos:02d} = entero rellenado a 2 dígitos (5 → "05")
    return f"{horas}:{minutos:02d}:{seg:02d}" if horas else f"{minutos}:{seg:02d}"


def limpiar_nombre(nombre: str) -> str:
    """Saca caracteres que Windows/Linux no permiten en nombres de archivo.

    re.sub(patron, reemplazo, texto) sustituye TODO lo que coincida.
    El patrón [\\/:*?"<>|] es una "clase de caracteres": coincide con
    cualquiera de esos símbolos prohibidos. El segundo sub() colapsa
    espacios repetidos en uno solo.
    """
    nombre = re.sub(r'[\\/:*?"<>|]', "_", nombre)
    nombre = re.sub(r"\s+", " ", nombre).strip()  # \s+ = uno o más espacios
    return nombre or "Sin titulo"   # si quedó vacío, devolvemos algo usable


# ============================================================
# PASO 1: DETECTAR LOS SILENCIOS ENTRE TEMAS
# ============================================================

def detectar_silencios(ruta: Path, umbral_db: float, silencio_minimo: float):
    """Devuelve una lista de tuplas (inicio, fin) con cada silencio detectado.

    Usamos el filtro 'silencedetect' de ffmpeg:
      - noise=-35dB → todo lo que suene MÁS BAJO que eso cuenta como silencio
      - d=1.5       → solo lo reporta si dura al menos 1.5 segundos

    El truco de '-f null -': le dice a ffmpeg que procese el audio pero
    no escriba ningún archivo de salida; solo nos interesa el REPORTE
    que imprime. Ese reporte sale por stderr (el canal de avisos/errores),
    no por stdout — por eso abajo leemos 'errores' y no 'salida'.
    """
    codigo, _, errores = ejecutar([
        "ffmpeg", "-hide_banner", "-i", str(ruta),
        "-af", f"silencedetect=noise={umbral_db}dB:d={silencio_minimo}",
        "-f", "null", "-",
    ])
    if codigo != 0:
        sys.exit(f"ERROR corriendo silencedetect:\n{errores[-1000:]}")

    # re.findall busca TODAS las apariciones del patrón y devuelve una lista.
    # (-?[\d.]+) es un "grupo de captura": un número con decimales, con signo
    # negativo opcional. \d = un dígito, + = una o más veces, \s* = espacios.
    # La línea completa usa "list comprehension": crea una lista de floats
    # a partir de cada texto encontrado, todo en una sola expresión.
    inicios = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", errores)]
    finales = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)", errores)]

    # Emparejamos cada inicio con su final. Caso borde: si el disco TERMINA
    # en silencio, ffmpeg reporta el último silence_start sin su silence_end;
    # guardamos None y lo resolvemos en el paso siguiente.
    silencios = []
    for i, inicio in enumerate(inicios):   # enumerate da (índice, valor)
        fin = finales[i] if i < len(finales) else None
        silencios.append((max(inicio, 0.0), fin))
    return silencios


# ============================================================
# PASO 2: CONVERTIR LOS SILENCIOS EN SEGMENTOS (TEMAS)
# ============================================================

def armar_segmentos(silencios, duracion_total: float, tema_minimo: float):
    """Convierte la lista de silencios en segmentos: un segmento = un tema.

    Idea central: el punto de corte entre dos temas es el PUNTO MEDIO de
    cada silencio. Así no le cortamos la cola de reverb al tema que
    termina, ni el arranque al que empieza.

    Después fusionamos los segmentos demasiado cortos (< tema_minimo) con
    el siguiente: una pausa dramática ADENTRO de una canción genera un
    "falso silencio", y sin esta fusión la partiría en dos.
    """
    # --- 1) Calcular los puntos de corte (el medio de cada silencio) ---
    cortes = []
    for inicio, fin in silencios:
        if fin is None:               # silencio que llega hasta el final
            fin = duracion_total
        medio = (inicio + fin) / 2.0
        # Ignoramos cortes pegados al borde del disco (< 0.5s del inicio/fin)
        if 0.5 < medio < duracion_total - 0.5:
            cortes.append(medio)

    # --- 2) Armar los límites: [0, corte1, corte2, ..., duracion_total] ---
    # Sumar listas en Python las concatena: [0] + [5, 9] + [12] → [0, 5, 9, 12]
    limites = [0.0] + sorted(cortes) + [duracion_total]

    # --- 3) Cerrar un segmento solo cuando ya es suficientemente largo ---
    # Si el segmento todavía es corto, NO lo cerramos: seguimos "estirando"
    # hasta el próximo límite. Eso es, en la práctica, la fusión.
    segmentos = []
    inicio_actual = limites[0]
    for limite in limites[1:]:        # [1:] = "slice": desde el segundo en adelante
        if limite - inicio_actual >= tema_minimo:
            segmentos.append((inicio_actual, limite))
            inicio_actual = limite

    # --- 4) Si quedó una cola corta al final, pegarla al último tema ---
    if inicio_actual < duracion_total - 0.05:
        if segmentos:
            inicio_ultimo, _ = segmentos.pop()  # pop() saca y devuelve el último
            segmentos.append((inicio_ultimo, duracion_total))
        else:
            # No hubo ningún corte: el disco entero queda como un solo segmento
            segmentos.append((0.0, duracion_total))
    return segmentos


# ============================================================
# PASO 3: CORTAR CADA SEGMENTO DEL ARCHIVO ORIGINAL
# ============================================================

def cortar_segmento(origen: Path, inicio: float, fin: float, destino: Path):
    """Extrae un pedazo del archivo original SIN re-encodear.

    Claves del comando ffmpeg:
      -ss / -to  → desde / hasta (en segundos)
      -c copy    → "stream copy": copia los datos de audio TAL CUAL están,
                   sin decodificar ni volver a comprimir. Por eso es casi
                   instantáneo y no pierde ni un bit de calidad.
      -avoid_negative_ts make_zero → corrige los timestamps internos del
                   pedazo cortado para que arranquen en cero.

    f"{inicio:.3f}" formatea el número con 3 decimales (milisegundos).
    """
    codigo, _, errores = ejecutar([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",  # -y: sobreescribir
        "-i", str(origen),
        "-ss", f"{inicio:.3f}", "-to", f"{fin:.3f}",
        "-c", "copy", "-avoid_negative_ts", "make_zero",
        str(destino),
    ])
    if codigo != 0:
        sys.exit(f"ERROR cortando {destino.name}:\n{errores}")


# ============================================================
# PASO 4 (OPCIONAL): IDENTIFICAR Y TAGGEAR CADA TEMA
# ============================================================

def identificar_tema(ruta: Path, clave_api: str):
    """Intenta reconocer qué canción es, usando AcoustID.

    Cómo funciona por dentro:
      1. fpcalc (Chromaprint) analiza el audio y genera un "fingerprint":
         una huella acústica compacta, mismo principio que Shazam.
      2. pyacoustid manda esa huella a la API de AcoustID, que la compara
         contra su base de datos colaborativa (ligada a MusicBrainz).
      3. La API devuelve candidatos ordenados por confianza (0 a 1).

    Devuelve (artista, titulo, confianza) del primer candidato decente,
    o None si no hubo coincidencia.
    """
    # Import "perezoso": el módulo solo se carga si se usa --identificar.
    # Así el script base funciona aunque pyacoustid no esté instalado.
    import acoustid

    try:
        # acoustid.match() es un GENERADOR: entrega resultados de a uno,
        # ordenados de mayor a menor confianza. Por eso con quedarnos con
        # el primero que pase el filtro ya alcanza.
        for confianza, _id, titulo, artista in acoustid.match(clave_api, str(ruta)):
            if titulo and confianza >= 0.5:    # pedimos 50% de confianza mínima
                return (artista or "", titulo, confianza)
    except acoustid.NoBackendError:
        sys.exit("ERROR: falta fpcalc (Chromaprint). En Windows: choco install chromaprint")
    except acoustid.FingerprintGenerationError as e:
        print(f"   ! no pude generar el fingerprint: {e}")
    except acoustid.WebServiceError as e:
        print(f"   ! error consultando AcoustID: {e}")
    return None


def etiquetar_archivo(ruta: Path, artista, titulo, album, numero, total):
    """Escribe los metadatos (tags) DENTRO del archivo de audio.

    mutagen sabe leer/escribir tags de muchos formatos: ID3 en mp3,
    Vorbis comments en flac/ogg, átomos MP4 en m4a, etc.
    Con easy=True nos da una interfaz unificada estilo diccionario:
    audio["artist"] = ... funciona igual en cualquier formato.
    """
    try:
        from mutagen import File as ArchivoMutagen
    except ImportError:
        return False    # sin mutagen no taggeamos, pero no es un error fatal

    audio = ArchivoMutagen(str(ruta), easy=True)
    if audio is None:                 # formato que mutagen no reconoce
        return False
    if audio.tags is None:            # el archivo no tiene bloque de tags aún
        try:
            audio.add_tags()          # lo creamos vacío
        except Exception:
            return False

    if artista:
        audio["artist"] = artista
    if titulo:
        audio["title"] = titulo
    if album:
        audio["album"] = album
    audio["tracknumber"] = f"{numero}/{total}"   # formato estándar: "3/12"
    try:
        audio.save()
        return True
    except Exception:
        return False


# ============================================================
# PROGRAMA PRINCIPAL: une todos los pasos
# ============================================================

def principal():
    # ---------- 1) Definir los argumentos de línea de comandos ----------
    # argparse genera solo la ayuda (--help) y valida los tipos (type=float).
    parser = argparse.ArgumentParser(
        description="Corta un disco completo en temas separados detectando silencios.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Más detalles y ejemplos en el docstring del archivo.",
    )
    parser.add_argument("entrada",
                        help="archivo de audio del disco completo (mp3/flac/m4a/wav/ogg...)")
    parser.add_argument("-o", "--salida", default=None,
                        help="carpeta de salida (default: <nombre>_temas)")
    parser.add_argument("--umbral", type=float, default=-35.0,
                        help="umbral de silencio en dB (default: -35). Más negativo = más exigente")
    parser.add_argument("--silencio-min", type=float, default=1.5,
                        help="duración mínima del silencio entre temas, en segundos (default: 1.5)")
    parser.add_argument("--tema-min", type=float, default=60.0,
                        help="duración mínima de un tema; segmentos más cortos se fusionan (default: 60)")
    parser.add_argument("--identificar", action="store_true",   # flag: presente=True
                        help="identificar cada tema con AcoustID y renombrar/taggear")
    parser.add_argument("--clave-api", default=os.environ.get("ACOUSTID_API_KEY", ""),
                        help="API key de AcoustID (o variable de entorno ACOUSTID_API_KEY)")
    parser.add_argument("--album", default=None,
                        help="nombre del álbum para los tags (default: nombre del archivo)")
    args = parser.parse_args()
    # Nota: argparse convierte los guiones en guiones bajos para acceder:
    # --silencio-min se lee como args.silencio_min

    # ---------- 2) Validaciones previas ----------
    verificar_programa("ffmpeg")
    verificar_programa("ffprobe")

    origen = Path(args.entrada).expanduser()   # expanduser resuelve el "~" de Linux/Mac
    if not origen.is_file():
        sys.exit(f"ERROR: no existe el archivo {origen}")

    if args.identificar:
        if not args.clave_api:
            sys.exit("ERROR: --identificar necesita una API key de AcoustID.\n"
                     "Conseguila gratis en https://acoustid.org/new-application y pasala\n"
                     "con --clave-api o en la variable de entorno ACOUSTID_API_KEY.")
        try:
            import acoustid  # noqa: F401  (solo verificamos que esté instalado)
        except ImportError:
            sys.exit("ERROR: falta pyacoustid. Instalá con: pip install pyacoustid mutagen")

    # ---------- 3) Preparar carpeta de salida y datos generales ----------
    # El operador / de Path arma rutas: carpeta / "archivo.mp3"
    carpeta_salida = Path(args.salida) if args.salida else origen.parent / f"{origen.stem}_temas"
    carpeta_salida.mkdir(parents=True, exist_ok=True)  # crea la carpeta si no existe
    album = args.album or origen.stem    # .stem = nombre del archivo sin extensión

    duracion_total = obtener_duracion(origen)
    print(f"Disco: {origen.name}  ({formatear_tiempo(duracion_total)})")
    print(f"Detectando silencios (umbral {args.umbral} dB, mínimo {args.silencio_min}s)...")

    # ---------- 4) Detectar silencios y armar los segmentos ----------
    silencios = detectar_silencios(origen, args.umbral, args.silencio_min)
    print(f"  → {len(silencios)} silencios encontrados")

    segmentos = armar_segmentos(silencios, duracion_total, args.tema_min)
    cantidad_temas = len(segmentos)
    if cantidad_temas <= 1:
        print("\nNo encontré cortes claros. Probá ajustar --umbral (ej. -30) o "
              "--silencio-min (ej. 1.0).")
        if cantidad_temas == 0:
            sys.exit(1)

    print(f"  → {cantidad_temas} temas detectados\n")

    # ---------- 5) Cortar (e identificar) cada tema ----------
    # zfill rellena con ceros a la izquierda: "1" → "01". Calculamos cuántos
    # dígitos hacen falta según la cantidad de temas (mínimo 2).
    relleno = max(2, len(str(cantidad_temas)))
    extension = origen.suffix            # .suffix = la extensión, con el punto
    resultados = []

    # enumerate(lista, 1) itera dando (1, item1), (2, item2)... arranca en 1
    for i, (inicio, fin) in enumerate(segmentos, 1):
        numero = str(i).zfill(relleno)
        destino = carpeta_salida / f"{numero} - Tema{extension}"
        print(f"[{numero}/{cantidad_temas}] {formatear_tiempo(inicio)} → "
              f"{formatear_tiempo(fin)}  ({formatear_tiempo(fin - inicio)})")
        cortar_segmento(origen, inicio, fin, destino)

        archivo_final = destino
        etiqueta = f"Tema {i}"
        if args.identificar:
            print("   identificando...", end=" ", flush=True)   # end=" ": sin salto de línea
            coincidencia = identificar_tema(destino, args.clave_api)
            time.sleep(0.4)   # AcoustID permite máx. 3 consultas por segundo

            if coincidencia:
                # "Desempaquetado" de tupla: asigna los 3 valores de una
                artista, titulo, confianza = coincidencia
                etiqueta = f"{artista} - {titulo}" if artista else titulo
                # {confianza:.0%} formatea 0.87 como "87%"
                print(f"✓ {etiqueta}  (confianza {confianza:.0%})")

                nombre_nuevo = limpiar_nombre(f"{numero} - {etiqueta}") + extension
                archivo_final = carpeta_salida / nombre_nuevo
                if archivo_final != destino:
                    if archivo_final.exists():
                        archivo_final.unlink()    # borra si quedó de una corrida anterior
                    destino.rename(archivo_final)
                etiquetar_archivo(archivo_final, artista, titulo, album, i, cantidad_temas)
            else:
                print("✗ sin coincidencia, queda como Tema")
                etiquetar_archivo(destino, "", f"Tema {i}", album, i, cantidad_temas)

        resultados.append((archivo_final.name, fin - inicio))

    # ---------- 6) Resumen final ----------
    print(f"\nListo. {cantidad_temas} temas en: {carpeta_salida.resolve()}")
    for nombre, duracion in resultados:
        # {x:>6} alinea el texto a la derecha en un ancho de 6 caracteres
        print(f"  {formatear_tiempo(duracion):>6}  {nombre}")


# Este "if" es el punto de entrada estándar de un script en Python:
# el bloque solo se ejecuta cuando corrés el archivo directamente
# (python discsplit.py ...), NO cuando otro archivo lo importa como módulo.
if __name__ == "__main__":
    principal()