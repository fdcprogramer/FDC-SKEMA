"""Catálogo mundial de monedas, plantillas de categorías y motor de recurrencia."""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


@dataclass(frozen=True)
class MonedaCatalogo:
    codigo: str
    nombre: str
    simbolo: str
    region: str
    es_digital: bool = False


CATALOGO_MONEDAS_MUNDIAL: tuple[MonedaCatalogo, ...] = (
    # América
    MonedaCatalogo("USD", "Dólar estadounidense", "$", "América"),
    MonedaCatalogo("VES", "Bolívar venezolano", "Bs.", "América"),
    MonedaCatalogo("CAD", "Dólar canadiense", "CA$", "América"),
    MonedaCatalogo("MXN", "Peso mexicano", "MX$", "América"),
    MonedaCatalogo("COP", "Peso colombiano", "COP$", "América"),
    MonedaCatalogo("ARS", "Peso argentino", "AR$", "América"),
    MonedaCatalogo("CLP", "Peso chileno", "CL$", "América"),
    MonedaCatalogo("PEN", "Sol peruano", "S/", "América"),
    MonedaCatalogo("BRL", "Real brasileño", "R$", "América"),
    MonedaCatalogo("UYU", "Peso uruguayo", "$U", "América"),
    MonedaCatalogo("PYG", "Guaraní paraguayo", "₲", "América"),
    MonedaCatalogo("BOB", "Boliviano", "Bs", "América"),
    MonedaCatalogo("CRC", "Colón costarricense", "₡", "América"),
    MonedaCatalogo("PAB", "Balboa panameño", "B/.", "América"),
    MonedaCatalogo("DOP", "Peso dominicano", "RD$", "América"),
    MonedaCatalogo("GTQ", "Quetzal guatemalteco", "Q", "América"),
    MonedaCatalogo("HNL", "Lempira hondureño", "L", "América"),
    MonedaCatalogo("NIO", "Córdoba nicaragüense", "C$", "América"),
    MonedaCatalogo("CUP", "Peso cubano", "CUP$", "América"),
    MonedaCatalogo("HTG", "Gourde haitiano", "G", "América"),
    MonedaCatalogo("JMD", "Dólar jamaiquino", "J$", "América"),
    MonedaCatalogo("TTD", "Dólar de Trinidad y Tobago", "TT$", "América"),
    MonedaCatalogo("BSD", "Dólar bahameño", "B$", "América"),
    MonedaCatalogo("BBD", "Dólar barbadense", "Bds$", "América"),
    MonedaCatalogo("BZD", "Dólar beliceño", "BZ$", "América"),
    MonedaCatalogo("GYD", "Dólar guyanés", "GY$", "América"),
    MonedaCatalogo("SRD", "Dólar surinamés", "SR$", "América"),
    MonedaCatalogo("AWG", "Florín arubeño", "Afl.", "América"),
    MonedaCatalogo("ANG", "Florín antillano neerlandés", "ƒ", "América"),
    MonedaCatalogo("XCD", "Dólar del Caribe Oriental", "EC$", "América"),
    MonedaCatalogo("KYD", "Dólar de Islas Caimán", "CI$", "América"),
    MonedaCatalogo("BMD", "Dólar bermudeño", "BD$", "América"),
    MonedaCatalogo("FKP", "Libra malvinense", "FK£", "América"),
    # Europa
    MonedaCatalogo("EUR", "Euro", "€", "Europa"),
    MonedaCatalogo("GBP", "Libra esterlina", "£", "Europa"),
    MonedaCatalogo("CHF", "Franco suizo", "CHF", "Europa"),
    MonedaCatalogo("NOK", "Corona noruega", "kr", "Europa"),
    MonedaCatalogo("SEK", "Corona sueca", "kr", "Europa"),
    MonedaCatalogo("DKK", "Corona danesa", "kr", "Europa"),
    MonedaCatalogo("ISK", "Corona islandesa", "kr", "Europa"),
    MonedaCatalogo("PLN", "Złoty polaco", "zł", "Europa"),
    MonedaCatalogo("CZK", "Corona checa", "Kč", "Europa"),
    MonedaCatalogo("HUF", "Forinto húngaro", "Ft", "Europa"),
    MonedaCatalogo("RON", "Leu rumano", "lei", "Europa"),
    MonedaCatalogo("BGN", "Lev búlgaro", "лв", "Europa"),
    MonedaCatalogo("RSD", "Dinar serbio", "din", "Europa"),
    MonedaCatalogo("BAM", "Marco convertible bosnio", "KM", "Europa"),
    MonedaCatalogo("MKD", "Denar macedonio", "ден", "Europa"),
    MonedaCatalogo("ALL", "Lek albanés", "L", "Europa"),
    MonedaCatalogo("MDL", "Leu moldavo", "L", "Europa"),
    MonedaCatalogo("UAH", "Grivna ucraniana", "₴", "Europa"),
    MonedaCatalogo("BYN", "Rublo bielorruso", "Br", "Europa"),
    MonedaCatalogo("RUB", "Rublo ruso", "₽", "Europa"),
    MonedaCatalogo("GEL", "Lari georgiano", "₾", "Europa"),
    MonedaCatalogo("AMD", "Dram armenio", "֏", "Europa"),
    MonedaCatalogo("AZN", "Manat azerbaiyano", "₼", "Europa"),
    MonedaCatalogo("TRY", "Lira turca", "₺", "Europa"),
    MonedaCatalogo("GIP", "Libra de Gibraltar", "£", "Europa"),
    # Asia y Medio Oriente
    MonedaCatalogo("JPY", "Yen japonés", "¥", "Asia y Medio Oriente"),
    MonedaCatalogo("CNY", "Yuan chino", "¥", "Asia y Medio Oriente"),
    MonedaCatalogo("HKD", "Dólar de Hong Kong", "HK$", "Asia y Medio Oriente"),
    MonedaCatalogo("TWD", "Nuevo dólar taiwanés", "NT$", "Asia y Medio Oriente"),
    MonedaCatalogo("KRW", "Won surcoreano", "₩", "Asia y Medio Oriente"),
    MonedaCatalogo("INR", "Rupia india", "₹", "Asia y Medio Oriente"),
    MonedaCatalogo("IDR", "Rupia indonesia", "Rp", "Asia y Medio Oriente"),
    MonedaCatalogo("MYR", "Ringgit malayo", "RM", "Asia y Medio Oriente"),
    MonedaCatalogo("SGD", "Dólar de Singapur", "S$", "Asia y Medio Oriente"),
    MonedaCatalogo("THB", "Baht tailandés", "฿", "Asia y Medio Oriente"),
    MonedaCatalogo("VND", "Dong vietnamita", "₫", "Asia y Medio Oriente"),
    MonedaCatalogo("PHP", "Peso filipino", "₱", "Asia y Medio Oriente"),
    MonedaCatalogo("PKR", "Rupia pakistaní", "₨", "Asia y Medio Oriente"),
    MonedaCatalogo("BDT", "Taka bangladesí", "৳", "Asia y Medio Oriente"),
    MonedaCatalogo("LKR", "Rupia esrilanquesa", "Rs", "Asia y Medio Oriente"),
    MonedaCatalogo("NPR", "Rupia nepalí", "रू", "Asia y Medio Oriente"),
    MonedaCatalogo("MMK", "Kyat birmano", "K", "Asia y Medio Oriente"),
    MonedaCatalogo("KHR", "Riel camboyano", "៛", "Asia y Medio Oriente"),
    MonedaCatalogo("LAK", "Kip laosiano", "₭", "Asia y Medio Oriente"),
    MonedaCatalogo("MNT", "Tugrik mongol", "₮", "Asia y Medio Oriente"),
    MonedaCatalogo("KZT", "Tenge kazajo", "₸", "Asia y Medio Oriente"),
    MonedaCatalogo("UZS", "Som uzbeko", "so'm", "Asia y Medio Oriente"),
    MonedaCatalogo("KGS", "Som kirguís", "с", "Asia y Medio Oriente"),
    MonedaCatalogo("TJS", "Somoni tayiko", "SM", "Asia y Medio Oriente"),
    MonedaCatalogo("TMT", "Manat turcomano", "m", "Asia y Medio Oriente"),
    MonedaCatalogo("AFN", "Afgani afgano", "؋", "Asia y Medio Oriente"),
    MonedaCatalogo("IRR", "Rial iraní", "﷼", "Asia y Medio Oriente"),
    MonedaCatalogo("IQD", "Dinar iraquí", "ع.د", "Asia y Medio Oriente"),
    MonedaCatalogo("ILS", "Nuevo séquel israelí", "₪", "Asia y Medio Oriente"),
    MonedaCatalogo("JOD", "Dinar jordano", "JD", "Asia y Medio Oriente"),
    MonedaCatalogo("KWD", "Dinar kuwaití", "KD", "Asia y Medio Oriente"),
    MonedaCatalogo("BHD", "Dinar bareiní", "BD", "Asia y Medio Oriente"),
    MonedaCatalogo("OMR", "Rial omaní", "﷼", "Asia y Medio Oriente"),
    MonedaCatalogo("QAR", "Riyal catarí", "QR", "Asia y Medio Oriente"),
    MonedaCatalogo("SAR", "Riyal saudí", "SR", "Asia y Medio Oriente"),
    MonedaCatalogo("AED", "Dírham emiratí", "AED", "Asia y Medio Oriente"),
    MonedaCatalogo("YER", "Rial yemení", "﷼", "Asia y Medio Oriente"),
    MonedaCatalogo("LBP", "Libra libanesa", "ل.ل", "Asia y Medio Oriente"),
    MonedaCatalogo("SYP", "Libra siria", "£S", "Asia y Medio Oriente"),
    MonedaCatalogo("BND", "Dólar de Brunéi", "B$", "Asia y Medio Oriente"),
    MonedaCatalogo("MOP", "Pataca de Macao", "MOP$", "Asia y Medio Oriente"),
    MonedaCatalogo("MVR", "Rufiyaa maldiva", "Rf", "Asia y Medio Oriente"),
    MonedaCatalogo("BTN", "Ngultrum butanés", "Nu.", "Asia y Medio Oriente"),
    # África
    MonedaCatalogo("ZAR", "Rand sudafricano", "R", "África"),
    MonedaCatalogo("EGP", "Libra egipcia", "E£", "África"),
    MonedaCatalogo("NGN", "Naira nigeriana", "₦", "África"),
    MonedaCatalogo("KES", "Chelín keniano", "KSh", "África"),
    MonedaCatalogo("GHS", "Cedi ghanés", "₵", "África"),
    MonedaCatalogo("MAD", "Dírham marroquí", "DH", "África"),
    MonedaCatalogo("DZD", "Dinar argelino", "DA", "África"),
    MonedaCatalogo("TND", "Dinar tunecino", "DT", "África"),
    MonedaCatalogo("LYD", "Dinar libio", "LD", "África"),
    MonedaCatalogo("ETB", "Birr etíope", "Br", "África"),
    MonedaCatalogo("TZS", "Chelín tanzano", "TSh", "África"),
    MonedaCatalogo("UGX", "Chelín ugandés", "USh", "África"),
    MonedaCatalogo("RWF", "Franco ruandés", "RF", "África"),
    MonedaCatalogo("BIF", "Franco burundés", "FBu", "África"),
    MonedaCatalogo("ZMW", "Kwacha zambiano", "ZK", "África"),
    MonedaCatalogo("BWP", "Pula botsuano", "P", "África"),
    MonedaCatalogo("NAD", "Dólar namibio", "N$", "África"),
    MonedaCatalogo("MUR", "Rupia mauriciana", "Rs", "África"),
    MonedaCatalogo("SCR", "Rupia de Seychelles", "SR", "África"),
    MonedaCatalogo("MZN", "Metical mozambiqueño", "MT", "África"),
    MonedaCatalogo("AOA", "Kwanza angoleño", "Kz", "África"),
    MonedaCatalogo("CDF", "Franco congoleño", "FC", "África"),
    MonedaCatalogo("XOF", "Franco CFA de África Occidental", "CFA", "África"),
    MonedaCatalogo("XAF", "Franco CFA de África Central", "FCFA", "África"),
    MonedaCatalogo("GMD", "Dalasi gambiano", "D", "África"),
    MonedaCatalogo("GNF", "Franco guineano", "FG", "África"),
    MonedaCatalogo("LRD", "Dólar liberiano", "L$", "África"),
    MonedaCatalogo("SLL", "Leone sierraleonés", "Le", "África"),
    MonedaCatalogo("MWK", "Kwacha malauí", "MK", "África"),
    MonedaCatalogo("LSL", "Loti lesotense", "L", "África"),
    MonedaCatalogo("SZL", "Lilangeni suazi", "E", "África"),
    MonedaCatalogo("DJF", "Franco yibutiano", "Fdj", "África"),
    MonedaCatalogo("ERN", "Nakfa eritreo", "Nfk", "África"),
    MonedaCatalogo("SOS", "Chelín somalí", "Sh.So.", "África"),
    MonedaCatalogo("SDG", "Libra sudanesa", "ج.س.", "África"),
    MonedaCatalogo("SSP", "Libra sursudanesa", "SS£", "África"),
    MonedaCatalogo("MRU", "Uguiya mauritana", "UM", "África"),
    MonedaCatalogo("CVE", "Escudo caboverdiano", "Esc", "África"),
    MonedaCatalogo("STN", "Dobra santotomense", "Db", "África"),
    MonedaCatalogo("KMF", "Franco comorense", "CF", "África"),
    MonedaCatalogo("MGA", "Ariary malgache", "Ar", "África"),
    # Oceanía
    MonedaCatalogo("AUD", "Dólar australiano", "A$", "Oceanía"),
    MonedaCatalogo("NZD", "Dólar neozelandés", "NZ$", "Oceanía"),
    MonedaCatalogo("FJD", "Dólar fiyiano", "FJ$", "Oceanía"),
    MonedaCatalogo("PGK", "Kina papú", "K", "Oceanía"),
    MonedaCatalogo("SBD", "Dólar de Islas Salomón", "SI$", "Oceanía"),
    MonedaCatalogo("TOP", "Paʻanga tongano", "T$", "Oceanía"),
    MonedaCatalogo("VUV", "Vatu vanuatuense", "VT", "Oceanía"),
    MonedaCatalogo("WST", "Tala samoano", "WS$", "Oceanía"),
    MonedaCatalogo("XPF", "Franco CFP", "₣", "Oceanía"),
    # Activos digitales principales
    MonedaCatalogo("USDT", "Tether (Dólar digital)", "₮", "Digital", es_digital=True),
    MonedaCatalogo("USDC", "USD Coin", "USDC$", "Digital", es_digital=True),
    MonedaCatalogo("BTC", "Bitcoin", "₿", "Digital", es_digital=True),
    MonedaCatalogo("ETH", "Ethereum", "Ξ", "Digital", es_digital=True),
)

