# Third-party work

- `model/lume_encoder.onnx` and `model/lume_vocab.txt` come from [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) (sentence-transformers), under the Apache License 2.0, in `LICENSE-APACHE.txt`. Changes: vocabulary cut to English and Portuguese, weights converted to 8 bits.
- `model/lume_intents.json` was trained with data from OpenAssistant oasst2 and Aya Dataset (Apache 2.0), Tatoeba (tatoeba.org, CC BY 2.0 FR) and WildChat-1M (Allen Institute for AI, ODC-BY). It holds only numbers, no text from them.
- `static/dotgothic16.woff2` ([DotGothic16](https://github.com/fontworks-fonts/DotGothic16)) and `static/workbench.woff2` ([Workbench](https://github.com/jenskutilek/homecomputer-fonts)) are under the SIL Open Font License 1.1, in `LICENSE-OFL.txt`. Changes: only Latin characters.
