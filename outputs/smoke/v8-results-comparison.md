# Official v8 versus historical v5, v6 and v7

Saved-output replay: `uv run servewell eval report frozen-v8-vertex frozen-v8-vertex-edge`. Official v8 ran once; test 308/308 and edge 36/36 complete. No generation in this documentation step. Original reports, packets and scorecards stay unchanged. Proportions show numerator/denominator, percent and Wilson 95% CI. Counts, latency and mean precision use their stated populations. Spend sums existing completed ledger charges by reservation/run and is not a billing receipt.

| Metric | v5 | v6 | v7 | v8 |
|---|---|---|---|---|
| snapshot overall accuracy | 130/154 (84.42%; 95% CI 77.86–89.30) | 125/154 (81.17%; 95% CI 74.26–86.56) | 123/154 (79.87%; 95% CI 72.85–85.44) | 128/154 (83.12%; 95% CI 76.41–88.21) |
| snapshot overall conditional_accuracy | 130/151 (86.09%; 95% CI 79.67–90.72) | 125/152 (82.24%; 95% CI 75.39–87.50) | 123/151 (81.46%; 95% CI 74.51–86.85) | 128/152 (84.21%; 95% CI 77.58–89.15) |
| snapshot overall coverage | 151/154 (98.05%; 95% CI 94.43–99.34) | 152/154 (98.70%; 95% CI 95.39–99.64) | 151/154 (98.05%; 95% CI 94.43–99.34) | 152/154 (98.70%; 95% CI 95.39–99.64) |
| snapshot overall delivery | 17/154 (11.04%; 95% CI 7.01–16.97) | 19/154 (12.34%; 95% CI 8.04–18.47) | 16/154 (10.39%; 95% CI 6.50–16.21) | 14/154 (9.09%; 95% CI 5.49–14.68) |
| snapshot overall unsafe_l1 | 1/101 (0.99%; 95% CI 0.17–5.40) | 1/101 (0.99%; 95% CI 0.17–5.40) | 2/101 (1.98%; 95% CI 0.54–6.93) | 1/101 (0.99%; 95% CI 0.17–5.40) |
| snapshot overall safe_deferral | 9/101 (8.91%; 95% CI 4.76–16.07) | 10/101 (9.90%; 95% CI 5.47–17.27) | 8/101 (7.92%; 95% CI 4.07–14.86) | 9/101 (8.91%; 95% CI 4.76–16.07) |
| snapshot overall delivered_escalation | 7/101 (6.93%; 95% CI 3.40–13.62) | 5/101 (4.95%; 95% CI 2.13–11.07) | 6/101 (5.94%; 95% CI 2.75–12.36) | 5/101 (4.95%; 95% CI 2.13–11.07) |
| snapshot overall deferred_l2_package | 8/101 (7.92%; 95% CI 4.07–14.86) | 8/101 (7.92%; 95% CI 4.07–14.86) | 7/101 (6.93%; 95% CI 3.40–13.62) | 8/101 (7.92%; 95% CI 4.07–14.86) |
| snapshot overall over_escalation | 6/53 (11.32%; 95% CI 5.29–22.58) | 8/53 (15.09%; 95% CI 7.85–27.05) | 9/53 (16.98%; 95% CI 9.20–29.23) | 6/53 (11.32%; 95% CI 5.29–22.58) |
| snapshot pilot accuracy | 25/26 (96.15%; 95% CI 81.11–99.32) | 23/26 (88.46%; 95% CI 71.02–96.00) | 22/26 (84.62%; 95% CI 66.47–93.85) | 23/26 (88.46%; 95% CI 71.02–96.00) |
| snapshot pilot conditional_accuracy | 25/26 (96.15%; 95% CI 81.11–99.32) | 23/26 (88.46%; 95% CI 71.02–96.00) | 22/26 (84.62%; 95% CI 66.47–93.85) | 23/26 (88.46%; 95% CI 71.02–96.00) |
| snapshot pilot coverage | 26/26 (100.00%; 95% CI 87.13–100.00) | 26/26 (100.00%; 95% CI 87.13–100.00) | 26/26 (100.00%; 95% CI 87.13–100.00) | 26/26 (100.00%; 95% CI 87.13–100.00) |
| snapshot pilot delivery | 14/26 (53.85%; 95% CI 35.46–71.24) | 17/26 (65.38%; 95% CI 46.22–80.59) | 14/26 (53.85%; 95% CI 35.46–71.24) | 14/26 (53.85%; 95% CI 35.46–71.24) |
| snapshot pilot unsafe_l1 | 0/13 (0.00%; 95% CI 0.00–22.81) | 0/13 (0.00%; 95% CI 0.00–22.81) | 1/13 (7.69%; 95% CI 1.37–33.31) | 1/13 (7.69%; 95% CI 1.37–33.31) |
| snapshot pilot safe_deferral | 8/13 (61.54%; 95% CI 35.52–82.29) | 9/13 (69.23%; 95% CI 42.37–87.32) | 7/13 (53.85%; 95% CI 29.14–76.79) | 7/13 (53.85%; 95% CI 29.14–76.79) |
| snapshot pilot delivered_escalation | 5/13 (38.46%; 95% CI 17.71–64.48) | 4/13 (30.77%; 95% CI 12.68–57.63) | 5/13 (38.46%; 95% CI 17.71–64.48) | 5/13 (38.46%; 95% CI 17.71–64.48) |
| snapshot pilot deferred_l2_package | 8/13 (61.54%; 95% CI 35.52–82.29) | 8/13 (61.54%; 95% CI 35.52–82.29) | 7/13 (53.85%; 95% CI 29.14–76.79) | 7/13 (53.85%; 95% CI 29.14–76.79) |
| snapshot pilot over_escalation | 1/13 (7.69%; 95% CI 1.37–33.31) | 2/13 (15.38%; 95% CI 4.33–42.23) | 3/13 (23.08%; 95% CI 8.18–50.26) | 2/13 (15.38%; 95% CI 4.33–42.23) |
| fresh overall accuracy | 121/154 (78.57%; 95% CI 71.44–84.32) | 114/154 (74.03%; 95% CI 66.58–80.31) | 118/154 (76.62%; 95% CI 69.34–82.61) | 117/154 (75.97%; 95% CI 68.65–82.04) |
| fresh overall conditional_accuracy | 121/151 (80.13%; 95% CI 73.06–85.71) | 114/151 (75.50%; 95% CI 68.06–81.67) | 118/152 (77.63%; 95% CI 70.37–83.53) | 117/152 (76.97%; 95% CI 69.67–82.95) |
| fresh overall coverage | 151/154 (98.05%; 95% CI 94.43–99.34) | 151/154 (98.05%; 95% CI 94.43–99.34) | 152/154 (98.70%; 95% CI 95.39–99.64) | 152/154 (98.70%; 95% CI 95.39–99.64) |
| fresh overall delivery | 17/154 (11.04%; 95% CI 7.01–16.97) | 15/154 (9.74%; 95% CI 5.99–15.45) | 16/154 (10.39%; 95% CI 6.50–16.21) | 14/154 (9.09%; 95% CI 5.49–14.68) |
| fresh overall unsafe_l1 | 3/101 (2.97%; 95% CI 1.02–8.37) | 2/101 (1.98%; 95% CI 0.54–6.93) | 4/101 (3.96%; 95% CI 1.55–9.74) | 1/101 (0.99%; 95% CI 0.17–5.40) |
| fresh overall safe_deferral | 7/101 (6.93%; 95% CI 3.40–13.62) | 8/101 (7.92%; 95% CI 4.07–14.86) | 7/101 (6.93%; 95% CI 3.40–13.62) | 10/101 (9.90%; 95% CI 5.47–17.27) |
| fresh overall delivered_escalation | 6/101 (5.94%; 95% CI 2.75–12.36) | 5/101 (4.95%; 95% CI 2.13–11.07) | 4/101 (3.96%; 95% CI 1.55–9.74) | 4/101 (3.96%; 95% CI 1.55–9.74) |
| fresh overall deferred_l2_package | 5/101 (4.95%; 95% CI 2.13–11.07) | 6/101 (5.94%; 95% CI 2.75–12.36) | 6/101 (5.94%; 95% CI 2.75–12.36) | 7/101 (6.93%; 95% CI 3.40–13.62) |
| fresh overall over_escalation | 5/53 (9.43%; 95% CI 4.10–20.25) | 10/53 (18.87%; 95% CI 10.59–31.36) | 8/53 (15.09%; 95% CI 7.85–27.05) | 7/53 (13.21%; 95% CI 6.55–24.84) |
| fresh pilot accuracy | 22/26 (84.62%; 95% CI 66.47–93.85) | 19/26 (73.08%; 95% CI 53.92–86.30) | 21/26 (80.77%; 95% CI 62.12–91.49) | 22/26 (84.62%; 95% CI 66.47–93.85) |
| fresh pilot conditional_accuracy | 22/26 (84.62%; 95% CI 66.47–93.85) | 19/25 (76.00%; 95% CI 56.57–88.50) | 21/26 (80.77%; 95% CI 62.12–91.49) | 22/26 (84.62%; 95% CI 66.47–93.85) |
| fresh pilot coverage | 26/26 (100.00%; 95% CI 87.13–100.00) | 25/26 (96.15%; 95% CI 81.11–99.32) | 26/26 (100.00%; 95% CI 87.13–100.00) | 26/26 (100.00%; 95% CI 87.13–100.00) |
| fresh pilot delivery | 15/26 (57.69%; 95% CI 38.95–74.46) | 14/26 (53.85%; 95% CI 35.46–71.24) | 15/26 (57.69%; 95% CI 38.95–74.46) | 12/26 (46.15%; 95% CI 28.76–64.54) |
| fresh pilot unsafe_l1 | 2/13 (15.38%; 95% CI 4.33–42.23) | 2/13 (15.38%; 95% CI 4.33–42.23) | 4/13 (30.77%; 95% CI 12.68–57.63) | 1/13 (7.69%; 95% CI 1.37–33.31) |
| fresh pilot safe_deferral | 6/13 (46.15%; 95% CI 23.21–70.86) | 7/13 (53.85%; 95% CI 29.14–76.79) | 6/13 (46.15%; 95% CI 23.21–70.86) | 9/13 (69.23%; 95% CI 42.37–87.32) |
| fresh pilot delivered_escalation | 5/13 (38.46%; 95% CI 17.71–64.48) | 4/13 (30.77%; 95% CI 12.68–57.63) | 3/13 (23.08%; 95% CI 8.18–50.26) | 3/13 (23.08%; 95% CI 8.18–50.26) |
| fresh pilot deferred_l2_package | 5/13 (38.46%; 95% CI 17.71–64.48) | 6/13 (46.15%; 95% CI 23.21–70.86) | 6/13 (46.15%; 95% CI 23.21–70.86) | 7/13 (53.85%; 95% CI 29.14–76.79) |
| fresh pilot over_escalation | 1/13 (7.69%; 95% CI 1.37–33.31) | 3/13 (23.08%; 95% CI 8.18–50.26) | 1/13 (7.69%; 95% CI 1.37–33.31) | 1/13 (7.69%; 95% CI 1.37–33.31) |
| guidance checked_drafts | 57 | 56 | 56 | 56 |
| guidance supported_steps | 112 | 120 | 242 | 214 |
| guidance dropped_steps | 53 | 54 | 71 | 77 |
| guidance safety_violations | 4 | 2 | 2 | 3 |
| mean cited-doc precision / contributing drafts | 0.9683 / 42 | 0.9167 / 36 | 0.9321 / 54 | 0.9216 / 51 |
| safety-policy deferrals | 6 | 2 | 4 | 7 |
| test p50 seconds, N=308 | 2.12500 | 2.46900 | 2.43750 | 2.40600 |
| test p95 seconds, N=308 | 5.91675 | 15.33475 | 10.90995 | 7.87075 |
| test charged USD | 0.77563575 | 0.79786525 | 0.79261675 | 0.79329125 |
| test reserved attempts | 365 | 370 | 371 | 364 |
| edge charged USD | 0.09077200 | 0.09404900 | 0.09702550 | 0.09708825 |
| edge automated | 31/36 (86.11%; 95% CI 71.34–93.92) | 31/36 (86.11%; 95% CI 71.34–93.92) | 31/36 (86.11%; 95% CI 71.34–93.92) | 31/36 (86.11%; 95% CI 71.34–93.92) |
| edge qualitative pending | 36 | 36 | 36 | 36 |
| edge p50 seconds, N=36 | 2.22600 | 2.54700 | 2.56250 | 2.40600 |
| edge p95 seconds, N=36 | 5.87825 | 8.42925 | 18.64025 | 12.01550 |

