# Draft evaluation

- Sample size: 30
- Mode: configured LLM
- Actual model-generated predictions: 120
- Model-generated predictions used for scoring: 30
- Model-generated predictions used for repeated-run variation: 90
- Average drafting time: 2526.917 ms per sample

## Tag performance

| Tag | Precision | Recall | F1 |
|---|---:|---:|---:|
| 3d_printing | 1.000 | 0.833 | 0.909 |
| electronics | 0.857 | 1.000 | 0.923 |
| laser_cutting | 0.000 | 0.000 | 0.000 |
| metalwork | 1.000 | 0.833 | 0.909 |
| repair | 0.818 | 1.000 | 0.900 |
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

- S06: tags expected=['software'], predicted=['software', 'electronics']; needs_review expected=False, predicted=False
- S12: tags expected=['electronics', 'metalwork'], predicted=['electronics', 'repair']; needs_review expected=False, predicted=False
- S15: tags expected=['3d_printing', 'textiles'], predicted=['3d_printing', 'textiles', 'repair']; needs_review expected=False, predicted=False
- S16: tags expected=['3d_printing', 'electronics'], predicted=['electronics']; needs_review expected=False, predicted=False

## Repeated-run variation

- Changed output comparisons: 19/60 (0.317)

## Limitations

The labelled set contains only 30 short examples. These metrics describe this sample and do not establish performance on other applicants, areas, languages, or uncommon edge cases. The sample has no laser_cutting positives or predictions, so its zero precision/recall/F1 use a zero-when-undefined convention. The offline keyword baseline was developed against the provided synthetic examples, so these scores are an in-sample check rather than an independent test. In offline mode repeated runs are expected to be identical; this does not measure hosted model variability.
