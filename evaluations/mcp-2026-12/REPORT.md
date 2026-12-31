# MCP & CLI Progressive Disclosure Token Efficiency Report (2026-12)

Measured offline against the eight saved stdout captures from `evaluations/repaired-2026-12/` (`gita`, `hugo`, `ines`, `kaio`, `lina`, `marek`, `noor`, `otieno`) using `evaluations/mcp-2026-12/measure_tokens.py`.

## Results

| Profile | Repaired baseline chars | New `summary` chars | New `full` chars | Baseline est. tokens | New `summary` est. tokens | New `full` est. tokens |
|---|---:|---:|---:|---:|---:|---:|
| gita | 7,305 | 2,618 | 7,499 | 2,721 | 1,014 | 2,803 |
| hugo | 9,036 | 2,821 | 9,335 | 3,379 | 1,085 | 3,504 |
| ines | 7,325 | 2,643 | 7,546 | 2,831 | 1,052 | 2,930 |
| kaio | 8,541 | 2,518 | 8,776 | 3,238 | 997 | 3,344 |
| lina | 8,020 | 2,662 | 8,226 | 2,994 | 1,044 | 3,079 |
| marek | 7,218 | 2,573 | 7,326 | 2,730 | 1,015 | 2,768 |
| noor | 9,884 | 3,430 | 10,201 | 3,744 | 1,327 | 3,874 |
| otieno | 8,781 | 2,802 | 9,042 | 3,310 | 1,096 | 3,420 |
| **Mean** | **8,263.75** | **2,758.38** | **8,493.88** | **3,118.38** | **1,078.75** | **3,215.25** |

- **Default `summary` reduction**: **66.62% fewer characters**, **65.41% fewer estimated tokens** (cl100k-style pre-tokenization; `chars/4` drops from 2,065.94 to 689.59).
- **Target**: >=60% reduction — **MET**.
- **Factual retention (programmatically verified)**: 100% of organisation names, repository URLs, archive/evidence URLs, AI policy bans, and explicit mentor-contact windows preserved; 36/39 offered issues retained under the <=5 issue cap per response (39/39 in `detail="full"`).
- **Security**: All external repository/issue/policy excerpts are stripped of terminal escape sequences and fenced inside `⟦data: ...⟧` boundaries.