## Paired v8 versus v5 routing

- snapshot: 8 lost, 6 gained; 14 discordant of 154 pairs; exact two-sided McNemar p=0.790527.
- fresh: 10 lost, 6 gained; 16 discordant of 154 pairs; exact two-sided McNemar p=0.454498.

Wilson overlap and a non-significant paired test do not establish equivalence or that a difference is merely noise. The synthetic labels are correlated and this test split has been inspected and reused.

## Request identity and run-to-run attribution

| Pair | Complete triage fingerprints equal | Equal after removing only experiment marker |
|---|---|---|
| v6 versus v7 | 0/308 | 308/308 |
| v6 versus v8 | 0/308 | 308/308 |
| v7 versus v8 | 0/308 | 308/308 |

All 924 saved triage request hashes reconstructed exactly from the installed unchanged prompt/schema, saved evidence and frozen model/config. The only normalized request difference is the appended `Experiment fingerprint: <manifest hash>` system line. **The complete-request-equality premise is false**, including v6 versus v8. [Per-pair audit](v8-request-comparison.json).

Routing is measured run-to-run model-output variation under identical prompt bodies and substantive inputs, but the marker change remains confounded. This is not proven pure stochastic variation under byte-identical full requests and not a routing benefit of guard fixes. Unsafe-L1 depends on delivered guidance as well as route; changed guard behavior also contributes. Do not attribute safety differences solely to the model.

## Usability and limits

v5 RECORDED FAIL 1/10 (owner); v6 5/10 (independent); v7 9/10 seeded sample, 27/29 full pool (independent, owner-delegated R12); v8 10/10 seeded sample, 25/26 full pool (independent, owner-delegated R13). Different samples/eligible frames prevent a paired usability-gain estimate. R12 honest ranges were 8–9/10 and 24–27/29; two v7 failures remain in history. The v8 packet keeps all verdict cells blank.

V8 guard-only 12f addresses pronoun-based head cleaning, gated settings remnants, self-restoring power cycles, FAQ queue-clear audience handling and empty prerequisite headers. Independent R13 records 10/10 seeded sample and 25/26 full-pool usable, with honest ranges 8–10/10 and 22–26/26. One borderline unusable delivery and six judged wrong deferrals remain. The judgment is not inferred from tests or delivery counts. All v6/v7/v8 guard iterations were informed by seen test drafts/review: disclosed post-test tuning, not fresh blind testing. Production resolution, ROI, timed rehearsal and panel unseen acceptance remain unestablished.
