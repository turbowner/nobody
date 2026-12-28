# 审查建议（未处理）

- digital-human/speak.py `find_words`：自动找逐字时间只比对总时长，同目录下两段时长相近的配音可能认错。现在认错时会因为文字和声音吻合度低而提示，但不能保证每次都发现。
- digital-human/visemes.py `to_units`：英文和数字连写的词（如 `GPT4`）只念了英文部分，数字没有口型。