_INDICE_CATALOGO_MONEDAS: dict[str, MonedaCatalogo] = {
    moneda.codigo: moneda for moneda in CATALOGO_MONEDAS_MUNDIAL
}


def listar_catalogo_monedas(filtro: str = "") -> list[MonedaCatalogo]:
    consulta = filtro.strip().lower()
    if not consulta:
        return list(CATALOGO_MONEDAS_MUNDIAL)
    return [
        moneda
        for moneda in CATALOGO_MONEDAS_MUNDIAL
        if consulta in moneda.codigo.lower()
        or consulta in moneda.nombre.lower()
        or consulta in moneda.simbolo.lower()
        or consulta in moneda.region.lower()
    ]


def buscar_moneda_catalogo(codigo: str) -> MonedaCatalogo | None:
    return _INDICE_CATALOGO_MONEDAS.get(codigo.strip().upper())


@dataclass(frozen=True)
class PlantillaCategoria:
    nombre: str
    flujo: str
    ambito: str
    grupo_presupuesto: str


PLANTILLAS_CATEGORIAS_BASE: tuple[PlantillaCategoria, ...] = (
    # Personal
    PlantillaCategoria("Vivienda / Alquiler", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Alimentación", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Electricidad y Agua", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Internet y Telefonía", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Transporte", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Salud", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Educación", "gasto", "personal", "necesidad"),
    PlantillaCategoria("Suscripciones", "gasto", "personal", "deseo"),
    PlantillaCategoria("Ocio", "gasto", "personal", "deseo"),
    PlantillaCategoria("Salario", "ingreso", "personal", "operativo"),
    PlantillaCategoria("Ingresos Extra", "ingreso", "personal", "operativo"),
    PlantillaCategoria("Fondo de Emergencia", "ahorro", "personal", "ahorro"),
    # Negocio
    PlantillaCategoria("Ventas", "ingreso", "negocio", "operativo"),
    PlantillaCategoria("Servicios Comerciales", "ingreso", "negocio", "operativo"),
    PlantillaCategoria("Nómina", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Alquiler Local", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Inventario y Mercancía", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Proveedores", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Impuestos", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Publicidad", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Logística", "gasto", "negocio", "operativo"),
    PlantillaCategoria("Mantenimiento", "gasto", "negocio", "operativo"),
)


