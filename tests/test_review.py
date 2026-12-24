from pid_reviewer.extract import Sheet, TextLine, Instrument, LineNo
from pid_reviewer.review import check_relief, check_loops, check_line_list, check_pfd, read_line_list


def sheet(texts=(), tags=()):
    sh = Sheet("S1", "s1.pdf", 1, 1000, 700, True)
    sh.lines = [TextLine(t, x, y, x + 20, y + 8) for t, x, y in texts]
    sh.instruments = [Instrument(f"{f}-{n}", f, n, 0, 0) for f, n in tags]
    return sh


VESSEL = [("V-1001", 100, 50), ("V-1001", 400, 300)]


def test_vessel_without_relief_is_a_finding():
    assert [i.status for i in check_relief([sheet(VESSEL)], {})] == ["Finding"]


def test_relief_on_sheet_still_needs_verifying():
    assert [i.status for i in check_relief([sheet(VESSEL, [("RV", "001")])], {})] == ["Verify"]


def test_loops():
    ok = check_loops([sheet(tags=[("FT", "001"), ("FC", "001"), ("FV", "001")])])
    assert [i.status for i in ok] == ["OK"]
    bad = check_loops([sheet(tags=[("LV", "002")])])
    assert bad[0].status == "Finding"


def test_line_list(tmp_path):
    f = tmp_path / "l.csv"
    f.write_text('Line Number,Size,Spec\n6"-P-1001-A1A,8,A1A\n4"-P-1002-A1A,4,A1A\n')
    sh = sheet()
    sh.line_nos = [LineNo('6"-P-1001-A1A', "6", "P", "1001", "A1A", None, 0, 0),
                   LineNo('2"-P-1003-A1A', "2", "P", "1003", "A1A", None, 0, 0)]
    got = {i.tag: i.message for i in check_line_list([sh], read_line_list(f))}
    assert "differs" in got["P-1001"]
    assert "not in the line list" in got["P-1003"]
    assert "not found" in got["P-1002"]


def test_pfd():
    got = {i.tag: i.status for i in check_pfd([sheet(VESSEL)], [sheet([("V-1001", 10, 10), ("P-1001A/B", 50, 10)])])}
    assert got == {"V-1001": "OK", "P-1001A": "Finding", "P-1001B": "Finding"}
