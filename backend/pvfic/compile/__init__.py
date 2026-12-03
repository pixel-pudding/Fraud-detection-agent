"""Verification-gated report compilation and the Report Integrity Invariant (Stage D)."""

from pvfic.compile.compiler import CaseReport, ReportLine, compile_report
from pvfic.compile.invariant import Violation, audit

__all__ = ["CaseReport", "ReportLine", "compile_report", "audit", "Violation"]
