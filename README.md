# Entre Hilos · API de control de stock

API REST en Python para llevar el inventario de **Entre Hilos**, un emprendimiento de textiles para el hogar (manteles, servilletas, paneras, tote bags, delantales) que vende por Instagram.

## 🔗 Cómo acceder a la API

**URL base:** **<https://entre-hilos-api.joaquin-riesco2001.workers.dev>**

- **Publicada en:** Cloudflare Workers (Python) con base de datos Cloudflare D1.
- **Acceso:** pública, sin contraseña ni inicio de sesión. Basta con pegar la URL en la barra de direcciones de cualquier navegador (Chrome, Edge, Firefox o Safari) y la API responde con JSON.

URL listas para pegar en el navegador:

| Qué muestra | URL |
|---|---|
| Presentación de la API y lista de rutas | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/> |
| Listado de productos | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/productos> |
| Un producto | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/productos/1> |
| Filtro por categoría | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/productos?categoria=mantel> |
| Filtro por estado del stock | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/productos?estado=bajo> |
| Alertas de reposición | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/alertas> |
| Resumen del inventario | <https://entre-hilos-api.joaquin-riesco2001.workers.dev/resumen> |

Los métodos `POST`, `PUT`, `PATCH` y `DELETE` se prueban con los [ejemplos de uso](#ejemplos-de-uso) más abajo.

---

## Integrantes

| Nombre completo | Sección |
|---|---|
| Joaquín Riesco Hidalgo | INGEB001 · NRC 27084|
| Leonor González Guerrero | INGEB001 · NRC 27084|
| Josué Ruiz Riquelme | INGEB001 · NRC 27084|

> El grupo tiene tres integrantes por autorización excepcional del profesor Guillermo Fuentes.

---

## El problema

### 1. ¿Cuál es el problema?
Entre Hilos vende por mensajes directos de Instagram, y el stock se lleva de memoria y en notas del celular. Cuando un cliente pregunta por un producto, se le confirma sin poder revisar cuántas unidades quedan. A veces el producto ya estaba agotado, y hay que retroceder: avisarle al cliente, ofrecerle otra cosa o devolverle el dinero. Esto pasa un par de veces al mes, sobre todo después de publicar un producto nuevo. Las consecuencias son ventas perdidas, clientes molestos y reposiciones tardías, porque nadie se da cuenta de que algo se está acabando hasta que ya no hay.

### 2. ¿A quién afecta?
A uno de nosotros (Joaquín), que administra Entre Hilos, y a las personas que confeccionan los productos, porque reciben los pedidos de reposición a última hora.

### 3. ¿Qué datos hay que guardar o consultar?
Por cada producto: nombre, categoría, precio, unidades en stock, stock mínimo antes de reponer, si la tela es repelente a líquidos y la fecha de la última reposición. Con eso la API calcula si el producto está **agotado**, **bajo** el mínimo u **ok**, cuánto dinero hay en inventario y cuántas unidades conviene reponer.

### 4. ¿Por qué una API?
Porque la misma información la necesitan varios: el celular de quien responde los mensajes de Instagram (antes de confirmar una venta), una planilla o una página web interna para ver las alertas de reposición, y a futuro un formulario o una tienda en línea. Una API REST permite que cualquiera de esos programas consulte y actualice el stock en un mismo lugar.

> Los productos cargados en la API son datos de ejemplo representativos. No se publica información personal de clientes.

---

## Recurso y campos

Recurso: **`/productos`**

| Campo | Tipo | Obligatorio | Reglas de validación |
|---|---|---|---|
| `id` | entero | automático | Lo asigna la base de datos. No se envía. |
| `nombre` | texto | sí | Entre 3 y 80 caracteres. No se puede repetir (sin distinguir mayúsculas y minúsculas). |
| `categoria` | categoría | sí | Una de: `mantel`, `camino_de_mesa`, `servilletas`, `panera`, `tote_bag`, `delantal`, `manta`, `repasador`, `cojin`, `piecera`, `otro`. |
| `precio` | entero (CLP) | sí | Entre 500 y 1.000.000. Sin puntos ni comillas. |
| `stock` | entero | sí | Entre 0 y 5.000. |
| `stock_minimo` | entero | sí | Entre 0 y 500. Bajo o igual a este número se considera "bajo". |
| `repelente` | booleano | sí | `true` o `false`, sin comillas. |
| `fecha_reposicion` | fecha | sí | Formato `AAAA-MM-DD`, entre 2020-01-01 y hoy (no puede ser futura). |

Los campos desconocidos se rechazan con 400.

**Campos calculados** (los agrega la API en cada respuesta, no se envían):

| Campo | Qué indica |
|---|---|
| `estado_stock` | `agotado` si el stock es 0; `bajo` si el stock es menor o igual al stock mínimo; `ok` en otro caso. |
| `valor_inventario` | `precio × stock`, en pesos. |
| `dias_desde_reposicion` | Días transcurridos desde `fecha_reposicion`. |
| `es_ejemplo` | `true` para los 5 productos de ejemplo, que no se pueden eliminar. |

---

## Endpoints

| Método | Ruta | Qué hace | Respuesta esperada |
|---|---|---|---|
| GET | `/` | Presenta la API y lista sus rutas | 200 |
| GET | `/productos` | Lista los productos. Filtros opcionales: `?categoria=`, `?estado=agotado\|bajo\|ok`, `?repelente=true\|false` (se pueden combinar) | 200 · 400 si el filtro es inválido |
| GET | `/productos/{id}` | Muestra un producto | 200 · 404 |
| POST | `/productos` | Crea un producto (todos los campos) | 201 · 400 · 409 (nombre repetido o máximo alcanzado) · 413 |
| PUT | `/productos/{id}` | Reemplaza un producto completo (todos los campos) | 200 · 400 · 404 · 409 |
| PATCH | `/productos/{id}` | Modifica solo los campos enviados | 200 · 400 · 404 · 409 |
| DELETE | `/productos/{id}` | Elimina un producto | 200 · 404 · 409 (producto de ejemplo) |
| POST | `/productos/{id}/ventas` | Registra una venta `{"cantidad": n}` y descuenta stock. Avisa si el producto queda bajo o agotado | 200 · 400 · 404 · 409 (stock insuficiente) |
| GET | `/alertas` | Productos agotados o bajo el mínimo, ordenados por urgencia, con unidades sugeridas a reponer | 200 |
| GET | `/resumen` | Total de productos, unidades, valor del inventario y desglose por categoría | 200 |
| otro método | cualquier ruta existente | Método no permitido (incluye cabecera `Allow`) | 405 |
| cualquiera | ruta inexistente | Ruta no encontrada | 404 |
| cualquiera | cualquiera | Se superó el límite de peticiones | 429 |

### Lógica propia del problema
- **`estado_stock`**: dice al instante si se puede prometer un producto a un cliente.
- **`/alertas`**: lista qué reponer primero (los agotados arriba) y cuántas unidades, con la regla *reponer hasta el doble del stock mínimo*.
- **`/productos/{id}/ventas`**: descuenta el stock de forma segura (nunca queda negativo) y, si el producto queda bajo o agotado, lo avisa en la misma respuesta.
- **`/resumen`**: muestra cuánto dinero hay inmovilizado en inventario y en qué categorías.

---

## Ejemplos de uso

En los ejemplos, reemplacen `https://entre-hilos-api.joaquin-riesco2001.workers.dev` por la URL base de arriba. El `id` del producto creado puede ser distinto de 6: usen el que devuelva el `POST`.

### PowerShell (Windows)

```powershell
$BASE = "https://entre-hilos-api.joaquin-riesco2001.workers.dev"

# GET: listar y obtener uno
Invoke-RestMethod "$BASE/productos"
Invoke-RestMethod "$BASE/productos/1"

# POST: crear
$nuevo = '{"nombre":"Mantel picnic elasticado","categoria":"mantel","precio":21990,"stock":4,"stock_minimo":2,"repelente":true,"fecha_reposicion":"2026-11-25"}'
Invoke-RestMethod -Method Post -Uri "$BASE/productos" -ContentType "application/json" -Body $nuevo

# PUT: reemplazar completo (usar el id que devolvió el POST)
$completo = '{"nombre":"Mantel picnic elasticado","categoria":"mantel","precio":19990,"stock":10,"stock_minimo":2,"repelente":true,"fecha_reposicion":"2026-11-25"}'
Invoke-RestMethod -Method Put -Uri "$BASE/productos/6" -ContentType "application/json" -Body $completo

# PATCH: modificar solo el stock
Invoke-RestMethod -Method Patch -Uri "$BASE/productos/6" -ContentType "application/json" -Body '{"stock":1}'

# POST: registrar una venta
Invoke-RestMethod -Method Post -Uri "$BASE/productos/6/ventas" -ContentType "application/json" -Body '{"cantidad":1}'

# DELETE: eliminar
Invoke-RestMethod -Method Delete -Uri "$BASE/productos/6"
```

### curl (macOS, Linux o Git Bash)

```bash
BASE="https://entre-hilos-api.joaquin-riesco2001.workers.dev"

curl "$BASE/productos/1"

curl -X POST "$BASE/productos" -H "Content-Type: application/json" \
  -d '{"nombre":"Mantel picnic elasticado","categoria":"mantel","precio":21990,"stock":4,"stock_minimo":2,"repelente":true,"fecha_reposicion":"2026-11-25"}'

curl -X PUT "$BASE/productos/6" -H "Content-Type: application/json" \
  -d '{"nombre":"Mantel picnic elasticado","categoria":"mantel","precio":19990,"stock":10,"stock_minimo":2,"repelente":true,"fecha_reposicion":"2026-11-25"}'

curl -X PATCH "$BASE/productos/6" -H "Content-Type: application/json" -d '{"stock":1}'

curl -X POST "$BASE/productos/6/ventas" -H "Content-Type: application/json" -d '{"cantidad":1}'

curl -X DELETE "$BASE/productos/6"
```

### Respuestas obtenidas

Con PowerShell, `Invoke-RestMethod` muestra la respuesta como tabla en vez de JSON, pero el contenido es el mismo. El valor de `dias_desde_reposicion` cambia según el día de la consulta.

**POST `/productos` → 201 Created**
```json
{
  "id": 6,
  "nombre": "Mantel picnic elasticado",
  "categoria": "mantel",
  "precio": 21990,
  "stock": 4,
  "stock_minimo": 2,
  "repelente": true,
  "fecha_reposicion": "2026-11-25",
  "estado_stock": "ok",
  "valor_inventario": 87960,
  "dias_desde_reposicion": 4,
  "es_ejemplo": false
}
```

**GET `/productos/1` → 200 OK**
```json
{
  "id": 1,
  "nombre": "Mantel cuadrillé rojo 6 personas",
  "categoria": "mantel",
  "precio": 24990,
  "stock": 3,
  "stock_minimo": 4,
  "repelente": true,
  "fecha_reposicion": "2026-10-15",
  "estado_stock": "bajo",
  "valor_inventario": 74970,
  "dias_desde_reposicion": 45,
  "es_ejemplo": true
}
```

**PUT `/productos/6` → 200 OK**
```json
{
  "id": 6,
  "nombre": "Mantel picnic elasticado",
  "categoria": "mantel",
  "precio": 19990,
  "stock": 10,
  "stock_minimo": 2,
  "repelente": true,
  "fecha_reposicion": "2026-11-25",
  "estado_stock": "ok",
  "valor_inventario": 199900,
  "dias_desde_reposicion": 4,
  "es_ejemplo": false
}
```

**PATCH `/productos/6` con `{"stock":1}` → 200 OK**
```json
{
  "id": 6,
  "nombre": "Mantel picnic elasticado",
  "categoria": "mantel",
  "precio": 19990,
  "stock": 1,
  "stock_minimo": 2,
  "repelente": true,
  "fecha_reposicion": "2026-11-25",
  "estado_stock": "bajo",
  "valor_inventario": 19990,
  "dias_desde_reposicion": 4,
  "es_ejemplo": false
}
```

**POST `/productos/6/ventas` con `{"cantidad":1}` → 200 OK**
```json
{
  "mensaje": "Venta registrada: 1 unidad(es).",
  "producto": { "id": 6, "nombre": "Mantel picnic elasticado", "stock": 0, "estado_stock": "agotado", "...": "..." },
  "alerta": "'Mantel picnic elasticado' quedó en estado agotado (0 unidades). Conviene reponer 4."
}
```

**DELETE `/productos/6` → 200 OK**
```json
{
  "mensaje": "Producto 6 eliminado.",
  "eliminado": { "id": 6, "nombre": "Mantel picnic elasticado", "...": "..." }
}
```

**Errores**
```jsonc
// POST /productos con {"nombre":"Mantel","precio":"mucho"} → 400
{
  "error": "Datos inválidos.",
  "codigo": 400,
  "detalles": [
    "Faltan campos obligatorios: categoria, stock, stock_minimo, repelente, fecha_reposicion.",
    "'precio' debe ser un número entero (pesos chilenos, sin puntos)."
  ]
}

// GET /productos/99 → 404
{ "error": "No existe un producto con id 99.", "codigo": 404 }

// DELETE /productos → 405 (cabecera Allow: GET, POST)
{ "error": "Método no permitido en esta ruta. Métodos válidos: GET, POST.", "codigo": 405 }

// Más de 30 peticiones en un minuto → 429 (cabecera Retry-After: 60)
{ "error": "Demasiadas peticiones. Espera un minuto e intenta de nuevo.", "codigo": 429 }
```

---

## Seguridad

| Protección | Cómo | Por qué |
|---|---|---|
| Límite de peticiones | Binding de Rate Limiting de Cloudflare (`LIMITADOR`): 30 peticiones por minuto por IP. Si se supera, responde **429** con `Retry-After`. | La API es pública. Así nadie puede saturarla ni agotar la cuota gratuita. |
| Máximo de registros | Máximo 200 productos. Al llegar al tope, `POST` responde **409**. | Evita que alguien llene la base de datos. |
| Tamaño del cuerpo | Máximo 2.048 bytes por petición. Si se supera, responde **413**. | Evita envíos gigantes. |
| Topes de datos | Largo del nombre (3–80), rangos de precio, stock, stock mínimo y cantidad vendida (1–100), y fechas válidas y no futuras. | Los datos se mantienen realistas y acotados. |
| Validación | Tipos estrictos (por ejemplo, `"15990"` entre comillas no es un número y `"si"` no es un booleano), campos obligatorios, campos desconocidos rechazados y lista de errores clara con **400**. | El cliente sabe exactamente qué corregir. |
| Inyección SQL | Todas las consultas usan parámetros `?` con `.bind()`. Nunca se concatena texto del usuario en el SQL. | Nadie puede ejecutar SQL propio. |
| Errores sin detalles internos | Cualquier error inesperado responde **500** con un mensaje genérico, sin trazas, SQL ni rutas de archivos. | No se le da información útil a un atacante. |
| Productos de ejemplo protegidos | Los 5 productos iniciales no se pueden eliminar (**409**). | Los enlaces de este README siempre muestran datos. |
| Sin secretos | No hay contraseñas, tokens ni claves en el repositorio. El `database_id` de D1 es un identificador, no una credencial: sin la cuenta de Cloudflare no da acceso a nada. | Cumple el requisito H. |

---

## Cómo ejecutarla

No hay que instalar nada en el computador: Cloudflare despliega la API desde GitHub.

1. **Base de datos:** en Cloudflare, ir a *Almacenamiento y bases de datos → D1* y crear la base `entre-hilos-db`. Copiar su ID y pegarlo en `database_id` dentro de `wrangler.toml`. La tabla y los productos de ejemplo se crean solos en la primera petición.
2. **Worker:** ir a *Cómputo → Workers y Pages → Crear aplicación* y conectar GitHub con este repositorio. El nombre del proyecto debe ser `entre-hilos-api`, igual que `name` en `wrangler.toml`. Dejar vacío el comando de compilación y usar `npx wrangler deploy` como comando de despliegue.
3. Cada commit en la rama `main` publica automáticamente una versión nueva.

Opcionalmente, para correrla en local con Node.js instalado: `npx wrangler dev`, y luego abrir <http://localhost:8787>.

### Estructura del repositorio

```
entre-hilos-api/
├── src/
│   └── entry.py      # Código de la API: validación, lógica, rutas y punto de entrada del Worker
├── wrangler.toml     # Configuración del Worker: nombre, Python, base D1 y límite de peticiones
├── .gitignore
└── README.md         # Este documento
```

### Tecnologías
- Python en Cloudflare Workers (clase `Default` con método `fetch`).
- Cloudflare D1 (SQLite) para la persistencia.
- Rate Limiting de Cloudflare Workers.
