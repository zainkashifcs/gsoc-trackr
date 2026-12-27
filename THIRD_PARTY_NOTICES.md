# Third-party notices

GSoC Trackr is under the [MIT licence](LICENSE). It has no dependencies at run time. A program compared its code with the source of the 22 tools in [docs/COMPETITORS.md](docs/COMPETITORS.md) on 27 December 2026 and found no four lines in a row that are the same.

## A method from an MIT-licensed project

`benchmarks/replays.py` rebuilds the forecasts of other tools for past years. Its method C2 follows the definitions in `build_features.py` and `train_model.py` of [ChetanDevv06/gsoc-2027-org-predictor](https://github.com/ChetanDevv06/gsoc-2027-org-predictor):

```
MIT License

Copyright (c) 2026 Chetan Jagadeesha

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The other methods in that file were written from what the tools publish about themselves. Two of those tools, starDust1703/Orglytics and bhanu2006-24/GSOC-planner, have no licence. Their method is described there and none of their code is used.

## Quotations

- Pages on [developers.google.com](https://developers.google.com/open-source/gsoc/faq) are quoted under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The quotations are unchanged and carry their link.
- Rules of open source projects on AI and contact are quoted sentence by sentence with their link, in the policy benchmark, the tests and the documents. They belong to their authors.

## Tools for development

They are not part of the package: hatchling, pytest, pytest-cov and Ruff (MIT), coverage (Apache-2.0), scikit-learn (BSD-3-Clause, for one benchmark).
