"""Regression tests for validate.py: good records pass, each rule violation fails. Run: py -3.11 -I test_validate.py"""
import os, subprocess, sys, tempfile

V = os.path.join(os.path.dirname(os.path.abspath(__file__)), "validate.py")
GOOD = ("Quality: Sound kinetics and DMA; relaxation only at one temperature, SI not inspected.\n"
        "Citation: Doe et al. 2023, J. Test 1, doi 10.1/x: Tg of TGMDA-diacid network.\n"
        "Novelty: Meaningful incremental contribution; priority not established.\n"
        "Recommendation: cite with limitations - for Tg data only.")
BAD = {
    "three lines": "\n".join(GOOD.split("\n")[:3]),
    "wrong order": "\n".join([GOOD.split("\n")[i] for i in (1, 0, 2, 3)]),
    "names person": GOOD.replace("for Tg data only.", "Dr. Smith to check mechanism."),
    "bad verdict": GOOD.replace("cite with limitations", "probably fine"),
    "unscoped first": GOOD.replace("Meaningful incremental contribution; priority not established.", "First vitrimer TTT diagram."),
    "over 100 words": GOOD.replace("Tg of TGMDA-diacid network.", " ".join(["word"] * 95) + "."),
    "mojibake": GOOD.replace("Tg of TGMDA-diacid network.", "Tg = 47 Â°C for TGMDA-diacid network."),
}


def run(text):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
    r = subprocess.run([sys.executable, "-I", V, "--compact", f.name], capture_output=True, text=True)
    os.unlink(f.name)
    return r.returncode


def test_quote_check():
    Q = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quote_check.py")
    paper = "The glass transition was Tg = 47 °C at a strain rate of 10−3 s−1 (author’s note)."
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as pf:
        pf.write(paper); ppath = pf.name
    cases = [
        ("typographic ok", '[{"issue_id":"I1","quote":"Tg = 47 °C at a strain rate of 10-3 s-1 (author\'s note)"}]', 0),
        ("paraphrase fail", '[{"issue_id":"I2","quote":"glass transition temperature was measured at 47 C"}]', 1),
        ("mojibake fail", '[{"issue_id":"I3","quote":"Tg = 47 Â°C"}]', 1),
    ]
    bad_q = 0
    for name, js, want in cases:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as jf:
            jf.write(js); jpath = jf.name
        rc = subprocess.run([sys.executable, "-I", Q, ppath, jpath], capture_output=True, text=True).returncode
        os.unlink(jpath)
        if rc != want:
            print(f"FAIL quote_check {name}: got {rc}, want {want}"); bad_q += 1
    os.unlink(ppath)
    return bad_q


fails = 0
if run(GOOD) != 0:
    print("FAIL good record rejected"); fails += 1
for name, text in BAD.items():
    if run(text) == 0:
        print("FAIL not caught:", name); fails += 1
fails += test_quote_check()
print("all passed" if not fails else f"{fails} failure(s)")
sys.exit(1 if fails else 0)
