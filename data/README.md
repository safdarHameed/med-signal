# data/

Local working directory for clinical datasets. **Nothing in this folder except
this README and the `.gitkeep` markers is ever committed.**

| Folder       | Purpose                                                      |
| ------------ | ------------------------------------------------------------ |
| `raw/`       | Original MIMIC-IV files, placed here manually by an authorised team member. |
| `processed/` | Derived extracts and local inspection reports (`processed/inspection/`, aggregate only). |

## MIMIC-IV access

MIMIC-IV is a credentialed dataset distributed by PhysioNet. Using it requires:

1. A PhysioNet account with completed credentialing.
2. Completion of the required human-subjects research training.
3. A signed data use agreement for the specific MIMIC-IV release.

MedSignal **never downloads MIMIC-IV automatically**. Each authorised team member
must obtain the data themselves and place it under `data/raw/`. Do not share the
files outside the authorised team, upload them to third-party services (including
LLM APIs), or commit them to version control.

## Synthetic data

Any synthetic or illustrative data used for development must be clearly labelled
as such and must never be presented as real patient observations.

## MIMIC-IV Clinical Database Demo

The openly available demo (100 patients) is expected at `raw/mimic-iv-demo/2.2/`. Inspect
it locally with `python -m app.data_inspection`; see `docs/MIMIC_IV_DEMO_INSPECTION.md`.
It is real, de-identified data: keep it local and never send rows to external services,
including LLM APIs.
