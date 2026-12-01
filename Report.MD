# Model report: student depression classifier

| metric | value |
|---|---|
| accuracy | 0.8455 |
| precision | 0.8589 |
| recall | 0.8810 |
| f1 | 0.8698 |
| roc_auc | 0.9194 |

## Confusion matrix (test split)

| | predicted 0 | predicted 1 |
|---|---|---|
| **actual 0** | 1840 | 473 |
| **actual 1** | 389 | 2879 |

## MLflow

- Run: `8dbfd4e4d1a34af999dadcf112e640bf`
- Registered model: `student-depression` version **2**
- UI (local): http://localhost:5000/#/models/student-depression/versions/2

Promotion to `@champion` is decided after this report by `src/promote.py`.
