# mednews-latam

Aplicación web que lee una noticia de salud en español, extrae sus afirmaciones médicas y muestra, para cada una,
un ranking de artículos de PubMed.

**La aplicación no dice si una noticia es verdadera o falsa.** Muestra artículos relacionados para que la persona
los lea y saque su conclusión.

> **Estado (24/12/2026): en diseño.** Este repositorio todavía no tiene código. Lo que sigue es el plan, y lo que
> falta decidir está en [Por definir](#por-definir).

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
| Reconocer términos | Se queda con la causa o el tratamiento, la enfermedad y la población | scispaCy y MeSH |
| Buscar | Une los términos con `AND`; si hay pocos artículos, quita la población y busca otra vez | API de PubMed (E-utilities) |
| Ordenar | Compara la afirmación con el título y el resumen de cada artículo | Embeddings y similitud coseno |

Los modelos se ejecutan en el servidor. El navegador solo envía la noticia y muestra el resultado.

## Límites de PubMed

| Límite | Valor |
| --- | --- |
| Sin clave | 3 solicitudes por segundo, sumando todo lo que sale de la misma IP |
| Con clave gratuita de NCBI | 10 solicitudes por segundo por clave |
| Si se supera | La API devuelve un error y NCBI puede bloquear la IP |

Todas las visitas salen de la IP del servidor, así que comparten ese límite. Para respetarlo, la aplicación deberá:

- poner las solicitudes en una cola común para todas las visitas;
- pedir en una sola solicitud los resúmenes de todas las afirmaciones de una noticia, en formato MEDLINE, que pesa
  menos que XML;
- guardar por un tiempo las búsquedas repetidas;
- identificarse en cada solicitud con los parámetros `tool` y `email`;
- leer la clave de una variable de entorno y nunca guardarla en el repositorio.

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
- Modelo de embeddings para el ranking.
- Tecnología de la interfaz y del servidor.
- Dónde se publicará el modelo.
- Desde cuántos artículos se amplía la búsqueda y qué similitud mínima se exige para mostrarlos.
- Cómo elegir los dos o tres términos centrales entre los que reconoce scispaCy, incluidos los que no están en MeSH,
  como los medicamentos nuevos.