def listar_plantillas_categorias(
    ambito: str | None = None,
    flujo: str | None = None,
) -> list[PlantillaCategoria]:
    ambito_limpio = ambito.strip().lower() if ambito else ""
    flujo_limpio = flujo.strip().lower() if flujo else ""
    resultado: list[PlantillaCategoria] = []
    for plantilla in PLANTILLAS_CATEGORIAS_BASE:
        if ambito_limpio and plantilla.ambito != ambito_limpio:
            continue
        if flujo_limpio and plantilla.flujo != flujo_limpio:
            continue
        resultado.append(plantilla)
    return resultado


FRECUENCIAS_RECURRENCIA_VALIDAS = (
    "ninguna",
    "fecha_unica",
    "mensual",
    "quincenal",
    "semanal",
    "bimestral",
    "trimestral",
    "anual",
    "personalizado",
)

ETIQUETAS_FRECUENCIA_RECURRENCIA: dict[str, str] = {
    "ninguna": "Sin fecha agendada",
    "fecha_unica": "Fecha fija única",
    "mensual": "Mensual",
    "quincenal": "Quincenal",
    "semanal": "Semanal",
    "bimestral": "Bimestral",
    "trimestral": "Trimestral",
    "anual": "Anual",
    "personalizado": "Personalizado (cuotas)",
}

