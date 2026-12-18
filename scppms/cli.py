"""
CLI (View layer of the MVC architecture). Talks only to controllers
(Permit/Access/Citation/VisitorPass/Report) and to the Store for simple
look-ups -- it holds no business rules of its own.

Run with:  python -m scppms.cli
"""
from __future__ import annotations

import os
from datetime import date

from .app import load_or_seed_app
from .clock import OffsetClock
from .enums import PermitType, Role, ViolationCode
from .exceptions import DomainError


def _ask(prompt: str) -> str:
    return input(prompt).strip()


def _print_header(title: str) -> None:
    print("\n" + "=" * 50)
    print(title)
    print("=" * 50)


def login_menu(app) -> object | None:
    _print_header("SCPPMS - Log In (simulated SSO / FR1)")
    print("Demo accounts: S001/S001, S002/S002, S003/S003 (students; S003 has no car), T001/T001 (staff),")
    print("               A001/A001 (admin),")
    print("               P001/P001 (PEO), K001/K001 (police), F001/F001 (finance), V001/V001 (visitor)")
    demo = hasattr(app.clock, "advance")
    user_id = _ask("User ID (blank = Gate Simulator, 'q' = quit"
                   + (", 't' = time machine, 'f' = fail next payment" if demo else "") + "): ")
    if user_id == "":
        return "GATE_SIM"
    if user_id.lower() == "q":
        return None
    if user_id.lower() == "t" and demo:
        days = int(_ask("Advance how many days? ") or 0)
        hours = int(_ask("Advance how many hours? ") or 0)
        seconds = int(_ask("Advance how many seconds? ") or 0)
        app.clock.advance(days=days, hours=hours, seconds=seconds)
        print(f"Demo clock is now {app.clock.now():%Y-%m-%d %H:%M}")
        return "RETRY"
    if user_id.lower() == "f" and demo:
        app.gateway.fail_next()
        print("Demo: the next payment will be declined by the gateway.")
        return "RETRY"
    password = _ask("Password: ")
    user = app.store.identity.authenticate(user_id, password)
    if user is None:
        print("Login failed.")
        return "RETRY"
    print(f"Welcome, {user.name} ({user.get_role().value})")
    return user


def student_staff_menu(app, user) -> None:
    while True:
        _print_header(f"Menu - {user.name} ({user.get_role().value})")
        print("1. Register vehicle")
        print("2. Apply for permit")
        print("3. View my permits")
        print("4. Renew a permit")
        print("5. Cancel a permit")
        print("6. View lot availability")
        print("7. Request visitor pass")
        print("8. View my citations")
        print("9. Pay a citation")
        print("10. Submit an appeal")
        print("0. Log out")
        choice = _ask("> ")
        try:
            if choice == "1":
                plate = _ask("Plate number: ")
                app.vehicles.register_vehicle(user.user_id, plate,
                                              _ask("Make: "), _ask("Model: "), _ask("Color: "))
                print("Vehicle registered.")
            elif choice == "2":
                print("Types:", ", ".join(t.value for t in PermitType if t != PermitType.VISITOR_DAY))
                ptype = PermitType(_ask("Permit type: ").upper())
                print("Zones:", ", ".join(app.store.zones.keys()))
                zone_id = _ask("Zone: ")
                permit = app.permits.apply_for_permit(user.user_id, ptype, zone_id)
                print(f"Permit {permit.permit_id[:8]} is now {permit.status.value}.")
            elif choice == "3":
                vehicle = app.store.vehicle_for_user(user.user_id)
                permits = vehicle.permits if vehicle else []
                for p in permits:
                    print(f"  {p.permit_id[:8]} | {p.type.value} | {p.status.value} | zone={p.zone_id} | "
                          f"ends {p.end_date}")
                if not permits:
                    print("  (none)")
            elif choice == "4":
                pid = _ask("Permit ID (first 8 chars ok): ")
                permit = _find_permit(app, pid)
                p = app.permits.renew_permit(permit.permit_id)
                print(f"Renewed until {p.end_date}.")
            elif choice == "5":
                pid = _ask("Permit ID: ")
                permit = _find_permit(app, pid)
                app.permits.cancel_permit(permit.permit_id)
                print("Permit cancelled.")
            elif choice == "6":
                for row in app.reports.occupancy_report():
                    print(f"  {row['name']}: {row['free_spaces']} free / {row['capacity']}"
                          f"{' (FULL)' if row['full'] else ''}")
            elif choice == "7":
                name = _ask("Visitor name: ")
                phone = _ask("Visitor phone: ")
                plate = _ask("Visitor plate: ")
                d = date.fromisoformat(_ask("Visit date (YYYY-MM-DD): "))
                vp = app.visitor_passes.request_pass(user.user_id, name, phone, plate, d)
                print(f"Pass {vp.pass_id[:8]} status: {vp.status.value}")
            elif choice == "8":
                for c in app.store.citations_for_user(user.user_id):
                    print(f"  {c.citation_id[:8]} | {c.violation_code.value} | {c.fine_amount} EGP | "
                          f"{c.status.value} | due {c.due_date}")
            elif choice == "9":
                cid = _ask("Citation ID: ")
                citation = _find_citation(app, cid)
                app.citations.pay_fine(citation.citation_id)
                print("Payment confirmed; citation marked Paid.")
            elif choice == "10":
                cid = _ask("Citation ID: ")
                citation = _find_citation(app, cid)
                reason = _ask("Appeal reason: ")
                app.citations.submit_appeal(citation.citation_id, reason)
                print("Appeal submitted.")
            elif choice == "0":
                return
            else:
                print("Unknown option.")
        except DomainError as e:
            print(f"  -> {e}")
        except (KeyError, ValueError, StopIteration) as e:
            print(f"  -> Not found / invalid input: {e}")


