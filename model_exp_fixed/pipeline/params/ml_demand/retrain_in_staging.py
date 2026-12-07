"""Re-estimate frozen training controls from five aggregate diary folds before demand replay.

Run in the pipeline's temporary params copy. Only the two upstream sufficient-statistic
tables (folds.csv and features.csv) are used in fitting. Stage 2 observations are not read.
"""
import csv
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

def run(folder):
    with tempfile.TemporaryDirectory(prefix="fit-check-",dir=folder) as tmp:
        work=Path(tmp)
        names=("features.csv","folds.csv","fit_demand.py","prepare_training.py","ml_demand.py","training_inputs.json","protocol.md")
        for name in names:
            shutil.copyfile(folder/name,work/name)
        subprocess.run([sys.executable,"-B",str(work/"fit_demand.py")],check=True,stdout=subprocess.DEVNULL)
        def factors(path):
            with path.open(encoding="utf8") as f:
                return {(r["purpose"],r["side"],r["zone_id"]):float(r["factor"]) for r in csv.DictReader(f)}
        fresh=factors(work/"ml_factors.csv")
        locked=factors(folder/"ml_factors.csv")
        if set(fresh)!=set(locked) or any(not math.isclose(v,locked[k],rel_tol=0,abs_tol=2e-12) for k,v in fresh.items()):
            raise ValueError("RHTS-only refit diverges from the preregistered spatial fit")
        # Consume regenerated factors. They are 15-digit rounded; any platform-specific
        # roundoff remains subject to the full offline scored model-replay comparison.
        shutil.copyfile(work/"ml_factors.csv",folder/"ml_factors.csv")
if __name__=="__main__":
    run(Path(__file__).resolve().parent)

