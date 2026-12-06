# Draft evaluation

- Sample size: 30
- Mode: offline deterministic
- Average drafting time: 0.016 ms per sample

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

- Accuracy: 0.133
- Precision: 0.133
- Recall: 1.000
- F1: 0.235

| | Predicted no | Predicted yes |
|---|---:|---:|
| Actual no | 0 | 26 |
| Actual yes | 0 | 4 |

## Disagreements

- S01: tags expected=['repair'], predicted=['repair']; needs_review expected=False, predicted=True
- S02: tags expected=['3d_printing', 'software'], predicted=['3d_printing', 'software']; needs_review expected=False, predicted=True
- S03: tags expected=['repair'], predicted=['repair']; needs_review expected=False, predicted=True
- S04: tags expected=['electronics', 'repair'], predicted=['electronics', 'repair']; needs_review expected=False, predicted=True
- S05: tags expected=['software'], predicted=['software']; needs_review expected=False, predicted=True
- S06: tags expected=['software'], predicted=['software']; needs_review expected=False, predicted=True
- S07: tags expected=['textiles'], predicted=['textiles']; needs_review expected=False, predicted=True
- S08: tags expected=['repair'], predicted=['repair']; needs_review expected=False, predicted=True
- S09: tags expected=['metalwork', 'repair'], predicted=['metalwork', 'repair']; needs_review expected=False, predicted=True
- S10: tags expected=['3d_printing'], predicted=['3d_printing']; needs_review expected=False, predicted=True
- S11: tags expected=['electronics', 'woodworking'], predicted=['woodworking', 'electronics']; needs_review expected=False, predicted=True
- S12: tags expected=['electronics', 'metalwork'], predicted=['electronics', 'metalwork']; needs_review expected=False, predicted=True
- S13: tags expected=['metalwork'], predicted=['metalwork']; needs_review expected=False, predicted=True
- S14: tags expected=['software', 'textiles'], predicted=['textiles', 'software']; needs_review expected=False, predicted=True
- S15: tags expected=['3d_printing', 'textiles'], predicted=['3d_printing', 'textiles']; needs_review expected=False, predicted=True
- S16: tags expected=['3d_printing', 'electronics'], predicted=['electronics', '3d_printing']; needs_review expected=False, predicted=True
- S17: tags expected=['repair'], predicted=['repair']; needs_review expected=False, predicted=True
- S18: tags expected=['3d_printing', 'metalwork'], predicted=['3d_printing', 'metalwork']; needs_review expected=False, predicted=True
- S19: tags expected=['metalwork', 'repair'], predicted=['metalwork', 'repair']; needs_review expected=False, predicted=True
- S20: tags expected=['software', 'textiles'], predicted=['textiles', 'software']; needs_review expected=False, predicted=True
- S21: tags expected=['woodworking'], predicted=['woodworking']; needs_review expected=False, predicted=True
- S22: tags expected=['electronics', 'repair'], predicted=['electronics', 'repair']; needs_review expected=False, predicted=True
- S23: tags expected=['woodworking'], predicted=['woodworking']; needs_review expected=False, predicted=True
- S24: tags expected=['woodworking'], predicted=['woodworking']; needs_review expected=False, predicted=True
- S25: tags expected=['textiles'], predicted=['textiles']; needs_review expected=False, predicted=True
- S26: tags expected=['metalwork'], predicted=['metalwork']; needs_review expected=False, predicted=True

## Repeated-run variation

- Changed output comparisons: 0/60 (0.000)

## Limitations

The labelled set contains only 30 short examples. These metrics describe this sample and do not establish performance on other applicants, areas, languages, or uncommon edge cases. The offline keyword baseline was developed against the provided synthetic examples, so these scores are an in-sample check rather than an independent test. In offline mode repeated runs are expected to be identical; this does not measure hosted model variability.
