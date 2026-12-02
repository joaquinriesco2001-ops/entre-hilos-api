"""
API REST de stock para Entre Hilos (textiles para el hogar).

Corre en Cloudflare Workers (Python) y guarda los datos en Cloudflare D1.
Recurso principal: /productos
"""

import json
from datetime import date, datetime, timedelta, timezone

try:  # En Cloudflare existen estos módulos; en pruebas locales se simulan.
    from workers import Response, WorkerEntrypoint
except ImportError:  # pragma: no cover
    Response = None
    WorkerEntrypoint = object


# ---------------------------------------------------------------------------
# Configuración y reglas del negocio
# ---------------------------------------------------------------------------

CATEGORIAS = [
    "mantel",
    "camino_de_mesa",
    "servilletas",
    "panera",
    "tote_bag",
    "delantal",
    "manta",
    "repasador",
    "cojin",
    "piecera",
    "otro",
]

CAMPOS = ["nombre", "categoria", "precio", "stock", "stock_minimo", "repelente", "fecha_reposicion"]

LIMITES = {
    "nombre_min": 3,
    "nombre_max": 80,
    "precio_min": 500,
    "precio_max": 1_000_000,
    "stock_max": 5_000,
    "stock_minimo_max": 500,
    "venta_max": 100,
    "max_productos": 200,
    "max_bytes_cuerpo": 2_048,
    "fecha_min": "2020-01-01",
}

ESTADOS = ["agotado", "bajo", "ok"]

SQL_CREAR_TABLA = """
CREATE TABLE IF NOT EXISTS productos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    categoria        TEXT    NOT NULL,
    precio           INTEGER NOT NULL,
    stock            INTEGER NOT NULL,
    stock_minimo     INTEGER NOT NULL,
    repelente        INTEGER NOT NULL,
    fecha_reposicion TEXT    NOT NULL,
    protegido        INTEGER NOT NULL DEFAULT 0
)
"""

# Productos de ejemplo (ficticios) que se cargan si la tabla está vacía.
# Están protegidos contra DELETE para que los enlaces del README sigan funcionando.
PRODUCTOS_EJEMPLO = [
    ("Mantel cuadrillé rojo 6 personas", "mantel", 24990, 3, 4, 1, "2026-10-15"),
    ("Servilletas florales set de 4", "servilletas", 12990, 15, 6, 1, "2026-11-02"),
    ("Panera acolchada beige", "panera", 9990, 0, 3, 1, "2026-09-20"),
    ("Delantal de lino natural", "delantal", 17990, 8, 2, 0, "2026-10-28"),
    ("Tote bag floral edición limitada", "tote_bag", 14990, 2, 5, 1, "2026-11-10"),
]

_tabla_lista = False  # Evita repetir CREATE TABLE en cada petición del mismo worker.


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

class ErrorAPI(Exception):
    """Error controlado que se transforma en una respuesta JSON."""

    def __init__(self, estado, mensaje, detalles=None, cabeceras=None):
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje
        self.detalles = detalles
        self.cabeceras = cabeceras or {}


def hoy():
    # Chile continental está en UTC-3 / UTC-4; se usa UTC-3 como referencia.
    return datetime.now(timezone(timedelta(hours=-3))).date()


def a_python(valor):
    """Convierte un objeto de JavaScript (JsProxy) a Python, si corresponde."""
    if hasattr(valor, "to_py"):
        return valor.to_py()
    return valor


def a_js(dic):
    """Convierte un dict de Python a un objeto de JavaScript."""
    try:
        from js import Object
        from pyodide.ffi import to_js

        return to_js(dic, dict_converter=Object.fromEntries)
    except ImportError:  # pruebas locales
        return dic


def filas(resultado):
    """Extrae la lista de filas de un resultado de D1 como lista de dicts."""
    if resultado is None:
        return []
    if isinstance(resultado, dict):
        crudas = resultado.get("results")
    else:
        crudas = getattr(resultado, "results", None)
    crudas = a_python(crudas) or []
    return [fila if isinstance(fila, dict) else a_python(fila) for fila in crudas]