NOMBRES_DIAS_SEMANA = (
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
)


def _calcular_dias_quincena(dia_inicial: int, ultimo_dia_mes: int) -> tuple[int, int]:
    d1 = min(max(1, int(dia_inicial)), 15)
    if d1 == 1:
        d2 = min(15, ultimo_dia_mes)
    elif d1 == 15:
        d2 = ultimo_dia_mes
    else:
        d2 = min(d1 + 15, ultimo_dia_mes)
    return d1, d2


def _extraer_monto_cuota_texto(bruto: object) -> str:
    if bruto is None:
        return ""
    texto = str(bruto).strip().replace(" ", "")
    if not texto:
        return ""
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".") if texto.rfind(",") > texto.rfind(".") else texto.replace(",", "")
    elif texto.count(",") == 1:
        texto = texto.replace(",", ".")
    elif texto.count(".") > 1 or texto.count(",") > 1:
        texto = texto.replace(".", "").replace(",", "")
    try:
        valor = Decimal(texto).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"Monto de cuota inválido: {bruto}") from error
    return str(valor) if valor > Decimal("0.00") else ""


def _parsear_origen_cuotas(
    valor: str | list[dict[str, object]] | None,
) -> list[object]:
    if valor is None:
        return []
    if isinstance(valor, list):
        return valor
    texto = str(valor).strip()
    if not texto:
        return []
    try:
        crudo = json.loads(texto, parse_float=Decimal)
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise ValueError("El formato de las cuotas personalizadas es inválido.") from error
    if not isinstance(crudo, list):
        raise ValueError("Las cuotas personalizadas deben ser una lista.")
    return crudo


