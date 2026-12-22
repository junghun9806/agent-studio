"""Extract bounded facts from untrusted suite output. Never relay arbitrary log text."""
import re
import subprocess

ERRORS = ("AssertionError", "SyntaxError", "TypeError", "ReferenceError", "ValueError",
          "AttributeError", "IndexError", "KeyError", "RangeError", "TimeoutError")
LOC = re.compile(r'(?:/src/|^|\s|\()((?:frontend|integration|backend|tests)/[\w./-]+)(?::|", line )(\d{1,6})\b',re.M)
SCALAR = r"(?:true|false|null|undefined|None|True|False|-?\d{1,5}|'en'|'ko')"


def failure(log, error, files):
    if isinstance(error,subprocess.TimeoutExpired):
        return dict(kind="timeout")
    try:
        with log.open("rb") as handle:
            handle.seek(max(0,log.stat().st_size-131072))
            text = handle.read().decode("utf8","replace")
    except OSError:
        return dict(kind="runner_unavailable")
    if re.search(r"(?m)^bwrap:",text):
        return dict(kind="sandbox_unavailable")
    if "ERR_MODULE_NOT_FOUND" in text or "ModuleNotFoundError" in text or "MODULE_NOT_FOUND" in text:
        return dict(kind="dependency_missing")
    found = re.search(r"\b("+"|".join(ERRORS)+r")\b",text)
    if not found and not re.search(r"(?m)^(?:FAIL:|ERROR:|not ok )",text):
        return dict(kind="incomplete")
    result = dict(kind="test_failure",error=found[1] if found else "failed_test")
    locations = []
    for match in LOC.finditer(text):
        if match[1] in files:
            site = f"{match[1]}:{match[2]}"
            if site not in locations:
                locations.append(site)
            if len(locations)==4:
                break
    if locations:
        result["locations"] = locations
    if result["error"]=="AssertionError":
        for field in ("expected","actual"):
            value = re.search(r"(?m)^\s*"+field+r": ("+SCALAR+r"),?\s*$",text)
            if value:
                result[field] = value[1]
        operator = re.search(r"operator: '(strictEqual|deepStrictEqual|equal|match|notStrictEqual)'",text)
        if operator:
            result["operator"] = operator[1]
    return result
