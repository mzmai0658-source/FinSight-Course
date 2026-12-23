"""Resume paid OCR jobs by immutable PDF hash. Never resubmit uncertain requests."""

from pathlib import Path
import sys, json, hashlib, shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env", override=True)
from src.etl.submission_ocr import fresh_ocr, PaddleJobs
from src.etl.submission_store import SubmissionStore
from src.etl.ocr_client import _atomic_write

OUT = ROOT / "data/runtime/course/expansion"


def run():
    store = SubmissionStore(OUT / "ocr.sqlite3")
    manifest = json.loads((ROOT / "data/expansion.json").read_text("utf8"))
    for r in manifest["reports"]:
        if r["status"] != "verified" or (
            len(sys.argv) > 1 and r["report_id"] not in sys.argv[1:]
        ):
            continue
        h = r["sha256"]
        name = r["report_id"]
        path = (
            ROOT
            / "data_root/financial_reports/course"
            / r["stock_code"]
            / (name + ".pdf")
        )
        if hashlib.file_digest(path.open("rb"), "sha256").hexdigest() != h:
            raise ValueError(name)
        target = ROOT / "data_root/financial_reports/submissions" / (h + ".pdf")
        if not target.exists():
            shutil.copyfile(path, target)
        store.register(h, dict(source_path=target.relative_to(ROOT).as_posix()))
        folder = OUT / h
        if (store.ocr_submission(h) or {}).get("state") in ("uncertain", "submitting"):
            print(name, "awaiting job reconciliation", flush=True)
            continue
        try:

            class SourceJob(PaddleJobs):
                def submit(self, path):
                    from src.utils.ocr_async_json import submit_async_ocr_job

                    url = r["source_url"]
                    if not url.startswith("https://static.cninfo.com.cn/finalpage/"):
                        raise ValueError("Invalid source")
                    return submit_async_ocr_job(
                        url,
                        model=self.model,
                        timeout=180,
                        job_url=self.url,
                        token=self.token,
                    )

            result = fresh_ocr(
                target, h, store, folder, poll_interval=6, client=SourceJob()
            )
            print(name, result["pages"], "completed", flush=True)
        except Exception as e:
            print(name, type(e).__name__, str(e)[:105], flush=True)
            if e.__context__:
                print(
                    type(e.__context__).__name__,
                    str(e.__context__)[:128]
                    if type(e.__context__).__name__ == "RuntimeError"
                    else "",
                    flush=True,
                )
            if (
                not store.ocr_submission(h)
                or store.ocr_submission(h)["state"] == "uncertain"
            ):
                break
        finally:
            _atomic_write(
                OUT / "usage.json",
                json.dumps(
                    [
                        {
                            "report_id": x["report_id"],
                            "pages": x["page_count"],
                            "state": (store.ocr_submission(x["sha256"]) or {}).get(
                                "state"
                            ),
                        }
                        for x in manifest["reports"]
                        if x["status"] == "verified"
                    ],
                    indent=2,
                ).encode(),
            )


if __name__ == "__main__":
    run()
