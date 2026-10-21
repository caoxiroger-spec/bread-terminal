from app.services.inline_filing_facts import parse_inline


def source(facts):
    return '''<html><xbrli:context id="q"><xbrli:entity><xbrli:identifier>0000024741</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startdate>2026-04-01</xbrli:startdate><xbrli:enddate>2026-06-30</xbrli:enddate></xbrli:period></xbrli:context>
    <xbrli:context id="segment"><xbrli:entity><xbrli:identifier>0000024741</xbrli:identifier><xbrli:segment><xbrldi:explicitMember>Optical</xbrldi:explicitMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
    <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
    <xbrli:unit id="eps"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>''' + facts + '</html>'


def test_inline_extracts_scaled_signed_consolidated_facts_and_eps():
    raw = source('''<ix:nonFraction name="us-gaap:Revenues" contextRef="q" unitRef="usd" scale="6" format="ixt:num-dot-decimal">4,510</ix:nonFraction>
    <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="q" unitRef="usd" scale="6" sign="-">100</ix:nonFraction>
    <ix:nonFraction name="us-gaap:EarningsPerShareBasic" contextRef="q" unitRef="eps">0.64</ix:nonFraction>
    <ix:nonFraction name="us-gaap:Assets" contextRef="segment" unitRef="usd">500</ix:nonFraction>''')
    rows = parse_inline(raw, "24741", "https://www.sec.gov/filing.htm", "2026-07-30", "10-Q", "accession")
    assert len(rows) == 3
    assert next(row for row in rows if row["metric"] == "营业收入")["value"] == 4510000000
    assert next(row for row in rows if row["metric"] == "净利润")["value"] == -100000000
    assert next(row for row in rows if row["metric"] == "基本EPS")["unit"] == "USD/shares"
    assert all(row["period_type"] == "quarter" and row["start"] == "2026-04-01" for row in rows)


def test_inline_rejects_other_issuer_unknown_formats_and_unmapped_metrics():
    raw = source('''<ix:nonFraction name="us-gaap:Revenues" contextRef="q" unitRef="usd" format="ixt:unknown">100</ix:nonFraction>
    <ix:nonFraction name="company:SomethingElse" contextRef="q" unitRef="usd">999</ix:nonFraction>''')
    assert parse_inline(raw, "24741", "https://example.com", "2026-07-30", "10-Q", "acc") == []
    raw = source('<ix:nonFraction name="us-gaap:Revenues" contextRef="q" unitRef="usd">100</ix:nonFraction>')
    assert parse_inline(raw, "1737806", "https://example.com", "2026-07-30", "10-Q", "acc") == []


def test_inline_excludes_footnotes_and_preserves_zero():
    raw = source('''<ix:nonFraction name="us-gaap:Revenues" contextRef="q" unitRef="usd">100<ix:exclude>1</ix:exclude></ix:nonFraction>
    <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="q" unitRef="usd" format="ixt:zerodash">—</ix:nonFraction>''')
    rows = parse_inline(raw, "24741", "https://example.com", "2026-07-30", "10-Q", "acc")
    assert {row["value"] for row in rows} == {100, 0}
