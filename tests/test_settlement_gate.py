"""Offline regression: intraday bars must never reach the append path."""
import datetime as dt
import tempfile
from pathlib import Path
from unittest.mock import patch
from src import daily_level as m

def run():
    for stamp, allowed in [("2026-12-02T17:44:26+00:00", False),
                           ("2026-12-02T21:59:59+00:00", False),
                           ("2026-12-02T22:00:00+00:00", True),
                           ("2026-12-03T06:00:00+00:00", True),
                           ("2026-07-20T20:59:59+00:00", False),
                           ("2026-07-20T21:00:00+00:00", True)]:
        day = "2026-07-20" if "07-20" in stamp else "2026-12-02"
        try:
            m.require_settled_bar(day, dt.datetime.fromisoformat(stamp))
            assert allowed, stamp
        except ValueError:
            assert not allowed, stamp
    for day in ["2026-12-03", "2027-01-01"]:
        try:
            m.require_settled_bar(day, dt.datetime.fromisoformat("2026-12-02T23:00:00+00:00"))
            raise AssertionError("future accepted")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "level.csv"
        p.write_text("date,level,n_constituents\n2026-12-01,100,1\n")
        before = p.read_bytes()
        with patch.object(m, "LEVELS", p), patch.object(m, "load_active", return_value=[("X",1)]), patch.object(m, "fetch_closes", return_value=({"X":101},"2026-12-02",None)), patch.object(m, "require_settled_bar", side_effect=ValueError("unsettled")):
            try:
                m.main()
                raise AssertionError("writer accepted intraday bar")
            except ValueError:
                pass
        assert p.read_bytes() == before
        # A late scheduled run that sees today's intraday bar exits quietly, writes nothing.
        today = dt.datetime.now(m.ET).date().isoformat()
        with patch.dict("os.environ", {"GITHUB_EVENT_NAME": "schedule"}), patch.object(m, "LEVELS", p), patch.object(m, "load_active", return_value=[("X",1)]), patch.object(m, "fetch_closes", return_value=({"X":101},today,None)), patch.object(m, "require_settled_bar", side_effect=ValueError("unsettled")):
            m.main()
        assert p.read_bytes() == before
        # ...but a scheduled run with a non-today unsettled bar still fails closed.
        with patch.dict("os.environ", {"GITHUB_EVENT_NAME": "schedule"}), patch.object(m, "LEVELS", p), patch.object(m, "load_active", return_value=[("X",1)]), patch.object(m, "fetch_closes", return_value=({"X":101},"2099-01-02",None)), patch.object(m, "require_settled_bar", side_effect=ValueError("unsettled")):
            try:
                m.main()
                raise AssertionError("scheduled run accepted a future bar")
            except ValueError:
                pass
        assert p.read_bytes() == before
    # Other writers must call the same gate before fetching/writing.
    from src import open_books as ob, reconstitute as rc
    with tempfile.TemporaryDirectory() as d:
        with patch.object(ob, "CONSTITUENTS", Path(d)/"absent"), patch.object(m, "require_settled_bar", side_effect=ValueError("unsettled")) as gate:
            try:
                ob.main()
                raise AssertionError("opening bypassed settlement")
            except ValueError:
                pass
            assert gate.called and not list(Path(d).iterdir())
    with patch.object(rc, "load_review_log", return_value=[]), patch.object(m, "require_settled_bar", side_effect=ValueError("unsettled")) as gate:
        try:
            rc.main(today=dt.date(2027,1,4), sessions=["2027-01-04"])
            raise AssertionError("reconstitution bypassed settlement")
        except ValueError:
            pass
        assert gate.called
    print("PASS settlement gate: winter/summer, boundary, midnight, future, no write, late schedule")

if __name__ == "__main__":
    run()
