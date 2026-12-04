"""Report formats built from one deterministic scan dossier."""
import csv
from html import escape
from io import BytesIO, StringIO
import json

from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .verification import report_rows
from .defect_risk import report_rows as risk_rows

ORDER = {level: position for position, level in enumerate(("critical", "high", "medium", "low", "info"))}


def priority(item):
    return ORDER.get(item["severity"], len(ORDER)), item["file"], item["start_line"] or 0, item["rule_id"]


def export_rows(data, limit=None):
    scan = data["scan"]
    yield ("Overview", "Repository", "", "", "", "", "", scan["repository"] or scan["source_kind"], "", "")
    yield ("Overview", "Snapshot", "", "", "", "", "", scan["snapshot"], "", "")
    yield ("Overview", "Processing", "", "", "", "", scan["status"], f'{scan["processed"]}/{scan["total"]} files', "", "")
    for key, value in data["counts"].items():
        yield ("Overview", "Finding count", "", "", "", key, "", value, "", "")
    for key, value in scan["coverage"].items():
        yield ("Coverage", key, "", "", "", "", "", json.dumps(value, ensure_ascii=False, sort_keys=True), "", "")
    for key, value in data["quality_metrics"].items():
        yield ("Quality", key, "", "", "", "", "", value if value is not None else "Unavailable", "", "")
    for run in data["history"]:
        yield ("History", run["created_at"], "", "", "", "", run["status"], run["id"], "", "")
    if dossier := data.get("verification"):
        yield from report_rows(dossier)
    if risk := data.get("defect_risk"):
        yield from risk_rows(risk)
    findings = data["findings"]
    for item in findings[:limit]:
        yield (item["category"], item["title"], item["file"], item["start_line"], item["end_line"],
               item["severity"], item["verification_status"],
               f'{item["rule_id"]}: {item["evidence"]} ({item["confidence"]} confidence). {item["explanation"]}',
               item["impact"], item["remediation"])
        if dep := item.get("dependency"):
            yield ("Advisory", dep.get("package") or item["rule_id"], item["file"], item["start_line"], item["end_line"],
                   item["severity"], item["verification_status"], json.dumps(dep, ensure_ascii=False), "", "")
    if limit and len(findings) > limit:
        yield ("Overview", "PDF detail limit", "", "", "", "", "", f"{len(findings) - limit} findings omitted. See JSON or CSV.", "", "")
    context = data.get("intelligence")
    if context:
        graph = context["graph"]
        for key, value in (("coverage", context["coverage"]), ("semantic status", context["semantics"]),
                           ("graph limited", graph["limited"]),
                           ("files", len(graph["nodes"])), ("relationships", len(graph["edges"]))):
            yield ("Architecture", key, "", "", "", "", "", json.dumps(value, ensure_ascii=False), "", "")
        for cycle in graph["cycles"][:limit]:
            yield ("Architecture", "Cycle", "", "", "", "", "", " -> ".join(cycle["path"]), "", "")
        for edge in graph["edges"][:limit]:
            yield ("Architecture", edge["kind"], edge["source"], edge["line"], edge["line"], "", edge["confidence"],
                   edge["target"] or edge["dependency"], "", "")
        for group in (context["clones"] + context["semantic_candidates"])[:limit]:
            yield ("Duplication", group["type"], "", "", "", "", "",
                   json.dumps({**group, "members": group["members"][:25] if limit else group["members"]}, ensure_ascii=False),
                   "", group.get("recommendation", ""))
        if limit:
            yield ("Architecture", "PDF detail limit", "", "", "", "", "",
                   "Up to 100 entries per architecture subsection and 25 clone locations per group are shown. See JSON or CSV.", "", "")
    for review in data["ai_reviews"][:limit]:
        yield ("AI review", review["finding_id"] or "Repository review", "", "", "", "", review["verification"],
               review["answer"] + " | " + "; ".join(review["root_causes"]),
               "; ".join(f'{ref["file"]}:{ref["start_line"] or "?"}-{ref["end_line"] or "?"}'
                         for ref in review["citations"]),
               "; ".join(review["remediation"]))


def csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_report(data):
    return csv_rows(export_rows(data))


def csv_rows(rows, filename="repoguard-scan.csv"):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(("section", "title", "file", "start_line", "end_line", "severity", "verification", "evidence", "impact", "remediation"))
    writer.writerows(tuple(map(csv_cell, row)) for row in rows)
    return Response(buffer.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def pdf_report(data):
    return pdf_rows(export_rows(data, 100))


def pdf_rows(rows, title="RepoGuard engineering report", filename="repoguard-scan.pdf"):
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles["Heading3"].textColor = colors.HexColor("#3730a3")
    story = [Paragraph(escape(title), styles["Title"]), Spacer(1, 10)]
    for section, label, file, start, end, severity, status, evidence, impact, remediation in rows:
        heading = f"{section} | {label}" + (f" | {severity}" if severity else "")
        # Keep headings short enough to travel with the first body lines.
        story.append(Paragraph(escape(heading[:110] + ("…" if len(heading) > 110 else "")), styles["Heading3"]))
        fields = [
            heading if len(heading) > 110 else "",
            f"{file}:{start or '?'}-{end or '?'}" if file else "",
            status, str(evidence), f"Impact: {impact}" if impact else "",
            f"Remediation: {remediation}" if remediation else "",
        ]
        story.append(Paragraph("<br/>".join(escape(value) for value in fields if value), styles["BodyText"]))
        story.append(Spacer(1, 6))

    def page_number(canvas, document):
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(document.pagesize[0] - 45, 34, f"RepoGuard | {document.page}")

    SimpleDocTemplate(buffer, title=title, bottomMargin=54).build(
        story, onFirstPage=page_number, onLaterPages=page_number)
    return Response(buffer.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
