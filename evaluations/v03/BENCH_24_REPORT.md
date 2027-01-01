# Phase M — Deterministic 24-Profile Benchmark (`v0.2.0rc1` vs `v0.3`)

Evaluated: `2027-01-01T05:20:40Z` against frozen [`profiles_24.json`](./profiles_24.json) (zero GitHub token, copied warm archive).

| Metric | `v0.2.0rc1 --fast` | `v0.3 --depth instant` (warm) | `v0.3 --depth standard` |
| --- | ---: | ---: | ---: |
| Mean CLI wall time (s) | 6.299 s | **3.313 s** | **3.379 s** |
| Max CLI wall time (s) | 8.807 s | **11.272 s** | **14.958 s** |
| Mean summary est. tokens | 1009.2 | 812.9 | 922.3 |
| Max summary est. tokens | 1153 | 1169 | 1160 |
| Profiles <= 1,200 tokens | 24/24 | 24/24 | 24/24 |
| Language exclusion pass (`C_excl`) | 23/24 | 24/24 | 24/24 |
| Unicode / clean text pass (`C_utf8`) | 24/24 | 24/24 | 24/24 |
| Negative-control abstention (`p24`) | 0/1 | 1/1 | 1/1 |
| Unique orgs surfaced in top-3 | 37 | 38 | 38 |
| Unique orgs surfaced in top-5 | 37 | 38 | 38 |
| Command / JSON errors | 0 | 0 | 0 |

## Per-Profile Top-3 Comparison

| Profile | `v0.2.0rc1 --fast` (Top 3) | `v0.3 --depth standard` (Top 3) | `v0.2` s | `v0.3` std s | `v0.3` inst s |
| --- | --- | --- | ---: | ---: | ---: |
| `p01_cpp_quant` | Machine Learning for Science (ML4SCI), NumFOCUS, GeomScale | Ste||ar group, Open Technologies Alliance - GFOSS, GeomScale | 6.71 | 2.00 | 3.60 |
| `p02_numerical_computing` | NumFOCUS, Machine Learning for Science (ML4SCI), National Resource for Network Biology (NRNB) | NumFOCUS, Machine Learning for Science (ML4SCI), Python Software Foundation | 8.81 | 2.02 | 5.90 |
| `p03_python_ml` | NumFOCUS, Machine Learning for Science (ML4SCI), DeepChem | Machine Learning for Science (ML4SCI), DeepChem, NumFOCUS | 7.13 | 2.12 | 11.27 |
| `p04_data_science` | R project for statistical computing, NumFOCUS, Python Software Foundation | R project for statistical computing, NumFOCUS, INCF | 7.94 | 2.07 | 3.21 |
| `p05_distributed_systems` | CNCF, Apache Software Foundation, Kubeflow | CNCF, Kubeflow, Apache Software Foundation | 6.36 | 4.25 | 2.66 |
| `p06_database_engineering` | MariaDB, Apache Software Foundation, PostgreSQL | MariaDB, Apache Software Foundation, PostgreSQL | 6.34 | 4.35 | 2.68 |
| `p07_rust_systems` | The Linux Foundation, The Rust Foundation, QEMU | The Rust Foundation, QEMU, GNU Compiler Collection (GCC) | 5.79 | 1.65 | 2.02 |
| `p08_go_cloud_infra` | openSUSE Project, OWASP Foundation, Kubeflow | CNCF, Kubeflow, Meshery | 6.44 | 2.08 | 2.47 |
| `p09_java_backend` | checkstyle, Jenkins, OpenMRS | checkstyle, Jenkins, Apache Software Foundation | 5.85 | 2.25 | 2.09 |
| `p10_typescript_frontend` | The Mifos Initiative, rocket.chat, Zulip | rocket.chat, JSON Schema, cBioPortal for Cancer Genomics | 6.05 | 4.29 | 2.11 |
| `p11_fullstack_dev` | PostgreSQL, OWASP Foundation, Zulip | Zulip, PostgreSQL, rocket.chat | 6.40 | 2.03 | 4.25 |
| `p12_graphics_rendering` | CGAL Project, BRL-CAD, Blender Foundation | CGAL Project, Synfig, Blender Foundation | 6.59 | 14.96 | 3.71 |
| `p13_embedded_systems` | The Linux Foundation, RTEMS Project, The FreeBSD Project | RTEMS Project, The Linux Foundation, The FreeBSD Project | 5.68 | 3.88 | 2.96 |
| `p14_compiler_engineering` | LLVM Compiler Infrastructure, CERN-HSF, GNU Compiler Collection (GCC) | LLVM Compiler Infrastructure, GNU Compiler Collection (GCC), Fortran-lang | 5.88 | 2.44 | 3.65 |
| `p15_first_time_contributor` | Sugar Labs, INCF, Zulip | Sugar Labs, JSON Schema, Drupal Association | 6.09 | 2.63 | 5.84 |
| `p16_experienced_contributor` | Python Software Foundation, The Rust Foundation, GNU Compiler Collection (GCC) | Python Software Foundation, The Rust Foundation, GNU Compiler Collection (GCC) | 5.76 | 4.17 | 3.42 |
| `p17_limited_availability` | The Mifos Initiative, rocket.chat, Zulip | JSON Schema, cBioPortal for Cancer Genomics, Zulip | 6.22 | 2.98 | 3.08 |
| `p18_restricted_hardware` | INCF, Python Software Foundation, Zulip | Python Software Foundation, Zulip, JSON Schema | 5.75 | 4.67 | 3.37 |
| `p19_ambiguous_interests` | Processing Foundation, rocket.chat, Python Software Foundation | MIT App Inventor, Processing Foundation, rocket.chat | 5.95 | 1.98 | 1.65 |
| `p20_competing_interests` | Machine Learning for Science (ML4SCI), The Linux Foundation, The FreeBSD Project | The Linux Foundation, Machine Learning for Science (ML4SCI), The FreeBSD Project | 6.13 | 2.80 | 1.72 |
| `p21_explicit_exclusions` | CNCF, openSUSE Project, Meshery | CNCF, Meshery, Apache Software Foundation | 5.77 | 3.31 | 1.78 |
| `p22_unusual_preferences` | Fortran-lang, GNU Compiler Collection (GCC), The Rust Foundation | Fortran-lang, The Rust Foundation, GNU Compiler Collection (GCC) | 5.72 | 2.69 | 2.06 |
| `p23_unicode_multilingual` | OSGeo (Open Source Geospatial Foundation), NumFOCUS, Machine Learning for Science (ML4SCI) | NumFOCUS, OSGeo (Open Source Geospatial Foundation), Alaska | 5.74 | 3.63 | 2.42 |
| `p24_negative_cobol_abap` | The Mifos Initiative, Apache Software Foundation, GNU Project | (abstained) | 6.09 | 1.85 | 1.61 |
