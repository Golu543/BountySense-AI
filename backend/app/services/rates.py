"""Dated, indicative ECB exchange rates. Never a live trading quote."""
from datetime import datetime, timezone
from decimal import Decimal
import re
import xml.etree.ElementTree as ET

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
QUERY = re.compile(r"(?:what is (?:the )?)?(?:exchange|(?:latest )?(?:ecb )?reference) rate "
                   r"(?:of |from )?([a-z]{3}) (?:to|in) ([a-z]{3})")
CUBE = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}Cube"


def fresh(stamp):
    return 0 <= (datetime.now(timezone.utc).date() - stamp).days <= 3


def quote(pair, raw, missing):
    if len(raw) > 65536 or b"<!" in raw or b"\x00" in raw:
        raise ValueError
    try:
        root = ET.fromstring(raw.decode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError from exc
    table, = root.findall(f"./{CUBE}/{CUBE}")
    stamp = datetime.strptime(table.attrib["time"], "%Y-%m-%d").date()
    if not fresh(stamp):
        raise missing
    values = {"EUR": Decimal(1)}
    for row in table.findall(CUBE):
        code, rate = row.attrib["currency"], row.attrib["rate"]
        if (code in values or not re.fullmatch("[A-Z]{3}", code)
                or not re.fullmatch(r"\d{1,8}(?:\.\d{1,10})?", rate) or Decimal(rate) <= 0):
            raise ValueError
        values[code] = Decimal(rate)
    base, target = pair.split()
    if base == target or base not in values or target not in values:
        raise missing
    result = values[target] / values[base]
    brief = f"ECB reference for {stamp}: 1 {base} = {result:.8g} {target}."
    return (brief + "\n[1] Calculated from dated ECB euro rates for information only. "
            "This is not a live trading quote.", [URL], f"On {stamp} the ECB rate was 1 {base} = {result:.8g} {target}.", stamp)