def peo_police_menu(app, user) -> None:
    is_police = user.get_role() == Role.POLICE
    while True:
        _print_header(f"Menu - {user.name} ({user.get_role().value})")
        print("1. Look up plate")
        print("2. Issue citation")
        if is_police:
            print("3. Emergency gate override")
        print("0. Log out")
        choice = _ask("> ")
        try:
            if choice == "1":
                plate = _ask("Plate: ")
                print(" ", app.access.look_up_plate(plate))
            elif choice == "2":
                plate = _ask("Plate: ")
                print("Codes:", ", ".join(v.value for v in ViolationCode))
                code = ViolationCode(_ask("Violation code: ").upper())
                gps = _ask("GPS location: ")
                photo = _ask("Photo file name (blank = none): ")
                citation = app.citations.issue_citation(plate, code, gps, [photo] if photo else [],
                                                        user.user_id)
                print(f"Citation {citation.citation_id[:8]} issued, fine {citation.fine_amount} EGP.")
            elif choice == "3" and is_police:
                gate_id = _ask("Gate ID: ")
                reason = _ask("Reason: ")
                app.access.override(gate_id, user.user_id, reason)
                print("Gate opened (override logged).")
            elif choice == "0":
                return
            else:
                print("Unknown option.")
        except DomainError as e:
            print(f"  -> {e}")
        except ValueError as e:
            print(f"  -> {e}")


def admin_menu(app, user) -> None:
    while True:
        _print_header(f"Menu - {user.name} (ADMIN)")
        print("1. List pending appeals")
        print("2. Decide an appeal")
        print("3. Generate occupancy report")
        print("4. Generate citations report")
        print("5. Emergency gate override")
        print("6. Export a report to a file (CSV or PDF)")
        print("0. Log out")
        choice = _ask("> ")
        try:
            if choice == "1":
                for a in app.store.appeals.values():
                    if a.is_open():
                        print(f"  {a.appeal_id[:8]} | citation {a.citation_id[:8]} | reason: {a.reason}")
            elif choice == "2":
                aid = _ask("Appeal ID: ")
                appeal = _find_appeal(app, aid)
                decision = _ask("Decision (upheld/dismissed): ").lower()
                app.citations.decide_appeal(appeal.appeal_id, decision == "upheld", user.user_id)
                print("Decision recorded.")
            elif choice == "3":
                for row in app.reports.occupancy_report():
                    print(" ", row)
            elif choice == "4":
                start = date.fromisoformat(_ask("Start date (YYYY-MM-DD): "))
                end = date.fromisoformat(_ask("End date (YYYY-MM-DD): "))
                rows = app.reports.citations_report(start, end)
                for row in rows:
                    print(" ", row)
                print(app.reports.export_csv(rows))
            elif choice == "5":
                gate_id = _ask("Gate ID: ")
                reason = _ask("Reason: ")
                app.access.override(gate_id, user.user_id, reason)
                print("Gate opened (override logged).")
            elif choice == "6":
                _export_report(app)
            elif choice == "0":
                return
            else:
                print("Unknown option.")
        except DomainError as e:
            print(f"  -> {e}")
        except ValueError as e:
            print(f"  -> {e}")


