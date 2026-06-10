<p align="center">
  <img src="https://img.icons8.com/fluency/96/audio-wave.png" alt="discsplit logo" width="96"/>
</p>

<h1 align="center">discsplit</h1>

<p align="center">
  <strong>Cortá un disco completo en temas separados — sin pérdida de calidad.</strong>
</p>

<p align="center">
  <a href="#características"><img src="https://img.shields.io/badge/features-✨-blue?style=flat-square" alt="Features"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="License"/></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.8+-yellow?style=flat-square&logo=python&logoColor=white" alt="Python 3.8+"/></a>
  <a href="https://ffmpeg.org/"><img src="https://img.shields.io/badge/ffmpeg-required-orange?style=flat-square&logo=ffmpeg&logoColor=white" alt="FFmpeg"/></a>
</p>

---

## 🎯 ¿Qué hace?

**discsplit** toma un archivo de audio con un disco/álbum completo (vinilo, cassette, CD ripeado en una sola pista) y lo separa automáticamente en temas individuales:

1. 🔍 **Detecta los silencios** entre canciones usando ffmpeg
2. ✂️ **Corta sin re-encodear** (`-c copy`) — cero pérdida de calidad, casi instantáneo
3. 🎵 **Identifica cada tema** (opcional) con AcoustID/Chromaprint y lo renombra/taggea

---

## ✨ Características

- **Lossless**: corta con `stream copy`, sin tocar los datos de audio
- **Multi-formato**: funciona con MP3, FLAC, WAV, OGG, M4A, y cualquier formato que ffmpeg soporte
- **Detección inteligente**: los puntos de corte se calculan en el punto medio de cada silencio, preservando colas de reverb y arranques
- **Anti falsos-positivos**: fusiona segmentos cortos para evitar que pausas dramáticas partan un tema en dos
- **Identificación automática** (opcional): reconoce canciones con AcoustID + MusicBrainz y escribe los tags (artista, título, álbum, número de pista)
- **Ajustable**: umbrales de silencio, duración mínima de tema, y más — todo configurable por CLI

---

## 📋 Requisitos

### Base (solo para cortar)
- **Python 3.8+**
- **ffmpeg** y **ffprobe** en el PATH

```bash
# Windows (con Chocolatey)
choco install ffmpeg

# macOS (con Homebrew)
brew install ffmpeg

# Linux (Debian/Ubuntu)
sudo apt install ffmpeg
```

### Para identificar temas (opcional)
```bash
pip install pyacoustid mutagen
```
- Binario **fpcalc** (Chromaprint): `choco install chromaprint` (Windows) / `brew install chromaprint` (macOS)
- API key gratuita de AcoustID → [acoustid.org/new-application](https://acoustid.org/new-application)

---

## 🚀 Instalación

```bash
git clone https://github.com/juliandeveloper05/discsplit.git
cd discsplit

# (Opcional) instalar dependencias de identificación
pip install -r requirements.txt
```

---

## 📖 Uso

### Uso básico
```bash
python discsplit.py disco.mp3
```

### Con opciones
```bash
# Carpeta de salida personalizada + ajustar detección
python discsplit.py disco.mp3 -o salida --umbral -40 --silencio-min 1.0

# Identificar temas automáticamente
python discsplit.py disco.flac --identificar --clave-api TU_CLAVE_API

# Especificar álbum para los tags
python discsplit.py disco.flac --identificar --album "Clics Modernos"
```

### Opciones disponibles

| Opción | Default | Descripción |
|--------|---------|-------------|
| `entrada` | — | Archivo de audio del disco completo |
| `-o`, `--salida` | `<nombre>_temas` | Carpeta de salida |
| `--umbral` | `-35` dB | Umbral de silencio. Más negativo = más exigente |
| `--silencio-min` | `1.5` s | Duración mínima de silencio entre temas |
| `--tema-min` | `60` s | Duración mínima de un tema (fusiona segmentos cortos) |
| `--identificar` | off | Activar identificación con AcoustID |
| `--clave-api` | env `ACOUSTID_API_KEY` | API key de AcoustID |
| `--album` | nombre del archivo | Nombre del álbum para los tags |

---

## 🔧 Tips de ajuste

| Problema | Solución |
|----------|----------|
| Corta de más (parte un tema al medio) | Subí `--silencio-min` (ej. `2.0`) o bajá `--umbral` (ej. `-45`) |
| No detecta cortes (vinilo/cassette ruidoso) | Subí `--umbral` (ej. `-30`) o bajá `--silencio-min` (ej. `1.0`) |
| Temas muy cortos (intros, interludes) | Subí `--tema-min` (ej. `90`) |

---

## 📂 Ejemplo de salida

```
Disco: album_completo.flac  (45:32)
Detectando silencios (umbral -35 dB, mínimo 1.5s)...
  → 6 silencios encontrados
  → 7 temas detectados

[01/07] 0:00 → 6:12  (6:12)
[02/07] 6:12 → 12:45  (6:33)
[03/07] 12:45 → 18:30  (5:45)
...

Listo. 7 temas en: C:\Music\album_completo_temas
   6:12  01 - Tema.flac
   6:33  02 - Tema.flac
   5:45  03 - Tema.flac
   ...
```

---

## 🤝 Contribuir

¡Las contribuciones son bienvenidas! Sentite libre de abrir un issue o pull request.

---

## 📄 Licencia

Este proyecto está bajo la [Licencia MIT](LICENSE).

---

<p align="center">
  Hecho con 🎶 por <a href="https://github.com/juliandeveloper05">Julian Soto</a>
</p>