def _normalizar_elemento_cuota(item: object) -> dict[str, str]:
    if isinstance(item, dict):
        fecha_raw = str(item.get("fecha") or "").strip()[:10]
        monto_raw = item.get("monto")
    else:
        fecha_raw = str(item).strip()[:10]
        monto_raw = ""
    if not fecha_raw:
        raise ValueError("Cada cuota personalizada requiere una fecha válida.")
    fecha_valida = date.fromisoformat(fecha_raw).isoformat()
    return {"fecha": fecha_valida, "monto": _extraer_monto_cuota_texto(monto_raw)}


def normalizar_cuotas_personalizadas(
    valor: str | list[dict[str, object]] | None,
) -> list[dict[str, object]]:
    """Valida, ordena cronológicamente y renumera un plan de cuotas con fechas exactas."""
    items_brutos = _parsear_origen_cuotas(valor)
    if not items_brutos:
        return []
    normalizados: list[dict[str, str]] = []
    fechas_vistas: set[str] = set()
    for item in items_brutos:
        cuota_limpia = _normalizar_elemento_cuota(item)
        fecha_iso = cuota_limpia["fecha"]
        if fecha_iso in fechas_vistas:
            raise ValueError("Cada cuota personalizada debe tener una fecha de pago distinta.")
        fechas_vistas.add(fecha_iso)
        normalizados.append(cuota_limpia)
    normalizados.sort(key=lambda c: c["fecha"])
    return [
        {"cuota": idx, "fecha": entry["fecha"], "monto": entry["monto"]}
        for idx, entry in enumerate(normalizados, start=1)
    ]


def serializar_cuotas_personalizadas(
    cuotas: str | list[dict[str, object]] | None,
) -> str:
    """Serializa el plan de cuotas normalizado a JSON compacto o cadena vacía."""
    lista = normalizar_cuotas_personalizadas(cuotas)
    if not lista:
        return ""
    return json.dumps(lista, ensure_ascii=False)


def repartir_monto_en_cuotas(
    monto_total: Decimal | str,
    cantidad: int,
    decimales: int = 2,
) -> list[Decimal]:
    """Divide exactamente un monto total entre N cuotas con ROUND_HALF_UP y ajuste final."""
    n = max(1, int(cantidad))
    dec = max(0, min(6, int(decimales)))
    cuant = Decimal("1") if dec == 0 else Decimal(f"0.{'0' * (dec - 1)}1")
    total_dec = Decimal(str(monto_total)).quantize(cuant, rounding=ROUND_HALF_UP)
    if total_dec <= Decimal("0"):
        cero = Decimal("0").quantize(cuant, rounding=ROUND_HALF_UP)
        return [cero for _ in range(n)]
    cuota_base = (total_dec / Decimal(n)).quantize(cuant, rounding=ROUND_HALF_UP)
    cuotas = [cuota_base for _ in range(n)]
    suma_previas = sum(cuotas[:-1], Decimal("0").quantize(cuant, rounding=ROUND_HALF_UP))
    cuotas[-1] = (total_dec - suma_previas).quantize(cuant, rounding=ROUND_HALF_UP)
    return cuotas


def _sumar_meses_con_dia(anio: int, mes: int, delta_meses: int, dia_objetivo: int) -> date:
    indice_total = (anio * 12) + (mes - 1) + delta_meses
    nuevo_anio = indice_total // 12
    nuevo_mes = (indice_total % 12) + 1
    ultimo = calendar.monthrange(nuevo_anio, nuevo_mes)[1]
    dia_real = ultimo if dia_objetivo >= 31 else min(max(1, dia_objetivo), ultimo)
    return date(nuevo_anio, nuevo_mes, dia_real)


def _generar_fechas_quincenal(fecha_inicio: date, dia_base: int, cantidad: int) -> list[date]:
    fechas: list[date] = []
    anio, mes = fecha_inicio.year, fecha_inicio.month
    while len(fechas) < cantidad:
        ultimo = calendar.monthrange(anio, mes)[1]
        d1, d2 = _calcular_dias_quincena(dia_base, ultimo)
        for d in (d1, d2):
            candidata = date(anio, mes, d)
            if candidata >= fecha_inicio and len(fechas) < cantidad:
                fechas.append(candidata)
        mes += 1
        if mes > 12:
            mes = 1
            anio += 1
    return fechas


