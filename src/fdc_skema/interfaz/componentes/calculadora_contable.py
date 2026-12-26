"""Calculadora contable y financiera profesional con aritmética Decimal pura."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes

CERO = Decimal("0")
UNO = Decimal("1")
CIEN = Decimal("100")


class ErrorExpresionContable(ValueError):
    """Expresión o cálculo contable inválido."""


@dataclass(frozen=True)
class _Token:
    tipo: str
    valor: str


def _cuantizar(valor: Decimal, decimales: int) -> Decimal:
    paso = Decimal("1").scaleb(-max(0, min(8, int(decimales))))
    return valor.quantize(paso, rounding=ROUND_HALF_UP)


def _formatear_decimal(valor: Decimal, decimales: int) -> str:
    cuantizado = _cuantizar(valor, decimales)
    texto = f"{cuantizado:,.{max(0, min(8, int(decimales)))}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _parsear_numero_usuario(texto: str) -> Decimal:
    limpio = texto.strip().replace(" ", "").replace("−", "-")
    if not limpio:
        return CERO
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        limpio = limpio.replace(",", ".")
    try:
        valor = Decimal(limpio)
    except InvalidOperation as error:
        raise ErrorExpresionContable(f"Número inválido: '{texto}'.") from error
    if not valor.is_finite():
        raise ErrorExpresionContable("El resultado numérico no es finito.")
    return valor


def _tokenizar(expresion: str) -> list[_Token]:
    normalizada = (
        expresion.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("√", "raiz")
        .replace(" ", "")
    )
    if not normalizada:
        raise ErrorExpresionContable("Introduce una operación.")

    tokens: list[_Token] = []
    i = 0
    largo = len(normalizada)
    while i < largo:
        ch = normalizada[i]
        if ch.isdigit() or ch in (".", ","):
            inicio = i
            i += 1
            while i < largo and (normalizada[i].isdigit() or normalizada[i] in (".", ",")):
                i += 1
            crudo_orig = normalizada[inicio:i]
            if "," in crudo_orig and "." in crudo_orig:
                if crudo_orig.rfind(",") > crudo_orig.rfind("."):
                    if crudo_orig.count(",") > 1:
                        raise ErrorExpresionContable("Formato numérico con separador repetido.")
                    crudo = crudo_orig.replace(".", "").replace(",", ".")
                else:
                    if crudo_orig.count(".") > 1:
                        raise ErrorExpresionContable("Formato numérico con separador repetido.")
                    crudo = crudo_orig.replace(",", "")
            elif "," in crudo_orig:
                if crudo_orig.count(",") > 1:
                    raise ErrorExpresionContable("Formato numérico con separador repetido.")
                crudo = crudo_orig.replace(",", ".")
            elif crudo_orig.count(".") > 1:
                grupos = crudo_orig.split(".")
                if not grupos[0].isdigit() or any(len(g) != 3 or not g.isdigit() for g in grupos[1:]):
                    raise ErrorExpresionContable("Formato numérico con separador repetido.")
                crudo = "".join(grupos)
            else:
                crudo = crudo_orig
            if crudo == ".":
                raise ErrorExpresionContable("Separador decimal sin dígitos.")
            tokens.append(_Token("NUM", crudo))
            continue

        if ch.isalpha():
            inicio = i
            i += 1
            while i < largo and normalizada[i].isalpha():
                i += 1
            nombre = normalizada[inicio:i].lower()
            if nombre not in ("raiz", "ln", "log", "exp", "abs"):
                raise ErrorExpresionContable(f"Función desconocida: '{nombre}'.")
            tokens.append(_Token("FUNC", nombre))
            continue

        if ch == "*" and i + 1 < largo and normalizada[i + 1] == "*":
            tokens.append(_Token("OP", "^"))
            i += 2
            continue

        if ch in "+-*/^":
            tokens.append(_Token("OP", ch))
            i += 1
            continue

        if ch == "%":
            tokens.append(_Token("PCT", "%"))
            i += 1
            continue

        if ch == "(":
            tokens.append(_Token("PAR_IZQ", ch))
            i += 1
            continue

        if ch == ")":
            tokens.append(_Token("PAR_DER", ch))
            i += 1
            continue

        raise ErrorExpresionContable(f"Carácter no permitido: '{ch}'.")

    return tokens


class _AnalizadorDecimal:
    """Analizador recursivo descendente con porcentajes contables contextuales."""

    def __init__(self, tokens: list[_Token]) -> None:
        self._tokens = tokens
        self._pos = 0

    def _actual(self) -> _Token | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _avanzar(self) -> _Token:
        token = self._tokens[self._pos]
        self._pos += 1
        return token

    def analizar(self) -> Decimal:
        resultado = self._expresion()
        if self._actual() is not None:
            raise ErrorExpresionContable("Sobra contenido al final de la expresión.")
        if not resultado.is_finite():
            raise ErrorExpresionContable("El resultado numérico no es finito.")
        return resultado

    def _expresion(self) -> Decimal:
        izquierda, _es_pct = self._termino()
        while True:
            tok = self._actual()
            if tok is not None and tok.tipo == "OP" and tok.valor in ("+", "-"):
                op = self._avanzar().valor
                derecha, era_pct = self._termino()
                if era_pct:
                    ajuste = izquierda * (derecha / CIEN)
                    izquierda = izquierda + ajuste if op == "+" else izquierda - ajuste
                else:
                    izquierda = izquierda + derecha if op == "+" else izquierda - derecha
                continue
            break
        return izquierda

    def _termino(self) -> tuple[Decimal, bool]:
        izquierda, era_pct_izq = self._potencia()
        solo_pct = era_pct_izq
        while True:
            tok = self._actual()
            if tok is not None and tok.tipo == "OP" and tok.valor in ("*", "/"):
                op = self._avanzar().valor
                derecha, era_pct_der = self._potencia()
                solo_pct = False
                if op == "*":
                    valor_der = derecha / CIEN if era_pct_der else derecha
                    if era_pct_izq:
                        izquierda = (izquierda / CIEN) * valor_der
                        era_pct_izq = False
                    else:
                        izquierda = izquierda * valor_der
                else:
                    valor_der = derecha / CIEN if era_pct_der else derecha
                    if valor_der == CERO:
                        raise ErrorExpresionContable("No es posible dividir entre cero.")
                    if era_pct_izq:
                        izquierda = (izquierda / CIEN) / valor_der
                        era_pct_izq = False
                    else:
                        izquierda = izquierda / valor_der
                continue
            break
        if solo_pct:
            return izquierda, True
        return (izquierda / CIEN if era_pct_izq else izquierda), False

    def _potencia(self) -> tuple[Decimal, bool]:
        base, era_pct = self._unario()
        tok = self._actual()
        if tok is not None and tok.tipo == "OP" and tok.valor == "^":
            self._avanzar()
            exp_val, exp_pct = self._potencia()
            exponente = exp_val / CIEN if exp_pct else exp_val
            if era_pct:
                base = base / CIEN
            if exponente == exponente.to_integral_value() and abs(exponente) <= Decimal("1000"):
                return base ** int(exponente), False
            if base <= CERO:
                raise ErrorExpresionContable("Potencia fraccionaria requiere base positiva.")
            return (base.ln() * exponente).exp(), False
        return base, era_pct

    def _unario(self) -> tuple[Decimal, bool]:
        tok = self._actual()
        if tok is not None and tok.tipo == "OP" and tok.valor in ("+", "-"):
            op = self._avanzar().valor
            valor, era_pct = self._unario()
            return (-valor if op == "-" else valor), era_pct
        return self._primario()

    def _primario(self) -> tuple[Decimal, bool]:
        tok = self._actual()
        if tok is None:
            raise ErrorExpresionContable("Expresión incompleta.")

        if tok.tipo == "NUM":
            self._avanzar()
            try:
                valor = Decimal(tok.valor)
            except InvalidOperation as error:
                raise ErrorExpresionContable(f"Número inválido: '{tok.valor}'.") from error
            if self._actual() is not None and self._actual().tipo == "PCT":
                self._avanzar()
                return valor, True
            return valor, False

        if tok.tipo == "FUNC":
            nombre = self._avanzar().valor
            siguiente = self._actual()
            if siguiente is not None and siguiente.tipo == "PAR_IZQ":
                self._avanzar()
                argumento = self._expresion()
                cierre = self._actual()
                if cierre is None or cierre.tipo != "PAR_DER":
                    raise ErrorExpresionContable("Falta cerrar paréntesis en función.")
                self._avanzar()
            else:
                arg_raw, arg_pct = self._unario()
                argumento = arg_raw / CIEN if arg_pct else arg_raw
            resultado = _aplicar_funcion(nombre, argumento)
            if self._actual() is not None and self._actual().tipo == "PCT":
                self._avanzar()
                return resultado, True
            return resultado, False

        if tok.tipo == "PAR_IZQ":
            self._avanzar()
            valor = self._expresion()
            cierre = self._actual()
            if cierre is None or cierre.tipo != "PAR_DER":
                raise ErrorExpresionContable("Falta cerrar paréntesis.")
            self._avanzar()
            if self._actual() is not None and self._actual().tipo == "PCT":
                self._avanzar()
                return valor, True
            return valor, False

        raise ErrorExpresionContable(f"Token inesperado: '{tok.valor}'.")


def _aplicar_funcion(nombre: str, x: Decimal) -> Decimal:
    if nombre == "raiz":
        if x < CERO:
            raise ErrorExpresionContable("No existe raíz real de un número negativo.")
        return x.sqrt()
    if nombre == "ln":
        if x <= CERO:
            raise ErrorExpresionContable("El logaritmo natural requiere un valor positivo.")
        return x.ln()
    if nombre == "log":
        if x <= CERO:
            raise ErrorExpresionContable("El logaritmo base 10 requiere un valor positivo.")
        return x.log10()
    if nombre == "exp":
        if x > Decimal("500") or x < Decimal("-500"):
            raise ErrorExpresionContable("Exponente fuera de rango seguro.")
        return x.exp()
    if nombre == "abs":
        return abs(x)
    raise ErrorExpresionContable(f"Función no soportada: '{nombre}'.")


def evaluar_expresion_contable(expresion: str, decimales: int = 2) -> Decimal:
    """Evalúa expresiones matemáticas y contables con Decimal puro (sin eval ni float)."""
    tokens = _tokenizar(expresion)
    with localcontext() as ctx:
        ctx.prec = 28
        resultado = _AnalizadorDecimal(tokens).analizar()
        # Si el término superior era un porcentaje aislado (ej. '15%'), dividir entre 100
        if len(tokens) >= 2 and tokens[-1].tipo == "PCT" and not any(
            t.tipo == "OP" and t.valor in ("+", "-") for t in tokens
        ):
            if len(tokens) == 2 and tokens[0].tipo == "NUM":
                resultado = resultado / CIEN
        return _cuantizar(resultado, decimales)


def calcular_cuota_francesa_decimal(
    capital: Decimal,
    tasa_anual_pct: Decimal,
    meses: int,
    decimales: int = 2,
) -> tuple[Decimal, Decimal, Decimal]:
    """Devuelve (cuota_mensual, intereses_totales, total_pagado) con aritmética Decimal."""
    if capital <= CERO:
        raise ErrorExpresionContable("El capital debe ser mayor que cero.")
    if meses <= 0 or meses > 600:
        raise ErrorExpresionContable("El plazo en meses debe estar entre 1 y 600.")
    if tasa_anual_pct < CERO:
        raise ErrorExpresionContable("La tasa anual no puede ser negativa.")

    with localcontext() as ctx:
        ctx.prec = 28
        if tasa_anual_pct == CERO:
            cuota = _cuantizar(capital / Decimal(meses), decimales)
        else:
            tasa_mes = tasa_anual_pct / CIEN / Decimal("12")
            factor = UNO - ((UNO + tasa_mes) ** (-meses))
            cuota = _cuantizar((capital * tasa_mes) / factor, decimales)
        total = _cuantizar(cuota * Decimal(meses), decimales)
        intereses = _cuantizar(total - capital, decimales)
        return cuota, intereses, total


def calcular_interes_compuesto_decimal(
    capital: Decimal,
    tasa_anual_pct: Decimal,
    meses: int,
    decimales: int = 2,
) -> tuple[Decimal, Decimal]:
    """Devuelve (valor_futuro, intereses_ganados) con capitalización mensual."""
    if capital <= CERO:
        raise ErrorExpresionContable("El capital debe ser mayor que cero.")
    if meses <= 0 or meses > 600:
        raise ErrorExpresionContable("El plazo en meses debe estar entre 1 y 600.")
    if tasa_anual_pct < CERO:
        raise ErrorExpresionContable("La tasa anual no puede ser negativa.")

    with localcontext() as ctx:
        ctx.prec = 28
        tasa_mes = tasa_anual_pct / CIEN / Decimal("12")
        futuro = _cuantizar(capital * ((UNO + tasa_mes) ** meses), decimales)
        ganado = _cuantizar(futuro - capital, decimales)
        return futuro, ganado


class CalculadoraContable(QWidget):
    """Calculadora contable y financiera con cinta auditable, memorias e impuestos."""

    texto_para_nota = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        gestor_ajustes: GestorAjustes | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self._memoria: Decimal = CERO
        self._gran_total: Decimal = CERO
        self._ultimo_resultado: Decimal | None = None
        self._numero_linea: int = 0
        self._ultimo_texto_cinta: str = ""
        self._construir_interfaz()

    def _decimales_activos(self) -> int:
        return int(self.cmb_redondeo.currentData() or 2)

    def _impuesto_activo(self) -> Decimal:
        valor = _parsear_numero_usuario(self.ed_impuesto.text())
        if valor < CERO:
            raise ErrorExpresionContable("El impuesto no puede ser negativo.")
        return valor

    def _margen_activo(self) -> Decimal:
        valor = _parsear_numero_usuario(self.ed_margen.text())
        if valor < CERO or valor >= CIEN:
            raise ErrorExpresionContable("El margen comercial debe estar entre 0 y 99.99 %.")
        return valor

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(4)

        # Barra de parámetros contables
        barra_param = QHBoxLayout()
        barra_param.setSpacing(4)
        impuesto_ini = (
            str(self.gestor_ajustes.impuesto_predeterminado)
            if self.gestor_ajustes is not None
            else "16.00"
        )
        self.ed_impuesto = QLineEdit(impuesto_ini)
        self.ed_impuesto.setMaximumWidth(56)
        self.ed_impuesto.setToolTip("Porcentaje de impuesto (IVA / tributo)")
        self.ed_margen = QLineEdit("30.00")
        self.ed_margen.setMaximumWidth(56)
        self.ed_margen.setToolTip("Margen comercial sobre precio de venta (%)")
        self.cmb_redondeo = QComboBox()
        self.cmb_redondeo.addItem("2 dec", 2)
        self.cmb_redondeo.addItem("4 dec", 4)
        self.cmb_redondeo.addItem("6 dec", 6)

        barra_param.addWidget(QLabel("Imp%"))
        barra_param.addWidget(self.ed_impuesto)
        barra_param.addWidget(QLabel("Mrg%"))
        barra_param.addWidget(self.ed_margen)
        barra_param.addStretch(1)
        barra_param.addWidget(self.cmb_redondeo)
        raiz.addLayout(barra_param)

        # Divisor interno entre cinta auditable y controles/teclado
        self.divisor_calculadora = QSplitter(Qt.Orientation.Vertical)
        self.divisor_calculadora.setChildrenCollapsible(False)

        panel_cinta = QWidget()
        lay_cinta = QVBoxLayout(panel_cinta)
        lay_cinta.setContentsMargins(0, 0, 0, 0)
        lay_cinta.setSpacing(3)

        self.cinta = QPlainTextEdit()
        self.cinta.setReadOnly(True)
        self.cinta.setMinimumHeight(40)
        self.cinta.setPlaceholderText("Cinta de auditoría contable…")
        lay_cinta.addWidget(self.cinta, 1)

        fila_cinta_acc = QHBoxLayout()
        fila_cinta_acc.setSpacing(4)
        self.etiqueta_estado = QLabel("M: 0.00 | GT: 0.00")
        self.etiqueta_estado.setStyleSheet("font-size: 11px;")
        self.boton_copiar = QPushButton("Copiar")
        self.boton_a_notas = QPushButton("A notas")
        self.boton_limpiar_cinta = QPushButton("Limpiar")
        self.boton_copiar.clicked.connect(self._copiar_resultado)
        self.boton_a_notas.clicked.connect(self._enviar_a_notas)
        self.boton_limpiar_cinta.clicked.connect(self.limpiar_cinta)
        fila_cinta_acc.addWidget(self.etiqueta_estado, 1)
        fila_cinta_acc.addWidget(self.boton_copiar)
        fila_cinta_acc.addWidget(self.boton_a_notas)
        fila_cinta_acc.addWidget(self.boton_limpiar_cinta)
        lay_cinta.addLayout(fila_cinta_acc)

        # Panel inferior: visor + barra financiera + teclado contable
        panel_teclado = QWidget()
        lay_teclado = QVBoxLayout(panel_teclado)
        lay_teclado.setContentsMargins(0, 0, 0, 0)
        lay_teclado.setSpacing(4)

        self.pantalla_expresion = QLineEdit()
        self.pantalla_expresion.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.pantalla_expresion.setPlaceholderText("Ej: 1250 + 16%  |  raiz(144)  |  (800*1.16)^2")
        self.pantalla_expresion.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.pantalla_expresion.returnPressed.connect(self.evaluar)
        lay_teclado.addWidget(self.pantalla_expresion)

        self.panel_financiero = QFrame()
        self.panel_financiero.setFrameShape(QFrame.Shape.StyledPanel)
        lay_fin = QHBoxLayout(self.panel_financiero)
        lay_fin.setContentsMargins(5, 4, 5, 4)
        lay_fin.setSpacing(4)
        self.ed_fin_capital = QLineEdit()
        self.ed_fin_capital.setPlaceholderText("Capital")
        self.ed_fin_tasa = QLineEdit("18.00")
        self.ed_fin_tasa.setPlaceholderText("% Anual")
        self.ed_fin_tasa.setMaximumWidth(58)
        self.ed_fin_meses = QLineEdit("36")
        self.ed_fin_meses.setPlaceholderText("Meses")
        self.ed_fin_meses.setMaximumWidth(52)
        btn_cuota = QPushButton("Cuota")
        btn_compuesto = QPushButton("Interés C.")
        btn_cuota.clicked.connect(self.calcular_cuota_prestamo)
        btn_compuesto.clicked.connect(self.calcular_interes_compuesto)
        lay_fin.addWidget(self.ed_fin_capital, 1)
        lay_fin.addWidget(self.ed_fin_tasa)
        lay_fin.addWidget(self.ed_fin_meses)
        lay_fin.addWidget(btn_cuota)
        lay_fin.addWidget(btn_compuesto)
        self.panel_financiero.setVisible(False)
        lay_teclado.addWidget(self.panel_financiero)

        rejilla = QGridLayout()
        rejilla.setContentsMargins(0, 0, 0, 0)
        rejilla.setSpacing(3)

        botones: list[tuple[str, int, int, Callable[[], None], str]] = [
            ("+Imp", 0, 0, self.aplicar_mas_impuesto, "Sumar impuesto al monto actual"),
            ("-Imp", 0, 1, self.aplicar_menos_impuesto, "Desglosar base e impuesto incluido"),
            ("Margen", 0, 2, self.aplicar_margen, "Calcular precio de venta según margen %"),
            ("Δ%", 0, 3, self.aplicar_variacion_porcentual, "Variación % frente al resultado anterior"),
            ("Cuota", 0, 4, self._alternar_panel_financiero, "Mostrar cálculo de cuota e interés compuesto"),

            ("MC", 1, 0, self.memoria_limpiar, "Limpiar memoria"),
            ("MR", 1, 1, self.memoria_recuperar, "Insertar valor en memoria"),
            ("M+", 1, 2, self.memoria_sumar, "Sumar a memoria"),
            ("M-", 1, 3, self.memoria_restar, "Restar de memoria"),
            ("GT", 1, 4, self.mostrar_gran_total, "Mostrar e insertar Gran Total"),

            ("(", 2, 0, lambda: self._insertar("("), "Abrir paréntesis"),
            (")", 2, 1, lambda: self._insertar(")"), "Cerrar paréntesis"),
            ("^", 2, 2, lambda: self._insertar("^"), "Potencia"),
            ("√", 2, 3, lambda: self._insertar("raiz("), "Raíz cuadrada"),
            ("⌫", 2, 4, self._retroceder, "Borrar último carácter"),

            ("7", 3, 0, lambda: self._insertar("7"), ""),
            ("8", 3, 1, lambda: self._insertar("8"), ""),
            ("9", 3, 2, lambda: self._insertar("9"), ""),
            ("÷", 3, 3, lambda: self._insertar("/"), "División"),
            ("CA", 3, 4, self.limpiar_todo, "Limpiar entrada, memoria y GT"),

            ("4", 4, 0, lambda: self._insertar("4"), ""),
            ("5", 4, 1, lambda: self._insertar("5"), ""),
            ("6", 4, 2, lambda: self._insertar("6"), ""),
            ("×", 4, 3, lambda: self._insertar("*"), "Multiplicación"),
            ("%", 4, 4, lambda: self._insertar("%"), "Porcentaje contable"),

            ("1", 5, 0, lambda: self._insertar("1"), ""),
            ("2", 5, 1, lambda: self._insertar("2"), ""),
            ("3", 5, 2, lambda: self._insertar("3"), ""),
            ("−", 5, 3, lambda: self._insertar("-"), "Resta"),
            ("ln", 5, 4, lambda: self._insertar("ln("), "Logaritmo natural"),

            ("0", 6, 0, lambda: self._insertar("0"), ""),
            ("00", 6, 1, lambda: self._insertar("00"), ""),
            (",", 6, 2, lambda: self._insertar(","), "Coma decimal"),
            ("+", 6, 3, lambda: self._insertar("+"), "Suma"),
            ("=", 6, 4, self.evaluar, "Calcular resultado (Enter)"),
        ]
        for texto, fila, col, accion, ayuda in botones:
            btn = QPushButton(texto)
            btn.setObjectName("botonTeclaCalculadora")
            if ayuda:
                btn.setToolTip(ayuda)
            btn.clicked.connect(accion)
            rejilla.addWidget(btn, fila, col)

        lay_teclado.addLayout(rejilla)
        self.divisor_calculadora.addWidget(panel_cinta)
        self.divisor_calculadora.addWidget(panel_teclado)
        self.divisor_calculadora.setSizes([110, 250])
        raiz.addWidget(self.divisor_calculadora, 1)

    def _actualizar_etiqueta_estado(self, aviso: str = "") -> None:
        dec = self._decimales_activos()
        base = f"M: {_formatear_decimal(self._memoria, dec)} | GT: {_formatear_decimal(self._gran_total, dec)}"
        self.etiqueta_estado.setText(f"{base} · {aviso}" if aviso else base)

    def _anotar_cinta(self, detalle: str) -> None:
        self._numero_linea += 1
        linea = f"{self._numero_linea:03d} · {detalle}"
        self._ultimo_texto_cinta = linea
        self.cinta.appendPlainText(linea)

    def _insertar(self, fragmento: str) -> None:
        pos = self.pantalla_expresion.cursorPosition()
        texto = self.pantalla_expresion.text()
        self.pantalla_expresion.setText(texto[:pos] + fragmento + texto[pos:])
        self.pantalla_expresion.setCursorPosition(pos + len(fragmento))
        self.pantalla_expresion.setFocus()

    def _retroceder(self) -> None:
        pos = self.pantalla_expresion.cursorPosition()
        if pos > 0:
            texto = self.pantalla_expresion.text()
            self.pantalla_expresion.setText(texto[: pos - 1] + texto[pos:])
            self.pantalla_expresion.setCursorPosition(pos - 1)
        self.pantalla_expresion.setFocus()

    def _valor_actual_o_ultimo(self) -> Decimal:
        texto = self.pantalla_expresion.text().strip()
        if texto:
            return evaluar_expresion_contable(texto, self._decimales_activos())
        if self._ultimo_resultado is not None:
            return self._ultimo_resultado
        raise ErrorExpresionContable("Introduce un monto primero.")

    def _alternar_panel_financiero(self) -> None:
        mostrar = not self.panel_financiero.isVisible()
        self.panel_financiero.setVisible(mostrar)
        if mostrar and not self.ed_fin_capital.text().strip():
            texto = self.pantalla_expresion.text().strip()
            if texto:
                self.ed_fin_capital.setText(texto)
            elif self._ultimo_resultado is not None:
                self.ed_fin_capital.setText(str(self._ultimo_resultado))

    def evaluar(self) -> Decimal | None:
        expresion = self.pantalla_expresion.text().strip()
        if not expresion:
            return None
        dec = self._decimales_activos()
        try:
            resultado = evaluar_expresion_contable(expresion, dec)
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        self._ultimo_resultado = resultado
        self._gran_total = _cuantizar(self._gran_total + resultado, dec)
        self._anotar_cinta(f"{expresion} = {_formatear_decimal(resultado, dec)}")
        self.pantalla_expresion.setText(str(resultado))
        self._actualizar_etiqueta_estado()
        return resultado

    def aplicar_mas_impuesto(self) -> Decimal | None:
        dec = self._decimales_activos()
        try:
            base = self._valor_actual_o_ultimo()
            tasa = self._impuesto_activo()
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        with localcontext() as ctx:
            ctx.prec = 28
            impuesto = _cuantizar(base * tasa / CIEN, dec)
            total = _cuantizar(base + impuesto, dec)
        self._ultimo_resultado = total
        self._gran_total = _cuantizar(self._gran_total + total, dec)
        self._anotar_cinta(
            f"Base {_formatear_decimal(base, dec)} + Imp {tasa}% "
            f"({_formatear_decimal(impuesto, dec)}) = {_formatear_decimal(total, dec)}"
        )
        self.pantalla_expresion.setText(str(total))
        self._actualizar_etiqueta_estado()
        return total

    def aplicar_menos_impuesto(self) -> Decimal | None:
        dec = self._decimales_activos()
        try:
            total = self._valor_actual_o_ultimo()
            tasa = self._impuesto_activo()
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        with localcontext() as ctx:
            ctx.prec = 28
            base = _cuantizar(total / (UNO + tasa / CIEN), dec)
            impuesto = _cuantizar(total - base, dec)
        self._ultimo_resultado = base
        self._anotar_cinta(
            f"Total {_formatear_decimal(total, dec)} - Imp {tasa}% "
            f"({_formatear_decimal(impuesto, dec)}) → Base {_formatear_decimal(base, dec)}"
        )
        self.pantalla_expresion.setText(str(base))
        self._actualizar_etiqueta_estado()
        return base

    def aplicar_margen(self) -> Decimal | None:
        dec = self._decimales_activos()
        try:
            costo = self._valor_actual_o_ultimo()
            margen = self._margen_activo()
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        with localcontext() as ctx:
            ctx.prec = 28
            precio = _cuantizar(costo / (UNO - margen / CIEN), dec)
            utilidad = _cuantizar(precio - costo, dec)
        self._ultimo_resultado = precio
        self._anotar_cinta(
            f"Costo {_formatear_decimal(costo, dec)} / Margen {margen}% → "
            f"Precio {_formatear_decimal(precio, dec)} (Util. {_formatear_decimal(utilidad, dec)})"
        )
        self.pantalla_expresion.setText(str(precio))
        self._actualizar_etiqueta_estado()
        return precio

    def aplicar_variacion_porcentual(self) -> Decimal | None:
        dec = self._decimales_activos()
        if self._ultimo_resultado is None or self._ultimo_resultado == CERO:
            self._actualizar_etiqueta_estado("Se requiere un resultado previo distinto de cero.")
            return None
        try:
            actual = evaluar_expresion_contable(self.pantalla_expresion.text().strip(), dec)
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        anterior = self._ultimo_resultado
        with localcontext() as ctx:
            ctx.prec = 28
            variacion = _cuantizar((actual - anterior) * CIEN / anterior, 2)
        self._ultimo_resultado = actual
        self._anotar_cinta(
            f"Δ% ({_formatear_decimal(anterior, dec)} → {_formatear_decimal(actual, dec)}) = {variacion}%"
        )
        self.pantalla_expresion.setText(str(variacion))
        self._actualizar_etiqueta_estado()
        return variacion

    def calcular_cuota_prestamo(self) -> Decimal | None:
        dec = self._decimales_activos()
        try:
            capital = _parsear_numero_usuario(self.ed_fin_capital.text() or self.pantalla_expresion.text())
            tasa = _parsear_numero_usuario(self.ed_fin_tasa.text())
            meses = int(self.ed_fin_meses.text().strip())
            cuota, intereses, total = calcular_cuota_francesa_decimal(capital, tasa, meses, dec)
        except (ErrorExpresionContable, ValueError) as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        self._ultimo_resultado = cuota
        self._anotar_cinta(
            f"Cuota ({_formatear_decimal(capital, dec)}, {tasa}%/a, {meses}m) = "
            f"{_formatear_decimal(cuota, dec)} | Int. {_formatear_decimal(intereses, dec)} | "
            f"Total {_formatear_decimal(total, dec)}"
        )
        self.pantalla_expresion.setText(str(cuota))
        self._actualizar_etiqueta_estado()
        return cuota

    def calcular_interes_compuesto(self) -> Decimal | None:
        dec = self._decimales_activos()
        try:
            capital = _parsear_numero_usuario(self.ed_fin_capital.text() or self.pantalla_expresion.text())
            tasa = _parsear_numero_usuario(self.ed_fin_tasa.text())
            meses = int(self.ed_fin_meses.text().strip())
            futuro, ganado = calcular_interes_compuesto_decimal(capital, tasa, meses, dec)
        except (ErrorExpresionContable, ValueError) as error:
            self._actualizar_etiqueta_estado(str(error))
            return None
        self._ultimo_resultado = futuro
        self._anotar_cinta(
            f"Compuesto ({_formatear_decimal(capital, dec)}, {tasa}%/a, {meses}m) = "
            f"{_formatear_decimal(futuro, dec)} (Gan. {_formatear_decimal(ganado, dec)})"
        )
        self.pantalla_expresion.setText(str(futuro))
        self._actualizar_etiqueta_estado()
        return futuro

    def memoria_limpiar(self) -> None:
        self._memoria = CERO
        self._actualizar_etiqueta_estado("Memoria limpia")

    def memoria_recuperar(self) -> None:
        self.pantalla_expresion.setText(str(self._memoria))
        self._actualizar_etiqueta_estado()

    def memoria_sumar(self) -> None:
        dec = self._decimales_activos()
        try:
            valor = self._valor_actual_o_ultimo()
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return
        self._memoria = _cuantizar(self._memoria + valor, dec)
        self._anotar_cinta(f"M+ {_formatear_decimal(valor, dec)} → M {_formatear_decimal(self._memoria, dec)}")
        self._actualizar_etiqueta_estado()

    def memoria_restar(self) -> None:
        dec = self._decimales_activos()
        try:
            valor = self._valor_actual_o_ultimo()
        except ErrorExpresionContable as error:
            self._actualizar_etiqueta_estado(str(error))
            return
        self._memoria = _cuantizar(self._memoria - valor, dec)
        self._anotar_cinta(f"M- {_formatear_decimal(valor, dec)} → M {_formatear_decimal(self._memoria, dec)}")
        self._actualizar_etiqueta_estado()

    def mostrar_gran_total(self) -> Decimal:
        dec = self._decimales_activos()
        self._anotar_cinta(f"GT = {_formatear_decimal(self._gran_total, dec)}")
        self.pantalla_expresion.setText(str(self._gran_total))
        self._actualizar_etiqueta_estado()
        return self._gran_total

    def limpiar_cinta(self) -> None:
        self.cinta.clear()
        self._numero_linea = 0
        self._ultimo_texto_cinta = ""
        self._gran_total = CERO
        self._actualizar_etiqueta_estado()

    def limpiar_todo(self) -> None:
        self.pantalla_expresion.clear()
        self._ultimo_resultado = None
        self._memoria = CERO
        self._gran_total = CERO
        self._actualizar_etiqueta_estado("Listo")

    def _copiar_resultado(self) -> None:
        texto = self.pantalla_expresion.text().strip() or self._ultimo_texto_cinta
        if not texto:
            return
        portapapeles = QApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(texto)
        self._actualizar_etiqueta_estado("Copiado")

    def _enviar_a_notas(self) -> None:
        texto = self._ultimo_texto_cinta or self.pantalla_expresion.text().strip()
        if not texto:
            return
        self.texto_para_nota.emit(texto)
        self._actualizar_etiqueta_estado("Enviado a notas")


__all__ = [
    "CalculadoraContable",
    "ErrorExpresionContable",
    "calcular_cuota_francesa_decimal",
    "calcular_interes_compuesto_decimal",
    "evaluar_expresion_contable",
]
