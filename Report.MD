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

- Run: `a6830d1b6e0946919d292daca428107a`
- Registered model: `student-depression` version **1**
- UI (local): http://localhost:5000/#/models/student-depression/versions/1

Promotion to `@champion` is decided after this report by `src/promote.py`.
