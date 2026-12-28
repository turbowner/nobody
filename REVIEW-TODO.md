# 审查建议（未处理）

- digital-human/speak.py `find_words`：自动找逐字时间只比对总时长，同目录下两段时长相近的配音可能认错。现在认错时会因为文字和声音吻合度低而提示，但不能保证每次都发现。
- digital-human/visemes.py `to_units`：英文和数字连写的词（如 `GPT4`）只念了英文部分，数字没有口型。
- digital-human/server.mjs：人头文件如果是指向别处的符号链接，仍会读到链接目标。
- digital-human/speak.py：默认名的成片已存在时，直接用 `--no-video` 不会找到旁边手改过的语气文件，要用 `--moods` 指定。
- digital-human/visemes.py：很短又没有逐字时间的配音（几秒），自动听写的时间不准，对位的把握也低，偏差可能到 0.2 秒。