def respuesta(datos, estado=200, cabeceras=None):
    cuerpo = "" if datos is None else json.dumps(datos, ensure_ascii=False, indent=2)
    h = {
        "Content-Type": "application/json; charset=utf-8",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
        "X-Content-Type-Options": "nosniff",
    }
    h.update(cabeceras or {})
    return Response(cuerpo, status=estado, headers=h)


def presentar(fila):
    """Prepara un producto para mostrarlo, agregando los campos calculados."""
    stock = int(fila["stock"])
    minimo = int(fila["stock_minimo"])
    precio = int(fila["precio"])
    if stock == 0:
        estado = "agotado"
    elif stock <= minimo:
        estado = "bajo"
    else:
        estado = "ok"
    try:
        dias = (hoy() - date.fromisoformat(fila["fecha_reposicion"])).days
    except (TypeError, ValueError):
        dias = None
    return {
        "id": int(fila["id"]),
        "nombre": fila["nombre"],
        "categoria": fila["categoria"],
        "precio": precio,
        "stock": stock,
        "stock_minimo": minimo,
        "repelente": bool(fila["repelente"]),
        "fecha_reposicion": fila["fecha_reposicion"],
        "estado_stock": estado,
        "valor_inventario": precio * stock,
        "dias_desde_reposicion": dias,
        "es_ejemplo": bool(fila.get("protegido", 0)),
    }


def unidades_sugeridas(producto):
    """Sugerencia de reposición: llegar al doble del stock mínimo."""
    objetivo = max(producto["stock_minimo"] * 2, 1)
    return max(objetivo - producto["stock"], 1)


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------

def es_entero(v):
    return isinstance(v, int) and not isinstance(v, bool)


def validar_producto(datos, parcial=False):
    """Valida el cuerpo de POST/PUT (parcial=False) o PATCH (parcial=True).

    Devuelve un dict limpio listo para guardar o lanza ErrorAPI(400).
    """
    if not isinstance(datos, dict):
        raise ErrorAPI(400, "El cuerpo debe ser un objeto JSON, por ejemplo {\"nombre\": \"...\"}.")
    if not datos:
        raise ErrorAPI(400, "El cuerpo está vacío: envía al menos un campo.")

    errores = []
    desconocidos = [k for k in datos if k not in CAMPOS]
    if desconocidos:
        errores.append(
            "Campos no permitidos: " + ", ".join(sorted(map(str, desconocidos)))
            + ". Campos válidos: " + ", ".join(CAMPOS) + "."
        )

    if not parcial:
        faltan = [c for c in CAMPOS if c not in datos]
        if faltan:
            errores.append("Faltan campos obligatorios: " + ", ".join(faltan) + ".")

    limpio = {}

    if "nombre" in datos:
        v = datos["nombre"]
        if not isinstance(v, str):
            errores.append("'nombre' debe ser texto.")
        else:
            v = " ".join(v.split())  # quita espacios repetidos y saltos de línea
            if not (LIMITES["nombre_min"] <= len(v) <= LIMITES["nombre_max"]):
                errores.append(
                    f"'nombre' debe tener entre {LIMITES['nombre_min']} y {LIMITES['nombre_max']} caracteres."
                )
            else:
                limpio["nombre"] = v

    if "categoria" in datos:
        v = datos["categoria"]
        if not isinstance(v, str) or v.strip().lower() not in CATEGORIAS:
            errores.append("'categoria' debe ser una de: " + ", ".join(CATEGORIAS) + ".")
        else:
            limpio["categoria"] = v.strip().lower()

    if "precio" in datos:
        v = datos["precio"]
        if not es_entero(v):
            errores.append("'precio' debe ser un número entero (pesos chilenos, sin puntos).")
        elif not (LIMITES["precio_min"] <= v <= LIMITES["precio_max"]):
            errores.append(
                f"'precio' debe estar entre {LIMITES['precio_min']} y {LIMITES['precio_max']}."
            )
        else:
            limpio["precio"] = v

    if "stock" in datos:
        v = datos["stock"]
        if not es_entero(v):
            errores.append("'stock' debe ser un número entero.")
        elif not (0 <= v <= LIMITES["stock_max"]):
            errores.append(f"'stock' debe estar entre 0 y {LIMITES['stock_max']}.")
        else:
            limpio["stock"] = v

    if "stock_minimo" in datos:
        v = datos["stock_minimo"]
        if not es_entero(v):
            errores.append("'stock_minimo' debe ser un número entero.")
        elif not (0 <= v <= LIMITES["stock_minimo_max"]):
            errores.append(f"'stock_minimo' debe estar entre 0 y {LIMITES['stock_minimo_max']}.")
        else:
            limpio["stock_minimo"] = v

    if "repelente" in datos:
        v = datos["repelente"]
        if not isinstance(v, bool):
            errores.append("'repelente' debe ser true o false (sin comillas).")
        else:
            limpio["repelente"] = 1 if v else 0

    if "fecha_reposicion" in datos:
        v = datos["fecha_reposicion"]
        try:
            if not isinstance(v, str) or len(v) != 10:
                raise ValueError
            f = date.fromisoformat(v)
            if f < date.fromisoformat(LIMITES["fecha_min"]) or f > hoy() + timedelta(days=1):
                errores.append(
                    f"'fecha_reposicion' debe estar entre {LIMITES['fecha_min']} y hoy (no puede ser futura)."
                )
            else:
                limpio["fecha_reposicion"] = f.isoformat()
        except ValueError:
            errores.append("'fecha_reposicion' debe ser una fecha válida con formato AAAA-MM-DD.")

    if errores:
        raise ErrorAPI(400, "Datos inválidos.", detalles=errores)
    return limpio


