# PM2.5 data coverage

Created by `uv run python -m aqi.ingest.coverage`. Do not edit by hand.

- Period: 2025-03-01 to 2026-12-19 (Indian days, 659 days)
- An hour counts if it has at least one reading of 0 or more. A day is usable with 16 or more hours.
- Spike and stuck-sensor checks are not applied yet, so final coverage may be lower.
- **GO: 15 of 19 stations have at least 70% of hours (need 5).**

| Station | City | OpenAQ ID | Hours | Usable days | Longest gap (days) | Pass |
|---|---|---|---|---|---|---|
| US Embassy | Delhi | 8118 | 93.7% | 615 (93.3%) | 15 | yes |
| Nehru Nagar | Delhi | 8365 | 91.4% | 604 (91.7%) | 10 | yes |
| DTU | Delhi | 5626 | 91.3% | 602 (91.4%) | 10 | yes |
| Knowledge Park V | Greater Noida | 6986 | 90.7% | 596 (90.4%) | 10 | yes |
| Dwarka Sector 8 | Delhi | 6931 | 90.3% | 595 (90.3%) | 10 | yes |
| Dhyan Chand Stadium | Delhi | 6929 | 90.0% | 596 (90.4%) | 10 | yes |
| Sanjay Nagar | Ghaziabad | 10919 | 89.2% | 586 (88.9%) | 10 | yes |
| Vivek Vihar | Delhi | 6938 | 89.0% | 579 (87.9%) | 11 | yes |
| Jahangirpuri | Delhi | 8235 | 88.6% | 588 (89.2%) | 10 | yes |
| Najafgarh | Delhi | 10488 | 88.5% | 584 (88.6%) | 10 | yes |
| Knowledge Park III | Greater Noida | 6978 | 87.1% | 569 (86.3%) | 10 | yes |
| Sector 1 | Noida | 6980 | 86.8% | 561 (85.1%) | 10 | yes |
| Vasundhara | Ghaziabad | 5665 | 85.4% | 549 (83.3%) | 10 | yes |
| Gwal Pahari | Gurugram | 10921 | 84.9% | 555 (84.2%) | 10 | yes |
| Loni | Ghaziabad | 7005 | 81.4% | 527 (80.0%) | 10 | yes |
| Sector 51 | Gurugram | 10825 | 63.1% | 415 (63.0%) | 181 | no |
| Sector 11 | Faridabad | 10908 | 61.0% | 398 (60.4%) | 182 | no |
| Nathu Colony, Ballabgarh | Faridabad | 6972 | 56.5% | 374 (56.8%) | 220 | no |
| Teri Gram | Gurugram | 10900 | 52.2% | 322 (48.9%) | 183 | no |

Data: OpenAQ and the original station owners (CC BY 4.0).
