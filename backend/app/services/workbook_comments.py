"""Add rationale comments without reserializing the original workbook."""
import io
import posixpath
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.comments.comment_sheet import CommentRecord, CommentSheet
from openpyxl.xml.functions import fromstring, tostring

from app.utils import safe_xml

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
C = "http://schemas.openxmlformats.org/package/2006/content-types"


def add_rationales(content, edits, case, revision):
    reasons = {key: value["reason"] for key, value in edits.items() if "reason" in value}
    if not reasons:
        return content
    with ZipFile(io.BytesIO(content)) as archive:
        parts = {info.filename: archive.read(info.filename) for info in archive.infolist()}
        infos = {info.filename: info for info in archive.infolist()}
    book = load_workbook(io.BytesIO(content))
    changed = set()
    for key, reason in reasons.items():
        sheet, address = key.rsplit("!", 1)
        book[sheet][address].comment = Comment(f"{case} / r{revision}\n{reason}", "Bread-terminal") if reason else None
        changed.add(sheet)
    wb = safe_xml.fromstring_workbook(parts["xl/workbook.xml"])
    wb_rels = {
        node.get("Id"): node.get("Target")
        for node in safe_xml.fromstring_workbook(
            parts["xl/_rels/workbook.xml.rels"]
        )
    }
    ct = safe_xml.fromstring_workbook(parts["[Content_Types].xml"])
    for index, sheet in enumerate(wb.find(f"{{{S}}}sheets"), 1):
        name = sheet.get("name")
        if name not in changed:
            continue
        target = wb_rels[sheet.get(f"{{{OFFICE_NS}}}id")]
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
        rel_path = posixpath.join(posixpath.dirname(path), "_rels", posixpath.basename(path) + ".rels")
        rels = (
            safe_xml.fromstring_workbook(parts[rel_path])
            if rel_path in parts
            else ET.Element(f"{{{R}}}Relationships")
        )
        def relation(kind, default_path):
            existing = next((node for node in rels if node.get("Type") == f"{OFFICE_NS}/{kind}"), None)
            if existing is None:
                ids = {node.get("Id") for node in rels}
                identifier = f"bread{kind}"
                while identifier in ids:
                    identifier += "_"
                existing = ET.SubElement(rels, f"{{{R}}}Relationship", {"Id": identifier, "Type": f"{OFFICE_NS}/{kind}", "Target": "/" + default_path})
            location = existing.get("Target")
            return existing.get("Id"), location.lstrip("/") if location.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(path), location))
        _, comment_path = relation("comments", f"xl/comments/bread{index}.xml")
        vml_id, vml_path = relation("vmlDrawing", f"xl/drawings/bread{index}.vml")
        records = [CommentRecord.from_cell(cell) for row in book[name] for cell in row if cell.comment]
        comments = CommentSheet.from_comments(records)
        parts[comment_path] = tostring(comments.to_tree())
        if vml_path in parts:
            safe_xml.validate_bytes(
                parts[vml_path], max_bytes=safe_xml.WORKBOOK_MAX_BYTES,
            )
            parts[vml_path] = comments.write_shapes(fromstring(parts[vml_path]))
        else:
            parts[vml_path] = comments.write_shapes(None)
        root = safe_xml.fromstring_workbook(parts[path])
        legacy = root.find(f"{{{S}}}legacyDrawing")
        if legacy is None:
            legacy = ET.Element(f"{{{S}}}legacyDrawing")
            following = {"legacyDrawingHF", "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst"}
            position = next((i for i, node in enumerate(root) if node.tag.split("}")[-1] in following), len(root))
            root.insert(position, legacy)
        legacy.set(f"{{{OFFICE_NS}}}id", vml_id)
        parts[path] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        parts[rel_path] = ET.tostring(rels, encoding="utf-8", xml_declaration=True)
        if not any(node.get("PartName") == "/" + comment_path for node in ct):
            ET.SubElement(ct, f"{{{C}}}Override", {"PartName": "/" + comment_path, "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"})
    if not any(node.get("Extension") == "vml" for node in ct):
        ET.SubElement(ct, f"{{{C}}}Default", {"Extension": "vml", "ContentType": "application/vnd.openxmlformats-officedocument.vmlDrawing"})
    parts["[Content_Types].xml"] = ET.tostring(ct, encoding="utf-8", xml_declaration=True)
    book.close()
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, raw in parts.items():
            archive.writestr(infos.get(name, name), raw)
    return output.getvalue()
