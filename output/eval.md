# Draft evaluation

- Sample size: 30
- Mode: offline deterministic
- Actual model-generated predictions: 0
- Model-generated predictions used for scoring: 0
- Model-generated predictions used for repeated-run variation: 0
- Average drafting time: 0.019 ms per sample

## Tag performance

| Tag | Precision | Recall | F1 |
|---|---:|---:|---:|
| 3d_printing | 1.000 | 1.000 | 1.000 |
| electronics | 1.000 | 1.000 | 1.000 |
| laser_cutting | 0.000 | 0.000 | 0.000 |
| metalwork | 1.000 | 1.000 | 1.000 |
| repair | 1.000 | 1.000 | 1.000 |
| software | 1.000 | 1.000 | 1.000 |
| textiles | 1.000 | 1.000 | 1.000 |
| woodworking | 1.000 | 1.000 | 1.000 |

## Needs review

- Accuracy: 1.000
- Precision: 1.000
- Recall: 1.000
- F1: 1.000

| | Predicted no | Predicted yes |
|---|---:|---:|
| Actual no | 26 | 0 |
| Actual yes | 0 | 4 |

## Disagreements

- None.

## Repeated-run variation

- Changed output comparisons: 0/60 (0.000)

## Limitations

The labelled set contains only 30 short examples. These metrics describe this sample and do not establish performance on other applicants, areas, languages, or uncommon edge cases. The sample has no laser_cutting positives or predictions, so its zero precision/recall/F1 use a zero-when-undefined convention. The offline keyword baseline was developed against the provided synthetic examples, so these scores are an in-sample check rather than an independent test. In offline mode repeated runs are expected to be identical; this does not measure hosted model variability.
