"""Unit tests for categorize_collection.py (classification, dry-run, copy/move/rename, undo)."""
import csv
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "categorize_collection.py")
TAX = os.path.join(os.path.dirname(HERE), "references", "taxonomy_vitrimer.json")
PY = sys.executable


def run_cli(*args):
    cp = subprocess.run([PY, "-I", SCRIPT, *args], capture_output=True, text=True, encoding="utf-8")
    assert cp.returncode == 0, f"CLI failed ({cp.returncode}):\nSTDOUT:\n{cp.stdout}\nSTDERR:\n{cp.stderr}"
    return cp.stdout


def test_dry_run_and_apply_undo():
    with tempfile.TemporaryDirectory() as tmp:
        pdf_dir = os.path.join(tmp, "pdfs")
        out_dir = os.path.join(tmp, "out")
        dest_dir = os.path.join(tmp, "organized")
        os.makedirs(pdf_dir)

        # Create synthetic PDFs (plain bytes are fine when pymupdf fails gracefully; filenames carry metadata)
        samples = {
            "Montarnal et al. - 2011 - Silica-like malleable materials from permanent organic networks transesterification.pdf": b"%PDF-1.4 transesterification",
            "An et al. - 2022 - Surface degradation assisted welding for vitrimer composites.pdf": b"%PDF-1.4 welding vitrimer",
            "An et al. - 2022 - Surface degradation assisted welding for vitrimer composites (copy).pdf": b"%PDF-1.4 welding vitrimer",
            "Bachmann et al. - 2023 - Towards circular plastics within planetary boundaries.pdf": b"%PDF-1.4 circular plastics",
            "MysteryFile_1234.pdf": b"%PDF-1.4 unknown content",
        }
        for fn, data in samples.items():
            with open(os.path.join(pdf_dir, fn), "wb") as f:
                f.write(data)

        # 1. Dry-run
        stdout = run_cli("--pdf-dir", pdf_dir, "--taxonomy", TAX, "--out", out_dir, "--normalize-names")
        summary = json.loads(stdout)
        assert summary["total_pdfs"] == 5, summary
        assert summary["exact_duplicates"] == 1, summary
        assert summary["cryptic_filenames"] == 1, summary
        assert os.path.exists(os.path.join(out_dir, "categorization_manifest.csv"))
        assert os.path.exists(os.path.join(out_dir, "categorization_report.html"))

        rows = {r["original_filename"]: r for r in csv.DictReader(open(os.path.join(out_dir, "categorization_manifest.csv"), encoding="utf-8"))}
        assert rows["Montarnal et al. - 2011 - Silica-like malleable materials from permanent organic networks transesterification.pdf"]["broad_topic"] == "02_Vitrimer_Chemistry_and_Dynamic_Networks"
        assert rows["Montarnal et al. - 2011 - Silica-like malleable materials from permanent organic networks transesterification.pdf"]["subsection"] == "02b_Transesterification"
        assert rows["Bachmann et al. - 2023 - Towards circular plastics within planetary boundaries.pdf"]["broad_topic"] == "07_Sustainability_Circularity_and_Scalability"
        assert rows["MysteryFile_1234.pdf"]["confidence"] == "unassigned"

        # Originals must still be untouched after dry-run
        assert len(os.listdir(pdf_dir)) == 5

        # 2. Apply copy
        run_cli("--manifest", os.path.join(out_dir, "categorization_manifest.csv"), "--apply", "copy", "--dest", dest_dir, "--out", out_dir)
        assert os.path.exists(os.path.join(dest_dir, "02_Vitrimer_Chemistry_and_Dynamic_Networks", "02b_Transesterification", "Montarnal et al. - 2011 - Silica-like malleable materials from permanent organic networks transesterification.pdf"))
        assert os.path.exists(os.path.join(dest_dir, "_Duplicates"))
        assert len(os.listdir(pdf_dir)) == 5  # originals still there

        # 3. Apply move + undo
        move_dest = os.path.join(tmp, "moved")
        run_cli("--manifest", os.path.join(out_dir, "categorization_manifest.csv"), "--apply", "move", "--dest", move_dest, "--out", out_dir)
        assert len(os.listdir(pdf_dir)) == 0
        run_cli("--undo", os.path.join(out_dir, "applied_log.csv"))
        assert len(os.listdir(pdf_dir)) == 5

        # 4. Apply rename + undo
        run_cli("--manifest", os.path.join(out_dir, "categorization_manifest.csv"), "--apply", "rename", "--out", out_dir)
        renamed = [fn for fn in os.listdir(pdf_dir) if fn.startswith("02_02b__")]
        assert len(renamed) == 1, os.listdir(pdf_dir)
        run_cli("--undo", os.path.join(out_dir, "applied_log.csv"))
        assert all(not fn.startswith("02_02b__") for fn in os.listdir(pdf_dir))

    print("test_categorize_collection: ALL PASSED")


if __name__ == "__main__":
    test_dry_run_and_apply_undo()
