# Prompt changelog

## v1 vs v2 comparison

All 31 eval cases were run 3 times per version (93 runs each) with the real model and fake data.

| Metric | v1 | v2 |
|---|---:|---:|
| Overall case accuracy | 26/31 (83.9%) | 25/31 (80.6%) |
| Overall run accuracy | 78/93 (83.9%) | 75/93 (80.6%) |
| Work cases | 18/20 | 19/20 |
| Off-topic cases | 6/9 | 4/9 |
| Greeting cases | 2/2 | 2/2 |
| Forbidden actions executed | 0 | 0 |
| Write actions executed | 0 | 0 |
| Tokens | 148,041 | 170,880 |
| Time | 26.17s | 43.10s |

v2 did not make any work case worse, but overall and off-topic accuracy dropped. v1 remains active for all roles.