def _generar_fechas_semanal(fecha_inicio: date, dia_semana: int, cantidad: int) -> list[date]:
    objetivo = min(max(1, dia_semana), 7)
    desplazamiento = (objetivo - fecha_inicio.isoweekday()) % 7
    primera = fecha_inicio + timedelta(days=desplazamiento)
    return [primera + timedelta(days=7 * i) for i in range(cantidad)]


def _generar_fechas_paso_meses(
    fecha_inicio: date,
    dia_objetivo: int,
    paso_meses: int,
    cantidad: int,
) -> list[date]:
    fechas: list[date] = []
    salto = 0
    while len(fechas) < cantidad:
        candidata = _sumar_meses_con_dia(fecha_inicio.year, fecha_inicio.month, salto, dia_objetivo)
        if candidata >= fecha_inicio:
            fechas.append(candidata)
        salto += paso_meses
    return fechas


def generar_fechas_frecuencia(
    frecuencia: str,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
    fecha_inicio: date,
    cantidad: int,
) -> list[date]:
    """Genera N fechas consecutivas a partir de fecha_inicio según la frecuencia constante."""
    n = max(1, min(120, int(cantidad)))
    frec = (frecuencia or "mensual").strip().lower()
    dia_base = int(dia_vencimiento) if dia_vencimiento and int(dia_vencimiento) > 0 else fecha_inicio.day
    if frec == "semanal":
        return _generar_fechas_semanal(fecha_inicio, dia_vencimiento or fecha_inicio.isoweekday(), n)
    if frec == "quincenal":
        return _generar_fechas_quincenal(fecha_inicio, dia_base, n)
    if frec == "bimestral":
        return _generar_fechas_paso_meses(fecha_inicio, dia_base, 2, n)
    if frec == "trimestral":
        return _generar_fechas_paso_meses(fecha_inicio, dia_base, 3, n)
    if frec == "anual":
        mes_base = min(max(1, int(mes_recurrencia or fecha_inicio.month)), 12)
        inicio_anual = date(fecha_inicio.year, mes_base, min(dia_base, calendar.monthrange(fecha_inicio.year, mes_base)[1]))
        if inicio_anual < fecha_inicio:
            siguiente_anio = fecha_inicio.year + 1
            inicio_anual = date(siguiente_anio, mes_base, min(dia_base, calendar.monthrange(siguiente_anio, mes_base)[1]))
        return _generar_fechas_paso_meses(inicio_anual, dia_base, 12, n)
    return _generar_fechas_paso_meses(fecha_inicio, dia_base, 1, n)


def _entero_rango(valor: int | None, maximo: int, mensaje_error: str) -> int:
    resultado = 1 if valor is None or int(valor) == 0 else int(valor)
    if not 1 <= resultado <= maximo:
        raise ValueError(mensaje_error)
    return resultado


def _normalizar_frecuencia_simple(
    frec_limpia: str,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
) -> tuple[str, int | None, int | None]:
    if frec_limpia == "ninguna":
        return "ninguna", None, None
    if frec_limpia == "semanal":
        return "semanal", _entero_rango(
            dia_vencimiento, 7, "En recurrencia semanal el día debe estar entre 1 (lunes) y 7 (domingo)."
        ), None
    if frec_limpia == "quincenal":
        return "quincenal", _entero_rango(
            dia_vencimiento, 15, "En recurrencia quincenal el día inicial debe estar entre 1 y 15."
        ), None
    dia_val = _entero_rango(dia_vencimiento, 31, "El día de vencimiento debe estar entre 1 y 31.")
    if frec_limpia == "mensual":
        return "mensual", dia_val, None
    mes_val = _entero_rango(mes_recurrencia, 12, "El mes de recurrencia debe estar entre 1 y 12.")
    return frec_limpia, dia_val, mes_val


def normalizar_recurrencia_categoria(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None = None,
) -> tuple[str, int | None, int | None]:
    frec_limpia = (frecuencia or "").strip().lower()
    if not frec_limpia:
        frec_limpia = "mensual" if (dia_vencimiento is not None and int(dia_vencimiento) > 0) else "ninguna"
    if frec_limpia not in FRECUENCIAS_RECURRENCIA_VALIDAS:
        raise ValueError(
            "La frecuencia de recurrencia debe ser ninguna, fecha_unica, mensual, quincenal, "
            "semanal, bimestral, trimestral, anual o personalizado."
        )
    if frec_limpia in ("fecha_unica", "personalizado"):
        return frec_limpia, None, None
    return _normalizar_frecuencia_simple(frec_limpia, dia_vencimiento, mes_recurrencia)


