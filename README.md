# mednews-latam

Aplicación web que lee una noticia de salud en español, extrae sus afirmaciones médicas y muestra, para cada una,
un ranking de artículos de PubMed.

**La aplicación no dice si una noticia es verdadera o falsa.** Muestra artículos relacionados para que la persona
los lea y saque su conclusión.

> **Estado (24/12/2026).** Ya funciona la búsqueda desde la terminal: recibe afirmaciones en español y devuelve su
> ranking de artículos. Faltan el modelo que extrae las afirmaciones y la página. Lo que falta decidir está en
> [Por definir](#por-definir).

## Qué verá la persona

1. Pega el enlace o el texto de una noticia.
2. Recibe la lista de afirmaciones médicas que contiene.
3. Al elegir una, ve al lado su ranking de artículos: título, revista, año y enlace a PubMed.

Si no hay artículos que traten la afirmación, verá el aviso «Sin evidencia directa en PubMed». Ese aviso no
significa que la afirmación sea falsa.

## Cómo funcionará

```mermaid
flowchart LR
    A[Enlace o texto] --> B[Extraer afirmaciones]
    B --> C[Traducir al inglés]
    C --> D[Reconocer términos médicos]
    D --> E[Buscar en PubMed]
    E --> F[Ordenar artículos]
    F --> G[Ranking por afirmación]
```

| Paso | Qué hace | Con qué |
| --- | --- | --- |
| Extraer | Escribe una o más afirmaciones a partir de la noticia | Modelo ajustado en el repositorio de experimentos |
| Traducir | Completa las siglas y pasa la afirmación al inglés | DeCS y NLLB-200 (600 M) |
| Reconocer términos | Descarta lugares, cifras y expresiones generales, y elige los tres términos más parecidos a la afirmación | scispaCy, MeSH y embeddings |
| Buscar | Une los tres términos con `AND`; si hay pocos artículos, busca otra vez y acepta los que tengan al menos dos | API de PubMed (E-utilities) |
| Ordenar | Compara la afirmación con el título y el resumen de cada artículo | Embeddings y similitud coseno |

Por ejemplo, para «La semaglutida se asocia con un mayor riesgo de neuropatía óptica isquémica en personas con
diabetes tipo 2» se busca `ischemic optic neuropathy AND type 2 diabetes AND semaglutide`.

MeSH solo sirve para descartar. Un término que no está en MeSH se conserva, porque puede ser un nombre de uso común o
un medicamento nuevo. MeSH se descarga al servidor para no gastar solicitudes.

Los modelos se ejecutan en el servidor. El navegador solo envía la noticia y muestra el resultado.

## Usar la búsqueda

Necesita Python 3.11 o 3.12 y unos 6 GB libres.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[modelos,dev]"
.venv/bin/mednews preparar
```

`preparar` se ejecuta una sola vez: descarga MeSH y crea el traductor cuantizado a 8 bits en `datos/`, que no se sube
al repositorio. Después:

```bash
.venv/bin/mednews buscar "La semaglutida se asocia con un mayor riesgo de neuropatía óptica isquémica en personas con diabetes tipo 2."
```

Acepta varias afirmaciones a la vez. Con `--json` entrega los datos completos y con `--articulos 10` muestra más
artículos. Las pruebas no necesitan internet ni modelos:

```bash
.venv/bin/python -m pytest
```

| Variable de entorno | Para qué sirve |
| --- | --- |
| `NCBI_API_KEY` | Clave de NCBI. Sube el límite de 3 a 10 solicitudes por segundo |
| `NCBI_EMAIL` | Correo de contacto que pide NCBI |
| `MEDNEWS_EMBEDDINGS` | Otro modelo de embeddings, para comparar |
| `MEDNEWS_TRADUCTOR` | Otra versión de NLLB-200, para usarla con `preparar` |
| `MEDNEWS_DATOS` | Otra carpeta en lugar de `datos/` |

| Archivo de `src/mednews/` | Qué hace |
| --- | --- |
| `traduccion.py` | Glosario de siglas y nombres regionales, y traducción al inglés |
| `terminos.py` | Reconoce los términos, descarta los que no sirven, elige tres y escribe la consulta |
| `mesh.py` | Descarga los nombres de lugares y organizaciones que se descartan |
| `pubmed.py` | Busca y descarga artículos sin pasar los límites |
| `buscador.py` | Une los pasos, ordena los artículos y decide el aviso |

## Límites de PubMed

| Límite | Valor |
| --- | --- |
| Sin clave | 3 solicitudes por segundo, sumando todo lo que sale de la misma IP |
| Con clave gratuita de NCBI | 10 solicitudes por segundo por clave |
| Si se supera | La API devuelve un error y NCBI puede bloquear la IP |

Todas las visitas salen de la IP del servidor, así que comparten ese límite. Para respetarlo, la aplicación:

- pone las solicitudes en una cola común para todas las visitas y deja un margen: 2 por segundo sin clave, porque al
  ir justo a 3 PubMed rechazó algunas;
- si PubMed rechaza una solicitud o se corta la conexión, espera y lo intenta de nuevo;
- pide en una sola solicitud los resúmenes de todas las afirmaciones de una noticia, en formato MEDLINE, que pesa
  menos que XML;
- guarda por un tiempo las búsquedas repetidas;
- se identifica en cada solicitud con los parámetros `tool` y `email`;
- lee la clave de una variable de entorno y nunca la guarda en el repositorio.

En una prueba sin GPU, una noticia con cuatro afirmaciones tardó unos 15 segundos, y entre 13 y 29 con dos visitas a la
vez. Es una medida en una computadora personal; falta repetirla en el servidor.

La cola y las búsquedas guardadas viven en la memoria del programa. Si el servidor usara varios procesos, cada uno
tendría su propio límite y juntos podrían pasarse: hay que usar uno solo o compartir la cola.

Fuentes: [reglas de uso de E-utilities](https://eutilities.github.io/site/API_Key/usageandkey) y
[claves de API de NCBI](https://ncbiinsights.ncbi.nlm.nih.gov/2017/11/02/new-api-keys-for-the-e-utilities).

## Dos repositorios

| Repositorio | Qué contiene |
| --- | --- |
| [latam-medical-misinformation-classification](https://github.com/RenzoAL7/latam-medical-misinformation-classification) | Preparación de datos, entrenamiento, evaluación y elección del modelo |
| `mednews-latam` (este) | La página, el servidor, la búsqueda en PubMed y el ranking |

El modelo elegido se publicará aparte y esta aplicación lo descargará. Los pesos, los datos de entrenamiento y las
noticias no se suben a este repositorio.

## Por definir

- Modelo de extracción: se elegirá al terminar los experimentos.
- Modelo de embeddings para elegir los términos y ordenar los artículos.
- Tecnología de la interfaz y del servidor.
- Dónde se publicará el modelo.
- Desde cuántos artículos se amplía la búsqueda y qué similitud mínima se exige para mostrarlos.
- Lista de expresiones generales que se descartan, como «people» o «risk». La actual es provisional.
- Qué hacer cuando scispaCy no reconoce un término central. Pasa pocas veces: en «Vitamin D prevents fractures in older
  adults» omite «fractures» y la búsqueda queda demasiado general.
- Glosario de siglas y nombres regionales. El actual es corto y falta completarlo con DeCS.
- Licencia: NLLB-200 solo permite usos no comerciales (CC BY-NC 4.0).
