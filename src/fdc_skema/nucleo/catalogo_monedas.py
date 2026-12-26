"""Catálogo mundial de monedas, plantillas de categorías y motor de recurrencia."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta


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
    "mensual",
    "quincenal",
    "semanal",
    "bimestral",
    "trimestral",
    "anual",
)

ETIQUETAS_FRECUENCIA_RECURRENCIA: dict[str, str] = {
    "ninguna": "Puntual (sin recurrencia)",
    "mensual": "Mensual",
    "quincenal": "Quincenal",
    "semanal": "Semanal",
    "bimestral": "Bimestral",
    "trimestral": "Trimestral",
    "anual": "Anual",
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


def normalizar_recurrencia_categoria(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None = None,
) -> tuple[str, int | None, int | None]:
    frec_limpia = (frecuencia or "").strip().lower()
    if not frec_limpia:
        if dia_vencimiento is not None and int(dia_vencimiento) > 0:
            frec_limpia = "mensual"
        else:
            frec_limpia = "ninguna"

    if frec_limpia not in FRECUENCIAS_RECURRENCIA_VALIDAS:
        raise ValueError(
            "La frecuencia de recurrencia debe ser ninguna, mensual, quincenal, "
            "semanal, bimestral, trimestral o anual."
        )

    if frec_limpia == "ninguna":
        return "ninguna", None, None

    if frec_limpia == "semanal":
        dia_val = 1 if dia_vencimiento is None or int(dia_vencimiento) == 0 else int(dia_vencimiento)
        if not 1 <= dia_val <= 7:
            raise ValueError("En recurrencia semanal el día debe estar entre 1 (lunes) y 7 (domingo).")
        return "semanal", dia_val, None

    if frec_limpia == "quincenal":
        dia_val = 1 if dia_vencimiento is None or int(dia_vencimiento) == 0 else int(dia_vencimiento)
        if not 1 <= dia_val <= 15:
            raise ValueError("En recurrencia quincenal el día inicial debe estar entre 1 y 15.")
        return "quincenal", dia_val, None

    dia_val = 1 if dia_vencimiento is None or int(dia_vencimiento) == 0 else int(dia_vencimiento)
    if not 1 <= dia_val <= 31:
        raise ValueError("El día de vencimiento debe estar entre 1 y 31.")

    if frec_limpia == "mensual":
        return "mensual", dia_val, None

    mes_val = 1 if mes_recurrencia is None or int(mes_recurrencia) == 0 else int(mes_recurrencia)
    if not 1 <= mes_val <= 12:
        raise ValueError("El mes de recurrencia debe estar entre 1 y 12.")
    return frec_limpia, dia_val, mes_val


def categoria_vence_en_fecha(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None,
    fecha_obj: date,
) -> bool:
    if dia_vencimiento is None or int(dia_vencimiento) <= 0:
        return False

    frec_limpia = (frecuencia or "").strip().lower()
    if frec_limpia in ("", "ninguna"):
        frec_limpia = "mensual"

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


def rango_periodo_recurrencia(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    fecha_obj: date,
) -> tuple[str, str]:
    frec_limpia = (frecuencia or "").strip().lower()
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


def describir_recurrencia_categoria(
    frecuencia: str | None,
    dia_vencimiento: int | None,
    mes_recurrencia: int | None = None,
) -> str:
    if dia_vencimiento is None or int(dia_vencimiento) <= 0:
        return "—"

    frec_limpia = (frecuencia or "").strip().lower()
    if frec_limpia in ("", "ninguna"):
        frec_limpia = "mensual"

    dia_num = int(dia_vencimiento)
    if frec_limpia == "mensual":
        return f"Mensual · día {dia_num}"
    if frec_limpia == "quincenal":
        d1 = min(max(1, dia_num), 15)
        if d1 == 15:
            return "Quincenal · día 15 y fin de mes"
        return f"Quincenal · días {d1} y {d1 + 14 if d1 == 1 else d1 + 15}"
    if frec_limpia == "semanal":
        indice = min(max(1, dia_num), 7) - 1
        return f"Semanal · cada {NOMBRES_DIAS_SEMANA[indice]}"
    if frec_limpia == "bimestral":
        return f"Bimestral · día {dia_num}"
    if frec_limpia == "trimestral":
        return f"Trimestral · día {dia_num}"
    if frec_limpia == "anual":
        mes_num = min(max(1, int(mes_recurrencia or 1)), 12)
        return f"Anual · {dia_num:02d}/{mes_num:02d}"
    return "—"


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
    "listar_catalogo_monedas",
    "listar_plantillas_categorias",
    "normalizar_recurrencia_categoria",
    "rango_periodo_recurrencia",
]