def leer_id(texto):
    if not texto.isdigit() or len(texto) > 9 or int(texto) < 1:
        raise ErrorAPI(400, "El id debe ser un número entero positivo, por ejemplo /productos/1.")
    return int(texto)


# ---------------------------------------------------------------------------
# Lógica de la API (independiente de Cloudflare, para poder probarla)
# ---------------------------------------------------------------------------

class API:
    def __init__(self, db):
        self.db = db

    # --- base de datos -----------------------------------------------------

    async def consultar(self, sql, *params):
        stmt = self.db.prepare(sql)
        if params:
            stmt = stmt.bind(*params)
        return filas(await stmt.all())

    async def preparar_tabla(self):
        global _tabla_lista
        if _tabla_lista:
            return
        await self.db.prepare(SQL_CREAR_TABLA).run()
        total = await self.consultar("SELECT COUNT(*) AS n FROM productos")
        if int(total[0]["n"]) == 0:
            for p in PRODUCTOS_EJEMPLO:
                await self.consultar(
                    "INSERT INTO productos (nombre, categoria, precio, stock, stock_minimo, repelente,"
                    " fecha_reposicion, protegido) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                    *p,
                )
        _tabla_lista = True

    async def buscar(self, id_):
        r = await self.consultar("SELECT * FROM productos WHERE id = ?", id_)
        if not r:
            raise ErrorAPI(404, f"No existe un producto con id {id_}.")
        return r[0]

    async def nombre_repetido(self, nombre, excluir_id=0):
        r = await self.consultar(
            "SELECT id FROM productos WHERE nombre = ? COLLATE NOCASE AND id != ?", nombre, excluir_id
        )
        return bool(r)

    # --- rutas -------------------------------------------------------------

    def inicio(self, base):
        return {
            "api": "Entre Hilos · Control de stock",
            "descripcion": (
                "API REST para llevar el inventario de Entre Hilos, un emprendimiento de textiles "
                "para el hogar que vende por Instagram. Avisa qué productos están agotados o "
                "por agotarse antes de prometerlos a un cliente."
            ),
            "version": "1.0",
            "rutas": {
                "GET /": "Esta presentación.",
                "GET /productos": "Lista los productos. Filtros: ?categoria=mantel, ?estado=bajo, ?repelente=true",
                "GET /productos/{id}": "Muestra un producto.",
                "POST /productos": "Crea un producto (JSON con todos los campos).",
                "PUT /productos/{id}": "Reemplaza un producto completo.",
                "PATCH /productos/{id}": "Modifica solo algunos campos.",
                "DELETE /productos/{id}": "Elimina un producto.",
                "POST /productos/{id}/ventas": "Registra una venta y descuenta stock. JSON: {\"cantidad\": 2}",
                "GET /alertas": "Productos agotados o bajo el stock mínimo, con unidades sugeridas a reponer.",
                "GET /resumen": "Totales del inventario y desglose por categoría.",
            },
            "ejemplos": [
                base + "/productos",
                base + "/productos/1",
                base + "/productos?categoria=mantel",
                base + "/productos?estado=bajo",
                base + "/alertas",
                base + "/resumen",
            ],
            "categorias": CATEGORIAS,
            "documentacion": "Ver README del repositorio en GitHub.",
        }

    async def listar(self, query):
        permitidos = {"categoria", "estado", "repelente"}
        extra = [k for k in query if k not in permitidos]
        if extra:
            raise ErrorAPI(400, "Filtros no permitidos: " + ", ".join(sorted(extra))
                           + ". Usa categoria, estado o repelente.")

        sql = "SELECT * FROM productos"
        condiciones, params = [], []
        if "categoria" in query:
            c = query["categoria"].strip().lower()
            if c not in CATEGORIAS:
                raise ErrorAPI(400, "Categoría inválida. Usa una de: " + ", ".join(CATEGORIAS) + ".")
            condiciones.append("categoria = ?")
            params.append(c)
        if "repelente" in query:
            r = query["repelente"].strip().lower()
            if r not in ("true", "false"):
                raise ErrorAPI(400, "El filtro 'repelente' debe ser true o false.")
            condiciones.append("repelente = ?")
            params.append(1 if r == "true" else 0)
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY id"

        productos = [presentar(f) for f in await self.consultar(sql, *params)]

        if "estado" in query:
            e = query["estado"].strip().lower()
            if e not in ESTADOS:
                raise ErrorAPI(400, "El filtro 'estado' debe ser uno de: " + ", ".join(ESTADOS) + ".")
            productos = [p for p in productos if p["estado_stock"] == e]

        return {"total": len(productos), "productos": productos}

    async def crear(self, datos):
        limpio = validar_producto(datos)
        total = await self.consultar("SELECT COUNT(*) AS n FROM productos")
        if int(total[0]["n"]) >= LIMITES["max_productos"]:
            raise ErrorAPI(409, f"Se alcanzó el máximo de {LIMITES['max_productos']} productos. "
                                "Elimina alguno antes de crear otro.")
        if await self.nombre_repetido(limpio["nombre"]):
            raise ErrorAPI(409, "Ya existe un producto con ese nombre.")
        r = await self.consultar(
            "INSERT INTO productos (nombre, categoria, precio, stock, stock_minimo, repelente, fecha_reposicion)"
            " VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *",
            *[limpio[c] for c in CAMPOS],
        )
        return presentar(r[0])

    async def reemplazar(self, id_, datos):
        await self.buscar(id_)
        limpio = validar_producto(datos)
        if await self.nombre_repetido(limpio["nombre"], id_):
            raise ErrorAPI(409, "Ya existe otro producto con ese nombre.")
        r = await self.consultar(
            "UPDATE productos SET nombre = ?, categoria = ?, precio = ?, stock = ?, stock_minimo = ?,"
            " repelente = ?, fecha_reposicion = ? WHERE id = ? RETURNING *",
            *[limpio[c] for c in CAMPOS], id_,
        )
        return presentar(r[0])

    async def modificar(self, id_, datos):
        await self.buscar(id_)
        limpio = validar_producto(datos, parcial=True)
        if "nombre" in limpio and await self.nombre_repetido(limpio["nombre"], id_):
            raise ErrorAPI(409, "Ya existe otro producto con ese nombre.")
        columnas = [c for c in CAMPOS if c in limpio]  # nombres fijos, nunca texto del usuario
        sql = ("UPDATE productos SET " + ", ".join(f"{c} = ?" for c in columnas)
               + " WHERE id = ? RETURNING *")
        r = await self.consultar(sql, *[limpio[c] for c in columnas], id_)
        return presentar(r[0])

    async def eliminar(self, id_):
        fila = await self.buscar(id_)
        if int(fila.get("protegido", 0)):
            raise ErrorAPI(409, "Este es un producto de ejemplo y no se puede eliminar. "
                                "Crea uno con POST y elimina ese.")
        await self.consultar("DELETE FROM productos WHERE id = ?", id_)
        return {"mensaje": f"Producto {id_} eliminado.", "eliminado": presentar(fila)}

    async def vender(self, id_, datos):
        await self.buscar(id_)
        if not isinstance(datos, dict) or set(datos) != {"cantidad"}:
            raise ErrorAPI(400, "Envía solo el campo 'cantidad', por ejemplo {\"cantidad\": 2}.")
        cantidad = datos["cantidad"]
        if not es_entero(cantidad) or not (1 <= cantidad <= LIMITES["venta_max"]):
            raise ErrorAPI(400, f"'cantidad' debe ser un entero entre 1 y {LIMITES['venta_max']}.")
        r = await self.consultar(
            "UPDATE productos SET stock = stock - ? WHERE id = ? AND stock >= ? RETURNING *",
            cantidad, id_, cantidad,
        )
        if not r:
            actual = presentar(await self.buscar(id_))
            raise ErrorAPI(409, f"Stock insuficiente: quedan {actual['stock']} unidades.")
        p = presentar(r[0])
        resultado = {"mensaje": f"Venta registrada: {cantidad} unidad(es).", "producto": p}
        if p["estado_stock"] != "ok":
            resultado["alerta"] = (
                f"'{p['nombre']}' quedó en estado {p['estado_stock']} ({p['stock']} unidades). "
                f"Conviene reponer {unidades_sugeridas(p)}."
            )
        return resultado

    async def alertas(self):
        productos = [presentar(f) for f in await self.consultar("SELECT * FROM productos ORDER BY id")]
        criticos = [p for p in productos if p["estado_stock"] != "ok"]
        criticos.sort(key=lambda p: (p["estado_stock"] != "agotado", p["stock"] - p["stock_minimo"]))
        return {
            "total": len(criticos),
            "alertas": [
                {
                    "id": p["id"],
                    "nombre": p["nombre"],
                    "estado_stock": p["estado_stock"],
                    "stock": p["stock"],
                    "stock_minimo": p["stock_minimo"],
                    "unidades_sugeridas": unidades_sugeridas(p),
                    "mensaje": (
                        f"AGOTADO: no ofrecer hasta reponer {unidades_sugeridas(p)} unidades."
                        if p["estado_stock"] == "agotado"
                        else f"Quedan {p['stock']} (mínimo {p['stock_minimo']}). "
                             f"Reponer {unidades_sugeridas(p)}."
                    ),
                }
                for p in criticos
            ],
        }

    async def resumen(self):
        productos = [presentar(f) for f in await self.consultar("SELECT * FROM productos ORDER BY id")]
        por_cat = {}
        for p in productos:
            c = por_cat.setdefault(p["categoria"], {"categoria": p["categoria"], "productos": 0,
                                                    "unidades": 0, "valor_inventario": 0})
            c["productos"] += 1
            c["unidades"] += p["stock"]
            c["valor_inventario"] += p["valor_inventario"]
        return {
            "total_productos": len(productos),
            "unidades_totales": sum(p["stock"] for p in productos),
            "valor_inventario_total": sum(p["valor_inventario"] for p in productos),
            "agotados": sum(1 for p in productos if p["estado_stock"] == "agotado"),
            "bajo_stock": sum(1 for p in productos if p["estado_stock"] == "bajo"),
            "por_categoria": sorted(por_cat.values(), key=lambda c: -c["valor_inventario"]),
        }


