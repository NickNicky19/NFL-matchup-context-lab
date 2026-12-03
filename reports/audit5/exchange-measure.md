# H1 grade exchange transfer and retention

The observed grade amendment weighs **11,025 bytes**. It updates 83 of 2,303 cases for a recipient already holding the 124,881-byte original crosswalk. Against a complete update that reuses the same ordered case index, the amendment avoids 3,850 bytes (25.88%). Against a full update that repeats every case fingerprint, the measured difference is 103,457 bytes (90.37%). These percentages depend on the encoding and the prior copy at the receiver.

| Recipient or storage scenario | Update transfer | Prior plus update, retained separately |
|---|---:|---:|
| Resident crosswalk, actual amendment | 11,025 B | 135,906 B |
| Resident crosswalk, full ordered grade array | 14,875 B | 139,756 B |
| Resident crosswalk, full individually addressed update | 114,482 B | 239,363 B |
| First acquisition, both actual packets | 135,906 B | 135,906 B |
| First acquisition, self-contained equivalent history | 136,370 B | 136,370 B |

The three complete representations are local comparison artifacts. Each preserves every prior assertion and changed source clock either in its own bytes or via the identified resident crosswalk. The dense alternative sends an explicit current grade for every original ordinal and references the known case index. The individually addressed alternative also repeats every original full-offer fingerprint. Each generated representation recreated the exact original two JSON streams, including earlier unknown outcomes. The original stored compressed files also reproduced byte for byte.

All 2,303 original identities were reopened against Session C's frozen case file. Ordinal and full-offer fingerprint had to agree. The 44 numerical additions and 39 statistical DNPs produced 1,204 Under, 1,038 Over, 55 DNP and six unresolved. All three full encodings returned the established complete grade SHA-256 `9c45553c202beb60878e86c68faccfe5dacf76e513906e7f4ed6eeeefd1788ee`. The checker compared each of the 83 final-event and 83 final-roster response hashes and collection times with the source manifest. Publisher update times were absent on these records. No bookmaker settlement is inferred.

These are measurements of encoded bytes on the Lab side. The historical vendor bodies, models, private forecasts and price records were excluded from the exchange. Recipient network usage, data retention policy, execution time, paid resources and predictive performance require evidence from the consuming owner. A fresh receiver must account for the original crosswalk as well as the amendment. [Measured byte counts and artifact SHA-256 values](exchange-measure.json) · [Original data-transfer receipt](../audit4/consumer-readbacks.json) · [Verified grading study](../audit4/probability-final-labels.md)
