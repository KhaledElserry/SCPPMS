"""ReportController - UC: Generate Reports (FR14)."""
from __future__ import annotations

import csv
import io
from datetime import date

from ..enums import PaymentStatus
from ..store import Store


class ReportController:
    def __init__(self, store: Store):
        self.store = store

    def occupancy_report(self) -> list[dict]:
        return [
            {"lot_id": lot.lot_id, "name": lot.name, "capacity": lot.capacity,
             "occupancy": lot.get_occupancy(), "free_spaces": lot.get_free_spaces(),
             "full": lot.is_full()}
            for lot in self.store.lots.values()
        ]

    def permits_report(self, start: date, end: date) -> list[dict]:
        return [
            {"permit_id": p.permit_id, "type": p.type.value, "status": p.status.value,
             "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat()}
            for p in self.store.permits.values()
            if start <= p.start_date <= end
        ]

    def citations_report(self, start: date, end: date) -> list[dict]:
        return [
            {"citation_id": c.citation_id, "plate": c.plate_number, "code": c.violation_code.value,
             "fine": c.fine_amount, "status": c.status.value, "issued_at": c.issued_at.isoformat()}
            for c in self.store.citations.values()
            if start <= c.issued_at.date() <= end
        ]

    def revenue_report(self, start: date, end: date) -> dict:
        total = 0.0
        for payment in self.store.payments.values():
            if payment.status == PaymentStatus.SUCCESS and payment.paid_at and start <= payment.paid_at.date() <= end:
                total += payment.amount
        return {"start": start.isoformat(), "end": end.isoformat(), "total_revenue": total}

    def export_csv(self, rows: list[dict]) -> str:
        if not rows:
            return ""
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()

    def export_pdf(self, title: str, rows: list[dict]) -> bytes:
        """FR14: dependency-free, text-only PDF (one page per ~45 lines).

        A real deployment would use a PDF library; for the prototype a
        hand-written PDF keeps requirements.txt free of extra packages.
        """
        lines = [title, ""]
        if rows:
            keys = list(rows[0].keys())
            lines.append(" | ".join(keys))
            lines.extend(" | ".join(str(r.get(k, "")) for k in keys) for r in rows)
        else:
            lines.append("(no data)")
        pages = [lines[i:i + 45] for i in range(0, len(lines), 45)]

        def esc(t: str) -> str:
            t = t.encode("latin-1", "replace").decode("latin-1")
            return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

        objs: list[bytes] = []
        n_pages = len(pages)
        page_ids = [4 + 2 * i for i in range(n_pages)]
        objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
        objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
        for i, page in enumerate(pages):
            content_id = page_ids[i] + 1
            objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                         f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>").encode())
            stream = "BT /F1 9 Tf 36 760 Td 14 TL\n" + "\n".join(f"({esc(l)}) '" for l in page) + "\nET"
            data = stream.encode("latin-1")
            objs.append(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n")
        offsets = []
        for num, body in enumerate(objs, start=1):
            offsets.append(len(out))
            out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)
