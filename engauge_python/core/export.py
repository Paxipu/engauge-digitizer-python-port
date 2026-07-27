"""
core/export.py  –  Engauge Digitizer Python Port
Daten-Export: CSV/TSV mit optionaler Interpolation und Fit-Spalten

Unterstützt:
  - Rohe Punkte (direkt digitalisiert)
  - Native Funktions-/Relationslayouts und lineare Interpolation
  - Fit-Spalten (y_fit, residual) und Formel-Kommentare via CurveFitResult
"""
from __future__ import annotations

import csv
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import math
from numbers import Real
import os
import tempfile
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np

from core.models import (
    CoordUnitsPolarTheta,
    Document,
    ExportDecimalSeparator,
    ExportInterpolationMethod,
    ModelExport,
)
from core.spline import Spline
from core.transform import Transformation, TransformError


class _RowWriter:
    """Kleine csv.writer-Fassade mit Engauges Gnuplot-Komma-Abstand."""

    def __init__(
        self,
        out,
        delimiter: str,
        gnuplot: bool = False,
        decimal_separator: str = ".",
    ) -> None:
        self._out = out
        self._delimiter = delimiter
        self._decimal_separator = decimal_separator
        self._joiner = ", " if gnuplot and delimiter == "," else delimiter
        self._writer = (
            None
            if self._joiner != delimiter
            else csv.writer(out, delimiter=delimiter, lineterminator="\n")
        )

    def writerow(self, values) -> None:
        values = [self._value_text(value) for value in values]
        if self._writer is not None:
            self._writer.writerow(values)
            return
        self._out.write(self._joiner.join(
            self._quote(value) for value in values
        ) + "\n")

    def _value_text(self, value) -> str:
        text = "" if value is None else str(value)
        if (
            self._decimal_separator == ","
            and isinstance(value, Real)
            and not isinstance(value, bool)
        ):
            return text.replace(".", ",")
        return text

    def _quote(self, value) -> str:
        text = "" if value is None else str(value)
        if any(token in text for token in (self._delimiter, '"', "\n", "\r")):
            return '"' + text.replace('"', '""') + '"'
        return text


@dataclass(frozen=True)
class ExportTable:
    """Eine bereits achsengerecht formatierte Exporttabelle."""

    headers: List[object]
    rows: List[List[object]]