# ---------------------------------------------------------------------------
# Enrutador
# ---------------------------------------------------------------------------

async def leer_json(request):
    largo = request.headers.get("Content-Length")
    if largo and largo.isdigit() and int(largo) > LIMITES["max_bytes_cuerpo"]:
        raise ErrorAPI(413, f"El cuerpo supera el máximo de {LIMITES['max_bytes_cuerpo']} bytes.")
    texto = await request.text()
    if len(texto.encode("utf-8")) > LIMITES["max_bytes_cuerpo"]:
        raise ErrorAPI(413, f"El cuerpo supera el máximo de {LIMITES['max_bytes_cuerpo']} bytes.")
    if not texto.strip():
        raise ErrorAPI(400, "Falta el cuerpo JSON de la petición.")
    try:
        return json.loads(texto)
    except ValueError:
        raise ErrorAPI(400, "El cuerpo no es JSON válido. Revisa comillas dobles y comas.")


def metodo_no_permitido(permitidos):
    raise ErrorAPI(
        405,
        "Método no permitido en esta ruta. Métodos válidos: " + ", ".join(permitidos) + ".",
        cabeceras={"Allow": ", ".join(permitidos)},
    )


async def atender(request, db):
    """Recibe la petición y devuelve (estado, datos, cabeceras)."""
    from urllib.parse import urlsplit, parse_qsl

    url = urlsplit(str(request.url))
    base = f"{url.scheme}://{url.netloc}"
    ruta = url.path.rstrip("/") or "/"
    partes = [p for p in ruta.split("/") if p]
    metodo = request.method.upper()

    if metodo == "OPTIONS":
        return 204, None, {}

    try:
        query = dict(parse_qsl(url.query, keep_blank_values=True))
    except ValueError:
        raise ErrorAPI(400, "Parámetros de consulta inválidos.")

    api = API(db)

    if ruta == "/":
        if metodo != "GET":
            metodo_no_permitido(["GET"])
        return 200, api.inicio(base), {}

    await api.preparar_tabla()

    if partes == ["productos"]:
        if metodo == "GET":
            return 200, await api.listar(query), {}
        if metodo == "POST":
            return 201, await api.crear(await leer_json(request)), {}
        metodo_no_permitido(["GET", "POST"])

    if len(partes) == 2 and partes[0] == "productos":
        permitidos = ["GET", "PUT", "PATCH", "DELETE"]
        if metodo not in permitidos:
            metodo_no_permitido(permitidos)
        id_ = leer_id(partes[1])
        if metodo == "GET":
            return 200, presentar(await api.buscar(id_)), {}
        if metodo == "PUT":
            return 200, await api.reemplazar(id_, await leer_json(request)), {}
        if metodo == "PATCH":
            return 200, await api.modificar(id_, await leer_json(request)), {}
        return 200, await api.eliminar(id_), {}

    if len(partes) == 3 and partes[0] == "productos" and partes[2] == "ventas":
        if metodo != "POST":
            metodo_no_permitido(["POST"])
        return 200, await api.vender(leer_id(partes[1]), await leer_json(request)), {}

    if partes == ["alertas"]:
        if metodo != "GET":
            metodo_no_permitido(["GET"])
        return 200, await api.alertas(), {}

    if partes == ["resumen"]:
        if metodo != "GET":
            metodo_no_permitido(["GET"])
        return 200, await api.resumen(), {}

    raise ErrorAPI(404, "Ruta no encontrada. Visita / para ver las rutas disponibles.")


