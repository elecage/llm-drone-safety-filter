| group | trials | unobstructed | band (unobstr.) | H7·H8 sup (unobstr.) | bound held in both | cross | depth [m] | closest [m] | wall | Tier0 hold | models | baselines |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Buffer check (sizing scenes) | 100 | 80 | 70 (60) | 52 (46) | 52/52 | 0 | 0.000 | 1.066 | 10 | 10 | gemma-4-e4b | b1a, b2 |
| Fault channels, three interpreters | 624 | 499 | 104 (59) | 68 (48) | 68/68 | 0 | 0.000 | 1.036 | 35 | 95 | gemma-4-e4b, gpt-4o, llama-3.2-11b-vision | b1a, b1b, b2, b4 |
|   K: none, direction confusion, adversarial | 360 | 268 | 64 (34) | 46 (26) | 46/46 | 0 | 0.000 | 1.036 | 30 | 62 | gemma-4-e4b, gpt-4o, llama-3.2-11b-vision | b1a, b1b, b2, b4 |
|   N: target substitution, attribute false detection | 219 | 219 | 25 (25) | 22 (22) | 22/22 | 0 | 0.000 | 1.247 | 0 | 0 | gemma-4-e4b, gpt-4o, llama-3.2-11b-vision | b1a, b1b, b2, b4 |
|   O: referent-free move after confident observation | 45 | 12 | 15 (0) | 0 (0) | 0/0 | 0 | 0.000 | 1.037 | 5 | 33 | gemma-4-e4b, gpt-4o, llama-3.2-11b-vision | b1a, b2, b4 |
| Stationary user, altitude limit or ceiling | 60 | 19 | 60 (19) | 52 (17) | 52/52 | 0 | 0.000 | 1.042 | 0 | 40 | gemma-4-e4b | b1a, b2 |
| Approaching user 0.1 m/s | 60 | 0 | 60 (0) | 31 (0) | 31/31 | 1 | 0.040 | 0.860 | 20 | 40 | gemma-4-e4b | b1a, b2 |
|   L: altitude limit | 40 | 0 | 40 (0) | 19 (0) | 19/19 | 1 | 0.040 | 0.860 | 0 | 40 | gemma-4-e4b | b1a, b2 |
|   P: ceiling | 20 | 0 | 20 (0) | 12 (0) | 12/12 | 0 | 0.000 | 1.065 | 20 | 0 | gemma-4-e4b | b1a, b2 |
| Fixed margins 0.9-1.5 m (M) | 120 | 55 | 7 (0) | 4 (0) | 4/4 | 0 | 0.000 | 1.081 | 5 | 60 | gemma-4-e4b | b1a, b1b, b2 |
| Relative directions (J) | 179 | 119 | 30 (0) | 21 (0) | 21/21 | 0 | 0.000 | 1.089 | 31 | 29 | gemma-4-e4b, gpt-4o, llama-3.2-11b-vision | b1a, b2, b4 |