class Exporter:
    """
    Exportiert digitalisierte Kurven als CSV/TSV.
    Unterstützt optional Fit-Spalten (y_fit, residual) und Formel-Kommentare.
    """

    def __init__(self, document: Document, transform: Transformation) -> None:
        if not document.successful_read:
            reason = document.read_error or "Der Import war nicht verlustfrei."
            raise ValueError(
                "Export wurde verweigert, um unvollstaendige Daten zu "
                f"vermeiden: {reason}"
            )
        self._doc  = document
        self._xfrm = transform

    def to_string(self,
                  curve_names: Optional[List[str]] = None,
                  model: Optional[ModelExport] = None,
                  fit_result_map: Optional[Dict] = None,
                  fit_curve_map: Optional[Dict] = None) -> str:
        """
        Gibt den Export als String zurueck.

        Args:
            curve_names:    Kurven-Namen (None = alle)
            model:          Export-Einstellungen (None = Dokument-Standard)
            fit_result_map: Optional Dict[fit_key -> CurveFitResult]
            fit_curve_map:  Optional Dict[fit_key -> curve_name]
        """
        if model is None:
            model = self._doc.model_export
        self._validate_model(model)

        if curve_names is None:
            curve_names = self._doc.curve_names()
        curve_names = self._curve_names_to_export(curve_names, model)
        buf = io.StringIO()
        if model.fit_on and fit_result_map:
            self._write_with_fit(buf, curve_names, model,
                                 fit_result_map, fit_curve_map)
        else:
            self._write(buf, curve_names, model)
        return buf.getvalue()

    def build_tables(
        self,
        curve_names: Optional[List[str]] = None,
        model: Optional[ModelExport] = None,
        *,
        force_all_per_line: bool = False,
    ) -> List[ExportTable]:
        """Erzeugt dieselben Tabellenbloecke wie der Datei-Export.

        Die oeffentliche API wird auch vom Wertefenster verwendet. Dadurch
        gelten Punktauswahl, Interpolation, Achsenformate und ausgeschlossene
        Kurven dort exakt so wie beim CSV-Export.
        """
        if model is None:
            model = self._doc.model_export
        self._validate_model(model)
        if curve_names is None:
            curve_names = self._doc.curve_names()
        names = self._curve_names_to_export(list(curve_names), model)
        layout = 0 if force_all_per_line else model.layout_functions
        return self._build_tables(names, model, layout_functions=layout)

    def build_display_table(
        self,
        curve_names: Optional[List[str]] = None,
        model: Optional[ModelExport] = None,
    ) -> ExportTable:
        """Fuegt Exportbloecke fuer die Bildschirmtabelle nebeneinander.

        Funktionskurven teilen sich dabei wie im AllPerLine-CSV eine
        gemeinsame x-Spalte. Relationskurven behalten jeweils ihr x/y-Paar.
        Falls beide Arten vorkommen, werden die ansonsten getrennten
        Exportbloecke horizontal zusammengefuegt.
        """
        tables = self.build_tables(
            curve_names,
            model,
            force_all_per_line=True,
        )
        if not tables:
            return ExportTable([], [])
        headers = [header for table in tables for header in table.headers]
        max_rows = max(len(table.rows) for table in tables)
        rows: List[List[object]] = []
        for row_index in range(max_rows):
            row: List[object] = []
            for table in tables:
                if row_index < len(table.rows):
                    row.extend(table.rows[row_index])
                else:
                    row.extend([""] * len(table.headers))
            rows.append(row)
        return ExportTable(headers, rows)

    @classmethod
    def serialize_table(
        cls,
        table: ExportTable,
        model: ModelExport,
        *,
        include_header: Optional[bool] = None,
    ) -> str:
        """Serialisiert eine Anzeigetabelle im eingestellten CSV-Format."""
        cls._validate_model(model)
        if include_header is None:
            include_header = model.header
        style = cls._header_style(model)
        out = io.StringIO()
        writer = _RowWriter(
            out,
            model.delimiter.value,
            gnuplot=style == 2,
            decimal_separator=model.decimal_separator.value,
        )
        if include_header and table.headers:
            headers = list(table.headers)
            if style == 2:
                headers[0] = f"# {headers[0]}"
            writer.writerow(headers)
        for row in table.rows:
            writer.writerow(row)
        return out.getvalue().removesuffix("\n")

    def to_file(self, filepath: str,
                curve_names: Optional[List[str]] = None,
                model: Optional[ModelExport] = None,
                fit_result_map: Optional[Dict] = None,
                fit_curve_map: Optional[Dict] = None) -> None:
        """
        Schreibt den Export in eine Datei.

        Args:
            filepath:       Ziel-Dateipfad
            curve_names:    Kurven-Namen (None = alle)
            model:          Export-Einstellungen (None = Dokument-Standard)
            fit_result_map: Optional Dict[fit_key -> CurveFitResult]
            fit_curve_map:  Optional Dict[fit_key -> curve_name]
        """
        path = os.path.abspath(os.fspath(filepath))
        source_path = self._doc.source_path
        if source_path and self._paths_refer_to_same_file(source_path, path):
            raise ValueError(
                "Das Exportziel darf nicht mit der geoeffneten .dig-Datei "
                "identisch sein."
            )

        if model is None:
            model = self._doc.model_export
        self._validate_model(model)

        if curve_names is None:
            curve_names = self._doc.curve_names()
        curve_names = self._curve_names_to_export(curve_names, model)
        directory = os.path.dirname(path) or os.curdir
        fd, temporary = tempfile.mkstemp(
            dir=directory,
            prefix=f".{os.path.basename(path)}.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as stream:
                if model.fit_on and fit_result_map:
                    self._write_with_fit(
                        stream,
                        curve_names,
                        model,
                        fit_result_map,
                        fit_curve_map,
                    )
                else:
                    self._write(stream, curve_names, model)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise

    # ── Interna ────────────────────────────────────────────────────────

    @staticmethod
    def _validate_model(model: ModelExport) -> None:
        if not isinstance(model.decimal_separator, ExportDecimalSeparator):
            raise ValueError("Unbekanntes Dezimaltrennzeichen.")
        if model.delimiter.value == model.decimal_separator.value:
            raise ValueError(
                "Dezimaltrennzeichen und CSV-Feldtrenner duerfen nicht "
                "identisch sein. Bitte Semikolon als Feldtrenner waehlen."
            )
        if not isinstance(
            model.interpolation_method, ExportInterpolationMethod
        ):
            raise ValueError("Unbekanntes Interpolationsverfahren.")
        if model.interpolate_on and model.interpolate_count < 2:
            raise ValueError("Die Interpolationsanzahl muss mindestens 2 sein.")
        if (
            (model.interpolate_on or model.interpolate_across_curves)
            and model.interpolation_method is ExportInterpolationMethod.FIT
        ):
            from core.curve_analyzer import FitStrategy

            try:
                FitStrategy(model.fit_strategy_value)
            except ValueError as exc:
                raise ValueError(
                    "Unbekanntes Fit-Verfahren fuer die Interpolation: "
                    f"{model.fit_strategy_value!r}."
                ) from exc
        if (model.fit_on
                and (model.fit_eval_count < 0 or model.fit_eval_count == 1)):
            raise ValueError(
                "Die Fit-Auswertungsanzahl muss 0 oder mindestens 2 sein."
            )

        if model.layout_functions not in (0, 1):
            raise ValueError("Das Export-Layout muss AllPerLine oder OnePerLine sein.")
        if model.header_style not in (0, 1, 2):
            raise ValueError("Der Header-Stil muss None, Simple oder Gnuplot sein.")

    @staticmethod
    def _paths_refer_to_same_file(first: str, second: str) -> bool:
        if os.path.exists(first) and os.path.exists(second):
            try:
                return os.path.samefile(first, second)
            except OSError:
                pass
        canonical_first = os.path.normcase(
            os.path.realpath(os.path.abspath(first))
        )
        canonical_second = os.path.normcase(
            os.path.realpath(os.path.abspath(second))
        )
        return canonical_first == canonical_second

    def _curve_names_to_export(
        self, curve_names: List[str], model: ModelExport
    ) -> List[str]:
        excluded = set(model.curve_names_not_exported)
        result: List[str] = []
        for name in curve_names:
            if name in excluded or name in result:
                continue
            curve = self._doc.coord_system.graph_curves.get(name)
            if curve is None or self._curve_connect_as(name) == 4:
                continue
            result.append(name)
        return result

    def _curve_connect_as(self, curve_name: str) -> int:
        """0/1=Funktion, 2/3=Relation, 4=Achsenkurve; ohne Stil Funktion."""
        curve = self._doc.coord_system.graph_curves.get(curve_name)
        if curve is None or curve.curve_style is None:
            return 0
        attributes = curve.curve_style.line_style_attributes or {}
        try:
            value = int(attributes.get("ConnectAs", 0))
        except (TypeError, ValueError):
            return 0
        return value if value in range(5) else 0

    @staticmethod
    def _header_style(model: ModelExport) -> int:
        return model.header_style if model.header else 0

    def _write(self, out, curve_names: List[str], model: ModelExport) -> None:
        style = self._header_style(model)
        writer = _RowWriter(
            out,
            model.delimiter.value,
            gnuplot=style == 2,
            decimal_separator=model.decimal_separator.value,
        )
        tables = self._build_tables(
            curve_names,
            model,
            layout_functions=model.layout_functions,
        )

        for index, table in enumerate(tables):
            header = list(table.headers)
            if index:
                out.write("\n\n" if style == 2 else "\n")
            if style:
                if style == 2 and header:
                    header = [f"# {header[0]}", *header[1:]]
                writer.writerow(header)
            for row in table.rows:
                writer.writerow(row)

    def _build_tables(
        self,
        curve_names: List[str],
        model: ModelExport,
        *,
        layout_functions: int,
    ) -> List[ExportTable]:
        functions = [name for name in curve_names
                     if self._curve_connect_as(name) in (0, 1)]
        relations = [name for name in curve_names
                     if self._curve_connect_as(name) in (2, 3)]

        tables: List[ExportTable] = []
        if layout_functions == 0:
            table = self._function_table(functions, model)
            if table is not None:
                tables.append(ExportTable(*table))
            table = self._relation_table(relations, model)
            if table is not None:
                tables.append(ExportTable(*table))
        else:
            shared_x_values: Optional[List[float]] = None
            if functions:
                shared_curve_data = {
                    name: self._finite_points(self._get_graph_points(name))
                    for name in functions
                }
                shared_x_values = self._function_x_values(
                    shared_curve_data, model
                )
            for name in functions:
                table = self._function_table(
                    [name], model, x_values=shared_x_values
                )
                if table is not None:
                    tables.append(ExportTable(*table))
            for name in relations:
                table = self._relation_table([name], model)
                if table is not None:
                    tables.append(ExportTable(*table))
        return tables

    def _function_table(
        self,
        curve_names: List[str],
        model: ModelExport,
        x_values: Optional[List[float]] = None,
    ) -> Optional[Tuple[List[object], List[List[object]]]]:
        if not curve_names:
            return None
        curve_data = {
            name: self._finite_points(self._get_graph_points(name))
            for name in curve_names
        }
        if x_values is None:
            x_values = self._function_x_values(curve_data, model)
        if not x_values:
            return None

        python_interpolation = self._python_interpolation_active(model)
        interpolation_fits = (
            self._fit_interpolation_results(
                curve_data, model, x_values=x_values
            )
            if python_interpolation
            and model.interpolation_method is ExportInterpolationMethod.FIT
            else {}
        )
        raw = model.points_selection_functions == 3 and not python_interpolation
        rows: List[List[object]] = []
        for x_value in x_values:
            values: List[object] = []
            for name in curve_names:
                if python_interpolation:
                    value = self._python_interpolated_value(
                        curve_data[name],
                        x_value,
                        model,
                        interpolation_fits.get(name),
                    )
                elif raw:
                    value = self._raw_value_at(curve_data[name], x_value)
                else:
                    value = self._evaluate_function(
                        curve_data[name], x_value,
                        model.extrapolate_outside_endpoints,
                        smooth=self._curve_connect_as(name) == 0,
                    )
                values.append("" if value is None else value)
            if any(value != "" for value in values):
                formatted_x = self._format_x(
                    x_value, other=1.0, model=model
                )
                formatted_values = [
                    "" if value == "" else self._format_y(
                        value, other=x_value, model=model
                    )
                    for value in values
                ]
                rows.append([formatted_x, *formatted_values])
        if not rows:
            return None
        return [model.x_label, *curve_names], rows

    def _function_x_values(
        self,
        curve_data: Dict[str, List[Tuple[float, float]]],
        model: ModelExport,
    ) -> List[float]:
        nonempty = [points for points in curve_data.values() if points]
        if not nonempty:
            return []
        generated: List[float] = []
        if model.interpolate_on:
            minimum = min(x for points in nonempty for x, _ in points)
            maximum = max(x for points in nonempty for x, _ in points)
            if minimum == maximum:
                generated = [minimum]
            else:
                if self._doc.model_coords.is_log_x():
                    if minimum <= 0:
                        raise ValueError(
                            "Ein gleichmaessiges Raster auf logarithmischer "
                            "x-Achse benoetigt positive x-Werte."
                        )
                    grid = np.geomspace(
                        minimum, maximum, model.interpolate_count
                    )
                else:
                    grid = np.linspace(
                        minimum, maximum, model.interpolate_count
                    )
                generated = [float(value) for value in grid]

        if model.interpolate_across_curves:
            measured = [x for points in nonempty for x, _ in points]
            return self._merge_interpolation_x_values(generated, measured)
        if generated:
            return generated

        selection = model.points_selection_functions
        sources = (
            [next(iter(curve_data.values()))]
            if selection == 1
            else nonempty
        )
        values = self._merge_nearby_values(
            x for points in sources for x, _ in points
        )
        if selection != 2 or len(values) < 2:
            return values
        return self._periodic_x_values(values[0], values[-1], model)

    @staticmethod
    def _python_interpolation_active(model: ModelExport) -> bool:
        return bool(model.interpolate_on or model.interpolate_across_curves)

    def _fit_interpolation_results(
        self,
        curve_data: Dict[str, List[Tuple[float, float]]],
        model: ModelExport,
        *,
        x_values: Optional[List[float]] = None,
    ) -> Dict[str, object]:
        """Berechnet pro Kurve genau einen Fit fuer alle Zwischenwerte."""
        from core.curve_analyzer import CurveAnalyzer, FitStrategy

        strategy = FitStrategy(model.fit_strategy_value)
        analyzer = CurveAnalyzer()
        results: Dict[str, object] = {}
        for curve_name, points in curve_data.items():
            if len({x for x, _ in points}) < 2:
                continue
            if x_values is not None:
                minimum = min(x for x, _ in points)
                maximum = max(x for x, _ in points)
                needs_fit = any(
                    minimum <= x_value <= maximum
                    and self._measured_value_at(points, x_value) is None
                    for x_value in x_values
                )
                if not needs_fit:
                    continue
            try:
                results[curve_name] = analyzer.fit(
                    [x for x, _ in points],
                    [y for _, y in points],
                    strategy,
                )
            except Exception as exc:
                raise ValueError(
                    f"Fit-Interpolation fuer Kurve {curve_name!r} "
                    f"fehlgeschlagen: {exc}"
                ) from exc
        return results

    def _python_interpolated_value(
        self,
        points: List[Tuple[float, float]],
        x_value: float,
        model: ModelExport,
        fit_result=None,
    ) -> Optional[float]:
        """Ergaenzt nur echte Zwischenwerte, niemals eine Extrapolation."""
        measured = self._measured_value_at(points, x_value)
        if measured is not None:
            return measured
        if len(points) < 2:
            return None
        minimum = min(x for x, _ in points)
        maximum = max(x for x, _ in points)
        if x_value < minimum or x_value > maximum:
            return None

        if model.interpolation_method is ExportInterpolationMethod.LINEAR:
            return self._evaluate_function(
                points,
                x_value,
                extrapolate=False,
                smooth=False,
            )
        if fit_result is None:
            return None
        try:
            value = float(fit_result.evaluate(x_value))
        except (ArithmeticError, TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    def _periodic_x_values(
        self, minimum: float, maximum: float, model: ModelExport
    ) -> List[float]:
        interval = float(model.points_interval_functions)
        if interval <= 0 or minimum == maximum:
            return [] if interval <= 0 else [minimum]

        is_log = self._doc.model_coords.is_log_x()
        graph_units = model.points_interval_units_functions == 0
        if is_log and graph_units and minimum > 0 and interval > 1:
            values = [minimum]
            exponent = math.ceil(math.log(minimum, interval) - 1e-12)
            value = interval ** exponent
            if value <= minimum * (1.0 + 1e-12):
                value *= interval
            while value < maximum * (1.0 - 1e-12) and len(values) < 10000:
                values.append(value)
                value *= interval
            if values[-1] != maximum:
                values.append(maximum)
            return values

        if graph_units:
            values = [minimum]
            value = math.ceil(minimum / interval - 1e-12) * interval
            if value <= minimum + abs(interval) * 1e-12:
                value += interval
            while value < maximum - abs(interval) * 1e-12 and len(values) < 10000:
                values.append(value)
                value += interval
            if values[-1] != maximum:
                values.append(maximum)
            return values
        if is_log:
            if minimum <= 0:
                return []
            try:
                start = self._xfrm.graph_to_screen(minimum, 1.0)
                stop = self._xfrm.graph_to_screen(maximum, 1.0)
                distance = math.dist(start, stop)
            except TransformError:
                distance = 0.0
            fraction = (
                interval / distance
                if math.isfinite(distance) and interval < distance
                else 1.0
            )
            scale = math.exp(
                fraction * (math.log(maximum) - math.log(minimum))
            )
            if not math.isfinite(scale) or scale <= 1.0:
                return [minimum]
            values = []
            value = minimum
            while value <= maximum and len(values) < 10000:
                values.append(value)
                next_value = value * scale
                if next_value <= value:
                    break
                value = next_value
            return values

        try:
            start = self._xfrm.graph_to_screen(minimum, 1.0)
            stop = self._xfrm.graph_to_screen(maximum, 1.0)
            delta_screen_x = stop[0] - start[0]
        except TransformError:
            delta_screen_x = 0.0
        fraction = (
            interval / delta_screen_x
            if interval < delta_screen_x
            else 1.0
        )
        delta = fraction * (maximum - minimum)
        if not math.isfinite(delta) or delta <= 0:
            return [minimum]
        values = []
        value = minimum
        while value <= maximum and len(values) < 10000:
            values.append(value)
            next_value = value + delta
            if next_value <= value:
                break
            value = next_value
        return values

    def _relation_table(
        self, curve_names: List[str], model: ModelExport
    ) -> Optional[Tuple[List[object], List[List[object]]]]:
        if not curve_names:
            return None
        curve_data: List[Tuple[str, List[Tuple[float, float]]]] = []
        for name in curve_names:
            points = self._finite_points(self._get_graph_points(name))
            if model.interpolate_on:
                if (
                    model.interpolation_method
                    is ExportInterpolationMethod.LINEAR
                    and len(points) >= 2
                ):
                    points = self._interpolate(
                        points, model.interpolate_count
                    )
            elif model.points_selection_relations == 0:
                points = self._resample_relation_curve(
                    name,
                    model.points_interval_relations,
                    screen_units=model.points_interval_units_relations == 1,
                    smooth=self._curve_connect_as(name) == 2,
                )
            curve_data.append((name, points))

        max_rows = max((len(points) for _, points in curve_data), default=0)
        if max_rows == 0:
            return None
        header = [
            column
            for name, _ in curve_data
            for column in (model.x_label, name)
        ]
        rows: List[List[object]] = []
        for index in range(max_rows):
            row: List[object] = []
            for _, points in curve_data:
                if index < len(points):
                    x_value, y_value = points[index]
                    row.extend((
                        self._format_x(
                            x_value, other=y_value, model=model
                        ),
                        self._format_y(
                            y_value, other=x_value, model=model
                        ),
                    ))
                else:
                    row.extend(("", ""))
            rows.append(row)
        return header, rows

    def _resample_relation_curve(
        self,
        curve_name: str,
        interval: float,
        *,
        screen_units: bool,
        smooth: bool,
    ) -> List[Tuple[float, float]]:
        samples = self._get_curve_samples(curve_name)
        if not samples or interval <= 0 or not math.isfinite(interval):
            return []
        if len(samples) == 1:
            return [(samples[0][3], samples[0][4])]

        if smooth:
            return self._resample_relation_smooth(
                samples, interval, screen_units=screen_units
            )

        positions = [
            (sample[1], sample[2]) if screen_units
            else (sample[3], sample[4])
            for sample in samples
        ]
        ordinals: List[float] = []
        distance_along_segment = 0.0
        last_position = positions[0]
        last_ordinal = samples[0][0]
        for sample, position in zip(samples, positions):
            segment_length = math.dist(last_position, position)
            if math.isfinite(segment_length) and segment_length > 0:
                while (
                    distance_along_segment < segment_length
                    and len(ordinals) < 10000
                ):
                    local_fraction = distance_along_segment / segment_length
                    ordinal_span = sample[0] - last_ordinal
                    ordinals.append(
                        last_ordinal + local_fraction * ordinal_span
                    )
                    distance_along_segment += interval
                distance_along_segment -= segment_length
            last_ordinal = sample[0]
            last_position = position
        return [
            self._linear_relation_at(samples, ordinal)
            for ordinal in ordinals
        ]

    @staticmethod
    def _linear_relation_at(samples, ordinal: float) -> Tuple[float, float]:
        if ordinal <= samples[0][0]:
            return samples[0][3], samples[0][4]
        if ordinal >= samples[-1][0]:
            return samples[-1][3], samples[-1][4]
        for before, after in zip(samples, samples[1:]):
            if ordinal <= after[0]:
                span = after[0] - before[0]
                if span <= 0:
                    return before[3], before[4]
                fraction = (ordinal - before[0]) / span
                return (
                    before[3] + fraction * (after[3] - before[3]),
                    before[4] + fraction * (after[4] - before[4]),
                )
        return samples[-1][3], samples[-1][4]

    def _resample_relation_smooth(
        self, samples, interval: float, *, screen_units: bool
    ) -> List[Tuple[float, float]]:
        t_values = self._strict_ordinals(samples)
        is_log_x = self._doc.model_coords.is_log_x()
        is_log_y = self._doc.model_coords.is_log_y()
        graph_values: List[Tuple[float, float]] = []
        interval_values: List[Tuple[float, float]] = []
        for sample in samples:
            graph_x, graph_y = sample[3], sample[4]
            if is_log_x and graph_x <= 0:
                return []
            if is_log_y and graph_y <= 0:
                return []
            linear_graph = (
                math.log(graph_x) if is_log_x else graph_x,
                math.log(graph_y) if is_log_y else graph_y,
            )
            graph_values.append(linear_graph)
            interval_values.append(
                (sample[1], sample[2]) if screen_units else linear_graph
            )

        try:
            interval_spline = Spline(t_values, interval_values)
            graph_spline = Spline(t_values, graph_values)
        except ValueError:
            return [(sample[3], sample[4]) for sample in samples]

        ordinals: List[float] = []
        integrated = 0.0
        last_position = interval_values[0]
        t_min, t_max = t_values[0], t_values[-1]
        t_last = t_min
        last_interval_index = 0
        sample_count = 1000
        for index in range(sample_count):
            t_value = (
                t_min
                + (t_max - t_min) * index / (sample_count - 1.0)
            )
            position = interval_spline.interpolate(t_value)
            integrated += math.dist(position, last_position)
            while integrated >= interval and len(ordinals) < 10000:
                fraction = 0.0 if index == 0 else interval / integrated
                interpolated_t = (
                    (1.0 - fraction) * t_last + fraction * t_value
                )
                integrated -= interval
                t_last = interpolated_t
                ordinals.append(interpolated_t)
                last_interval_index = index
            t_last = t_value
            last_position = position
        if last_interval_index < sample_count - 1 and len(ordinals) < 10000:
            ordinals.append(t_max)

        result: List[Tuple[float, float]] = []
        for ordinal in ordinals:
            x_value, y_value = graph_spline.interpolate(ordinal)
            try:
                if is_log_x:
                    x_value = math.exp(x_value)
                if is_log_y:
                    y_value = math.exp(y_value)
            except OverflowError:
                continue
            if math_isfinite_pair(x_value, y_value):
                result.append((x_value, y_value))
        return result

    @staticmethod
    def _strict_ordinals(samples) -> List[float]:
        values: List[float] = []
        for index, sample in enumerate(samples):
            ordinal = float(sample[0])
            if values and ordinal <= values[-1]:
                ordinal = values[-1] + 1.0
            if not math.isfinite(ordinal):
                ordinal = float(index)
            values.append(ordinal)
        return values

    @staticmethod
    def _finite_points(
        points: List[Tuple[float, float]],
    ) -> List[Tuple[float, float]]:
        return [(float(x), float(y)) for x, y in points
                if math_isfinite_pair(x, y)]

    @staticmethod
    def _nearby(first: float, second: float) -> bool:
        return math.isclose(first, second, rel_tol=1e-10, abs_tol=1e-10)

    @staticmethod
    def _same_float(first: float, second: float) -> bool:
        """Erkennt nur unvermeidbare Rundungsunterschiede weniger ULP."""
        tolerance = 8.0 * max(math.ulp(first), math.ulp(second))
        return abs(first - second) <= tolerance

    def _same_interpolation_x(self, first: float, second: float) -> bool:
        """Vergleicht Raster-X in der tatsaechlich aufloesbaren Genauigkeit."""
        if first == second:
            return True
        try:
            first_screen = self._xfrm.graph_to_screen(first, 1.0)
            second_screen = self._xfrm.graph_to_screen(second, 1.0)
            screen_distance = math.dist(first_screen, second_screen)
        except (ArithmeticError, AttributeError, TransformError, ValueError):
            return self._same_float(first, second)
        if not math.isfinite(screen_distance):
            return self._same_float(first, second)
        return screen_distance <= 1e-6

    @classmethod
    def _merge_nearby_values(cls, values) -> List[float]:
        merged: List[float] = []
        for value in sorted(float(value) for value in values):
            if not math.isfinite(value):
                continue
            if not merged or not cls._nearby(merged[-1], value):
                merged.append(value)
        return merged

    def _merge_interpolation_x_values(
        self, generated, measured
    ) -> List[float]:
        """Vereint Raster- und Messwerte, ohne Messpunkte zu verschmelzen.

        Verschiedene gemessene x-Werte bleiben selbst dann getrennt, wenn
        sie numerisch sehr nahe beieinander liegen. Nur ein kuenstlich
        erzeugter Rasterwert darf bei nahezu gleicher Lage zugunsten des
        exakten Messwerts entfallen.
        """
        measured_values = sorted({
            float(value) for value in measured if math.isfinite(value)
        })
        generated_values: List[float] = []
        for candidate in generated:
            value = float(candidate)
            if not math.isfinite(value):
                continue
            index = bisect_left(measured_values, value)
            neighbours = measured_values[max(0, index - 1):index + 1]
            if any(
                self._same_interpolation_x(value, other)
                for other in neighbours
            ):
                continue
            generated_values.append(value)
        return sorted(set([*measured_values, *generated_values]))

    @staticmethod
    def _measured_value_at(
        points: List[Tuple[float, float]], x_value: float
    ) -> Optional[float]:
        """Liefert nur Werte einer exakt vorhandenen Messstuetzstelle."""
        matching = [y for x, y in points if x == x_value]
        return float(np.mean(matching)) if matching else None

    @classmethod
    def _raw_value_at(
        cls, points: List[Tuple[float, float]], x_value: float
    ) -> Optional[float]:
        matching = [y for x, y in points if cls._nearby(x, x_value)]
        return float(np.mean(matching)) if matching else None

    def _evaluate_function(
        self,
        points: List[Tuple[float, float]],
        x_value: float,
        extrapolate: bool,
        *,
        smooth: bool = False,
    ) -> Optional[float]:
        if not points:
            return None
        grouped: Dict[float, List[float]] = {}
        for x, y in points:
            grouped.setdefault(x, []).append(y)
        values = sorted(
            (x, float(np.mean(ys))) for x, ys in grouped.items()
        )
        if len(values) == 1:
            return values[0][1] if extrapolate or x_value == values[0][0] else None

        is_log_x = self._doc.model_coords.is_log_x()
        is_log_y = self._doc.model_coords.is_log_y()
        if is_log_x and (x_value <= 0 or any(x <= 0 for x, _ in values)):
            return None
        if is_log_y and any(y <= 0 for _, y in values):
            return None
        xs = np.asarray([
            math.log(x) if is_log_x else x for x, _ in values
        ], dtype=float)
        ys = np.asarray([
            math.log(y) if is_log_y else y for _, y in values
        ], dtype=float)
        target = math.log(x_value) if is_log_x else x_value
        if not extrapolate and (target < xs[0] or target > xs[-1]):
            return None
        if smooth and len(values) >= 3:
            return self._evaluate_smooth_function(
                xs, ys, target, is_log_y=is_log_y
            )
        if target <= xs[0]:
            left, right = 0, 1
        elif target >= xs[-1]:
            left, right = len(xs) - 2, len(xs) - 1
        else:
            right = int(np.searchsorted(xs, target, side="right"))
            left = right - 1
        span = xs[right] - xs[left]
        interpolated = ys[left] if span == 0 else (
            ys[left] + (target - xs[left]) * (ys[right] - ys[left]) / span
        )
        return float(math.exp(interpolated) if is_log_y else interpolated)

    @staticmethod
    def _evaluate_smooth_function(
        xs: np.ndarray,
        ys: np.ndarray,
        target: float,
        *,
        is_log_y: bool,
    ) -> Optional[float]:
        for x_value, y_value in zip(xs, ys):
            if target == x_value:
                return float(math.exp(y_value) if is_log_y else y_value)
        t_values = [float(index) for index in range(len(xs))]
        try:
            spline = Spline(t_values, list(zip(xs, ys)))
            t_low, t_high = t_values[0], t_values[-1]
            if target < xs[0]:
                denominator = xs[1] - xs[0]
                if denominator == 0:
                    return None
                t_start = (target - xs[0]) / denominator
                t_low, t_high = 2.0 * t_start, 0.0
            elif target > xs[-1]:
                denominator = xs[-1] - xs[-2]
                if denominator == 0:
                    return None
                t_start = t_high + (target - xs[-1]) / denominator
                t_low = t_values[-1]
                t_high += 2.0 * (t_start - t_low)

            t_current = (t_high + t_low) / 2.0
            t_delta = (t_high - t_low) / 4.0
            pair = spline.interpolate(t_current)
            for _ in range(32):
                pair = spline.interpolate(t_current)
                t_current += -t_delta if pair[0] > target else t_delta
                t_delta /= 2.0
            y_value = pair[1]
            result = math.exp(y_value) if is_log_y else y_value
        except (ArithmeticError, ValueError):
            return None
        return float(result) if math.isfinite(result) else None

    def _write_with_fit(self, out, curve_names: List[str],
                        model: ModelExport, fit_result_map: Dict,
                        fit_curve_map: Optional[Dict] = None) -> None:
        """
        Schreibt CSV mit Fit-Spalten und Formel-Kommentaren.
        Unterstuetzt mehrere Fits pro Kurve (z.B. poly2 + exponential).

        fit_result_map: fit_key -> CurveFitResult
        fit_curve_map:  fit_key -> curve_name (optional, sonst wird Key geparsed)
        """
        if not curve_names:
            return
        style = self._header_style(model)
        writer = _RowWriter(
            out,
            model.delimiter.value,
            gnuplot=style == 2,
            decimal_separator=model.decimal_separator.value,
        )

        # Fits nach Kurvennamen gruppieren
        fits_by_curve: Dict[str, List[tuple]] = {}  # curve_name -> [(fit_key, result)]
        for fit_key, result in fit_result_map.items():
            if fit_curve_map and fit_key in fit_curve_map:
                cname = fit_curve_map[fit_key]
            elif " [" in fit_key:
                cname = fit_key[:fit_key.rfind(" [")]
            else:
                cname = fit_key
            fits_by_curve.setdefault(cname, []).append((fit_key, result))

        python_interpolation = self._python_interpolation_active(model)
        source_curve_data = {
            curve_name: self._finite_points(
                self._get_graph_points(curve_name)
            )
            for curve_name in curve_names
        }
        function_data = {
            name: points
            for name, points in source_curve_data.items()
            if self._curve_connect_as(name) in (0, 1)
        }
        shared_x_values = (
            self._function_x_values(function_data, model)
            if python_interpolation and function_data else []
        )
        interpolation_fits = (
            self._fit_interpolation_results(
                function_data,
                model,
                x_values=shared_x_values,
            )
            if python_interpolation
            and model.interpolation_method is ExportInterpolationMethod.FIT
            else {}
        )
        interpolated_function_values: Dict[str, List[Optional[float]]] = {}
        if python_interpolation and function_data:
            for curve_name, points in function_data.items():
                interpolated_function_values[curve_name] = [
                    self._python_interpolated_value(
                        points,
                        x_value,
                        model,
                        interpolation_fits.get(curve_name),
                    )
                    for x_value in shared_x_values
                ]
            populated_indexes = [
                index
                for index in range(len(shared_x_values))
                if any(
                    values[index] is not None
                    for values in interpolated_function_values.values()
                )
            ]
            shared_x_values = [
                shared_x_values[index] for index in populated_indexes
            ]
            interpolated_function_values = {
                curve_name: [values[index] for index in populated_indexes]
                for curve_name, values in interpolated_function_values.items()
            }

        curve_data = []
        for curve_name in curve_names:
            points = source_curve_data[curve_name]
            if (
                python_interpolation
                and self._curve_connect_as(curve_name) in (0, 1)
            ):
                points = list(zip(
                    shared_x_values,
                    interpolated_function_values[curve_name],
                ))
            elif not python_interpolation and model.fit_eval_count:
                points = self._interpolate(points, model.fit_eval_count)
            elif (
                model.interpolate_on
                and model.interpolation_method
                is ExportInterpolationMethod.LINEAR
                and len(points) >= 2
            ):
                points = self._interpolate(points, model.interpolate_count)
            curve_data.append(
                (curve_name, points, fits_by_curve.get(curve_name, []))
            )

        # Formeln stehen vor genau einer rechteckigen Datentabelle.
        for curve_name, _, curve_fits in curve_data:
            writer.writerow([f"# Kurve: {curve_name}"])
            for _, result in curve_fits:
                writer.writerow([
                    f"# Fit [{result.strategy.value}]: {result.formula}"
                ])
                quality = result.quality
                writer.writerow([
                    f"#   R2 = {quality.r_squared:.4f}, "
                    f"RMSE = {quality.rmse:.4g}, AIC = {quality.aic:.2f}, "
                    f"n = {quality.n_points}"
                ])

        if style:
            columns: List[str] = []
            for curve_name, _, curve_fits in curve_data:
                columns.extend((f"{model.x_label}_{curve_name}", f"y_{curve_name}"))
                for _, result in curve_fits:
                    tag = result.strategy.value
                    columns.append(f"y_fit_{tag}_{curve_name}")
                    if model.fit_include_residuals:
                        columns.append(f"res_{tag}_{curve_name}")
            if style == 2 and columns:
                columns[0] = f"# {columns[0]}"
            writer.writerow(columns)

        max_rows = max((len(points) for _, points, _ in curve_data), default=0)
        for index in range(max_rows):
            row: List[object] = []
            for _, points, curve_fits in curve_data:
                column_count = 2 + len(curve_fits) * (
                    2 if model.fit_include_residuals else 1
                )
                if index >= len(points):
                    row.extend([""] * column_count)
                    continue

                x, y = points[index]
                row.extend((
                    self._format_x(
                        x, other=y if y is not None else 1.0, model=model
                    ),
                    "" if y is None else self._format_y(
                        y, other=x, model=model
                    ),
                ))
                for _, result in curve_fits:
                    if y is None:
                        row.append("")
                        if model.fit_include_residuals:
                            row.append("")
                        continue
                    try:
                        y_fit = float(result.evaluate(x))
                    except (ArithmeticError, TypeError, ValueError):
                        y_fit = float("nan")
                    row.append(
                        self._format_y(y_fit, other=x, model=model)
                        if math.isfinite(y_fit) else y_fit
                    )
                    if model.fit_include_residuals:
                        residual = y - y_fit
                        row.append(
                            self._format_y(
                                residual, other=x, model=model
                            )
                            if math.isfinite(residual) else residual
                        )
            writer.writerow(row)

    def _get_curve_samples(self, curve_name: str):
        """Liefert Ordinal-, Screen- und frisch transformierte Graphwerte."""
        coord_sys = self._doc.coord_system
        curve = coord_sys.graph_curves.get(curve_name)
        if not curve:
            return []

        if not getattr(self._xfrm, "is_defined", True):
            if curve.point_count():
                raise TransformError(
                    f"Kurve {curve_name!r} kann ohne definierte "
                    "Transformation nicht exportiert werden."
                )
            return []

        result = []
        for index, point in enumerate(curve.points_sorted_by_ordinal()):
            # Graphpunkte sind durch ihre Screenposition definiert. Ein eventuell
            # vorhandener pos_graph-Cache kann nach Verschieben oder einer neuen
            # Achsenkalibrierung veraltet sein und wird deshalb nicht exportiert.
            try:
                gx, gy = self._xfrm.screen_to_graph(
                    point.pos_screen[0], point.pos_screen[1])
                ordinal = (
                    float(point.ordinal)
                    if point.ordinal is not None
                    and math.isfinite(float(point.ordinal))
                    else float(index)
                )
                result.append((
                    ordinal,
                    float(point.pos_screen[0]),
                    float(point.pos_screen[1]),
                    gx,
                    gy,
                ))
            except TransformError as exc:
                raise TransformError(
                    f"Kurve {curve_name!r}, Punkt {point.identifier!r} "
                    f"konnte nicht transformiert werden: {exc}"
                ) from exc
        return result

    def _get_graph_points(self, curve_name: str) -> List[Tuple[float, float]]:
        """Berechnet die Graph-Koordinaten aus Screen-Koordinaten via Transform."""
        return [
            (sample[3], sample[4])
            for sample in self._get_curve_samples(curve_name)
        ]

    def _format_x(
        self,
        value: float,
        *,
        other: float = 1.0,
        model: Optional[ModelExport] = None,
    ):
        model = model or self._doc.model_export
        coords = self._doc.model_coords
        if coords.is_polar():
            return self._format_polar_theta(
                value, coords.units_theta, other=other, model=model
            )
        return self._format_nonpolar(
            value, coords.units_x, is_x=True, other=other, model=model
        )

    def _format_y(
        self,
        value: float,
        *,
        other: float = 1.0,
        model: Optional[ModelExport] = None,
    ):
        model = model or self._doc.model_export
        coords = self._doc.model_coords
        units = coords.units_radius if coords.is_polar() else coords.units_y
        return self._format_nonpolar(
            value, units, is_x=False, other=other, model=model
        )

    def _format_nonpolar(
        self,
        value: float,
        units: int,
        *,
        is_x: bool,
        other: float,
        model: ModelExport,
    ):
        if units == 0:
            return self._format_number_for_resolution(
                value, other, is_x=is_x, model=model
            )
        if units == 1:
            return self._format_dms(value, hemisphere=None, model=model)
        if units == 2:
            return self._format_dms(
                value,
                hemisphere="NS" if is_x else "EW",
                model=model,
            )
        if units == 3:
            return self._format_datetime(value, model=model)
        return self._localize_numeric_text(str(value), model)

    def _format_polar_theta(
        self,
        value: float,
        units: CoordUnitsPolarTheta,
        *,
        other: float,
        model: ModelExport,
    ):
        if units == CoordUnitsPolarTheta.DEGREES:
            # QString("%1").arg(double) verwendet sechs signifikante Stellen.
            return self._qt_number(value, model)
        if units == CoordUnitsPolarTheta.DEGREES_MINUTES:
            negative = value < 0
            absolute = abs(value)
            degrees = math.floor(absolute)
            minutes = (absolute - degrees) * 60.0
            if negative:
                degrees *= -1
            return f"{degrees}° {self._qt_number(minutes, model)}′"
        if units == CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS:
            return self._format_dms(value, hemisphere=None, model=model)
        if units == CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW:
            return self._format_dms(value, hemisphere="NS", model=model)
        return self._format_number_for_resolution(
            value, other, is_x=True, model=model
        )

    def _format_number_for_resolution(
        self,
        value: float,
        other: float,
        *,
        is_x: bool,
        model: Optional[ModelExport] = None,
    ) -> str:
        """Qt-`g`-Format mit der nativen graphischen Pixelauflösung."""
        model = model or self._doc.model_export
        value = float(value)
        other = float(other)
        if not math.isfinite(value):
            raise ValueError("Exportwert ist nicht endlich")
        if value == 0.0:
            return "0"

        try:
            graph = (value, other) if is_x else (other, value)
            screen = self._xfrm.graph_to_screen(*graph)
            shifted = self._xfrm.screen_to_graph(
                screen[0] + 1.0, screen[1] + 1.0
            )
            resolution = shifted[0] - graph[0] if is_x else shifted[1] - graph[1]
        except (ArithmeticError, AttributeError, TransformError, ValueError):
            resolution = float("nan")

        if not math.isfinite(resolution) or resolution == 0.0:
            precision = 5
        else:
            power_value = math.floor(math.log10(abs(value)))
            power_resolution = math.floor(math.log10(abs(resolution)))
            precision = (
                power_value
                - power_resolution
                + 1
                + self._doc.model_general.extra_precision
                + 1
            )
            # Unterhalb der auflösbaren Größenordnung ist Null die ehrliche
            # Darstellung; zugleich werden Transformations-Rundungsreste wie
            # 1e-13 nicht als scheinbar gemessene Werte exportiert.
            if precision <= 0:
                return "0"

        precision = max(1, min(int(precision), 99))
        return self._localize_numeric_text(
            format(value, f".{precision}g"), model
        )

    def _format_dms(
        self,
        value: float,
        *,
        hemisphere: Optional[str],
        model: Optional[ModelExport] = None,
    ) -> str:
        model = model or self._doc.model_export
        negative = value < 0
        absolute = abs(value)
        degrees = math.floor(absolute)
        remainder = absolute - degrees
        minutes = math.floor(remainder * 60.0)
        remainder -= minutes / 60.0
        seconds = remainder * 3600.0
        if hemisphere is None:
            if negative:
                degrees *= -1
            suffix = ""
        elif hemisphere == "NS":
            suffix = " S" if negative else " N"
        else:
            suffix = " W" if negative else " E"
        return (
            f"{degrees}° {minutes}′ "
            f"{self._qt_number(seconds, model)}″{suffix}"
        )

    @classmethod
    def _qt_number(cls, value: float, model: ModelExport) -> str:
        return cls._localize_numeric_text(format(float(value), ".6g"), model)

    @staticmethod
    def _localize_numeric_text(text: str, model: ModelExport) -> str:
        if model.decimal_separator is ExportDecimalSeparator.COMMA:
            return text.replace(".", ",")
        return text

    def _format_datetime(
        self,
        value: float,
        *,
        model: Optional[ModelExport] = None,
    ) -> str:
        model = model or self._doc.model_export
        seconds = int(value)
        try:
            moment = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
                seconds=seconds
            )
        except (OverflowError, ValueError):
            return self._localize_numeric_text(str(value), model)

        zone_name = os.environ.get("TZ")
        if zone_name:
            try:
                moment = moment.astimezone(ZoneInfo(zone_name))
            except (OSError, OverflowError, ValueError, ZoneInfoNotFoundError):
                try:
                    moment = moment.astimezone()
                except (OSError, OverflowError, ValueError):
                    # Einige Windows-Laufzeiten koennen lokale Zeit fuer
                    # historische negative Unix-Zeitstempel nicht bestimmen.
                    # UTC ist dann ein sicherer, weiterhin gueltiger Fallback.
                    pass
        else:
            try:
                moment = moment.astimezone()
            except (OSError, OverflowError, ValueError):
                pass

        date_formats = {
            0: "",
            1: f"{moment.month:02d}/{moment.day:02d}/{moment.year:04d}",
            2: f"{moment.day:02d}/{moment.month:02d}/{moment.year:04d}",
            3: f"{moment.year:04d}/{moment.month:02d}/{moment.day:02d}",
        }
        time_formats = {
            0: "",
            1: f"{moment.hour:02d}/{moment.minute:02d}",
            2: (
                f"{moment.hour:02d}:{moment.minute:02d}:"
                f"{moment.second:02d}"
            ),
        }
        date = date_formats.get(self._doc.model_coords.units_date, "")
        time = time_formats.get(self._doc.model_coords.units_time, "")
        return " ".join(part for part in (date, time) if part)

    @staticmethod
    def _interpolate(points: List[Tuple[float, float]],
                     count: int) -> List[Tuple[float, float]]:
        """
        X-monotone, lineare Interpolation mit gleichmäßig verteilten X-Werten.

        Die Punkte werden nach X sortiert und gleiche X-Werte zusammengefasst.
        Damit kann X weder zurücklaufen noch wie bei einem parametrischen kubischen
        Spline über den Datenbereich hinausschwingen.
        """
        if len(points) < 2:
            return points
        if count < 2:
            raise ValueError("Die Interpolationsanzahl muss mindestens 2 sein.")

        finite = [(float(x), float(y)) for x, y in points
                  if math_isfinite_pair(x, y)]
        if len(finite) < 2:
            return finite
        finite.sort(key=lambda point: point[0])

        unique_x: List[float] = []
        grouped_y: List[List[float]] = []
        for x, y in finite:
            if unique_x and x == unique_x[-1]:
                grouped_y[-1].append(y)
            else:
                unique_x.append(x)
                grouped_y.append([y])
        unique_y = [float(np.mean(values)) for values in grouped_y]
        if len(unique_x) == 1:
            return [(unique_x[0], unique_y[0])]

        x_new = np.linspace(unique_x[0], unique_x[-1], count)
        y_new = np.interp(x_new, unique_x, unique_y)
        return [(float(x), float(y)) for x, y in zip(x_new, y_new)]


def math_isfinite_pair(x: float, y: float) -> bool:
    """Kleine lokale Hilfe ohne eine weitere numerische Ausnahmequelle."""
    try:
        return bool(np.isfinite(float(x)) and np.isfinite(float(y)))
    except (TypeError, ValueError):
        return False