# ---------------------------------------------------------------------------
# Punto de entrada de Cloudflare Workers
# ---------------------------------------------------------------------------

class Default(WorkerEntrypoint):
    async def fetch(self, request):
        try:
            # 1) Límite de peticiones por IP (configurado en wrangler.toml).
            ip = request.headers.get("CF-Connecting-IP") or "desconocida"
            resultado = await self.env.LIMITADOR.limit(a_js({"key": ip}))
            exito = resultado.get("success") if isinstance(resultado, dict) else getattr(resultado, "success", True)
            if not exito:
                raise ErrorAPI(429, "Demasiadas peticiones. Espera un minuto e intenta de nuevo.",
                               cabeceras={"Retry-After": "60"})

            # 2) Atender la ruta.
            estado, datos, cabeceras = await atender(request, self.env.DB)
            return respuesta(datos, estado, cabeceras)

        except ErrorAPI as e:
            cuerpo = {"error": e.mensaje, "codigo": e.estado}
            if e.detalles:
                cuerpo["detalles"] = e.detalles
            return respuesta(cuerpo, e.estado, e.cabeceras)
        except Exception:
            # Nunca se muestran detalles internos (trazas, SQL, rutas de archivos).
            return respuesta({"error": "Error interno del servidor. Intenta más tarde.", "codigo": 500}, 500)
