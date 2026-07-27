"""
core/curve_analyzer.py  –  Engauge Digitizer Python Port
Kurvenanalyse: Automatische Funktions-Extraktion

Unterstützte Strategien:
  - AUTO:         Testet alle Modelle, wählt via AIC optimal
  - POLY_1..7:    Festes Polynom-Grad
  - SPLINE:       Scipy UnivariateSpline
  - EXPONENTIAL:  y = a * e^(b*x)
  - EXP_LIMIT:    y = c + a * e^(-k*(x-x_ref))
  - HYPERBOLIC:   y = c + a*x/(K+x)
  - THEIL_SEN:    Robuste Gerade y = m*x + b
  - POWER:        y = a * x^b
  - LOGARITHMIC:  y = a * ln(x) + b
  - SIGMOID:      y = L / (1 + e^(-k*(x-x0))) + d
  - SINUSOIDAL:   y = a * sin(b*x + c) + d
  - GAUSSIAN:     y = a * e^(-(x-mu)^2 / (2*sigma^2)) + d

AIC-Formel: AIC = n*ln(RSS/n) + 2*k
  n   = Anzahl Punkte
  RSS = Summe der quadratischen Residuen
  k   = Anzahl Parameter
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np


# ──────────────────────────────────────────────
# Enumerationen
# ──────────────────────────────────────────────

class FitStrategy(Enum):
    AUTO        = "auto"
    POLY_1      = "poly1"
    POLY_2      = "poly2"
    POLY_3      = "poly3"
    POLY_4      = "poly4"
    POLY_5      = "poly5"
    POLY_6      = "poly6"
    POLY_7      = "poly7"
    SPLINE      = "spline"
    EXPONENTIAL = "exponential"
    EXPONENTIAL_LIMIT = "exponential_limit"
    HYPERBOLIC_SATURATION = "hyperbolic_saturation"
    THEIL_SEN   = "theil_sen"
    POWER       = "power"
    LOGARITHMIC = "logarithmic"
    SIGMOID     = "sigmoid"
    SINUSOIDAL  = "sinusoidal"
    GAUSSIAN    = "gaussian"

    def poly_degree(self) -> Optional[int]:
        """Gibt den Polynom-Grad zurueck, oder None fuer AUTO/SPLINE/andere."""
        mapping = {
            FitStrategy.POLY_1: 1, FitStrategy.POLY_2: 2,
            FitStrategy.POLY_3: 3, FitStrategy.POLY_4: 4,
            FitStrategy.POLY_5: 5, FitStrategy.POLY_6: 6,
            FitStrategy.POLY_7: 7,
        }
        return mapping.get(self, None)

    @staticmethod
    def display_names() -> List[Tuple["FitStrategy", str]]:
        """Gibt (Strategie, Anzeigename) fuer Dropdowns zurueck."""
        return [
            (FitStrategy.AUTO,        "Auto (AIC-optimal)"),
            (FitStrategy.POLY_1,      "Polynom Grad 1 (Linear)"),
            (FitStrategy.POLY_2,      "Polynom Grad 2 (Quadratisch)"),
            (FitStrategy.POLY_3,      "Polynom Grad 3 (Kubisch)"),
            (FitStrategy.POLY_4,      "Polynom Grad 4"),
            (FitStrategy.POLY_5,      "Polynom Grad 5"),
            (FitStrategy.POLY_6,      "Polynom Grad 6"),
            (FitStrategy.POLY_7,      "Polynom Grad 7"),
            (FitStrategy.EXPONENTIAL, "Exponential (a*e^(bx))"),
            (FitStrategy.EXPONENTIAL_LIMIT,
             "Exponential mit Grenzwert"),
            (FitStrategy.HYPERBOLIC_SATURATION,
             "Hyperbolische Sättigung"),
            (FitStrategy.THEIL_SEN,
             "Robuste Gerade (Theil–Sen)"),
            (FitStrategy.POWER,       "Potenz (a*x^b)"),
            (FitStrategy.LOGARITHMIC, "Logarithmisch (a*ln(x)+b)"),
            (FitStrategy.SIGMOID,     "Sigmoid / Logistisch"),
            (FitStrategy.SINUSOIDAL,  "Sinus (a*sin(bx+c)+d)"),
            (FitStrategy.GAUSSIAN,    "Gauss-Glocke"),
            (FitStrategy.SPLINE,      "Spline (nicht-parametrisch)"),
        ]


# ──────────────────────────────────────────────
# Datenklassen
# ──────────────────────────────────────────────

@dataclass
class FitQuality:
    """Guete-Metriken einer Kurvenanpassung."""
    r_squared: float    # Bestimmtheitsmass R^2
    rmse:      float    # Root Mean Square Error
    aic:       float    # Akaike Information Criterion (niedriger = besser)
    n_params:  int      # Anzahl Modell-Parameter
    n_points:  int      # Anzahl Datenpunkte


@dataclass
class CurveFitResult:
    """Vollstaendiges Ergebnis einer Kurvenanpassung."""
    strategy:        FitStrategy
    formula:         str                           # z.B. "y = 2.34*x^3 - 1.12*x + 0.55"
    evaluate:        Callable[[float], float]      # Auswertungs-Funktion f(x) -> y
    quality:         FitQuality
    coefficients:    Optional[List[float]] = None  # Polynom: hoechste Potenz zuerst
    chosen_strategy: Optional[FitStrategy] = None  # Bei AUTO: tatsaechlich gewaehltes Verfahren

    def evaluate_array(self, xs: Sequence[float]) -> List[float]:
        """Wertet den Fit fuer eine Liste von x-Werten aus."""
        return [self.evaluate(x) for x in xs]


# ──────────────────────────────────────────────
# Hilfs-Funktionen fuer Formel-String
# ──────────────────────────────────────────────

_SUPERSCRIPTS = {
    "0": "\u2070", "1": "\u00b9", "2": "\u00b2", "3": "\u00b3", "4": "\u2074",
    "5": "\u2075", "6": "\u2076", "7": "\u2077", "8": "\u2078", "9": "\u2079",
}


def _to_superscript(n: int) -> str:
    return "".join(_SUPERSCRIPTS.get(c, c) for c in str(n))


def _fmt(value: float, digits: int = 4) -> str:
    """Formatiert einen Koeffizienten mit sinnvoller Genauigkeit."""
    return f"{value:.{digits}g}"


def _sign_str(value: float) -> str:
    """Gibt '+' oder '\u2212' als Unicode-Vorzeichen zurueck."""
    return "+" if value >= 0 else "\u2212"


def _poly_formula(coeffs: List[float]) -> str:
    """
    Erzeugt einen menschenlesbaren Formel-String aus Koeffizienten.
    coeffs: hoechste Potenz zuerst (numpy.polyfit Konvention).
    Beispiel: [2.34, 0.0, -1.12, 0.55] -> "y = 2.34\u00b7x\u00b3 \u2212 1.12\u00b7x + 0.55"
    """
    degree = len(coeffs) - 1
    parts: List[Tuple[str, str]] = []

    for i, c in enumerate(coeffs):
        power = degree - i
        if abs(c) < 1e-14:
            continue

        abs_c = abs(c)
        sign  = _sign_str(c)

        if power == 0:
            term = _fmt(abs_c)
        elif power == 1:
            term = "x" if abs(abs_c - 1.0) < 1e-14 else f"{_fmt(abs_c)}\u00b7x"
        else:
            sup = _to_superscript(power)
            term = f"x{sup}" if abs(abs_c - 1.0) < 1e-14 else f"{_fmt(abs_c)}\u00b7x{sup}"

        parts.append((sign, term))

    if not parts:
        return "y = 0"

    first_sign, first_term = parts[0]
    result = f"y = \u2212{first_term}" if first_sign == "\u2212" else f"y = {first_term}"
    for sign, term in parts[1:]:
        result += f" {sign} {term}"
    return result


# ──────────────────────────────────────────────
# Haupt-Klasse
# ──────────────────────────────────────────────

class CurveAnalyzer:
    """
    Passt mathematische Funktionen an digitalisierte Kurven an.

    Verwendung:
        analyzer = CurveAnalyzer()
        result = analyzer.fit(x_vals, y_vals)   # AUTO
        print(result.formula)
        print(result.quality.r_squared)
        y_fit = result.evaluate(x)
    """

    MIN_POINTS_FOR_SPLINE = 4
    # scipy.stats.theilslopes bildet paarweise Steigungen und benoetigt damit
    # quadratischen Speicher. Gleichmaessiges, deterministisches Ausduennen
    # haelt den robusten Fit auch fuer sehr dichte Segmentkurven bedienbar.
    MAX_THEIL_SEN_POINTS = 2000

    def fit(self,
            x: Sequence[float],
            y: Sequence[float],
            strategy: FitStrategy = FitStrategy.AUTO) -> CurveFitResult:
        """
        Passt eine Funktion an die Punkte (x, y) an.

        Args:
            x:        x-Koordinaten
            y:        y-Koordinaten
            strategy: Fit-Strategie (AUTO waehlt via AIC)

        Returns:
            CurveFitResult mit Formel, evaluate-Funktion und Guete-Metriken

        Raises:
            ValueError: Wenn zu wenige Punkte vorhanden sind
        """
        x_arr = np.asarray(x, dtype=float)
        y_arr = np.asarray(y, dtype=float)

        if x_arr.ndim != 1 or y_arr.ndim != 1:
            raise ValueError("x und y müssen eindimensionale Folgen sein.")
        if len(x_arr) != len(y_arr):
            raise ValueError(
                f"x und y müssen gleich lang sein ({len(x_arr)} != {len(y_arr)})."
            )
        n = len(x_arr)
        if n < 2:
            raise ValueError(f"Mindestens 2 Punkte erforderlich, {n} gegeben.")
        if not np.all(np.isfinite(x_arr)) or not np.all(np.isfinite(y_arr)):
            raise ValueError("Fit-Daten dürfen weder NaN noch unendliche Werte enthalten.")
        if len(np.unique(x_arr)) < 2:
            raise ValueError("Mindestens zwei verschiedene x-Werte sind erforderlich.")

        dispatch = {
            FitStrategy.AUTO:        lambda: self._fit_auto(x_arr, y_arr),
            FitStrategy.SPLINE:      lambda: self._fit_spline(x_arr, y_arr),
            FitStrategy.EXPONENTIAL: lambda: self._fit_exponential(x_arr, y_arr),
            FitStrategy.EXPONENTIAL_LIMIT:
                lambda: self._fit_exponential_limit(x_arr, y_arr),
            FitStrategy.HYPERBOLIC_SATURATION:
                lambda: self._fit_hyperbolic_saturation(x_arr, y_arr),
            FitStrategy.THEIL_SEN:   lambda: self._fit_theil_sen(x_arr, y_arr),
            FitStrategy.POWER:       lambda: self._fit_power(x_arr, y_arr),
            FitStrategy.LOGARITHMIC: lambda: self._fit_logarithmic(x_arr, y_arr),
            FitStrategy.SIGMOID:     lambda: self._fit_sigmoid(x_arr, y_arr),
            FitStrategy.SINUSOIDAL:  lambda: self._fit_sinusoidal(x_arr, y_arr),
            FitStrategy.GAUSSIAN:    lambda: self._fit_gaussian(x_arr, y_arr),
        }

        if strategy in dispatch:
            return dispatch[strategy]()

        degree = strategy.poly_degree()
        if degree is not None:
            return self._fit_polynomial(x_arr, y_arr, degree)

        raise ValueError(f"Unbekannte Strategie: {strategy}")

    # ── AUTO: Testet alle Modelle via AIC ───────────────────────────────

    def _fit_auto(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        """Testet Polynome Grad 1-7 + alle nichtlinearen Modelle, waehlt via AIC."""
        n = len(x)
        # Ein Modell mit ebenso vielen Parametern wie Punkten interpoliert die
        # Daten zwangsläufig und gewinnt sonst mit AIC=-inf. AUTO lässt deshalb
        # (außer beim unvermeidbaren Zweipunkt-Fall) einen Freiheitsgrad übrig.
        max_degree = min(7, max(1, n - 2), len(np.unique(x)) - 1)

        candidates: List[CurveFitResult] = []

        # Polynome
        for degree in range(1, max_degree + 1):
            try:
                result = self._fit_polynomial(x, y, degree)
                if result.quality.n_params < n or n == 2:
                    candidates.append(result)
            except Exception:
                pass

        # Nichtlineare Modelle (Fehler tolerieren)
        for fit_fn in (self._fit_exponential, self._fit_exponential_limit,
                       self._fit_hyperbolic_saturation, self._fit_power,
                       self._fit_logarithmic, self._fit_sigmoid,
                       self._fit_sinusoidal, self._fit_gaussian):
            try:
                result = fit_fn(x, y)
                if result.quality.n_params < n:
                    candidates.append(result)
            except Exception:
                pass

        if not candidates:
            return self._fit_polynomial(x, y, 1)

        best = min(candidates, key=lambda r: r.quality.aic)

        return CurveFitResult(
            strategy=FitStrategy.AUTO,
            formula=best.formula,
            evaluate=best.evaluate,
            quality=best.quality,
            coefficients=best.coefficients,
            chosen_strategy=best.strategy,
        )

    # ── Polynom ─────────────────────────────────────────────────────────

    def _fit_polynomial(self, x: np.ndarray, y: np.ndarray,
                        degree: int) -> CurveFitResult:
        """Passt ein Polynom gegebenen Grads an."""
        n = len(x)
        if degree >= n:
            raise ValueError(
                f"Polynomgrad {degree} braucht mindestens {degree + 1} Punkte."
            )
        if len(np.unique(x)) <= degree:
            raise ValueError(
                f"Polynomgrad {degree} braucht mindestens {degree + 1} "
                "verschiedene x-Werte."
            )

        # Ein Fit direkt in den Rohwerten ist bei grossen X-Offsets und
        # kleinen Abstaenden schlecht konditioniert (beispielsweise
        # 1e16 + [0, 2, 4, 6]).  Zentrieren und skalieren erhaelt die
        # tatsaechliche Aufloesung der Stuetzstellen. ``full=True`` macht
        # einen Rangverlust zu einem kontrollierten Fehler statt zu einer
        # uebersehenen RankWarning.
        x_min = float(np.min(x))
        x_max = float(np.max(x))
        x_origin = x_min / 2.0 + x_max / 2.0
        offsets = x - x_origin
        x_scale = float(np.max(np.abs(offsets)))
        if not math.isfinite(x_scale) or x_scale <= 0.0:
            raise ValueError("Die x-Werte lassen sich nicht stabil skalieren.")
        x_normalized = offsets / x_scale
        coeffs_normalized, diagnostics = np.polynomial.polynomial.polyfit(
            x_normalized, y, degree, full=True
        )
        rank = int(diagnostics[1])
        if rank < degree + 1 or not np.all(np.isfinite(coeffs_normalized)):
            raise ValueError(
                f"Polynomgrad {degree} ist fuer diese x-Werte numerisch singulaer."
            )

        y_pred = np.polynomial.polynomial.polyval(
            x_normalized, coeffs_normalized
        )
        if not np.all(np.isfinite(y_pred)):
            raise ValueError("Der Polynom-Fit ergab keine endlichen Werte.")

        # Fuer Anzeige und API bleiben die Koeffizienten in der bisherigen
        # numpy.polyfit-Konvention (hoechste x-Potenz zuerst). Ausgewertet
        # wird dagegen bewusst in der stabilen normierten Basis.
        normalized_poly = np.polynomial.Polynomial(coeffs_normalized)
        affine_x = np.polynomial.Polynomial(
            [-x_origin / x_scale, 1.0 / x_scale]
        )
        with np.errstate(over="ignore", invalid="ignore"):
            coeffs = np.asarray(normalized_poly(affine_x).coef[::-1], dtype=float)
        if not np.all(np.isfinite(coeffs)):
            raise ValueError(
                "Die Polynomkoeffizienten liegen ausserhalb des darstellbaren "
                "Zahlenbereichs."
            )
        n_params = degree + 1
        quality  = self._compute_quality(y, y_pred, n_params)

        strategy_map = {1: FitStrategy.POLY_1, 2: FitStrategy.POLY_2,
                        3: FitStrategy.POLY_3, 4: FitStrategy.POLY_4,
                        5: FitStrategy.POLY_5, 6: FitStrategy.POLY_6,
                        7: FitStrategy.POLY_7}
        strategy = strategy_map.get(degree, FitStrategy.POLY_3)

        def evaluate(x_value: float) -> float:
            normalized = (float(x_value) - x_origin) / x_scale
            return float(np.polynomial.polynomial.polyval(
                normalized, coeffs_normalized
            ))

        return CurveFitResult(
            strategy=strategy,
            formula=_poly_formula(list(coeffs)),
            evaluate=evaluate,
            quality=quality,
            coefficients=list(coeffs),
        )

    # ── Spline ──────────────────────────────────────────────────────────

    def _fit_spline(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.interpolate import UnivariateSpline

        n = len(x)
        if n < self.MIN_POINTS_FOR_SPLINE:
            raise ValueError(
                f"Spline braucht mindestens {self.MIN_POINTS_FOR_SPLINE} Punkte, {n} gegeben.")

        sort_idx = np.argsort(x)
        x_s, y_s = x[sort_idx], y[sort_idx]
        if np.any(np.diff(x_s) <= 0):
            raise ValueError("Spline-Fit braucht eindeutige x-Werte.")

        k = min(3, n - 1)
        spl = UnivariateSpline(x_s, y_s, k=k, s=0)

        y_pred   = spl(x)
        n_params = k + 1
        quality  = self._compute_quality(y, y_pred, n_params)

        return CurveFitResult(
            strategy=FitStrategy.SPLINE,
            formula=f"y = Spline(x)  [k={k}, n={n}]",
            evaluate=lambda xv, _s=spl: float(_s(xv)),
            quality=quality,
            coefficients=None,
        )

    # ── Exponential: y = a * e^(b*x) ───────────────────────────────────

    def _fit_exponential(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.optimize import curve_fit

        if np.any(y <= 0):
            raise ValueError("Exponential-Fit braucht positive y-Werte.")

        # Startwerte via Log-Linearisierung: ln(y) = ln(a) + b*x
        log_y = np.log(y)
        b0, ln_a0 = np.polyfit(x, log_y, 1)
        a0 = math.exp(ln_a0)

        def model(xv, a, b):
            return a * np.exp(b * xv)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(model, x, y, p0=[a0, b0], maxfev=5000)
        a, b = popt

        y_pred  = model(x, a, b)
        quality = self._compute_quality(y, y_pred, n_params=2)

        formula = f"y = {_fmt(a)}\u00b7e^({_fmt(abs(b))}\u00b7x)" if b >= 0 \
            else f"y = {_fmt(a)}\u00b7e^(\u2212{_fmt(abs(b))}\u00b7x)"

        return CurveFitResult(
            strategy=FitStrategy.EXPONENTIAL,
            formula=formula,
            evaluate=lambda xv, _a=a, _b=b: _a * math.exp(_b * xv),
            quality=quality,
            coefficients=[a, b],
        )

    # -- Exponentialfunktion mit Grenzwert -------------------------------

    def _fit_exponential_limit(self, x: np.ndarray,
                               y: np.ndarray) -> CurveFitResult:
        """Passt ``y = c + a*exp(-k*(x-x_ref))`` mit ``k > 0`` an.

        ``x_ref`` ist der kleinste Messwert und kein freier Parameter. Die
        intern normierte x-Achse vermeidet Über- und Unterläufe während der
        Optimierung. Das Modell eignet sich sowohl für ansteigende als auch
        für abfallende Kurven, die sich einem horizontalen Grenzwert nähern.
        """
        from scipy.optimize import curve_fit

        if len(x) < 3:
            raise ValueError(
                "Exponential-Fit mit Grenzwert braucht mindestens 3 Punkte."
            )

        x_ref = float(np.min(x))
        x_span = float(np.max(x) - x_ref)
        if not math.isfinite(x_span) or x_span <= 0.0:
            raise ValueError("Die x-Werte lassen sich nicht stabil skalieren.")

        y_span = float(np.ptp(y))
        y_scale = max(1.0, float(np.max(np.abs(y))))
        if y_span <= np.finfo(float).eps * y_scale:
            raise ValueError(
                "Exponential-Fit mit Grenzwert braucht veränderliche y-Werte."
            )

        t = (x - x_ref) / x_span
        sort_idx = np.argsort(t)
        y_first = float(y[sort_idx[0]])
        y_last = float(y[sort_idx[-1]])
        direction = 1.0 if y_last >= y_first else -1.0

        # Der Grenzwert liegt als Startschätzung etwas jenseits des letzten
        # Messwerts in Trendrichtung. Aus dem verbleibenden Verhältnis folgt
        # eine brauchbare dimensionslose Abklingrate.
        c0 = y_last + direction * max(0.1 * y_span, 1e-6 * y_scale)
        a0 = y_first - c0
        ratio = abs((y_last - c0) / a0) if a0 != 0.0 else 0.5
        ratio = min(max(ratio, 1e-6), 0.999999)
        q0 = min(max(-math.log(ratio), 0.05), 20.0)

        def model(tv, a, q, c):
            return c + a * np.exp(-q * tv)

        rate_min = math.sqrt(np.finfo(float).eps)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(
                model,
                t,
                y,
                p0=[a0, q0, c0],
                bounds=([-np.inf, rate_min, -np.inf],
                        [np.inf, 100.0, np.inf]),
                maxfev=20000,
                x_scale="jac",
            )
        a, q, c = (float(value) for value in popt)
        k = q / x_span
        y_pred = model(t, a, q, c)
        quality = self._compute_quality(y, y_pred, n_params=3)

        if x_ref > 0.0:
            shifted_x = f"(x − {_fmt(x_ref)})"
        elif x_ref < 0.0:
            shifted_x = f"(x + {_fmt(abs(x_ref))})"
        else:
            shifted_x = "x"
        formula = (
            f"y = {_fmt(c)} {_sign_str(a)} {_fmt(abs(a))}·"
            f"e^(−{_fmt(k)}·{shifted_x})"
        )

        def evaluate(x_value: float) -> float:
            return c + a * math.exp(-k * (float(x_value) - x_ref))

        return CurveFitResult(
            strategy=FitStrategy.EXPONENTIAL_LIMIT,
            formula=formula,
            evaluate=evaluate,
            quality=quality,
            coefficients=[a, k, c],
        )

    # -- Hyperbolische Sättigung: y = c + a*x/(K+x) ---------------------

    def _fit_hyperbolic_saturation(self, x: np.ndarray,
                                   y: np.ndarray) -> CurveFitResult:
        """Passt eine Michaelis-Menten-artige Sättigungskurve an."""
        from scipy.optimize import curve_fit

        if len(x) < 3:
            raise ValueError(
                "Hyperbolische Sättigung braucht mindestens 3 Punkte."
            )
        if np.any(x < 0.0):
            raise ValueError(
                "Hyperbolische Sättigung braucht nichtnegative x-Werte."
            )

        x_scale = float(np.max(x))
        if not math.isfinite(x_scale) or x_scale <= 0.0:
            raise ValueError(
                "Hyperbolische Sättigung braucht mindestens einen positiven "
                "x-Wert."
            )

        y_span = float(np.ptp(y))
        y_scale = max(1.0, float(np.max(np.abs(y))))
        if y_span <= np.finfo(float).eps * y_scale:
            raise ValueError(
                "Hyperbolische Sättigung braucht veränderliche y-Werte."
            )

        t = x / x_scale
        sort_idx = np.argsort(t)
        y_first = float(y[sort_idx[0]])
        y_last = float(y[sort_idx[-1]])
        c0 = y_first
        delta = y_last - y_first
        if abs(delta) <= np.finfo(float).eps * y_scale:
            covariance = float(np.cov(t, y)[0, 1])
            delta = math.copysign(y_span, covariance if covariance else 1.0)
        a0 = 1.5 * delta
        positive_t = t[t > 0.0]
        q0 = float(np.median(positive_t)) if len(positive_t) else 0.5
        q0 = min(max(q0, 1e-3), 10.0)

        def model(tv, a, q, c):
            return c + a * tv / (q + tv)

        q_min = math.sqrt(np.finfo(float).eps)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(
                model,
                t,
                y,
                p0=[a0, q0, c0],
                bounds=([-np.inf, q_min, -np.inf],
                        [np.inf, 1e4, np.inf]),
                maxfev=20000,
                x_scale="jac",
            )
        a, q, c = (float(value) for value in popt)
        saturation_constant = q * x_scale
        if (not math.isfinite(saturation_constant)
                or saturation_constant <= 0.0):
            raise ValueError(
                "Die hyperbolische Sättigung ergab keine gültige "
                "Sättigungskonstante."
            )

        y_pred = model(t, a, q, c)
        quality = self._compute_quality(y, y_pred, n_params=3)
        formula = (
            f"y = {_fmt(c)} {_sign_str(a)} {_fmt(abs(a))}·x / "
            f"({_fmt(saturation_constant)} + x)"
        )

        def evaluate(x_value: float) -> float:
            xv = float(x_value)
            denominator = saturation_constant + xv
            if denominator == 0.0:
                raise ValueError(
                    "Die hyperbolische Sättigung ist bei x = −K nicht definiert."
                )
            return c + a * xv / denominator

        return CurveFitResult(
            strategy=FitStrategy.HYPERBOLIC_SATURATION,
            formula=formula,
            evaluate=evaluate,
            quality=quality,
            coefficients=[a, saturation_constant, c],
        )

    # -- Robuste Gerade nach Theil-Sen -----------------------------------

    def _fit_theil_sen(self, x: np.ndarray,
                       y: np.ndarray) -> CurveFitResult:
        """Robuste lineare Regression über den Median der Paarsteigungen."""
        from scipy.stats import theilslopes

        fit_x = x
        fit_y = y
        if len(x) > self.MAX_THEIL_SEN_POINTS:
            order = np.argsort(x, kind="stable")
            selected = np.linspace(
                0,
                len(order) - 1,
                self.MAX_THEIL_SEN_POINTS,
                dtype=int,
            )
            sample_indices = order[selected]
            fit_x = x[sample_indices]
            fit_y = y[sample_indices]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # Die gemeinsame Median-Schätzung hält auch dann stand, wenn ein
            # Ausreißer genau beim Median der x-Werte liegt.
            result = theilslopes(fit_y, fit_x, method="joint")
        slope = float(result.slope)
        # Der Achsenabschnitt ist billig linear berechenbar und nutzt deshalb
        # auch nach dem Ausduennen weiterhin saemtliche Originalpunkte.
        intercept = float(np.median(y - slope * x))
        if not math.isfinite(slope) or not math.isfinite(intercept):
            raise ValueError("Theil–Sen ergab keine endliche Gerade.")

        y_pred = slope * x + intercept
        quality = self._compute_quality(y, y_pred, n_params=2)

        return CurveFitResult(
            strategy=FitStrategy.THEIL_SEN,
            formula=_poly_formula([slope, intercept]),
            evaluate=lambda xv, _m=slope, _b=intercept: _m * xv + _b,
            quality=quality,
            coefficients=[slope, intercept],
        )

    # ── Power: y = a * x^b ─────────────────────────────────────────────

    def _fit_power(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.optimize import curve_fit

        if np.any(x <= 0) or np.any(y <= 0):
            raise ValueError("Potenz-Fit braucht positive x- und y-Werte.")

        # Startwerte via Log-Log-Linearisierung: ln(y) = ln(a) + b*ln(x)
        b0, ln_a0 = np.polyfit(np.log(x), np.log(y), 1)
        a0 = math.exp(ln_a0)

        def model(xv, a, b):
            return a * np.power(xv, b)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(model, x, y, p0=[a0, b0], maxfev=5000)
        a, b = popt

        y_pred  = model(x, a, b)
        quality = self._compute_quality(y, y_pred, n_params=2)

        formula = f"y = {_fmt(a)}\u00b7x^{_fmt(b)}"

        return CurveFitResult(
            strategy=FitStrategy.POWER,
            formula=formula,
            evaluate=lambda xv, _a=a, _b=b: _a * (xv ** _b),
            quality=quality,
            coefficients=[a, b],
        )

    # ── Logarithmic: y = a * ln(x) + b ─────────────────────────────────

    def _fit_logarithmic(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        if np.any(x <= 0):
            raise ValueError("Logarithmischer Fit braucht positive x-Werte.")

        log_x = np.log(x)
        coeffs = np.polyfit(log_x, y, 1)
        a, b = coeffs[0], coeffs[1]

        y_pred  = a * log_x + b
        quality = self._compute_quality(y, y_pred, n_params=2)

        sign_b = _sign_str(b)
        formula = f"y = {_fmt(a)}\u00b7ln(x) {sign_b} {_fmt(abs(b))}"

        return CurveFitResult(
            strategy=FitStrategy.LOGARITHMIC,
            formula=formula,
            evaluate=lambda xv, _a=a, _b=b: _a * math.log(xv) + _b,
            quality=quality,
            coefficients=[a, b],
        )

    # ── Sigmoid: y = L / (1 + e^(-k*(x-x0))) + d ───────────────────────

    def _fit_sigmoid(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.optimize import curve_fit
        from scipy.special import expit

        # Startwerte schaetzen
        y_min, y_max = float(np.min(y)), float(np.max(y))
        L0 = y_max - y_min
        d0 = y_min
        x0_0 = float(np.median(x))
        k0 = 1.0

        def model(xv, L, k, x0, d):
            return L * expit(k * (xv - x0)) + d

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(model, x, y, p0=[L0, k0, x0_0, d0], maxfev=10000)
        L, k, x0, d = popt

        y_pred  = model(x, L, k, x0, d)
        quality = self._compute_quality(y, y_pred, n_params=4)

        formula = (f"y = {_fmt(L)} / (1 + e^(\u2212{_fmt(abs(k))}\u00b7(x \u2212 {_fmt(x0)})))"
                   if k >= 0 else
                   f"y = {_fmt(L)} / (1 + e^({_fmt(abs(k))}\u00b7(x \u2212 {_fmt(x0)})))")
        if d >= 0:
            formula += f" + {_fmt(d)}"
        elif d < 0:
            formula += f" \u2212 {_fmt(abs(d))}"

        return CurveFitResult(
            strategy=FitStrategy.SIGMOID,
            formula=formula,
            evaluate=lambda xv, _L=L, _k=k, _x0=x0, _d=d:
                float(_L * expit(_k * (xv - _x0)) + _d),
            quality=quality,
            coefficients=[L, k, x0, d],
        )

    # ── Sinusoidal: y = a * sin(b*x + c) + d ───────────────────────────

    def _fit_sinusoidal(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.optimize import curve_fit

        n = len(x)
        if n < 4:
            raise ValueError("Sinus-Fit braucht mindestens 4 Punkte.")

        # Frequenz-Schaetzung via FFT
        sort_idx = np.argsort(x)
        x_s, y_s = x[sort_idx], y[sort_idx]
        dx = np.mean(np.diff(x_s))
        if dx <= 0:
            dx = 1.0
        fft_vals = np.abs(np.fft.rfft(y_s - np.mean(y_s)))
        if len(fft_vals) > 1:
            freqs = np.fft.rfftfreq(n, d=dx)
            # Ignoriere DC-Anteil (Index 0)
            peak_idx = np.argmax(fft_vals[1:]) + 1
            b0 = 2.0 * math.pi * freqs[peak_idx]
        else:
            b0 = 2.0 * math.pi / (x_s[-1] - x_s[0]) if x_s[-1] != x_s[0] else 1.0

        a0 = float((np.max(y) - np.min(y)) / 2.0)
        d0 = float(np.mean(y))

        def model(xv, a, b, c, d):
            return a * np.sin(b * xv + c) + d

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(model, x, y, p0=[a0, b0, 0.0, d0], maxfev=10000)
        a, b, c, d = popt

        y_pred  = model(x, a, b, c, d)
        quality = self._compute_quality(y, y_pred, n_params=4)

        sign_c = _sign_str(c)
        sign_d = _sign_str(d)
        formula = (f"y = {_fmt(a)}\u00b7sin({_fmt(b)}\u00b7x "
                   f"{sign_c} {_fmt(abs(c))}) {sign_d} {_fmt(abs(d))}")

        return CurveFitResult(
            strategy=FitStrategy.SINUSOIDAL,
            formula=formula,
            evaluate=lambda xv, _a=a, _b=b, _c=c, _d=d:
                _a * math.sin(_b * xv + _c) + _d,
            quality=quality,
            coefficients=[a, b, c, d],
        )

    # ── Gaussian: y = a * e^(-(x-mu)^2 / (2*sigma^2)) + d ──────────────

    def _fit_gaussian(self, x: np.ndarray, y: np.ndarray) -> CurveFitResult:
        from scipy.optimize import curve_fit

        # Startwerte
        d0 = float(np.min(y))
        a0 = float(np.max(y)) - d0
        mu0 = float(x[np.argmax(y)])
        sigma0 = float((np.max(x) - np.min(x)) / 4.0)
        if sigma0 <= 0:
            sigma0 = 1.0

        def model(xv, a, mu, sigma, d):
            return a * np.exp(-((xv - mu) ** 2) / (2.0 * sigma ** 2)) + d

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            popt, _ = curve_fit(model, x, y, p0=[a0, mu0, sigma0, d0], maxfev=10000)
        a, mu, sigma, d = popt
        if not math.isfinite(sigma) or abs(sigma) <= np.finfo(float).eps:
            raise ValueError("Gauss-Fit ergab eine ungültige Standardabweichung.")

        y_pred  = model(x, a, mu, sigma, d)
        quality = self._compute_quality(y, y_pred, n_params=4)

        sign_d = _sign_str(d)
        formula = (f"y = {_fmt(a)}\u00b7e^(\u2212(x \u2212 {_fmt(mu)})\u00b2 "
                   f"/ (2\u00b7{_fmt(abs(sigma))}\u00b2)) {sign_d} {_fmt(abs(d))}")

        return CurveFitResult(
            strategy=FitStrategy.GAUSSIAN,
            formula=formula,
            evaluate=lambda xv, _a=a, _mu=mu, _s=sigma, _d=d:
                _a * math.exp(-((xv - _mu) ** 2) / (2.0 * _s ** 2)) + _d,
            quality=quality,
            coefficients=[a, mu, sigma, d],
        )

    # ── Guete-Berechnung ────────────────────────────────────────────────

    def _compute_quality(self, y_true: np.ndarray,
                         y_pred: np.ndarray,
                         n_params: int) -> FitQuality:
        """Berechnet R^2, RMSE und AIC."""
        y_true = np.asarray(y_true, dtype=float)
        y_pred = np.asarray(y_pred, dtype=float)
        if y_true.shape != y_pred.shape or y_true.ndim != 1:
            raise ValueError("Mess- und Fit-Werte müssen gleich lange Vektoren sein.")
        if not np.all(np.isfinite(y_true)) or not np.all(np.isfinite(y_pred)):
            raise ValueError("Die Fit-Auswertung ergab NaN oder unendliche Werte.")

        n = len(y_true)
        if n == 0:
            raise ValueError("Für Gütemetriken ist mindestens ein Punkt erforderlich.")
        if n_params < 1:
            raise ValueError("Die Parameteranzahl muss positiv sein.")

        res = y_true - y_pred
        rss = float(np.sum(res ** 2))
        tss = float(np.sum((y_true - np.mean(y_true)) ** 2))
        if not math.isfinite(rss) or not math.isfinite(tss):
            raise ValueError("Die Residuen sind numerisch nicht endlich.")

        if tss > 0.0:
            r_squared = min(1.0, 1.0 - rss / tss)
        else:
            r_squared = 1.0 if rss == 0.0 else 0.0

        rmse = math.sqrt(rss / n)

        # AIC = n*ln(RSS/n) + 2*k
        mean_squared_error = max(rss / n, np.finfo(float).tiny)
        aic = n * math.log(mean_squared_error) + 2.0 * n_params

        return FitQuality(
            r_squared=r_squared,
            rmse=rmse,
            aic=aic,
            n_params=n_params,
            n_points=n,
        )
