# Model report: student depression classifier

| metric | value |
|---|---|
| accuracy | 0.8441 |
| precision | 0.8579 |
| recall | 0.8794 |
| f1 | 0.8685 |
| roc_auc | 0.9179 |

## Confusion matrix (test split)

| | predicted 0 | predicted 1 |
|---|---|---|
| **actual 0** | 1837 | 476 |
| **actual 1** | 394 | 2874 |

## MLflow

- Run: `8ae049c84dec487c8d4af4ed40501c9c`
- Registered model: `student-depression` version **2**
- UI (local): http://localhost:15000/#/models/student-depression/versions/2

Promotion to `@champion` is decided after this report by `src/promote.py`.