def _export_report(app) -> None:
    kind = _ask("Report (occupancy/permits/citations): ").lower()
    if kind == "occupancy":
        rows, title = app.reports.occupancy_report(), "Occupancy report"
    elif kind in ("permits", "citations"):
        start = date.fromisoformat(_ask("Start date (YYYY-MM-DD): "))
        end = date.fromisoformat(_ask("End date (YYYY-MM-DD): "))
        rows = (app.reports.permits_report if kind == "permits" else app.reports.citations_report)(start, end)
        title = f"{kind.capitalize()} report {start} to {end}"
    else:
        raise ValueError("Unknown report type")
    fmt = _ask("Format (csv/pdf): ").lower()
    path = _ask("File name: ")
    if fmt == "csv":
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(app.reports.export_csv(rows))
    elif fmt == "pdf":
        with open(path, "wb") as f:
            f.write(app.reports.export_pdf(title, rows))
    else:
        raise ValueError("Format must be csv or pdf")
    print(f"Saved {len(rows)} row(s) to {path}")


def finance_menu(app, user) -> None:
    while True:
        _print_header(f"Menu - {user.name} (FINANCE)")
        print("1. Generate revenue report")
        print("0. Log out")
        choice = _ask("> ")
        if choice == "1":
            start = date.fromisoformat(_ask("Start date (YYYY-MM-DD): "))
            end = date.fromisoformat(_ask("End date (YYYY-MM-DD): "))
            print(" ", app.reports.revenue_report(start, end))
        elif choice == "0":
            return
        else:
            print("Unknown option.")


def gate_simulator_menu(app) -> None:
    while True:
        _print_header("Gate Simulator (standing in for the ALPR / gate hardware)")
        print("Gates:", ", ".join(app.store.gates.keys()))
        print("1. Simulate plate at a gate")
        print("2. Simulate QR scan at a gate")
        print("0. Back")
        choice = _ask("> ")
        if choice == "1":
            gate_id = _ask("Gate ID: ")
            plate = _ask("Plate: ")
            if gate_id not in app.store.gates:
                print("  -> Unknown gate")
                continue
            event = app.access.check_plate(plate, gate_id)
            print(" ", event.get_summary())
        elif choice == "2":
            gate_id = _ask("Gate ID: ")
            token = _ask("QR token (paste from visitor's pass): ")
            if gate_id not in app.store.gates:
                print("  -> Unknown gate")
                continue
            event = app.access.check_qr(token, gate_id)
            print(" ", event.get_summary())
        elif choice == "0":
            return
        else:
            print("Unknown option.")


def visitor_menu(app, user) -> None:
    while True:
        _print_header(f"Menu - {user.name} (VISITOR)")
        print("1. View lot availability")
        print("2. Show QR code for a pass")
        print("0. Log out")
        choice = _ask("> ")
        if choice == "1":
            for row in app.reports.occupancy_report():
                print(f"  {row['name']}: {row['free_spaces']} free / {row['capacity']}")
        elif choice == "2":
            pid = _ask("Pass ID: ")
            vp = _find_pass(app, pid)
            token = vp.generate_qr(app.clock.now())
            print(f"  QR token (valid ~30s): {token}")
        elif choice == "0":
            return
        else:
            print("Unknown option.")


def _find_permit(app, prefix: str):
    for p in app.store.permits.values():
        if p.permit_id.startswith(prefix):
            return p
    raise KeyError("permit not found")


def _find_citation(app, prefix: str):
    for c in app.store.citations.values():
        if c.citation_id.startswith(prefix):
            return c
    raise KeyError("citation not found")


def _find_appeal(app, prefix: str):
    for a in app.store.appeals.values():
        if a.appeal_id.startswith(prefix):
            return a
    raise KeyError("appeal not found")


def _find_pass(app, prefix: str):
    for p in app.store.visitor_passes.values():
        if p.pass_id.startswith(prefix):
            return p
    raise KeyError("visitor pass not found")


def main(db_path: str = "scppms.db", clock=None) -> None:
    """Set SCPPMS_DEMO=1 to enable the time machine ('t' at the login prompt)
    for manual testing of the 48 h / 14 day business rules."""
    if clock is None and os.environ.get("SCPPMS_DEMO") == "1":
        clock = OffsetClock()
    app, repo = load_or_seed_app(db_path, clock)
    try:
        while True:
            app.run_periodic_sweeps()
            result = login_menu(app)
            if result is None:
                break
            if result in ("RETRY",):
                continue
            if result == "GATE_SIM":
                gate_simulator_menu(app)
                continue
            user = result
            role = user.get_role()
            if role in (Role.STUDENT, Role.STAFF):
                student_staff_menu(app, user)
            elif role in (Role.PEO, Role.POLICE):
                peo_police_menu(app, user)
            elif role == Role.ADMIN:
                admin_menu(app, user)
            elif role == Role.FINANCE:
                finance_menu(app, user)
            elif role == Role.VISITOR:
                visitor_menu(app, user)
            repo.save(app.store)
    finally:
        repo.save(app.store)
        repo.close()
        print("Goodbye.")


if __name__ == "__main__":
    main()
