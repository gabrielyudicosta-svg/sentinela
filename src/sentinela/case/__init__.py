"""Dossiê do caso: evidências verificáveis e um relatório escrito pela IA, conferido."""

from sentinela.case.evidence import CaseBuilder, CaseFile, Evidence
from sentinela.case.writer import (
    Report,
    build_prompt,
    check_report,
    gemini_complete,
    template_report,
    write_report,
)

__all__ = [
    "CaseBuilder",
    "CaseFile",
    "Evidence",
    "Report",
    "build_prompt",
    "check_report",
    "gemini_complete",
    "template_report",
    "write_report",
]