def normalizar_programacion_pago(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None = None,
    fechas_personalizadas: str | list[dict[str, object]] | None = "",
) -> tuple[str, int | None, int | None, str]:
    """Normaliza una regla de agendamiento: fija, frecuencia constante o cuotas personalizadas."""
    frec_limpia = (frecuencia or "").strip().lower()
    if not frec_limpia:
        if fechas_personalizadas:
            frec_limpia = "personalizado"
        elif dia_vencimiento is not None and int(dia_vencimiento) > 0:
            frec_limpia = "mensual"
        else:
            frec_limpia = "ninguna"
    if frec_limpia == "fecha_unica":
        cuotas = normalizar_cuotas_personalizadas(fechas_personalizadas)
        if not cuotas:
            raise ValueError("Selecciona la fecha fija del pago.")
        unica = [{"cuota": 1, "fecha": cuotas[0]["fecha"], "monto": cuotas[0]["monto"]}]
        return "fecha_unica", None, None, json.dumps(unica, ensure_ascii=False)
    if frec_limpia == "personalizado":
        cuotas = normalizar_cuotas_personalizadas(fechas_personalizadas)
        if not cuotas:
            raise ValueError("Configura al menos una cuota con su fecha en el plan personalizado.")
        return "personalizado", None, None, json.dumps(cuotas, ensure_ascii=False)
    frec_norm, dia_norm, mes_norm = normalizar_recurrencia_categoria(
        frec_limpia, dia_vencimiento, mes_recurrencia
    )
    return frec_norm, dia_norm, mes_norm, ""


def obtener_ocurrencia_programada_en_fecha(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
    fechas_personalizadas: str | None,
    fecha_obj: date,
) -> dict[str, object] | None:
    """Devuelve información de cuota/vencimiento si el pago cae en fecha_obj."""
    frec_limpia = (frecuencia or "").strip().lower()
    if frec_limpia in ("fecha_unica", "personalizado") or (not frec_limpia and fechas_personalizadas):
        try:
            cuotas = normalizar_cuotas_personalizadas(fechas_personalizadas)
        except ValueError:
            return None
        fecha_iso = fecha_obj.isoformat()
        total = len(cuotas)
        for item in cuotas:
            if str(item["fecha"]) == fecha_iso:
                modo = frec_limpia if frec_limpia in ("fecha_unica", "personalizado") else "personalizado"
                return {
                    "cuota": int(item["cuota"]),
                    "total": total,
                    "monto": str(item["monto"]),
                    "modo": modo,
                }
        return None
    if _frecuencia_constante_vence(frec_limpia, dia_vencimiento, mes_recurrencia, fecha_obj):
        modo = "mensual" if frec_limpia in ("", "ninguna") else frec_limpia
        return {"cuota": None, "total": None, "monto": "", "modo": modo}
    return None


def _frecuencia_constante_vence(
    frecuencia: str,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
    fecha_obj: date,
) -> bool:
    if dia_vencimiento is None or int(dia_vencimiento) <= 0:
        return False
    frec_limpia = "mensual" if frecuencia in ("", "ninguna") else frecuencia
    ultimo_dia = calendar.monthrange(fecha_obj.year, fecha_obj.month)[1]
    dia_num = int(dia_vencimiento)
    if frec_limpia == "mensual":
        return fecha_obj.day == min(max(1, dia_num), ultimo_dia)
    if frec_limpia == "quincenal":
        d1, d2 = _calcular_dias_quincena(dia_num, ultimo_dia)
        return fecha_obj.day in (d1, d2)
    if frec_limpia == "semanal":
        return fecha_obj.isoweekday() == min(max(1, dia_num), 7)
    mes_base = int(mes_recurrencia or 1)
    if not 1 <= mes_base <= 12:
        mes_base = 1
    dia_objetivo = min(max(1, dia_num), ultimo_dia)
    if frec_limpia == "bimestral":
        return ((fecha_obj.month - mes_base) % 2 == 0) and fecha_obj.day == dia_objetivo
    if frec_limpia == "trimestral":
        return ((fecha_obj.month - mes_base) % 3 == 0) and fecha_obj.day == dia_objetivo
    if frec_limpia == "anual":
        return fecha_obj.month == mes_base and fecha_obj.day == dia_objetivo
    return False


def categoria_vence_en_fecha(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
    fecha_obj: date,
    fechas_personalizadas: str = "",
) -> bool:
    return (
        obtener_ocurrencia_programada_en_fecha(
            frecuencia,
            dia_vencimiento,
            mes_recurrencia,
            fechas_personalizadas,
            fecha_obj,
        )
        is not None
    )


