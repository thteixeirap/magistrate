"""Reports of a run: Markdown for the PR, standalone HTML (RPT-02, RPT-03)."""

from magistrate.report.html import render_html
from magistrate.report.markdown import render_markdown
from magistrate.report.model import ReportView, build_report

__all__ = ["ReportView", "build_report", "render_html", "render_markdown"]
