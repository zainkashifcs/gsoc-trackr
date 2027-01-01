# Adaptive Depth & SQLite Performance Benchmark (v0.3)

- Mean cold `instant` (empty match-cache, warm SQLite): **9.055 s**
- Mean warm `instant` (warm match-cache, zero network): **0.188 s** (max 0.242 s, target <5 s)
- Mean `standard` (bounded live checks): **1.263 s** (max 2.068 s, target <20 s)

| Profile | Cold instant | Warm instant | Standard | Top organisations |
| --- | ---: | ---: | ---: | --- |
| `cpp_quant` | 11.239 s | 0.238 s | 2.068 s | Ste||ar group, NumFOCUS, CERN-HSF |
| `python_ml` | 8.423 s | 0.242 s | 1.368 s | Machine Learning for Science (ML4SCI), NumFOCUS, CERN-HSF |
| `rust_systems` | 8.943 s | 0.142 s | 0.169 s | The Rust Foundation, GNU Compiler Collection (GCC), QEMU |
| `java_backend` | 8.397 s | 0.151 s | 1.390 s | checkstyle, JBoss Community, The JPF team |
| `ts_fullstack` | 8.327 s | 0.171 s | 1.243 s | Sugar Labs, rocket.chat, cBioPortal for Cancer Genomics |
| `first_timer` | 9.002 s | 0.181 s | 1.341 s | Python Software Foundation, JSON Schema, Drupal Association |