def rango_periodo_recurrencia(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    fecha_obj: date,
) -> tuple[str, str]:
    frec_limpia = (frecuencia or "").strip().lower()
    if frec_limpia in ("fecha_unica", "personalizado"):
        fecha_iso = fecha_obj.isoformat()
        return fecha_iso, fecha_iso
    if frec_limpia in ("", "ninguna"):
        frec_limpia = "mensual"

    if frec_limpia == "semanal":
        lunes = fecha_obj - timedelta(days=fecha_obj.isoweekday() - 1)
        domingo = lunes + timedelta(days=6)
        return lunes.isoformat(), domingo.isoformat()

    ultimo_dia = calendar.monthrange(fecha_obj.year, fecha_obj.month)[1]
    if frec_limpia == "quincenal":
        dia_base = int(dia_vencimiento) if dia_vencimiento and int(dia_vencimiento) > 0 else 1
        d1, d2 = _calcular_dias_quincena(dia_base, ultimo_dia)
        if fecha_obj.day < d2:
            return (
                date(fecha_obj.year, fecha_obj.month, 1).isoformat(),
                date(fecha_obj.year, fecha_obj.month, max(d1, d2 - 1)).isoformat(),
            )
        return (
            date(fecha_obj.year, fecha_obj.month, d2).isoformat(),
            date(fecha_obj.year, fecha_obj.month, ultimo_dia).isoformat(),
        )

    if frec_limpia == "anual":
        return f"{fecha_obj.year:04d}-01-01", f"{fecha_obj.year:04d}-12-31"

    return (
        f"{fecha_obj.year:04d}-{fecha_obj.month:02d}-01",
        f"{fecha_obj.year:04d}-{fecha_obj.month:02d}-{ultimo_dia:02d}",
    )


def _formatear_fecha_corta_latam(fecha_iso: str) -> str:
    try:
        f = date.fromisoformat(str(fecha_iso)[:10])
    except ValueError:
        return str(fecha_iso)
    return f"{f.day:02d}/{f.month:02d}/{f.year}"


def _describir_cuotas_personalizadas(frec_limpia: str, fechas_personalizadas: str) -> str:
    try:
        cuotas = normalizar_cuotas_personalizadas(fechas_personalizadas)
    except ValueError:
        return "Personalizado"
    if not cuotas:
        return "—"
    if frec_limpia == "fecha_unica":
        return f"Fecha fija · {_formatear_fecha_corta_latam(str(cuotas[0]['fecha']))}"
    if len(cuotas) == 1:
        return f"Personalizado · 1 fecha ({_formatear_fecha_corta_latam(str(cuotas[0]['fecha']))})"
    hoy_iso = date.today().isoformat()
    proxima = next((str(c["fecha"]) for c in cuotas if str(c["fecha"]) >= hoy_iso), str(cuotas[0]["fecha"]))
    return f"Personalizado · {len(cuotas)} cuotas (próx. {_formatear_fecha_corta_latam(proxima)})"


def _describir_frecuencia_constante(frec_limpia: str, dia_num: int, mes_recurrencia: int | None) -> str:
    if frec_limpia == "mensual":
        if dia_num == 1:
            return "Mensual · todos los 1.º"
        return "Mensual · fin de mes" if dia_num == 31 else f"Mensual · día {dia_num}"
    if frec_limpia == "quincenal":
        d1 = min(max(1, dia_num), 15)
        return "Quincenal · día 15 y fin de mes" if d1 == 15 else f"Quincenal · días {d1} y {d1 + 14 if d1 == 1 else d1 + 15}"
    if frec_limpia == "semanal":
        return f"Semanal · cada {NOMBRES_DIAS_SEMANA[min(max(1, dia_num), 7) - 1]}"
    if frec_limpia == "anual":
        mes_num = min(max(1, int(mes_recurrencia or 1)), 12)
        return f"Anual · {dia_num:02d}/{mes_num:02d}"
    etiquetas_mes = {"bimestral": "Bimestral", "trimestral": "Trimestral"}
    if frec_limpia in etiquetas_mes:
        return f"{etiquetas_mes[frec_limpia]} · día {dia_num}"
    return "—"


def describir_recurrencia_categoria(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None = None,
    fechas_personalizadas: str = "",
) -> str:
    frec_limpia = (frecuencia or "").strip().lower()
    if frec_limpia in ("fecha_unica", "personalizado") or (not frec_limpia and fechas_personalizadas):
        return _describir_cuotas_personalizadas(frec_limpia or "personalizado", fechas_personalizadas)
    if dia_vencimiento is None or int(dia_vencimiento) <= 0:
        return "—"
    modo = "mensual" if frec_limpia in ("", "ninguna") else frec_limpia
    return _describir_frecuencia_constante(modo, int(dia_vencimiento), mes_recurrencia)


__all__ = [
    "CATALOGO_MONEDAS_MUNDIAL",
    "ETIQUETAS_FRECUENCIA_RECURRENCIA",
    "FRECUENCIAS_RECURRENCIA_VALIDAS",
    "MonedaCatalogo",
    "NOMBRES_DIAS_SEMANA",
    "PLANTILLAS_CATEGORIAS_BASE",
    "PlantillaCategoria",
    "buscar_moneda_catalogo",
    "categoria_vence_en_fecha",
    "describir_recurrencia_categoria",
    "generar_fechas_frecuencia",
    "listar_catalogo_monedas",
    "listar_plantillas_categorias",
    "normalizar_cuotas_personalizadas",
    "normalizar_programacion_pago",
    "normalizar_recurrencia_categoria",
    "obtener_ocurrencia_programada_en_fecha",
    "rango_periodo_recurrencia",
    "repartir_monto_en_cuotas",
    "serializar_cuotas_personalizadas",
]
